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
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from statelore.errors import SecurityError, StoreError, UsageError
from statelore.paths import (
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
NOTICE_REAPPROVE = "StateLore could not verify the connected directory. Confirm it again with statelore store allow."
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
    approval_unavailable: bool = False
    awaiting_initialization: bool = False
    identity: tuple[str, int, int] | None = None


@dataclass(frozen=True)
class StoreApproval:
    path: Path
    identity: tuple[str, int, int] | None
    legacy: bool = False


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


def project_memory_is_present(project_root: Path) -> bool:
    """Report a checkout-local store without opening it or reading its notes."""
    try:
        (project_root / PROJECT_LOCAL_STORE_DIR).lstat()
    except FileNotFoundError:
        return False
    return True


def load_store_approvals(config_dir: Path | None = None) -> tuple[dict[str, StoreApproval], bool]:
    """Return ``(project_id -> store directory, file_was_readable)``.

    A missing file is readable and empty. A symlink or a file that cannot be
    parsed is not readable. Callers then stay on the user store.
    """
    root = (config_dir or get_config_dir()).resolve()
    path = root / TRUST_FILE
    try:
        path.lstat()
    except FileNotFoundError:
        return {}, True
    if is_reparse_or_symlink(path):
        return {}, False
    try:
        payload = json.loads(safe_read_text(root, path, max_bytes=_MAX_TRUST_BYTES))
    except (OSError, SecurityError, StoreError, ValueError, RecursionError):
        return {}, False
    if not isinstance(payload, dict) or payload.get("schema_version") not in (1, 2):
        return {}, False
    raw_items = payload.get("approvals", [])
    if not isinstance(raw_items, list):
        return {}, False
    approvals: dict[str, StoreApproval] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            return {}, False
        project_id = item.get("project_id")
        store = item.get("store")
        if not isinstance(project_id, str) or not isinstance(store, str) or not Path(store).is_absolute() or project_id in approvals:
            return {}, False
        try:
            project_id = validate_safe_slug(project_id, field_name="project_id")
        except SecurityError:
            return {}, False
        raw_identity = item.get("directory_identity")
        identity = None
        if raw_identity is not None:
            if not isinstance(raw_identity, list) or len(raw_identity) != 3 or not isinstance(raw_identity[0], str):
                return {}, False
            if any(type(value) is not int for value in raw_identity[1:]):
                return {}, False
            identity = (raw_identity[0], raw_identity[1], raw_identity[2])
        approvals[project_id] = StoreApproval(Path(store), identity, "directory_identity" not in item)
    return approvals, True


def record_store_approval(
    config_dir: Path, project_id: str, store: Path, *, expected_identity: tuple[str, int, int] | Literal["inspect"] | None = "inspect"
) -> Path:
    """Remember one owner-confirmed store. This does not read or copy its notes."""
    project_id = validate_safe_slug(project_id, field_name="project_id")
    if is_reparse_or_symlink(store):
        raise UsageError("Refusing to connect a symlink. Name the real directory.")
    if "\n" in str(store) or "\r" in str(store):
        raise UsageError("Store path must be a single line.")
    resolved = store.expanduser().resolve()
    if _belongs_to_other_user_store(resolved, project_id):
        raise UsageError("That directory is another project's managed store. Choose a separate directory to connect.")
    root = config_dir.resolve()
    if path_is_inside(root, resolved):
        raise UsageError("The connected directory must keep the private StateLore configuration outside its tree.")
    with store_lock(root):
        identity = store_identity(resolved)
        if expected_identity != "inspect" and identity != expected_identity:
            raise UsageError("The directory changed during confirmation. Check it and retry.")
        current, readable = load_store_approvals(root)
        if not readable:
            raise UsageError("The trusted store list is unreadable. It was not changed.")
        current[project_id] = StoreApproval(resolved, identity)
        _save_approvals(root, current)
    return resolved


def _belongs_to_other_user_store(path: Path, project_id: str) -> bool:
    for ignore_env in (False, True):
        own = default_user_store_dir(project_id, ignore_env=ignore_env).resolve()
        if path != own and path.is_relative_to(own.parent):
            return True
    return False


def store_identity(store: Path) -> tuple[str, int, int] | None:
    try:
        information = store.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(information.st_mode) or is_reparse_or_symlink(store) or store.resolve() != store or not information.st_ino:
        raise UsageError("A connected store must be an identifiable directory at its canonical path.")
    return os.name, information.st_dev, information.st_ino


def bind_created_store(config_dir: Path, project_id: str, store: Path) -> None:
    """Bind an approved creation to the directory just initialized by StateLore."""
    with store_lock(config_dir):
        current, readable = load_store_approvals(config_dir)
        if not readable or current.get(project_id) != StoreApproval(store, None):
            raise UsageError("The store creation approval changed. Check the directory and confirm it again.")
        identity = store_identity(store)
        if identity is None:
            raise UsageError("The initialized store directory is missing. Confirm the store again.")
        current[project_id] = StoreApproval(store, identity)
        _save_approvals(config_dir, current)


def _save_approvals(root: Path, approvals: dict[str, StoreApproval]) -> None:
    raw = []
    for key, item in sorted(approvals.items()):
        entry: dict[str, object] = {"project_id": key, "store": str(item.path)}
        if not item.legacy:
            entry["directory_identity"] = item.identity
        raw.append(entry)
    content = json.dumps({"schema_version": 2, "approvals": raw}, indent=2) + "\n"
    if len(content.encode("utf-8")) > _MAX_TRUST_BYTES:
        raise UsageError("Too many store connections for the approval file.")
    atomic_write_text(root, root / TRUST_FILE, content)


def forget_store_approval(config_dir: Path, project_id: str) -> bool:
    """Remove one approval. Neither store directory is deleted or modified."""
    project_id = validate_safe_slug(project_id, field_name="project_id")
    root = config_dir.resolve()
    if not (root / TRUST_FILE).exists():
        return False
    with store_lock(root):
        current, readable = load_store_approvals(root)
        if not readable:
            raise UsageError("The trusted store list is unreadable. It was not changed.")
        if current.pop(project_id, None) is None:
            return False
        _save_approvals(root, current)
    return True


def select_store_dir(
    project_id: str,
    *,
    user_store: Path,
    requested: Path | None,
    project_root: Path,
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
    approvals: dict[str, StoreApproval]
    if config_inside:
        approvals, readable = {}, True
    else:
        approvals, readable = load_store_approvals(config)
    selected = user_resolved
    notice: str | None = NOTICE_INSIDE_PROJECT if config_inside or relocated_inside else None
    approved = approvals.get(project_id)
    approval_unavailable = False
    awaiting_initialization = False
    selected_identity = None
    if not readable:
        notice = NOTICE_UNREADABLE
        approval_unavailable = True
    elif approved is not None:
        if is_reparse_or_symlink(approved.path):
            notice = NOTICE_LINK
            approval_unavailable = True
        else:
            try:
                identity = store_identity(approved.path)
            except (OSError, UsageError, ValueError):
                notice = NOTICE_REAPPROVE
                approval_unavailable = True
            else:
                if approved.legacy or identity != approved.identity or _belongs_to_other_user_store(approved.path, project_id):
                    notice = NOTICE_REAPPROVE
                    approval_unavailable = True
                else:
                    selected = approved.path
                    awaiting_initialization = identity is None
                    selected_identity = identity
    ignored = False
    if requested is not None:
        try:
            requested_resolved = requested.expanduser().resolve()
        except OSError:
            requested_resolved = None
        if requested_resolved != selected:
            ignored = True
    unconfirmed = selected == user_resolved and project_memory_is_present(project_root)
    if ignored and unconfirmed:
        notice = NOTICE_BOTH
    elif ignored and notice is None:
        notice = NOTICE_IGNORED_REQUEST
    elif unconfirmed and notice is None:
        notice = NOTICE_UNCONFIRMED
    origin = "approved" if selected != user_resolved else "user"
    return StoreChoice(selected, notice, origin, approval_unavailable, awaiting_initialization, selected_identity)
