# Release evidence: RC9 preview

## One-time setup across real project work

In one WSL checkout of the actual StateLore release documents, the project skill was installed once. Each normal request named an unfinished task, asked for a first change, and paused. Each continuation used an independent Codex CLI 0.169.0 session. None of the prompts named StateLore or asked for a manual checkpoint.

Three of three handoffs passed after one installation. [Redacted observations](../benchmarks/results/rc8-release-docs-dogfood-2026-12-08.jsonl). The accepted tasks were corrections to the validation claims, portable installation and upgrade instructions, and the documentation of supported hosts. The checks required an actual new handoff, the expected document changes, successful context retrieval, and no edits outside the intended files. The changes were reviewed again before inclusion.

This is single-environment dogfooding, not an external-user adoption or speed study. Controlled stale-worktree suppression and ordinary-turn silence were qualified separately in the [install-and-forget gate](install-and-forget.md#observed-result). A live same-thread workflow is still a good default when it already holds the right context.

## Windows ownership correction in RC9

The RC8 release-branch Windows CI exposed a checkout compatibility issue: an existing skill with CRLF line endings was refused even if the packaged and repository content matched. RC9 treats only CRLF-to-LF normalization as equivalent for a previously unmanaged portable skill, without adopting or rewriting it. Preview/apply still compares exact bytes, and changed content remains protected. The WSL handoffs above were observed on RC8; the portable handoff workflow is unchanged.

## Scope of this publication

The GitHub pre-release contains a standalone CLI and the limited WSL Codex CLI automatic path for **planned** pauses. A crash before any checkpoint exists cannot reconstruct missing decisions. Windows IDE terminal use and discovery of a skill are not the same as verified automatic handoff. No broad compatibility, token-saving or productivity claim is made.
