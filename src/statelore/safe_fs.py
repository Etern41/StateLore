"""Hardened local filesystem operations for StateLore.

Protects against path traversal, symlink and Windows reparse-point escapes,
oversized file DoS, partial writes on interruption, and concurrent mutations.
"""

from __future__ import annotations

import importlib
import os
import stat
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from statelore.errors import SecurityError, StoreError

DEFAULT_MAX_READ_BYTES = 512 * 1024  # 512 KiB per record/metadata file
_WIN_REPARSE_ATTR = 0x0400
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if ``path`` is a POSIX symlink or Windows reparse point/junction."""
    return _is_reparse_or_symlink(path)


def _is_reparse_or_symlink(path: Path) -> bool:
    """Return True if ``path`` is a POSIX symlink or Windows reparse point/junction."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    win_attrs = getattr(st, "st_file_attributes", 0)
    return bool(win_attrs & _WIN_REPARSE_ATTR)


def validate_filename_component(name: str) -> str:
    """Validate a single filename component against traversal and OS-reserved names."""
    if not name or name in {".", ".."}:
        raise SecurityError(f"Unsafe filename component: {name!r}")
    if "/" in name or "\\" in name or "\x00" in name:
        raise SecurityError(f"Path separator or NUL byte in filename: {name!r}")
    if any(ord(ch) < 32 for ch in name):
        raise SecurityError(f"Control character in filename: {name!r}")
    stem = name.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        raise SecurityError(f"Reserved Windows filename rejected: {name!r}")
    return name


def check_no_symlinks_under(root: Path, target: Path) -> None:
    """Ensure no component at or below ``root`` leading to ``target`` is a symlink/reparse point."""
    resolved_root = root.resolve()
    if _is_reparse_or_symlink(root):
        raise SecurityError(f"Refusing symlink/reparse point as store root: {root}")

    try:
        rel = target.relative_to(root)
    except ValueError:
        try:
            rel = target.relative_to(resolved_root)
        except ValueError as exc:
            raise SecurityError(f"Path escapes allowed root {resolved_root}: {target}") from exc

    _check_components(resolved_root, rel)


def _check_components(resolved_root: Path, relative: Path) -> None:
    current = resolved_root
    for part in relative.parts:
        if part in {".", ".."}:
            raise SecurityError(f"Path traversal component rejected: {relative}")
        current = current / part
        if _is_reparse_or_symlink(current):
            raise SecurityError(f"Refusing symlink/reparse point inside store: {current}")


def ensure_within_root(root: Path, target: Path, *, allow_missing: bool = True, canonical_root: bool = False) -> Path:
    """Verify ``target`` stays strictly inside ``root`` without crossing symlinks."""
    resolved_root = root if canonical_root else root.resolve()
    if _is_reparse_or_symlink(root):
        raise SecurityError(f"Refusing symlink/reparse point as root: {root}")

    if any(part == ".." for part in target.parts):
        raise SecurityError(f"Parent traversal ('..') rejected: {target}")

    candidate = target if target.is_absolute() else (resolved_root / target)
    if not candidate.is_relative_to(resolved_root):
        raise SecurityError(f"Path escapes allowed root {resolved_root}: {candidate}")
    _check_components(resolved_root, candidate.relative_to(resolved_root))

    resolved_target = candidate.resolve(strict=False)
    if not resolved_target.is_relative_to(resolved_root):
        raise SecurityError(f"Resolved path escapes allowed root {resolved_root}: {resolved_target}")

    if not allow_missing and not resolved_target.exists():
        raise StoreError(f"Expected path does not exist: {resolved_target}")
    return resolved_target


def safe_mkdir(root: Path, directory: Path, *, mode: int = 0o700) -> Path:
    """Safely create ``directory`` inside ``root`` without following symlinks.

    Existing directories keep their permissions. Only directories created by
    this call are given ``mode`` on POSIX.
    """
    safe_dir = ensure_within_root(root, directory, allow_missing=True)
    created: list[Path] = []
    current = safe_dir
    while not current.exists():
        created.append(current)
        if current == root.resolve():
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    safe_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        for path in created:
            if path.is_dir() and not _is_reparse_or_symlink(path):
                with suppress(OSError):
                    os.chmod(path, mode)
    check_no_symlinks_under(root.resolve(), safe_dir)
    return safe_dir


def read_regular_text(path: Path, *, max_bytes: int) -> str:
    """Read bounded UTF-8 from a regular file without following a leaf link."""
    try:
        before = path.lstat()
    except OSError as exc:
        raise SecurityError(f"Cannot safely inspect {path}: {exc}") from exc
    reparse = getattr(before, "st_file_attributes", 0) & _WIN_REPARSE_ATTR
    if reparse or not stat.S_ISREG(before.st_mode):
        raise SecurityError(f"Refusing a non-regular file, symlink or reparse point: {path}")
    if before.st_size > max_bytes:
        raise SecurityError(f"File exceeds maximum allowed size ({max_bytes} bytes): {path}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise SecurityError(f"Cannot safely open {path}: {exc}") from exc
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            raise SecurityError(f"File changed before it could be read safely: {path}")
        data = bytearray()
        while len(data) <= max_bytes:
            chunk = os.read(fd, min(65_536, max_bytes + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > max_bytes:
            raise SecurityError(f"File exceeds maximum allowed size ({max_bytes} bytes): {path}")
        after = os.fstat(fd)
        if (opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise StoreError(f"File changed while being read: {path}")
    except OSError as exc:
        raise StoreError(f"Cannot finish reading {path}: {exc}") from exc
    finally:
        os.close(fd)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StoreError(f"File is not valid UTF-8: {path}: {exc}") from exc


def safe_read_text(
    root: Path,
    path: Path,
    *,
    max_bytes: int = DEFAULT_MAX_READ_BYTES,
    canonical_root: bool = False,
) -> str:
    """Read bounded UTF-8 from a regular file under a verified directory."""
    safe_path = ensure_within_root(root, path, canonical_root=canonical_root)
    return read_regular_text(safe_path, max_bytes=max_bytes)


def atomic_write_text(
    root: Path,
    path: Path,
    content: str,
    *,
    mode: int = 0o600,
) -> Path:
    """Atomically write UTF-8 text to ``path`` inside ``root`` using temp file + replace."""
    safe_path = ensure_within_root(root, path, allow_missing=True)
    validate_filename_component(safe_path.name)
    safe_mkdir(root, safe_path.parent)

    if _is_reparse_or_symlink(safe_path):
        raise SecurityError(f"Refusing to overwrite symlink/reparse point: {safe_path}")

    data = content.encode("utf-8")
    preserved_mode: int | None = None
    if safe_path.exists() and safe_path.is_file():
        preserved_mode = stat.S_IMODE(safe_path.stat().st_mode)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(safe_path.parent),
            prefix=".tmp-kr-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        with suppress(OSError):
            if preserved_mode is not None:
                os.chmod(tmp_path, preserved_mode)
            elif os.name == "posix":
                os.chmod(tmp_path, mode)
        os.replace(str(tmp_path), str(safe_path))
        tmp_path = None
    except OSError as exc:
        raise StoreError(f"Atomic write failed for {safe_path}: {exc}") from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            with suppress(OSError):
                tmp_path.unlink()
    return safe_path


def safe_unlink(root: Path, path: Path) -> bool:
    """Safely remove a regular file strictly inside ``root``."""
    safe_path = ensure_within_root(root, path, allow_missing=True)
    if not safe_path.exists():
        return False
    if _is_reparse_or_symlink(safe_path):
        raise SecurityError(f"Refusing to unlink symlink/reparse point: {safe_path}")
    if safe_path.is_dir():
        raise SecurityError(f"Refusing to unlink directory via safe_unlink: {safe_path}")
    safe_path.unlink()
    return True


def iter_safe_files(
    root: Path,
    subdir: Path,
    *,
    suffix: str = ".md",
    errors: list[str] | None = None,
) -> list[Path]:
    """List regular files directly inside ``subdir`` (within ``root``), sorted deterministically.

    A symlink or reparse point is reported and skipped so one hostile entry cannot
    hide the rest of the store. When ``errors`` is omitted, the first one is raised.
    """
    safe_dir = ensure_within_root(root, subdir, allow_missing=True)
    if not safe_dir.exists():
        return []
    files: list[Path] = []
    with os.scandir(safe_dir) as entries:
        for entry in sorted(entries, key=lambda item: item.name):
            if entry.name.startswith(".tmp-kr-"):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _WIN_REPARSE_ATTR:
                message = f"Symlink/reparse point detected inside store: {entry.path}"
                if errors is None:
                    raise SecurityError(message)
                errors.append(message)
                continue
            if stat.S_ISREG(info.st_mode) and entry.name.endswith(suffix):
                files.append(safe_dir / entry.name)
    return files


def scan_store_anomalies(root: Path) -> list[str]:
    """Walk ``root`` without following symlinks and report symlinks or stray temp files."""
    anomalies: list[str] = []
    if _is_reparse_or_symlink(root):
        return [f"Store root itself is a symlink/reparse point: {root}"]
    if not root.exists():
        return anomalies

    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            anomalies.append(f"Unreadable directory {current}: {exc}")
            continue
        for entry in entries:
            if _is_reparse_or_symlink(entry):
                anomalies.append(f"Symlink/reparse point inside store: {entry.relative_to(root)}")
                continue
            if entry.is_dir():
                stack.append(entry)
            elif entry.name.startswith(".tmp-kr-"):
                anomalies.append(f"Leftover temporary file from interrupted write: {entry.relative_to(root)}")
    return anomalies


@contextmanager
def store_lock(root: Path, *, timeout_seconds: float = 5.0) -> Iterator[None]:
    """Cross-platform advisory file lock for coordinating concurrent agents."""
    resolved_root = root.resolve()
    if _is_reparse_or_symlink(root):
        raise SecurityError(f"Refusing to lock symlinked store root: {root}")
    resolved_root.mkdir(parents=True, exist_ok=True)
    lock_path = ensure_within_root(resolved_root, resolved_root / ".statelore.lock")
    if _is_reparse_or_symlink(lock_path):
        raise SecurityError(f"Refusing symlinked lock file: {lock_path}")

    deadline = time.monotonic() + timeout_seconds
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if os.name == "posix":
            fcntl = importlib.import_module("fcntl")
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as exc:
                    if time.monotonic() >= deadline:
                        raise StoreError(
                            f"Timed out waiting for store lock after {timeout_seconds:.1f}s: {lock_path}"
                        ) from exc
                    time.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        else:
            msvcrt = importlib.import_module("msvcrt")
            os.lseek(fd, 0, os.SEEK_SET)
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise StoreError(
                            f"Timed out waiting for store lock after {timeout_seconds:.1f}s: {lock_path}"
                        ) from exc
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)
