"""Structured exception hierarchy and stable exit codes for StateLore."""

from __future__ import annotations


class StateLoreError(Exception):
    """Base error for all expected StateLore failures."""

    exit_code: int = 1


class UsageError(StateLoreError):
    """Invalid user arguments, flags, or unsupported invocation."""

    exit_code: int = 2


class SecurityError(StateLoreError):
    """Security boundary violation (path traversal, symlink, secret guard, etc.)."""

    exit_code: int = 3


class MalformedRecordError(StateLoreError):
    """Corrupted or schema-invalid frontmatter or Markdown record."""

    exit_code: int = 4


class StoreError(StateLoreError):
    """Store initialization, locking, or I/O failure."""

    exit_code: int = 5


class NotFoundError(StateLoreError):
    """Requested record, handoff, workspace, or target does not exist."""

    exit_code: int = 6


class ConflictError(StateLoreError):
    """Ambiguous state, cycle, drift, or unsafe overwrite refusal."""

    exit_code: int = 7
