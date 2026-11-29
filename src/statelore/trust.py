"""Owner approvals for stores that are not the per-project user directory.

The user data directory is used automatically. A directory inside a checkout,
a path named by a project file, ``--store``, and ``init`` do not grant that
permission. An approval is a record in the user config directory, written only
after the person at a terminal confirms the path. Approval allows StateLore to
open the directory. It does not make the notes inside trusted.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from statelore.errors import SecurityError, StoreError, UsageError
from statelore.paths import (
    LEGACY_LOCAL_STORE_DIR,
    PROJECT_LOCAL_STORE_DIR,
    default_user_store_dir,
    get_config_dir,
    validate_safe_slug,
)
from statelore.safe_fs import atomic_write_text, is_reparse_or_symlink, safe_read_text, store_lock

TRUST_FILE = "trusted-stores.json"
_MAX_TRUST_BYTES = 65_536

NOTICE_UNCONFIRMED = (
    "StateLore did not read project memory found in this checkout. "
    "This command uses the user store outside the repository. "
    "To connect the project copy, run statelore store allow in your terminal. "
    "Connecting a store does not make its notes trusted."
)
NOTICE_IGNORED_REQUEST = (
    "StateLore ignored --store. A command flag is not permission to open a store. "
    "The user store, or a store you already connected, stays in use."
)
NOTICE_BOTH = (
    "StateLore ignored --store and did not read project memory found in this checkout. "
    "The user store outside the repository stays in use. "
    "Run statelore store allow in your terminal to connect a store. "
    "Connecting a store does not make its notes trusted."
)
NOTICE_UNREADABLE = (
    "StateLore could not read the trusted store list, so it used the user store. "
    "Project memory was not opened or changed."
)
NOTICE_LINK = (
    "StateLore did not follow the connected store because it is a link. "
    "The user store stays in use. Project memory was not opened or changed."
)
NOTICE_FOREIGN_ID = (
    "StateLore ignored --project-id. An identifier does not grant another project's store. "
    "This checkout's store stays in use."
)


@dataclass(frozen=True)
class StoreChoice:
    """The directory StateLore will open, and why."""

    path: Path
    notice: str | None
    origin: str


NOTICE_INSIDE_PROJECT = (
    "StateLore ignored a store or config path inside this project. "
    "The user store outside the checkout stays in use. "
    "Project memory was not opened or changed."
)


def path_is_inside(path: Path, root: Path) -> bool:
    """Return True when ``path`` is ``root`` or a directory inside it."""
    try:
        left = path.resolve()
        right = root.resolve()
    except OSError:
        return False
    if os.name == "nt":
        left_text = str(left).lower().rstrip("\\/")
        right_text = str(right).lower().rstrip("\\/")
        return left_text == right_text or left_text.startswith(right_text + "\\")
    try:
        left.relative_to(right)
    except ValueError:
        return False
    return True


def project_memory_is_present(project_root: Path, *, config_names_store: bool) -> bool:
    """Report a checkout-local store without opening it or reading its notes."""
    for name in (PROJECT_LOCAL_STORE_DIR, LEGACY_LOCAL_STORE_DIR):
        try:
            (project_root / name).lstat()
        except FileNotFoundError:
            continue
        return True
    return config_names_store


def load_store_approvals(config_dir: Path | None = None) -> tuple[dict[str, Path], bool]:
    """Return ``(project_id -> store directory, file_was_readable)``.

    A missing file is readable and empty. A symlink or a file that cannot be
    parsed is not readable. Callers then stay on the user store.
    """
    root = (config_dir or get_config_dir()).resolve()
    path = root / TRUST_FILE
    if not path.exists():
        return {}, True
    if is_reparse_or_symlink(path):
        return {}, False
    try:
        payload = json.loads(safe_read_text(root, path, max_bytes=_MAX_TRUST_BYTES))
    except (OSError, SecurityError, StoreError, json.JSONDecodeError, UnicodeError):
        return {}, False
    if not isinstance(payload, dict):
        return {}, False
    raw_items = payload.get("approvals", [])
    if not isinstance(raw_items, list):
        return {}, False
    approvals: dict[str, Path] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            return {}, False
        project_id = item.get("project_id")
        store = item.get("store")
        if not isinstance(project_id, str) or not isinstance(store, str) or not store:
            return {}, False
        try:
            project_id = validate_safe_slug(project_id, field_name="project_id")
        except SecurityError:
            return {}, False
        approvals[project_id] = Path(store)
    return approvals, True


def record_store_approval(config_dir: Path, project_id: str, store: Path) -> Path:
    """Remember one owner-confirmed store. This does not read or copy its notes."""
    project_id = validate_safe_slug(project_id, field_name="project_id")
    if is_reparse_or_symlink(store):
        raise UsageError("Refusing to connect a symlink. Name the real directory.")
    if "\n" in str(store) or "\r" in str(store):
        raise UsageError("Store path must be a single line.")
    resolved = store.expanduser().resolve()
    if resolved.exists() and not resolved.is_dir():
        raise UsageError("A connected store must be a directory.")
    root = config_dir.resolve()
    current, readable = load_store_approvals(root)
    if not readable:
        raise UsageError("The trusted store list is unreadable. It was not changed.")
    current[project_id] = resolved
    payload = {
        "schema_version": 1,
        "approvals": [
            {"project_id": key, "store": str(current[key])}
            for key in sorted(current)
        ],
    }
    with store_lock(root):
        atomic_write_text(root, root / TRUST_FILE, json.dumps(payload, indent=2) + "\n")
    return resolved


def forget_store_approval(config_dir: Path, project_id: str) -> bool:
    """Remove one approval. Neither store directory is deleted or modified."""
    project_id = validate_safe_slug(project_id, field_name="project_id")
    root = config_dir.resolve()
    current, readable = load_store_approvals(root)
    if not readable:
        raise UsageError("The trusted store list is unreadable. It was not changed.")
    if project_id not in current:
        return False
    del current[project_id]
    payload = {
        "schema_version": 1,
        "approvals": [
            {"project_id": key, "store": str(current[key])}
            for key in sorted(current)
        ],
    }
    with store_lock(root):
        atomic_write_text(root, root / TRUST_FILE, json.dumps(payload, indent=2) + "\n")
    return True


def select_store_dir(
    project_id: str,
    *,
    user_store: Path,
    requested: Path | None,
    project_root: Path,
    config_names_store: bool,
    config_dir: Path | None = None,
) -> StoreChoice:
    """Choose the store directory without reading memory contents.

    ``requested`` is the path from ``--store`` or ``--local``. It is used only
    when it is already the selected store. It cannot approve a new one.
    """
    config = (config_dir or get_config_dir()).resolve()
    config_inside = path_is_inside(config, project_root)
    user_resolved = user_store.resolve()
    relocated_inside = path_is_inside(user_resolved, project_root)
    if relocated_inside:
        user_resolved = default_user_store_dir(project_id, ignore_env=True).resolve()
    approvals: dict[str, Path]
    if config_inside:
        approvals, readable = {}, True
    else:
        approvals, readable = load_store_approvals(config)
    selected = user_resolved
    notice: str | None = NOTICE_INSIDE_PROJECT if config_inside or relocated_inside else None
    approved = approvals.get(project_id)
    if not readable:
        notice = NOTICE_UNREADABLE
    elif approved is not None:
        if is_reparse_or_symlink(approved):
            notice = NOTICE_LINK
        else:
            selected = approved.expanduser().resolve()
    ignored = False
    if requested is not None:
        try:
            requested_resolved = requested.expanduser().resolve()
        except OSError:
            requested_resolved = None
        if requested_resolved != selected:
            ignored = True
    unconfirmed = selected == user_resolved and project_memory_is_present(
        project_root, config_names_store=config_names_store
    )
    if ignored and unconfirmed:
        notice = NOTICE_BOTH
    elif ignored and notice is None:
        notice = NOTICE_IGNORED_REQUEST
    elif unconfirmed and notice is None:
        notice = NOTICE_UNCONFIRMED
    origin = "approved" if selected != user_resolved else "user"
    return StoreChoice(selected, notice, origin)
