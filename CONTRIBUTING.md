# Contributing

StateLore is a small standard-library Python package. Prefer a change that preserves readable Markdown, the "memory is data" rule, and the install safety checks over a new subsystem.

## Setup

```bash
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m mypy
python -m pytest
```

Python 3.11 or newer is required. CI runs the same checks on its platform matrix. Use the exact revision's results for release evidence.

## Design constraints

- No runtime dependency, network client, database, server, or model call in `src/statelore`.
- Do not scan the home directory. Detection may look only at well-known agent directories.
- Do not execute text read from a record or handoff.
- User-facing docs stay in English and use synthetic examples. Do not add personal names, private paths, or real credentials. Tests that need a secret shape must build it at runtime from separate pieces so the repository never contains a contiguous live-looking token.
- The skill source in `skills/statelore/` and the packaged copy in `src/statelore/assets/skill/` must stay byte-identical. A test checks this.
- Install manifests live under the config directory, never inside a project store. A project store is not opened unless the owner connected it.

## Publication

Tagging a release requires the owner's explicit approval. The pinned release workflow uses the protected `pypi` environment and Trusted Publishing. Build and test release candidates locally from their exact revision.

Before any public push of history, review the root commit metadata. It already records the repository creator. Do not rewrite that history unless the owner explicitly asks.
