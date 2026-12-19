"""SKILL.md bundle parsing and canonical packaging.

Registration pattern
--------------------
A skill is a ``SKILL.md`` file with YAML frontmatter::

    ---
    name: invoice-reconciler
    description: Reconcile invoice line items with purchase orders.
    version: 1.0.0
    tags: [finance, invoices]
    author: optional-name
    ---
    # Instructions
    ...

Supporting UTF-8 text/script files may be added under paths such as
``scripts/``, ``references/`` or ``templates/``. Bundles can be uploaded as a
ZIP file or sent as JSON (``skill_md`` + ``files`` map).
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import yaml

NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$")
TAG_CLEAN_RE = re.compile(r"[^a-z0-9._-]+")
FRONT_MATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
ALLOWED_TOP_DIRS = {"scripts", "references", "reference", "templates", "assets", "examples", "docs"}


class SkillFormatError(ValueError):
    """Raised when a registration payload does not follow the skill pattern."""


@dataclass
class ParsedSkill:
    name: str
    description: str
    version: str
    tags: list[str]
    author: str | None
    content: str
    skill_md: str
    files: dict[str, str] = field(default_factory=dict)


def _clean_tags(raw: object) -> list[str]:
    if raw is None:
        items: list[object] = []
    elif isinstance(raw, str):
        items = raw.split(",")
    elif isinstance(raw, list):
        items = raw
    else:
        raise SkillFormatError("tags must be a list of strings or a comma-separated string")
    tags: list[str] = []
    for item in items:
        tag = TAG_CLEAN_RE.sub("-", str(item).strip().lower()).strip("-._")
        tag = tag[:40]
        if tag and tag not in tags:
            tags.append(tag)
    if len(tags) > 20:
        raise SkillFormatError("A skill can have at most 20 tags")
    return tags


def parse_skill_md(skill_md: str) -> ParsedSkill:
    if not isinstance(skill_md, str) or not skill_md.strip():
        raise SkillFormatError("skill_md is required")
    text = skill_md.replace("\r\n", "\n").lstrip("\ufeff")
    # Tolerate leading blank lines before the frontmatter.
    stripped = text.lstrip("\n")
    match = FRONT_MATTER_RE.match(stripped)
    if not match:
        raise SkillFormatError(
            "SKILL.md must start with YAML frontmatter delimited by '---' lines"
        )
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise SkillFormatError(f"Invalid YAML frontmatter: {exc}") from exc
    if not isinstance(meta, dict):
        raise SkillFormatError("YAML frontmatter must be a mapping")
    raw_name = str(meta.get("name") or "").strip().lower()
    if not raw_name:
        raise SkillFormatError("Frontmatter field 'name' is required")
    if not NAME_RE.match(raw_name):
        raise SkillFormatError(
            "name must be 1-80 characters: lowercase letters, digits and single hyphens "
            "(for example 'invoice-reconciler')"
        )
    description = str(meta.get("description") or "").strip()
    if not description:
        raise SkillFormatError("Frontmatter field 'description' is required")
    if len(description) > 2000:
        raise SkillFormatError("description must be at most 2000 characters")
    version = str(meta.get("version") or "1.0.0").strip()
    if len(version) > 64:
        raise SkillFormatError("version must be at most 64 characters")
    tags = _clean_tags(meta.get("tags"))
    author = str(meta["author"]).strip()[:120] if meta.get("author") else None
    body = match.group(2).strip()
    if not body:
        raise SkillFormatError("SKILL.md must contain instructions after the frontmatter")
    if len(body) > 500_000:
        raise SkillFormatError("SKILL.md instructions are too large (max 500,000 characters)")
    return ParsedSkill(
        name=raw_name,
        description=description,
        version=version,
        tags=tags,
        author=author,
        content=body,
        skill_md=stripped.strip() + "\n",
    )


def normalize_relative_path(path: str) -> str:
    raw = str(path).replace("\\", "/").strip()
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw or raw.startswith("/") or raw.endswith("/"):
        raise SkillFormatError(f"Invalid supporting file path: {path!r}")
    pure = PurePosixPath(raw)
    if pure.is_absolute() or ".." in pure.parts:
        raise SkillFormatError(f"Invalid supporting file path: {path!r}")
    if any(part in {"", ".", "__MACOSX"} for part in pure.parts):
        raise SkillFormatError(f"Invalid supporting file path: {path!r}")
    if pure.parts[0] == "SKILL.md" or raw == "SKILL.md":
        raise SkillFormatError("Do not include SKILL.md in the supporting files map")
    if len(pure.parts) < 2:
        raise SkillFormatError(
            f"Supporting file {path!r} must be inside a folder such as scripts/, references/ or templates/"
        )
    if len(raw) > 240:
        raise SkillFormatError(f"Supporting file path is too long: {path!r}")
    return str(pure)


def validate_files(files: dict[str, str], max_files: int = 100) -> dict[str, str]:
    if files is None:
        return {}
    if not isinstance(files, dict):
        raise SkillFormatError("files must be an object mapping relative paths to UTF-8 text")
    if len(files) > max_files:
        raise SkillFormatError(f"A skill can contain at most {max_files} supporting files")
    cleaned: dict[str, str] = {}
    total = 0
    for raw_path, content in files.items():
        path = normalize_relative_path(raw_path)
        if not isinstance(content, str):
            raise SkillFormatError(f"Supporting file {path!r} must be UTF-8 text")
        encoded = content.encode("utf-8")
        if len(encoded) > 250_000:
            raise SkillFormatError(f"Supporting file {path!r} is too large (max 250,000 bytes)")
        total += len(encoded)
        if total > 1_000_000:
            raise SkillFormatError("Supporting files are too large in total (max 1,000,000 bytes)")
        cleaned[path] = content
    return dict(sorted(cleaned.items()))


def build_bundle(skill: ParsedSkill) -> bytes:
    """Deterministic ZIP so the same bundle always produces the same hash."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        entries = {"SKILL.md": skill.skill_md.encode("utf-8")}
        for path, content in sorted(skill.files.items()):
            entries[path] = content.encode("utf-8")
        for path, data in sorted(entries.items()):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def parse_bundle_zip(data: bytes, max_mb: int = 10) -> tuple[str, dict[str, str]]:
    """Extract a ZIP upload into (skill_md, supporting files)."""
    limit = max_mb * 1024 * 1024
    if len(data) > limit:
        raise SkillFormatError(f"Skill bundle exceeds the {max_mb} MB limit")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise SkillFormatError("Uploaded file is not a valid ZIP archive") from exc
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > 101:
            raise SkillFormatError("Skill bundle contains too many files (max 100 supporting files)")
        if any(info.flag_bits & 0x1 for info in infos):
            raise SkillFormatError("Encrypted ZIP archives are not supported")
        total = 0
        raw_files: dict[str, str] = {}
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("__MACOSX/") or PurePosixPath(name).name == ".DS_Store":
                continue
            if name.startswith("/") or ".." in PurePosixPath(name).parts:
                raise SkillFormatError(f"Unsafe path in ZIP archive: {info.filename!r}")
            total += info.file_size
            if total > limit:
                raise SkillFormatError(f"Unpacked skill bundle exceeds the {max_mb} MB limit")
            try:
                raw_files[name] = archive.read(info).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SkillFormatError(
                    f"Supporting file {info.filename!r} must be UTF-8 text; binary assets are not supported"
                ) from exc

    skill_md_path = next(
        (path for path in raw_files if path == "SKILL.md" or path.endswith("/SKILL.md")), None
    )
    if skill_md_path is None:
        raise SkillFormatError("ZIP archive must contain SKILL.md at the root")
    if raw_files[skill_md_path].lstrip().startswith("---") is False:
        raise SkillFormatError("SKILL.md must start with YAML frontmatter")
    if skill_md_path == "SKILL.md":
        base = ""
    else:
        base = skill_md_path[: -len("SKILL.md")]
    skill_md = raw_files.pop(skill_md_path)
    extras: dict[str, str] = {}
    for path, content in raw_files.items():
        if base and path.startswith(base):
            path = path[len(base):]
        if not path:
            continue
        extras[path] = content
    return skill_md, extras


def hash_bundle(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
