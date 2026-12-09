<p align="center">
  <img src="docs/statelore-cover.svg" alt="StateLore: save a task, check the checkout, and resume only if the evidence still matches." width="840">
</p>

<p align="center">
  <strong>Resume the task, not the chat.</strong><br>
  Local, checked handoffs for AI coding agents.
</p>

<p align="center">
  <a href="#try-it-in-two-minutes">Quickstart</a> ·
  <a href="#using-it-with-an-ide-or-agent">Agent setup</a> ·
  <a href="#what-we-verified">Evidence</a> ·
  <a href="docs/start-ru.md">По-русски</a>
</p>

You left an unfinished change. A fresh agent sees your files, but not the next step you agreed on. **StateLore saves a named handoff and checks that it still matches your checkout.** It withholds the handoff if the files or Git revision no longer match the checkpoint. If your agent's built-in resume already works for you, use that instead.

**What it touches:** The CLI reads Git state and bounded local evidence, and saves Markdown under your local StateLore store. It makes no network or model calls. The demo needs no agent or API key. The optional portable install adds one project skill, not hooks, editor settings, or `AGENTS.md`.

**Version 0.3.1.** The portable skill explains a stale checkpoint on explicit resume, without returning its contents. In 0.3.0, planned-pause recovery in fresh sessions was verified on Click and Task in WSL with Codex CLI 0.169.0 and OpenCode 2.4.6. See [Native qualification on Click and Task](docs/release-validation-0.3.0.md) and the [support matrix](docs/ide-compatibility.md). Abrupt exits and other IDE agents are not qualified.

## Try it in two minutes

Try the published CLI without a persistent install. You need Python 3.11+ and Git.

```console
uvx --from statelore==0.3.1 statelore --version
```

For the commands below, install with `pipx install statelore` or prefix them with `uvx --from statelore==0.3.1` (for example, `uvx --from statelore==0.3.1 statelore --help`). Verify where the package came from using [PyPI distribution provenance](https://pypi.org/project/statelore/0.3.1/#files) or the [GitHub assets and SHA256SUMS](https://github.com/Etern41/StateLore/releases/tag/v0.3.1). Provenance identifies the build; it does not prove that the package is safe.

In a disposable Git repository with an initial commit:

```console
statelore handoff --task invoice-import --summary "Parser drafted" --next-step "Check empty CSV handling"
statelore resume-context --task invoice-import
statelore resume-context --task another-task
```

The second command prints the saved handoff as **historical data**. The last prints nothing. Change a Git-visible file after saving and the original task also falls silent. To include a specific local artifact, save the handoff with `--path relative/file.txt`. For an explanation, ask for `statelore resume-check --task invoice-import`; for manual review use `statelore brief --task invoice-import`. Append `--explain` to `resume-context` to distinguish a changed revision or file from a silent miss without showing the saved content. If you already installed the project skill, [upgrade the CLI and reapply a fresh portable plan](docs/update-uninstall.md#upgrade-a-portable-project). [Full demo, including setup and cleanup](docs/quickstart.md).

## Using it with an IDE or agent

**Any IDE with a local terminal:** run the CLI directly. There is no editor plugin to install. If your terminal is remote, install StateLore where the checkout and terminal run.

**An agent that loads project skills:** install a single, editor-neutral Agent Skill in the repository:

```console
statelore install --scope project --targets portable
statelore install --scope project --yes PLAN_ID
```

This writes only `.agents/skills/statelore/` in the project; preview and apply are separate. No IDE settings, `AGENTS.md`, or hooks are changed. This is the preferred starting point for a new project; for an existing StateLore project install, [review uninstall before switching layouts](docs/update-uninstall.md). [What each editor supports and what we tested](docs/ide-compatibility.md).

**Existing user-wide setup (optional):**

Preview `statelore setup --quiet`, then review and apply the exact plan with `statelore setup --yes PLAN_ID`. A project-only install is also available. The quiet plan adds no lifecycle hooks, daemon or scheduled jobs. It may remove StateLore's own legacy hooks; it does not remove other tools' hooks. Existing notes stay put.

The skill tells the agent to leave ordinary turns alone, save a named task before a planned pause or transfer, and consult StateLore when that task is continued without enough context. **A skill is guidance, not a guarantee of invocation.** If the host cannot read the skill or run the CLI under its normal permissions, use the direct CLI or the host's built-in resume. [Setup and permissions](docs/install.md) · [Compatibility](docs/compatibility.md) · [Rollback and uninstall](docs/update-uninstall.md)

## What it checks

- **One named task, not a transcript.** Ambiguity, stale or unavailable evidence, and incompatible Git state stop quiet recovery.
- **Uncommitted work, within limits.** In the same local checkout, branch and exact revision, the check includes Git-visible changes, staged state and explicitly named local evidence. It supports up to 64 regular UTF-8 files and 2 MiB in total. It does not snapshot your machine, move work to another checkout, or prove that a test still passes. [Exact coverage](docs/wip-continuity.md)
- **Local by default.** Records live in an inspectable Markdown store outside the checkout unless you connect a project store. StateLore itself makes no model calls or network requests. Your agent may send retrieved context to its model provider. A handoff never grants authorization or executes a stored command. [Threat model](docs/threat-model.md) · [Data retention](docs/data-retention.md)

## What we verified

In six frozen cases, the CLI and a carefully maintained Markdown handoff with independent file hashes both got **6/6** right. Commit and Git status alone missed **3 of 5** changed cases, including identical Git status with different file contents. That's evidence for automating the check, not for faster agents, better answers than careful manual notes, or lower token use.

If your agent's native resume works well, keep using it. StateLore is worth trying when you have separate named tasks and need to know whether a saved handoff still fits the working tree.

[Product decision and the install-and-forget gate](docs/install-and-forget.md) · [Native qualification on Click and Task](docs/release-validation-0.3.0.md) · [Reproduce the checks](docs/validation.md) · [Architecture](docs/architecture.md) · [Commands](docs/use.md) · [Changelog](CHANGELOG.md)

Apache-2.0.
