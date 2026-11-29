"""Optional structural outline utility for large code and document files.

Supports Python (via stdlib ``ast``), Rust, TypeScript/JavaScript, Go, and
Markdown without third-party dependencies or executing target code.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from statelore.errors import NotFoundError, SecurityError, UsageError
from statelore.security import neutralize_boundary_markers

MAX_OUTLINE_BYTES = 2 * 1024 * 1024  # 2 MiB


@dataclass(frozen=True)
class OutlineEntry:
    """One structural symbol or heading in a file."""

    line: int
    end_line: int | None
    kind: str
    signature: str
    depth: int = 0


@dataclass(frozen=True)
class OutlineResult:
    """Structured file outline."""

    path: str
    language: str
    total_lines: int
    entries: list[OutlineEntry]
    truncated: bool = False


def _outline_python(source: str) -> list[OutlineEntry]:
    tree = ast.parse(source)
    entries: list[OutlineEntry] = []

    def visit_body(nodes: list[ast.stmt], depth: int) -> None:
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                bases = ", ".join(ast.unparse(b) for b in node.bases) if node.bases else ""
                sig = f"class {node.name}({bases})" if bases else f"class {node.name}"
                entries.append(
                    OutlineEntry(
                        line=node.lineno,
                        end_line=node.end_lineno,
                        kind="class",
                        signature=sig,
                        depth=depth,
                    )
                )
                visit_body(node.body, depth + 1)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                args = ast.unparse(node.args)
                ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                sig = f"{prefix} {node.name}({args}){ret}"
                if len(sig) > 120:
                    sig = sig[:117] + "..."
                entries.append(
                    OutlineEntry(
                        line=node.lineno,
                        end_line=node.end_lineno,
                        kind="method" if depth > 0 else "function",
                        signature=sig,
                        depth=depth,
                    )
                )
            elif depth == 0 and isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.isupper():
                        entries.append(
                            OutlineEntry(
                                line=node.lineno,
                                end_line=node.end_lineno,
                                kind="const",
                                signature=target.id,
                                depth=0,
                            )
                        )

    visit_body(tree.body, 0)
    return entries


_RUST_RE = re.compile(
    r"^(?P<indent>\s*)(?P<vis>pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?"
    r"(?P<kind>mod|struct|enum|trait|impl|fn|type|const|static|macro_rules!)\s+"
    r"(?P<rest>[^\n{;]+)"
)
_JS_TS_RE = re.compile(
    r"^(?P<indent>\s*)(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:async\s+)?"
    r"(?P<kind>class|interface|type|enum|function)\s+(?P<rest>[^\n{;]+)"
)
_GO_RE = re.compile(r"^(?P<kind>func|type)\s+(?P<rest>[^\n{]+)")
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*$")


def _outline_regex(lines: list[str], pattern: re.Pattern[str]) -> list[OutlineEntry]:
    entries: list[OutlineEntry] = []
    for idx, line in enumerate(lines, start=1):
        m = pattern.match(line)
        if not m:
            continue
        indent = m.groupdict().get("indent", "")
        depth = 1 if len(indent) >= 2 else 0
        kind = m.group("kind").rstrip("!")
        vis = (m.groupdict().get("vis") or "").strip()
        rest = m.group("rest").strip()
        sig = f"{vis + ' ' if vis else ''}{kind} {rest}".strip()
        if len(sig) > 120:
            sig = sig[:117] + "..."
        entries.append(OutlineEntry(line=idx, end_line=None, kind=kind, signature=sig, depth=depth))
    return entries


def _outline_markdown(lines: list[str]) -> list[OutlineEntry]:
    entries: list[OutlineEntry] = []
    in_fence = False
    for idx, line in enumerate(lines, start=1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _MD_HEADING_RE.match(line)
        if m:
            hashes, title = m.group(1), m.group(2).strip()
            entries.append(
                OutlineEntry(
                    line=idx,
                    end_line=None,
                    kind=f"h{len(hashes)}",
                    signature=title,
                    depth=len(hashes) - 1,
                )
            )
    return entries


def outline_file(
    path: Path,
    *,
    max_items: int = 120,
    root: Path | None = None,
) -> OutlineResult:
    """Generate a compact structural outline for ``path``.

    When ``root`` is set, the resolved file must stay inside that directory and
    must not be a symlink. This keeps optional code navigation inside the project
    the user pointed at.
    """
    raw = path.expanduser()
    if root is not None:
        root_resolved = root.expanduser().resolve()
        candidate = raw if raw.is_absolute() else (root_resolved / raw)
        if candidate.is_symlink():
            raise SecurityError(f"Refusing to outline a symlink: {path}")
        target = candidate.resolve()
        if not target.is_relative_to(root_resolved):
            raise SecurityError(f"Outline path escapes workspace {root_resolved}: {target}")
    else:
        target = raw.resolve()
    if not target.exists():
        raise NotFoundError(f"File not found: {path}")
    if not target.is_file():
        raise UsageError(f"Outline target must be a regular file: {path}")
    size = target.stat().st_size
    if size > MAX_OUTLINE_BYTES:
        raise SecurityError(f"File exceeds outline size cap ({MAX_OUTLINE_BYTES} bytes): {path}")

    raw_bytes = target.read_bytes()
    if b"\x00" in raw_bytes[:8192]:
        raise UsageError(f"Binary file cannot be outlined: {path}")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UsageError(f"File is not valid UTF-8: {path}") from exc

    lines = text.splitlines()
    suffix = target.suffix.lower()

    if suffix in {".py", ".pyi"}:
        lang = "python"
        try:
            entries = _outline_python(text)
        except SyntaxError as exc:
            raise UsageError(f"Python syntax error while outlining {path}: {exc}") from exc
    elif suffix == ".rs":
        lang = "rust"
        entries = _outline_regex(lines, _RUST_RE)
    elif suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        lang = "typescript/javascript"
        entries = _outline_regex(lines, _JS_TS_RE)
    elif suffix == ".go":
        lang = "go"
        entries = _outline_regex(lines, _GO_RE)
    elif suffix in {".md", ".markdown"}:
        lang = "markdown"
        entries = _outline_markdown(lines)
    else:
        lang = "text"
        entries = [
            OutlineEntry(line=i + 1, end_line=None, kind="line", signature=line.strip()[:100])
            for i, line in enumerate(lines[: min(25, len(lines))])
            if line.strip()
        ]

    cap = max(1, max_items)
    truncated = len(entries) > cap
    return OutlineResult(
        path=str(path),
        language=lang,
        total_lines=len(lines),
        entries=entries[:cap],
        truncated=truncated,
    )


def format_outline_text(result: OutlineResult) -> str:
    """Render an ``OutlineResult`` concisely."""
    header = f"Outline: {result.path} ({result.language}, {result.total_lines} lines, {len(result.entries)} items)"
    if not result.entries:
        return f"{header}\n  (no structural symbols found)"
    rows = [header]
    for entry in result.entries:
        span = f"L{entry.line}-{entry.end_line}" if entry.end_line is not None else f"L{entry.line}"
        indent = "  " * (entry.depth + 1)
        rows.append(f"{indent}{span:11s} {neutralize_boundary_markers(entry.signature)}")
    if result.truncated:
        rows.append("  ... [outline truncated; pass --max-items to inspect more]")
    return "\n".join(rows)
