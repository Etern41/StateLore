# Compatibility

This page separates what was executed from what is only implemented.

## Executed for 0.1.4 before its tag

- Windows, CPython 3.12: `ruff`, strict `mypy`, and `pytest`. Creating a symlink failed with WinError 1314 where a test requires one.
- The context-size script was run once on that Windows machine with tiktoken `o200k_base`. See `docs/benchmarks/context-size.md`. No model API was called.
- WSL, CPython 3.12: the same suite, with the tool's home and store pointed at a temporary directory. Symlink cases ran there.

## Executed for 0.1.3 before its tag

- Windows, CPython 3.12: `ruff`, strict `mypy`, and `pytest`, including the ranking, store-identity, and marker tests. Creating a symlink failed with WinError 1314, so assertions that require a symlink did not run. The rest of those tests did.
- WSL, CPython 3.12: the same suite, including symlink cases, with the tool's home and store pointed at a temporary directory.

## Executed for 0.1.2 before its tag

- Windows, CPython 3.12: `ruff`, strict `mypy`, and `pytest`, including the new trust-boundary and install-plan tests. Creating a symlink failed with WinError 1314, so assertions that require a symlink did not run. The rest of those tests did.
- WSL, CPython 3.12: the same suite, including symlink cases, with the tool's home and store pointed at a temporary directory.

## Executed for 0.1.1 before its tag

- Windows, CPython 3.12: `ruff`, strict `mypy`, and `pytest`. Creating a symlink failed with WinError 1314, so the two assertions that require a symlink did not run. The rest of those tests did.
- WSL, CPython 3.12: the same suite, including symlink cases, with the tool's home and store pointed at a temporary directory.

## Executed for 0.1.0

- GitHub Actions run on commit `a389693`: Ubuntu with CPython 3.11, 3.12, and 3.13; Windows with 3.12; macOS with 3.12. All of those jobs passed.
- WSL, CPython 3.12, on the 0.1.0 tree: tests, ruff, mypy, package build, and `twine check`.
- Git operations against temporary repositories created by the tests: branches, amend, and a linked worktree.
- Non-Git directories, including the synthetic demo.
- Isolated stand-in home and project directories for Codex, Cursor, Claude, and Antigravity file placement. Settings files placed beside those directories were unchanged. No product process loaded the skill.

## Not a completed check

- No Mac was used outside GitHub-hosted macOS. The 0.1.0 macOS job passed; that does not prove every macOS release.
- 0.1.2 passed that workflow on its own commit. 0.1.3 is covered by the same workflow. A green run of the 0.1.3 commit is the confirmation for that revision.
- Python 3.11 and 3.13 were executed in the Ubuntu jobs through 0.1.2, not in the local 0.1.3 run.
- PyPI on 29 November 2026 listed 0.1.1 as yanked and 0.1.2 as the current release. 0.1.0 was not on the index.

## Agent adapters

The installer writes files in layouts documented for Codex, Cursor, Claude Code, Antigravity, and a generic `AGENTS.md` plus `.agents/skills` skill. Those layouts were taken from public documentation, including the Agent Skills specification (name and description limits, progressive disclosure). No session was run inside those products to prove they load the skill.

Limits that are already explicit in the installer:

- One skill directory is installed, not two, so Cursor does not load both `.agents/skills` and `.cursor/skills`.
- Claude, when combined with another target, gets a short pointer in `CLAUDE.md` rather than a second full copy. Claude Code reads `AGENTS.md` mainly when `CLAUDE.md` is absent.
- Antigravity is supported at project scope. A user-global Antigravity directory is not qualified.
- A cloud or isolated agent does not mount this machine's store unless you put the store somewhere that environment can read. StateLore will not copy it there.

## Git and non-Git

Both are first-class. Without Git, notes and handoffs still work, and provenance is `non_git` rather than a fake commit id. With Git, a rewritten history is reported. The tool does not try to guess which rewritten commit "should" match.
