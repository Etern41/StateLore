# Compatibility

This page separates what was executed from what is only implemented.

## Executed here

- Linux, CPython 3.12, for 0.1.0 (24 tests, ruff, mypy, package build, and `twine check`).
- Windows, CPython 3.12: `ruff`, strict `mypy`, and `pytest`. Creating a symlink failed with WinError 1314, so the two assertions that require a symlink did not run. The rest of those tests did. The eight-writer lock test passed.
- WSL, CPython 3.12: the test suite, including symlink cases, with the tool's home and store pointed at a temporary directory.
- Git operations against temporary repositories created by the tests: branches, amend, and a linked worktree.
- Non-Git directories, including the synthetic demo.
- Isolated stand-in home and project directories for Codex, Cursor, Claude, and Antigravity file placement. Settings files placed beside those directories were unchanged. No product process loaded the skill.

## Implemented and not executed on that platform

- macOS path locations (`Library/Application Support`, `Library/Caches`). No Mac ran the suite.
- Python 3.11 and 3.13. The package requires `>=3.11` and typechecks as 3.11. Only 3.12 executed the tests.
- The GitHub Actions matrix. A local Windows or WSL run is not that matrix.

The GitHub Actions workflow is set up to run Ubuntu (3.11, 3.12, 3.13), Windows (3.12), and macOS (3.12). Those jobs have not run. A later green run is what would qualify those platforms. Until then, do not describe them as tested.

## Agent adapters

The installer writes files in layouts documented for Codex, Cursor, Claude Code, Antigravity, and a generic `AGENTS.md` plus `.agents/skills` skill. Those layouts were taken from public documentation, including the Agent Skills specification (name and description limits, progressive disclosure). No session was run inside those products to prove they load the skill.

Limits that are already explicit in the installer:

- One skill directory is installed, not two, so Cursor does not load both `.agents/skills` and `.cursor/skills`.
- Claude, when combined with another target, gets a short pointer in `CLAUDE.md` rather than a second full copy. Claude Code reads `AGENTS.md` mainly when `CLAUDE.md` is absent.
- Antigravity is supported at project scope. A user-global Antigravity directory is not qualified.
- A cloud or isolated agent does not mount this machine's store unless you put the store somewhere that environment can read. StateLore will not copy it there.

## Git and non-Git

Both are first-class. Without Git, notes and handoffs still work, and provenance is `non_git` rather than a fake commit id. With Git, a rewritten history is reported. The tool does not try to guess which rewritten commit "should" match.
