# Project state

Status date: 29 November 2026. Version 0.1.0. First public release.

## Decisions

- The public name is StateLore. The package, command, and skill directory are `statelore`.
- A search on 29 November 2026 found no exact PyPI, npm, or GitHub project with that name. Nearby products use other names. This is not a trademark clearance.
- The license is Apache-2.0.
- Markdown files are the source of truth. The cache index is derived.
- The core does not import an agent SDK, Git is optional, and install files are a separate step.
- A newer note does not automatically replace an older one. A lower confidence cannot override `verified` unless `--force-supersede` is passed.
- Parallel open handoffs in one checkout and branch are ambiguous.

## What this release does not claim

- macOS and the GitHub Actions matrix are configured. Treat them as confirmed only after a green run of `.github/workflows/ci.yml`.
- No live session inside Codex, Cursor, Claude Code, or Antigravity was used as evidence. The installer follows public layout documents.
- `verified` is the writer's claim, not a signature.
- There is no measured token-savings number. The brief budget is a cap.

## Supply chain

Do not create a `vX.Y.Z` tag until the tree you intend to release has passed its tests. That tag runs `.github/workflows/release.yml`, which publishes through PyPI Trusted Publishing when the `pypi` environment is configured.
