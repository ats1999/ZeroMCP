"""Optional demo data for a first-run dashboard. Disabled unless SEED_DEMO_DATA=true."""
from __future__ import annotations

import hashlib
import json
import random
import textwrap
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import (
    ConversionEvent,
    ConversionRun,
    LlmCall,
    Skill,
    SkillInvocation,
    Tool,
    ToolAudit,
    ToolInvocation,
)
from app.services import config_service
from app.services.skills_service import add_event, compute_direct_stats, register_skill
from app.services.tool_service import publish_tool
from app.storage import get_storage

SLUGIFY_SCRIPT = textwrap.dedent(
    """
    import json
    import re
    import sys
    import unicodedata


    def main():
        payload = json.load(sys.stdin)
        text = str(payload.get("text", ""))
        separator = payload.get("separator") or "-"
        if len(separator) != 1:
            raise ValueError("separator must be a single character")
        normalized = unicodedata.normalize("NFKD", text)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
        slug = re.sub(r"[^a-z0-9]+", separator, ascii_text).strip(separator)
        slug = re.sub(re.escape(separator) + r"{2,}", separator, slug)
        print(json.dumps({"slug": slug}, ensure_ascii=False))


    if __name__ == "__main__":
        main()
    """
).strip() + "\n"

EMAILS_SCRIPT = textwrap.dedent(
    """
    import json
    import re
    import sys

    EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}")


    def main():
        payload = json.load(sys.stdin)
        text = payload.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        seen = []
        for match in EMAIL_RE.findall(text):
            email = match.lower()
            if email not in seen:
                seen.append(email)
        print(json.dumps({"emails": seen}, ensure_ascii=False))


    if __name__ == "__main__":
        main()
    """
).strip() + "\n"

CSV_SCRIPT = textwrap.dedent(
    """
    import csv
    import io
    import json
    import sys


    def main():
        payload = json.load(sys.stdin)
        rows = payload.get("rows")
        columns = payload.get("columns")
        if not isinstance(rows, list) or not rows:
            raise ValueError("rows must be a non-empty array")
        if not all(isinstance(row, dict) for row in rows):
            raise ValueError("every row must be an object")
        if columns is None:
            columns = list(dict.fromkeys(key for row in rows for key in row))
        if not isinstance(columns, list) or not all(isinstance(column, str) for column in columns):
            raise ValueError("columns must be an array of strings")
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})
        print(json.dumps({"csv": output.getvalue()}, ensure_ascii=False))


    if __name__ == "__main__":
        main()
    """
).strip() + "\n"

TABLE_SCRIPT = textwrap.dedent(
    """
    import json
    import sys


    def escape(value):
        return str(value).replace("|", "\\\\|").replace("\\n", " ")


    def main():
        payload = json.load(sys.stdin)
        headers = payload.get("headers")
        rows = payload.get("rows")
        if not isinstance(headers, list) or not headers:
            raise ValueError("headers must be a non-empty array")
        if not isinstance(rows, list):
            raise ValueError("rows must be an array")
        width = len(headers)
        lines = ["| " + " | ".join(escape(item) for item in headers) + " |"]
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for row in rows:
            if not isinstance(row, list):
                raise ValueError("each row must be an array")
            padded = list(row) + [""] * max(0, width - len(row))
            lines.append("| " + " | ".join(escape(item) for item in padded[:width]) + " |")
        print(json.dumps({"markdown": "\\n".join(lines)}, ensure_ascii=False))


    if __name__ == "__main__":
        main()
    """
).strip() + "\n"

SLUGIFY_INPUT = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "description": "Text to turn into a URL slug."},
        "separator": {
            "type": "string",
            "description": "Single separator character.",
            "maxLength": 1,
            "default": "-",
        },
    },
    "required": ["text"],
    "additionalProperties": False,
}
SLUGIFY_OUTPUT = {
    "type": "object",
    "properties": {"slug": {"type": "string"}},
    "required": ["slug"],
    "additionalProperties": False,
}

EMAILS_INPUT = {
    "type": "object",
    "properties": {"text": {"type": "string", "description": "Text to scan for email addresses."}},
    "required": ["text"],
    "additionalProperties": False,
}
EMAILS_OUTPUT = {
    "type": "object",
    "properties": {
        "emails": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Unique email addresses in first-seen order, lowercased.",
        }
    },
    "required": ["emails"],
    "additionalProperties": False,
}

CSV_INPUT = {
    "type": "object",
    "properties": {
        "rows": {
            "type": "array",
            "items": {"type": "object"},
            "description": "Objects to convert into CSV rows.",
        },
        "columns": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional column order. Defaults to first-seen keys.",
        },
    },
    "required": ["rows"],
    "additionalProperties": False,
}
CSV_OUTPUT = {
    "type": "object",
    "properties": {"csv": {"type": "string"}},
    "required": ["csv"],
    "additionalProperties": False,
}

TABLE_INPUT = {
    "type": "object",
    "properties": {
        "headers": {"type": "array", "items": {"type": "string"}},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
    },
    "required": ["headers", "rows"],
    "additionalProperties": False,
}
TABLE_OUTPUT = {
    "type": "object",
    "properties": {"markdown": {"type": "string"}},
    "required": ["markdown"],
    "additionalProperties": False,
}

SKILL_SPECS: list[dict[str, Any]] = [
    {
        "name": "slugify-text",
        "description": "Turn titles and article names into clean, URL-safe slugs with a configurable separator.",
        "version": "1.4.0",
        "tags": ["text", "transformation", "seo", "urls"],
        "author": "ZeroMCP Labs",
        "state": "published",
        "script": SLUGIFY_SCRIPT,
        "input_schema": SLUGIFY_INPUT,
        "output_schema": SLUGIFY_OUTPUT,
        "content": textwrap.dedent(
            """\
            # Slugify text

            Convert a human-readable title into a stable URL slug.

            ## Rules

            1. Normalize Unicode to ASCII where possible.
            2. Lowercase all letters.
            3. Replace every run of non-alphanumeric characters with the separator.
            4. Trim leading and trailing separators.
            5. Keep digits. Do not transliterate words beyond Unicode decomposition.
            6. Return `{"slug": "..."}`.

            ## Example

            Input: `{"text": "Hello, ZeroMCP World!", "separator": "-"}`
            Output: `{"slug": "hello-zeromcp-world"}`
            """
        ),
        "files": {
            "references/examples.md": (
                "# Slug examples\n\n"
                "- `10 Ways to Improve API Latency` -> `10-ways-to-improve-api-latency`\n"
                "- `Café & Crème` -> `cafe-creme`\n"
                "- `  release   notes  ` -> `release-notes`\n"
            )
        },
    },
    {
        "name": "extract-email-addresses",
        "description": "Find, normalize and de-duplicate email addresses in support tickets, documents and logs.",
        "version": "2.0.1",
        "tags": ["text", "extraction", "support", "pii"],
        "author": "ZeroMCP Labs",
        "state": "published",
        "script": EMAILS_SCRIPT,
        "input_schema": EMAILS_INPUT,
        "output_schema": EMAILS_OUTPUT,
        "content": textwrap.dedent(
            """\
            # Extract email addresses

            Scan a block of text and return every email address.

            ## Rules

            - Match normal mailbox@domain.tld addresses.
            - Lowercase each address.
            - Remove duplicates but preserve first-seen order.
            - Ignore surrounding punctuation.
            - Return `{"emails": [...]}`.
            """
        ),
    },
    {
        "name": "json-to-csv",
        "description": "Convert an array of JSON objects into CSV text with stable column ordering.",
        "version": "1.1.2",
        "tags": ["data", "conversion", "csv", "json"],
        "author": "Data Guild",
        "state": "published",
        "script": CSV_SCRIPT,
        "input_schema": CSV_INPUT,
        "output_schema": CSV_OUTPUT,
        "content": textwrap.dedent(
            """\
            # JSON to CSV

            Convert a list of flat JSON objects into CSV text suitable for spreadsheets.

            ## Rules

            1. If `columns` is supplied, use that order and omit other fields.
            2. Otherwise collect keys in first-seen order across all rows.
            3. Quote values with CSV rules. Missing values are empty cells.
            4. Return `{"csv": "..."}` with a header row and trailing newline from the writer.
            """
        ),
        "files": {
            "references/csv-contract.md": "This tool uses Python's csv.DictWriter with default dialect.\n",
        },
    },
    {
        "name": "markdown-table-builder",
        "description": "Build a clean GitHub-flavoured Markdown table from headers and rows.",
        "version": "0.9.0",
        "tags": ["text", "markdown", "formatting"],
        "author": "Docs Collective",
        "state": "shadow",
        "script": TABLE_SCRIPT,
        "input_schema": TABLE_INPUT,
        "output_schema": TABLE_OUTPUT,
        "content": textwrap.dedent(
            """\
            # Markdown table builder

            Given headers and rows, emit a GitHub-flavoured Markdown table.

            ## Rules

            - Escape pipe characters in cells.
            - Replace newlines inside cells with spaces.
            - Pad short rows with empty cells.
            - Do not truncate extra cells unless they exceed the header count.
            - Return `{"markdown": "..."}`.
            """
        ),
        "shadow_successes": 62,
    },
    {
        "name": "summarize-support-ticket",
        "description": "Summarize a customer support ticket into sentiment, issue and next action.",
        "version": "1.0.0",
        "tags": ["support", "summarization", "triage"],
        "author": "Ops Guild",
        "state": "idle",
        "content": textwrap.dedent(
            """\
            # Summarize support ticket

            Read a support ticket and produce a short triage summary.

            Return a JSON object with:
            - `sentiment`: positive, neutral or negative
            - `issue`: one sentence
            - `next_action`: the most useful next step for an agent
            - `priority`: low, normal, high or urgent

            Be concise. Do not invent facts. If the customer asks for a refund, priority is urgent.
            """
        ),
    },
    {
        "name": "invoice-number-validator",
        "description": "Validate supplier invoice numbers against the live ERP ledger before payment.",
        "version": "1.0.0",
        "tags": ["finance", "validation", "erp"],
        "author": "Finance Ops",
        "state": "not_scriptable",
        "content": textwrap.dedent(
            """\
            # Invoice number validator

            Check that a supplier invoice number exists in the live ERP ledger, is not already paid,
            and matches the purchase order. This requires authenticated access to the ERP API and
            human review for mismatches.
            """
        ),
    },
]


def _skill_md(spec: dict[str, Any]) -> str:
    front = "\n".join(
        [
            "---",
            f"name: {json.dumps(spec['name'])}",
            f"description: {json.dumps(spec['description'])}",
            f"version: {json.dumps(spec['version'])}",
            f"tags: {json.dumps(spec['tags'])}",
            f"author: {json.dumps(spec.get('author', 'ZeroMCP'))}",
            "---",
        ]
    )
    return front + "\n\n" + spec["content"].strip() + "\n"


def seed_demo_data() -> None:
    if not settings.seed_demo_data:
        return
    with SessionLocal() as db:
        if int(db.scalar(select(func.count(Skill.id))) or 0) > 0:
            return
        config_service.ensure_defaults(db)
    rng = random.Random(42)
    now = datetime.now(timezone.utc)
    agents = ["agent-research", "agent-ops", "copilot-local", "claude-desktop", None]
    with SessionLocal() as db:
        skill_ids: dict[str, int] = {}
        for spec in SKILL_SPECS:
            skill, _ = register_skill(db, _skill_md(spec), spec.get("files") or {})
            skill_ids[spec["name"]] = skill.id

        # Historical skill invocations (used by charts, threshold checks and direct stats).
        invocations: list[SkillInvocation] = []
        for spec in SKILL_SPECS:
            skill_id = skill_ids[spec["name"]]
            state = spec["state"]
            if state == "published":
                count = {"slugify-text": 186, "extract-email-addresses": 132, "json-to-csv": 88}[spec["name"]]
                for index in range(count):
                    created = now - timedelta(
                        days=rng.randint(0, 13),
                        hours=rng.randint(0, 23),
                        minutes=rng.randint(0, 59),
                    )
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="direct",
                            success=rng.random() > 0.02,
                            tokens_in=rng.randint(420, 2200),
                            tokens_out=rng.randint(60, 780),
                            latency_ms=rng.randint(700, 6500),
                            created_at=created,
                        )
                    )
                for _ in range(7):
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="verification",
                            success=True,
                            tokens_in=rng.randint(500, 900),
                            tokens_out=rng.randint(80, 220),
                            latency_ms=rng.randint(80, 420),
                            created_at=now - timedelta(minutes=rng.randint(2, 55)),
                        )
                    )
            elif state == "shadow":
                successes = int(spec.get("shadow_successes", 0))
                for index in range(successes):
                    created = now - timedelta(days=rng.randint(0, 5), hours=rng.randint(0, 20))
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="shadow",
                            success=True,
                            tokens_in=rng.randint(500, 950),
                            tokens_out=rng.randint(100, 240),
                            latency_ms=rng.randint(70, 420),
                            created_at=created,
                        )
                    )
                for _ in range(24):
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="direct",
                            success=True,
                            tokens_in=rng.randint(650, 1800),
                            tokens_out=rng.randint(120, 500),
                            latency_ms=rng.randint(900, 4200),
                            created_at=now - timedelta(days=rng.randint(2, 12)),
                        )
                    )
            elif state == "idle":
                for index in range(38):
                    created = now - timedelta(days=rng.randint(1, 13), hours=rng.randint(0, 20))
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="direct",
                            success=True,
                            tokens_in=rng.randint(700, 1900),
                            tokens_out=rng.randint(150, 600),
                            latency_ms=rng.randint(1000, 5000),
                            created_at=created,
                        )
                    )
                for index in range(6):
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="direct",
                            success=True,
                            tokens_in=rng.randint(800, 1700),
                            tokens_out=rng.randint(180, 500),
                            latency_ms=rng.randint(1100, 3800),
                            created_at=now - timedelta(minutes=10 + index * 7),
                        )
                    )
            else:
                for index in range(12):
                    created = now - timedelta(days=rng.randint(0, 20))
                    invocations.append(
                        SkillInvocation(
                            skill_id=skill_id,
                            agent_id=rng.choice(agents),
                            execution_mode="direct",
                            success=rng.random() > 0.1,
                            tokens_in=rng.randint(500, 1500),
                            tokens_out=rng.randint(60, 400),
                            latency_ms=rng.randint(900, 7000),
                            created_at=created,
                        )
                    )
        db.add_all(invocations)
        db.flush()

        tools: dict[str, Tool] = {}
        for spec in SKILL_SPECS:
            skill = db.get(Skill, skill_ids[spec["name"]])
            if spec["state"] == "published":
                stats = compute_direct_stats(db, skill.id)
                tool = publish_tool(
                    db,
                    skill,
                    script_code=spec["script"],
                    input_schema=spec["input_schema"],
                    output_schema=spec["output_schema"],
                    direct_stats=stats,
                )
                tool.audit_interval = 100
                tool.created_at = now - timedelta(days=21)
                tools[spec["name"]] = tool
                skill.is_scriptable = True
                skill.created_at = now - timedelta(days=30)
                skill.updated_at = now - timedelta(days=2)
                skill.conversion_reason = "Deterministic transformation with structured input and output."
                skill.last_checked_at = now - timedelta(days=4)
                skill.last_conversion_attempt_at = now - timedelta(days=4)
                _seed_events(
                    db,
                    skill.id,
                    [
                        ("registered", {"version": spec["version"]}, now - timedelta(days=30)),
                        ("analysis_started", {"version": spec["version"]}, now - timedelta(days=6)),
                        ("analysis_completed", {"scriptable": True}, now - timedelta(days=6)),
                        ("generation_verified", {"attempt": 1}, now - timedelta(days=5)),
                        ("shadow_started", {"shadow_target": 100}, now - timedelta(days=5)),
                        ("shadow_progress", {"successes": 100, "target": 100}, now - timedelta(days=2)),
                        ("published", {"tool_id": tool.id}, now - timedelta(days=2)),
                    ],
                )
            elif spec["state"] == "shadow":
                key = f"scripts/{spec['name']}/demo-shadow.py"
                get_storage().put_bytes(key, spec["script"].encode("utf-8"), "text/x-python")
                skill.is_scriptable = True
                skill.conversion_state = "shadow"
                skill.script_key = key
                skill.script_hash = hashlib.sha256(spec["script"].encode()).hexdigest()
                skill.script_version = 1
                skill.input_schema = spec["input_schema"]
                skill.output_schema = spec["output_schema"]
                skill.shadow_successes = int(spec.get("shadow_successes", 0))
                skill.shadow_target = 100
                skill.conversion_reason = "Deterministic formatting skill with structured input and output."
                skill.last_checked_at = now - timedelta(days=3)
                skill.last_conversion_attempt_at = now - timedelta(days=3)
                skill.created_at = now - timedelta(days=18)
                skill.updated_at = now - timedelta(hours=3)
                _seed_events(
                    db,
                    skill.id,
                    [
                        ("registered", {"version": spec["version"]}, now - timedelta(days=18)),
                        ("analysis_completed", {"scriptable": True}, now - timedelta(days=4)),
                        ("generation_verified", {"attempt": 1}, now - timedelta(days=4)),
                        ("shadow_started", {"shadow_target": 100}, now - timedelta(days=4)),
                        ("shadow_progress", {"successes": 62, "target": 100}, now - timedelta(hours=3)),
                    ],
                )
            elif spec["state"] == "idle":
                skill.conversion_state = "idle"
                skill.is_scriptable = None
                skill.created_at = now - timedelta(days=9)
                skill.updated_at = now - timedelta(days=1)
                _seed_events(
                    db,
                    skill.id,
                    [("registered", {"version": spec["version"]}, now - timedelta(days=9))],
                )
            else:
                skill.conversion_state = "not_scriptable"
                skill.is_scriptable = False
                skill.conversion_reason = (
                    "Requires live ERP access and human review; not deterministic offline."
                )
                skill.conversion_error = None
                skill.last_checked_at = now - timedelta(days=7)
                skill.last_conversion_attempt_at = now - timedelta(days=7)
                skill.created_at = now - timedelta(days=24)
                skill.updated_at = now - timedelta(days=7)
                _seed_events(
                    db,
                    skill.id,
                    [
                        ("registered", {"version": spec["version"]}, now - timedelta(days=24)),
                        ("analysis_started", {"version": spec["version"]}, now - timedelta(days=7)),
                        (
                            "analysis_completed",
                            {"scriptable": False, "reason": skill.conversion_reason},
                            now - timedelta(days=7),
                        ),
                        ("not_scriptable", {"reason": skill.conversion_reason}, now - timedelta(days=7)),
                    ],
                )
        db.flush()

        # Aggregated tool calls per agent and overall, like the runtime buffer flush.
        for name, tool in tools.items():
            total_calls = 0
            last_used = tool.created_at
            for day in range(14):
                for agent in rng.sample(agents, k=3):
                    count = rng.randint(1, 8)
                    success = count - (1 if rng.random() < 0.08 else 0)
                    created = now - timedelta(days=day, hours=rng.randint(0, 20))
                    total_calls += count
                    last_used = max(last_used, created)
                    duration = count * rng.randint(90, 300)
                    db.add(
                        ToolInvocation(
                            tool_id=tool.id,
                            agent_id=agent,
                            is_aggregate=False,
                            count=count,
                            success_count=success,
                            error_count=count - success,
                            total_duration_ms=duration,
                            created_at=created,
                        )
                    )
                    db.add(
                        ToolInvocation(
                            tool_id=tool.id,
                            agent_id=None,
                            is_aggregate=True,
                            count=count,
                            success_count=success,
                            error_count=count - success,
                            total_duration_ms=duration,
                            created_at=created,
                        )
                    )
            for _ in range(6):
                count = rng.randint(1, 3)
                created = now - timedelta(minutes=rng.randint(3, 50))
                total_calls += count
                last_used = max(last_used, created)
                duration = count * rng.randint(90, 240)
                db.add(
                    ToolInvocation(
                        tool_id=tool.id,
                        agent_id=rng.choice(agents),
                        is_aggregate=False,
                        count=count,
                        success_count=count,
                        error_count=0,
                        total_duration_ms=duration,
                        created_at=created,
                    )
                )
                db.add(
                    ToolInvocation(
                        tool_id=tool.id,
                        agent_id=None,
                        is_aggregate=True,
                        count=count,
                        success_count=count,
                        error_count=0,
                        total_duration_ms=duration,
                        created_at=created,
                    )
                )
            tool.use_count = total_calls
            tool.last_used_at = last_used
            tool.runs_since_audit = total_calls % max(1, tool.audit_interval)
            tool.direct_stats = compute_direct_stats(db, tool.skill_id)
            for index in range(4):
                created = now - timedelta(days=rng.randint(2, 20))
                db.add(
                    ToolAudit(
                        tool_id=tool.id,
                        success=index != 2,
                        reason="Outputs match semantically." if index != 2 else "Script omitted one edge-case row.",
                        script_output=None,
                        direct_output=None,
                        tokens_in=rng.randint(600, 1800),
                        tokens_out=rng.randint(80, 300),
                        created_at=created,
                    )
                )

        # Synthetic LLM accounting for the monitoring view.
        purposes = [
            ("skill.direct", 0.48),
            ("conversion.analyze", 0.08),
            ("conversion.generate", 0.12),
            ("conversion.compare", 0.08),
            ("shadow.verify", 0.12),
            ("audit.direct", 0.06),
            ("audit.compare", 0.06),
        ]
        for index in range(140):
            created = now - timedelta(days=rng.randint(0, 13), hours=rng.randint(0, 23))
            purpose = rng.choices([p[0] for p in purposes], weights=[p[1] for p in purposes])[0]
            success = rng.random() > 0.04
            db.add(
                LlmCall(
                    provider="openai_compatible",
                    model="gpt-4o-mini",
                    purpose=purpose,
                    skill_id=rng.choice(list(skill_ids.values())),
                    tool_id=rng.choice([tool.id for tool in tools.values()]) if rng.random() < 0.3 else None,
                    tokens_in=rng.randint(450, 2800),
                    tokens_out=rng.randint(50, 850),
                    duration_ms=rng.randint(280, 9000),
                    success=success,
                    error=None if success else "Upstream returned HTTP 429",
                    created_at=created,
                )
            )
        # The registration helper stamps its first event at seed time. Remove those
        # noisy auto-events and keep the historical timeline events below.
        db.execute(
            delete(ConversionEvent).where(
                ConversionEvent.event == "registered",
                ConversionEvent.created_at >= now - timedelta(minutes=10),
            )
        )
        for offset, trigger in [(2, "cron"), (26, "cron"), (50, "manual")]:
            started = now - timedelta(hours=offset)
            db.add(
                ConversionRun(
                    trigger=trigger,
                    status="completed",
                    started_at=started,
                    finished_at=started + timedelta(minutes=8),
                    skills_checked=3,
                    converted=1 if offset != 50 else 0,
                    not_scriptable=1,
                    published=0,
                    errors=0,
                    detail={"processed": [], "demo": True},
                )
            )
        db.commit()
        add_event(db, skill_ids["summarize-support-ticket"], "threshold_reached", {"uses_last_hour": 6})
        db.commit()


def _seed_events(
    db: Session, skill_id: int, events: list[tuple[str, dict[str, Any], datetime]]
) -> None:
    for event, detail, created_at in events:
        db.add(ConversionEvent(skill_id=skill_id, event=event, detail=detail, created_at=created_at))
