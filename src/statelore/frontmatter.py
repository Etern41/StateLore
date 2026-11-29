"""Strict, zero-dependency YAML-subset frontmatter parser and serializer.

Produces standard YAML 1.2 frontmatter compatible with Obsidian, GitHub, and
Agent Skills while rejecting arbitrary YAML tags, anchors, aliases, duplicate
keys, control characters, and deeply nested/malformed payloads.
"""

from __future__ import annotations

import json
import re
from typing import Any

from statelore.errors import MalformedRecordError

ScalarValue = str | int | bool | None
FrontmatterValue = ScalarValue | list[str]
FrontmatterDict = dict[str, FrontmatterValue]

MAX_FRONTMATTER_LINES = 256
MAX_LIST_ITEMS = 128

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SAFE_UNQUOTED_RE = re.compile(r"^[A-Za-z0-9._/@+-][A-Za-z0-9._/@+ -]*$")
_RESERVED_YAML_SCALARS = frozenset(
    {
        "true",
        "false",
        "null",
        "none",
        "yes",
        "no",
        "on",
        "off",
        "~",
    }
)
_DISALLOWED_YAML_PREFIXES = ("!", "&", "*", "{", "}", "|", ">", "%", "@", "`")


def _check_no_control_chars(text: str, *, allow_newlines: bool = False) -> None:
    for ch in text:
        code = ord(ch)
        if code == 0:
            raise MalformedRecordError("NUL byte is not allowed in frontmatter.")
        if code < 32:
            if allow_newlines and ch in {"\n", "\r", "\t"}:
                continue
            raise MalformedRecordError(f"Control character U+{code:04X} not allowed in frontmatter.")


def _parse_scalar(raw: str) -> ScalarValue:
    val = raw.strip()
    if val == "" or val in {"null", "~"}:
        return None
    if val == "true":
        return True
    if val == "false":
        return False
    if val.startswith('"'):
        try:
            decoded = json.loads(val)
        except json.JSONDecodeError as exc:
            raise MalformedRecordError(f"Invalid double-quoted frontmatter string: {exc}") from exc
        if not isinstance(decoded, str):
            raise MalformedRecordError("Quoted frontmatter scalar must decode to string.")
        _check_no_control_chars(decoded)
        return decoded
    if val.startswith("'"):
        if len(val) < 2 or not val.endswith("'"):
            raise MalformedRecordError("Unterminated single-quoted frontmatter string.")
        inner = val[1:-1].replace("''", "'")
        _check_no_control_chars(inner)
        return inner
    if val.startswith(_DISALLOWED_YAML_PREFIXES):
        raise MalformedRecordError(f"Disallowed YAML syntax in frontmatter value: {val[:24]!r}")
    if re.fullmatch(r"-?[0-9]+", val):
        return int(val)
    _check_no_control_chars(val)
    return val


def _parse_flow_list(raw: str) -> list[str]:
    stripped = raw.strip()
    if stripped == "[]":
        return []
    try:
        parsed: Any = json.loads(stripped)
    except json.JSONDecodeError:
        # Support simple unquoted YAML flow list like [foo, bar]
        inner = stripped[1:-1].strip()
        if not inner:
            return []
        items: list[str] = []
        for token in inner.split(","):
            scalar = _parse_scalar(token)
            if scalar is None:
                raise MalformedRecordError("Null item not allowed inside string list.") from None
            items.append(str(scalar))
        if len(items) > MAX_LIST_ITEMS:
            raise MalformedRecordError(f"List exceeds maximum length ({MAX_LIST_ITEMS}).") from None
        return items
    if not isinstance(parsed, list):
        raise MalformedRecordError("Expected list value.")
    if len(parsed) > MAX_LIST_ITEMS:
        raise MalformedRecordError(f"List exceeds maximum length ({MAX_LIST_ITEMS}).")
    out: list[str] = []
    for item in parsed:
        if not isinstance(item, str):
            raise MalformedRecordError("Frontmatter list items must be strings.")
        _check_no_control_chars(item)
        out.append(item)
    return out


def parse_document(text: str) -> tuple[FrontmatterDict, str]:
    """Parse a Markdown document with strict YAML-subset frontmatter.

    Returns ``(metadata, body)``.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in normalized:
        raise MalformedRecordError("Document contains NUL byte.")

    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        raise MalformedRecordError("Document is missing opening '---' frontmatter delimiter.")

    closing_idx: int | None = None
    for idx in range(1, min(len(lines), MAX_FRONTMATTER_LINES + 2)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break
    if closing_idx is None:
        raise MalformedRecordError(
            f"Document is missing closing '---' within {MAX_FRONTMATTER_LINES} lines."
        )

    fm_lines = lines[1:closing_idx]
    body_lines = lines[closing_idx + 1 :]
    body = "\n".join(body_lines)
    if body.startswith("\n"):
        body = body[1:]

    meta: FrontmatterDict = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line.startswith((" ", "\t")):
            raise MalformedRecordError(f"Unexpected indentation in frontmatter line {i + 2}.")
        if ":" not in line:
            raise MalformedRecordError(f"Expected 'key: value' at frontmatter line {i + 2}.")
        key_raw, val_raw = line.split(":", 1)
        key = key_raw.strip()
        if not _KEY_RE.match(key):
            raise MalformedRecordError(f"Invalid frontmatter key {key!r} at line {i + 2}.")
        if key in meta:
            raise MalformedRecordError(f"Duplicate frontmatter key {key!r}.")

        val_stripped = val_raw.strip()
        if val_stripped == "":
            # Either a block list on following indented lines, or null scalar
            items: list[str] = []
            j = i + 1
            saw_list = False
            while j < len(fm_lines):
                sub = fm_lines[j]
                if not sub.strip():
                    j += 1
                    continue
                if re.match(r"^\s+-\s*", sub):
                    saw_list = True
                    item_raw = re.sub(r"^\s+-\s*", "", sub, count=1)
                    scalar = _parse_scalar(item_raw)
                    if scalar is None:
                        raise MalformedRecordError(
                            f"Null item in frontmatter list {key!r} at line {j + 2}."
                        )
                    items.append(str(scalar))
                    if len(items) > MAX_LIST_ITEMS:
                        raise MalformedRecordError(
                            f"Frontmatter list {key!r} exceeds {MAX_LIST_ITEMS} items."
                        )
                    j += 1
                elif sub.startswith((" ", "\t")):
                    raise MalformedRecordError(
                        f"Unsupported nested mapping/indentation under {key!r} at line {j + 2}."
                    )
                else:
                    break
            if saw_list:
                meta[key] = items
                i = j
                continue
            meta[key] = None
            i += 1
            continue

        if val_stripped.startswith("["):
            if not val_stripped.endswith("]"):
                raise MalformedRecordError(
                    f"Unterminated inline list for {key!r} at line {i + 2}."
                )
            meta[key] = _parse_flow_list(val_stripped)
            i += 1
            continue

        meta[key] = _parse_scalar(val_stripped)
        i += 1

    return meta, body


def _format_scalar(value: ScalarValue) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    _check_no_control_chars(value)
    if (
        value
        and value.lower() not in _RESERVED_YAML_SCALARS
        and not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", value)
        and _SAFE_UNQUOTED_RE.match(value)
        and not value.startswith(("-", " "))
        and not value.endswith(" ")
        and ": " not in value
        and " #" not in value
    ):
        return value
    return json.dumps(value, ensure_ascii=False)


def dump_document(metadata: FrontmatterDict, body: str) -> str:
    """Serialize frontmatter metadata and Markdown body deterministically."""
    lines: list[str] = ["---"]
    for key, value in metadata.items():
        if not _KEY_RE.match(key):
            raise MalformedRecordError(f"Cannot serialize invalid frontmatter key {key!r}.")
        if isinstance(value, list):
            if len(value) > MAX_LIST_ITEMS:
                raise MalformedRecordError(
                    f"Frontmatter list {key!r} exceeds {MAX_LIST_ITEMS} items."
                )
            if not value:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                for item in value:
                    lines.append(f"  - {_format_scalar(str(item))}")
        else:
            lines.append(f"{key}: {_format_scalar(value)}")
    lines.append("---")

    clean_body = body.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if clean_body:
        return "\n".join(lines) + "\n\n" + clean_body + "\n"
    return "\n".join(lines) + "\n"
