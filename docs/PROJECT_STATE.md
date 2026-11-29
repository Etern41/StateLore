# Project state

Status date: 29 November 2026. Version 0.1.3. The source is https://github.com/Etern41/StateLore. On that date PyPI had 0.1.2 current and 0.1.1 yanked. 0.1.0 was not on PyPI.

## Decisions

- The public name is StateLore. The package, command, and skill directory are `statelore`.
- The license is Apache-2.0. The name was chosen for this project. That choice is not a trademark clearance.
- Markdown files are the source of truth. The cache index is derived.
- The core does not import an agent SDK, Git is optional, and install files are a separate step.
- A newer note does not automatically replace an older one. A lower confidence cannot override `verified` unless `--force-supersede` is passed.
- Parallel open handoffs in one checkout and branch are ambiguous.

## What this release does not claim

- Releases 0.1.0, 0.1.1, and 0.1.2 passed `.github/workflows/ci.yml` on Ubuntu 3.11, 3.12, and 3.13, Windows 3.12, and macOS 3.12. Confirm 0.1.3 only after that workflow passes on its own commit.
- The user store is outside the checkout. A project directory is not memory until the owner confirms `statelore store allow`.
- No live session inside Codex, Cursor, Claude Code, or Antigravity was used as evidence. The installer follows public layout documents.
- `verified` is the writer's claim, not a signature.
- There is no measured token-savings number. The brief budget is a cap.

## Supply chain

Do not create a `vX.Y.Z` tag until the tree you intend to release has passed its tests. That tag runs `.github/workflows/release.yml`, which publishes through PyPI Trusted Publishing when the `pypi` environment is configured.
