"""Cross-platform standard paths, Windows/WSL normalization, and project identity."""

from __future__ import annotations

import hashlib
import os
import platform
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from statelore.errors import SecurityError, UsageError
from statelore.safe_fs import is_reparse_or_symlink

APP_DIR_NAME = "statelore"
PROJECT_CONFIG_FILE = ".statelore.toml"
PROJECT_LOCAL_STORE_DIR = ".statelore"
LEGACY_APP_DIR_NAME = "keeprelay"
LEGACY_CONFIG_FILE = ".keeprelay.toml"
LEGACY_LOCAL_STORE_DIR = ".keeprelay"

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WSL_DRIVE_RE = re.compile(r"^/mnt/([a-zA-Z])(?:/(.*))?$")
_WIN_DRIVE_RE = re.compile(r"^([a-zA-Z]):[\\/](.*)$")
_WIN_DRIVE_ROOT_RE = re.compile(r"^([a-zA-Z]):\\?$")
_VALID_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def detect_os_kind() -> str:
    """Return one of 'windows', 'wsl', 'macos', or 'linux'."""
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return "windows"
    if sys_name == "darwin":
        return "macos"
    if sys_name == "linux":
        if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
            return "wsl"
        try:
            version_text = Path("/proc/version").read_text(encoding="utf-8", errors="ignore")
            if "microsoft" in version_text.lower():
                return "wsl"
        except OSError:
            pass
        return "linux"
    return sys_name or "unknown"


def get_config_dir(override: str | Path | None = None) -> Path:
    """Return OS-standard configuration directory for StateLore."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_home = os.environ.get("STATELORE_CONFIG_DIR")
    if env_home:
        return Path(env_home).expanduser().resolve()
    env_root = os.environ.get("STATELORE_HOME")
    if env_root:
        return (Path(env_root).expanduser().resolve()) / "config"

    sys_name = platform.system().lower()
    if sys_name == "windows":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
        return (root / APP_DIR_NAME).resolve()
    if sys_name == "darwin":
        return (Path.home() / "Library" / "Application Support" / APP_DIR_NAME / "config").resolve()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return (base_dir / APP_DIR_NAME).resolve()


def get_data_dir(override: str | Path | None = None, *, ignore_env: bool = False) -> Path:
    """Return OS-standard user data directory for StateLore memory stores."""
    if override is not None:
        return Path(override).expanduser().resolve()
    if not ignore_env:
        env_store = os.environ.get("STATELORE_STORE")
        if env_store:
            return Path(env_store).expanduser().resolve()
        env_root = os.environ.get("STATELORE_HOME")
        if env_root:
            return (Path(env_root).expanduser().resolve()) / "data"

    sys_name = platform.system().lower()
    if sys_name == "windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return (root / APP_DIR_NAME / "data").resolve()
    if sys_name == "darwin":
        return (Path.home() / "Library" / "Application Support" / APP_DIR_NAME / "data").resolve()
    xdg = os.environ.get("XDG_DATA_HOME")
    base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return (base_dir / APP_DIR_NAME).resolve()


def legacy_data_dir() -> Path:
    """Data directory used by the unpublished KeepRelay name.

    An existing store there is reused so a rename does not create an empty memory.
    """
    sys_name = platform.system().lower()
    if sys_name == "windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return (root / LEGACY_APP_DIR_NAME / "data").resolve()
    if sys_name == "darwin":
        return (Path.home() / "Library" / "Application Support" / LEGACY_APP_DIR_NAME / "data").resolve()
    xdg = os.environ.get("XDG_DATA_HOME")
    base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return (base_dir / LEGACY_APP_DIR_NAME).resolve()


def get_cache_dir(override: str | Path | None = None) -> Path:
    """Return OS-standard derived cache directory (always safe to delete and rebuild)."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_cache = os.environ.get("STATELORE_CACHE_DIR")
    if env_cache:
        return Path(env_cache).expanduser().resolve()
    env_root = os.environ.get("STATELORE_HOME")
    if env_root:
        return (Path(env_root).expanduser().resolve()) / "cache"

    sys_name = platform.system().lower()
    if sys_name == "windows":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return (root / APP_DIR_NAME / "cache").resolve()
    if sys_name == "darwin":
        return (Path.home() / "Library" / "Caches" / APP_DIR_NAME).resolve()
    xdg = os.environ.get("XDG_CACHE_HOME")
    base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return (base_dir / APP_DIR_NAME).resolve()


def normalize_portable_path(path: str | Path) -> str:
    """Normalize Windows and WSL drive paths to a consistent identity string.

    Maps both ``C:\\Users\\demo\\repo`` and ``/mnt/c/Users/demo/repo`` to
    ``win:c:/users/demo/repo`` so Windows and WSL agents targeting the same
    checkout share consistent project and checkout identities without
    hardcoding drive letters, usernames, or WSL distro names.
    """
    raw = str(path).strip()
    if not raw:
        return ""
    # Normalize Windows drive root or path
    m_win_root = _WIN_DRIVE_ROOT_RE.match(raw)
    if m_win_root:
        return f"win:{m_win_root.group(1).lower()}:/"
    m_win = _WIN_DRIVE_RE.match(raw)
    if m_win:
        drive = m_win.group(1).lower()
        rest = m_win.group(2).replace("\\", "/").strip("/")
        return f"win:{drive}:/{rest.lower()}" if rest else f"win:{drive}:/"
    # Normalize WSL /mnt/<drive>/... mount path
    m_wsl = _WSL_DRIVE_RE.match(raw)
    if m_wsl:
        drive = m_wsl.group(1).lower()
        rest = (m_wsl.group(2) or "").replace("\\", "/").strip("/")
        return f"win:{drive}:/{rest.lower()}" if rest else f"win:{drive}:/"
    cleaned = raw.replace("\\", "/")
    if cleaned != "/":
        cleaned = cleaned.rstrip("/")
    return cleaned


def slugify(text: str, *, fallback: str = "item", max_len: int = 48) -> str:
    """Produce a safe lowercase ASCII slug."""
    lowered = text.strip().lower()
    slug = _SLUG_RE.sub("-", lowered).strip("-")
    if not slug:
        slug = fallback
    return slug[:max_len].rstrip("-") or fallback


def validate_safe_slug(value: str, *, field_name: str = "identifier") -> str:
    """Validate an explicit identifier (project_id, task, record id) against traversal."""
    cleaned = value.strip().lower()
    if not _VALID_ID_RE.match(cleaned) or ".." in cleaned:
        raise SecurityError(
            f"Invalid {field_name!r}: must match ^[a-z0-9][a-z0-9._-]{{0,63}}$ without '..'."
        )
    return cleaned


def short_hash(value: str, length: int = 8) -> str:
    """Return a stable lowercase hex digest prefix."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def compute_checkout_id(workspace_root: Path) -> str:
    """Compute a portable, privacy-preserving checkout fingerprint."""
    canonical = normalize_portable_path(workspace_root.resolve())
    return f"chk-{short_hash(canonical, 10)}"


def canonical_project_id(workspace_root: Path, git_common_dir: Path | None = None) -> str:
    """Return the store id derived from this checkout, never from project config.

    Worktrees of one repository share the Git common directory and therefore the
    same id. A file inside the checkout cannot choose another id.
    """
    resolved_root = workspace_root.resolve()
    if git_common_dir is not None:
        common = git_common_dir.resolve()
        identity_source = normalize_portable_path(common)
        # The main checkout name is stable across linked worktrees.
        base_slug = slugify(common.parent.name or "workspace", fallback="workspace", max_len=36)
    else:
        identity_source = normalize_portable_path(resolved_root)
        base_slug = slugify(resolved_root.name or "workspace", fallback="workspace", max_len=36)
    return f"{base_slug}-{short_hash(identity_source, 8)}"


@dataclass(frozen=True)
class ProjectConfig:
    """Optional project-level configuration read from ``.statelore.toml``."""

    project_id: str | None = None
    store_path: Path | None = None
    default_budget_chars: int | None = None


def load_project_config(project_root: Path) -> ProjectConfig:
    """Read optional project config. ``.statelore.toml`` wins over the old filename."""
    cfg_path = project_root / PROJECT_CONFIG_FILE
    if not cfg_path.exists() or cfg_path.is_symlink():
        legacy = project_root / LEGACY_CONFIG_FILE
        cfg_path = legacy if legacy.exists() and not legacy.is_symlink() else cfg_path
    if not cfg_path.exists() or cfg_path.is_symlink():
        return ProjectConfig()
    try:
        raw = cfg_path.read_bytes()
        if len(raw) > 65_536:
            raise UsageError(f"{PROJECT_CONFIG_FILE} exceeds 64 KiB limit.")
        data = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise UsageError(f"Invalid {PROJECT_CONFIG_FILE}: {exc}") from exc

    project_id: str | None = None
    if "project_id" in data:
        if not isinstance(data["project_id"], str):
            raise UsageError("project_id in .statelore.toml must be a string.")
        project_id = validate_safe_slug(data["project_id"], field_name="project_id")

    store_path: Path | None = None
    if "store_path" in data:
        if not isinstance(data["store_path"], str) or not data["store_path"].strip():
            raise UsageError("store_path in .statelore.toml must be a non-empty string.")
        raw_sp = Path(data["store_path"]).expanduser()
        store_path = raw_sp.resolve() if raw_sp.is_absolute() else (project_root / raw_sp).resolve()

    budget: int | None = None
    if "default_budget_chars" in data:
        val = data["default_budget_chars"]
        if not isinstance(val, int) or isinstance(val, bool) or val < 500 or val > 100_000:
            raise UsageError("default_budget_chars must be an integer between 500 and 100000.")
        budget = val

    return ProjectConfig(
        project_id=project_id,
        store_path=store_path,
        default_budget_chars=budget,
    )


def _has_project_marker(candidate: Path) -> bool:
    return (
        (candidate / PROJECT_CONFIG_FILE).is_file()
        or (candidate / LEGACY_CONFIG_FILE).is_file()
        or (candidate / PROJECT_LOCAL_STORE_DIR).is_dir()
        or (candidate / LEGACY_LOCAL_STORE_DIR).is_dir()
    )


def find_project_marker_root(start_dir: Path) -> Path | None:
    """Find a project marker without binding to an unrelated ancestor.

    Inside the home directory the walk stops at home. Outside home, only the
    starting directory is considered, so a marker on ``/`` or ``/srv`` is ignored.
    """
    current = start_dir.resolve()
    home = Path.home().resolve()
    inside_home = current == home or home in current.parents
    candidates = (current, *current.parents) if inside_home else (current,)
    for candidate in candidates:
        if _has_project_marker(candidate):
            return candidate
        if inside_home and candidate == home:
            break
    return None


def install_store_hint(project_root: Path, store_dir: Path) -> str | None:
    """Return a project-relative store hint, never an absolute home path."""
    try:
        relative = store_dir.resolve().relative_to(project_root.resolve())
    except ValueError:
        return None
    text = relative.as_posix()
    if text in {"", "."}:
        return None
    return text


def default_user_store_dir(project_id: str, *, ignore_env: bool = False) -> Path:
    """Return the per-project store outside the checkout.

    ``STATELORE_STORE`` or ``STATELORE_HOME`` relocates that directory. Otherwise
    an existing KeepRelay data directory is reused when the StateLore directory
    does not exist yet. A directory inside the project is never selected here.
    ``ignore_env`` is used when those variables point back into the checkout.
    """
    project_id = validate_safe_slug(project_id, field_name="project_id")
    chosen = get_data_dir(ignore_env=ignore_env) / "projects" / project_id
    if not ignore_env and (os.environ.get("STATELORE_STORE") or os.environ.get("STATELORE_HOME")):
        return chosen
    legacy = legacy_data_dir() / "projects" / project_id
    try:
        legacy_exists = legacy.exists()
    except OSError:
        legacy_exists = False
    if not chosen.exists() and legacy_exists and not is_reparse_or_symlink(legacy):
        return legacy
    return chosen


def resolve_project_store_dir(
    workspace_root: Path,
    *,
    git_common_dir: Path | None = None,
    explicit_store: str | Path | None = None,
    explicit_store_is_exact: bool = False,
    explicit_project_id: str | None = None,
) -> tuple[str, Path, ProjectConfig]:
    """Resolve ``(project_id, user store, project_config)``.

    The store is the user directory for this checkout. ``--store``, ``init``,
    ``store_path``, and a project ``.statelore`` directory do not select it.
    ``project_id`` in ``.statelore.toml`` is not a store selector. The id comes
    from ``--project-id`` or from the checkout identity.
    """
    resolved_root = workspace_root.resolve()
    cfg = load_project_config(resolved_root)
    if explicit_project_id is not None:
        project_id = validate_safe_slug(explicit_project_id, field_name="project_id")
    else:
        project_id = canonical_project_id(resolved_root, git_common_dir)
    # Retained so older callers can still pass the flag. It is not permission.
    _ = (explicit_store, explicit_store_is_exact)
    return project_id, default_user_store_dir(project_id), cfg
