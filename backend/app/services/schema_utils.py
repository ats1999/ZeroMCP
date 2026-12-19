"""Small JSON Schema validator and file-value helpers.

Tools exchange JSON on stdin/stdout. File inputs and outputs are JSON objects:

    {"filename": "invoice.pdf", "mime_type": "application/pdf", "content_base64": "..."}

Schemas may describe such a field with ``"type": "file"`` (a shorthand that is
validated like an object carrying ``content_base64`` or ``content``).
"""
from __future__ import annotations

import base64
import binascii
from typing import Any

MAX_FILE_BYTES = 5 * 1024 * 1024


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    if expected == "file":
        return isinstance(value, dict) and (
            isinstance(value.get("content_base64"), str) or isinstance(value.get("content"), str)
        )
    return True


def validate_against_schema(value: Any, schema: Any, path: str = "$") -> list[str]:
    """Return a list of validation errors. Supports the subset used by tools."""
    if not isinstance(schema, dict) or not schema:
        return []
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        types = expected if isinstance(expected, list) else [expected]
        if not any(_type_matches(value, str(item)) for item in types):
            return [f"{path}: expected {' or '.join(map(str, types))}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: must be <= {schema['maximum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < int(schema["minLength"]):
            errors.append(f"{path}: must have at least {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            errors.append(f"{path}: must have at most {schema['maxLength']} characters")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(validate_against_schema(item, schema["items"], f"{path}[{index}]"))
    if isinstance(value, dict):
        for required in schema.get("required", []):
            if required not in value:
                errors.append(f"{path}: missing required field '{required}'")
        properties = schema.get("properties") or {}
        for key, subschema in properties.items():
            if key in value:
                errors.extend(validate_against_schema(value[key], subschema, f"{path}.{key}"))
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append(f"{path}: unexpected field '{key}'")
        if expected == "file" and not (
            isinstance(value.get("content_base64"), str) or isinstance(value.get("content"), str)
        ):
            errors.append(f"{path}: file value needs 'content_base64' or 'content'")
    for key in ("anyOf", "oneOf"):
        if isinstance(schema.get(key), list):
            matches = sum(
                1 for option in schema[key] if not validate_against_schema(value, option, path)
            )
            if (key == "anyOf" and matches == 0) or (key == "oneOf" and matches != 1):
                errors.append(f"{path}: value does not match the allowed schema options")
    return errors


def file_bytes(value: dict[str, Any]) -> bytes:
    if isinstance(value.get("content_base64"), str):
        try:
            return base64.b64decode(value["content_base64"], validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("invalid base64 file content") from exc
    if isinstance(value.get("content"), str):
        return value["content"].encode("utf-8")
    raise ValueError("file value needs 'content_base64' or 'content'")
