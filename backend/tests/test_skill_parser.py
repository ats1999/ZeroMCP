from __future__ import annotations

import io
import zipfile

import pytest

from app.services.embeddings import chunk_text
from app.services.schema_utils import validate_against_schema
from app.services.skill_parser import (
    SkillFormatError,
    build_bundle,
    hash_bundle,
    parse_bundle_zip,
    parse_skill_md,
    validate_files,
)

VALID = """---
name: invoice-reconciler
description: Reconcile invoice rows with purchase orders.
version: 1.2.0
tags: [finance, invoices]
author: Finance Ops
---

# Instructions

Compare line items and return matches.
"""


def test_parse_skill_md() -> None:
    skill = parse_skill_md(VALID)
    assert skill.name == "invoice-reconciler"
    assert skill.version == "1.2.0"
    assert skill.tags == ["finance", "invoices"]
    assert "Compare line items" in skill.content


def test_requires_frontmatter_and_name_pattern() -> None:
    with pytest.raises(SkillFormatError):
        parse_skill_md("# No frontmatter")
    with pytest.raises(SkillFormatError):
        parse_skill_md(VALID.replace("invoice-reconciler", "Invoice Reconciler"))


def test_bundle_hash_is_deterministic() -> None:
    skill = parse_skill_md(VALID)
    skill.files = validate_files({"references/rules.md": "one rule\n"})
    first = build_bundle(skill)
    second = build_bundle(skill)
    assert first == second
    assert hash_bundle(first) == hash_bundle(second)


def test_zip_with_nested_folder_and_traversal_guard() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("bundle/SKILL.md", VALID)
        archive.writestr("bundle/scripts/run.py", "print('ok')\n")
    skill_md, files = parse_bundle_zip(buffer.getvalue())
    assert skill_md.startswith("---")
    assert files == {"scripts/run.py": "print('ok')\n"}

    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("SKILL.md", VALID)
        archive.writestr("../escape.txt", "no")
    with pytest.raises(SkillFormatError):
        parse_bundle_zip(bad.getvalue())


def test_chunk_text_always_advances() -> None:
    text = ("A paragraph with useful instructions. " * 80).strip()
    chunks = chunk_text(text, chunk_size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(chunk) <= 420 for chunk in chunks)


def test_schema_validation_supports_files() -> None:
    schema = {
        "type": "object",
        "properties": {
            "file": {"type": "file"},
            "name": {"type": "string", "minLength": 2},
        },
        "required": ["file", "name"],
        "additionalProperties": False,
    }
    assert not validate_against_schema(
        {"file": {"filename": "a.txt", "content": "hello"}, "name": "ok"}, schema
    )
    errors = validate_against_schema({"file": {"filename": "a.txt"}, "name": "x"}, schema)
    assert errors
