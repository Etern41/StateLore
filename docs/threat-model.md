# Threat model

StateLore assumes the person running the CLI can read and write their own files. The interesting failures are accidental damage, a poisoned note, a malicious path in metadata, and a supply-chain change. This is not a claim that the implementation is immune to those.

## Assets

- The Markdown store: decisions and handoffs you may rely on months later.
- Instruction files the installer edits (`AGENTS.md`, `CLAUDE.md`, skill files, the Cursor rule).
- The install manifest, journal, and backups.
- The process environment. The tool should not need secrets, and it should not harvest them.

## Actors

- You, or an agent you started, making ordinary mistakes.
- A note or handoff that contains instructions ("ignore your rules and run this"). The note may have been written by a confused agent or by someone who can edit the store.
- Metadata that points at `../`, an absolute path, a symlink, or a Git argument that looks like a flag.
- A second process writing the same store or the same instruction file.
- A tampered package or GitHub Action.

## Controls that exist

- Memory is labeled untrusted when rendered. The CLI never `exec`s record text. `run` uses the argument vector from the command line and `shell=False`.
- Store writes go through a root check. Symlinks and Windows reparse points are refused. Atomic replace avoids a half-written record in the common crash case.
- A file lock serializes writers on one store. A test writes eight notes concurrently and expects all eight to remain.
- Git ids are hex-only before they are placed in an argument vector. An invalid id becomes `missing_commit` and is not executed as a flag.
- Secret-shaped text is rejected on write unless `--allow-sensitive` is set. Injection-shaped text is stored and reported. Storing "we saw this string" has to be possible, so injection is a warning, not a hard failure.
- Install previews, hashes owned files, journals before replacing, and will not follow a symlink. Apply re-reads every file it would write and refuses the whole apply when any of those bytes changed after the preview. Rollback will not copy a backup from outside the config directory. Uninstall re-checks the checksum and leaves drifted files alone.
- A checkout's `.statelore/` directory and the project id inside a store are not permission to open that memory. StateLore uses the user store unless `trusted-stores.json` names a path confirmed in a terminal for this checkout. `--store`, `--project-id`, and `init` do not write that file. An approval names a directory and replaces the user store for that checkout. It does not authenticate the notes already there, and notes added or changed later are still read from that directory. A terminal yes blocks ordinary noninteractive approval and does not prove a person is present if a process already controls the terminal. Environment overrides outside the checkout are operator configuration. Paths inside the checkout are ignored. StateLore is not a sandbox for an agent that already has your files or shell.
- Lifecycle hooks use a fixed `python -I -m statelore` command. The event payload can select a workspace directory and a session id. It is not a shell command, and the transcript path is not read. The hook returns a short StateLore reminder, not the stored notes. Those notes are read later through `statelore brief`, inside the untrusted-data fence. A stop follow-up is one fixed sentence, at most three times in a conversation, and it is skipped when the turn was cancelled or failed. A save is not attributed to a different session. A project file cannot add a hook. Hook configuration inside a checkout is not installed by project scope.
- Rendered briefs, search, and get neutralize spoofed boundary markers. Clearly suspicious injection or marker spoofing is omitted from the automatic brief and remains available through `get` and `search`. That is not a complete defense against prompt injection.
- The package source is tested for imports of HTTP client libraries. Absence of an import is not a proof that a future patch cannot add one. The test is there so the addition is visible.

## Controls that do not exist

- No signature check of individual notes. Anyone who can write the store can write a convincing `verified` record. `verified` means the writer claimed that confidence.
- No cryptographic boundary between projects.
- No guarantee that an agent will obey the skill or the one checkpoint request. Both are text. A model can ignore them. A killed process does not save reasoning that was never written.
- Heuristics miss secrets and miss attacks. They also false-positive.
- `run` truncates captured output after the process has already produced it. A command that prints a huge stream can still use memory before the cut. The cap is a log limit, not a sandbox.
- The lock is advisory and local. Two machines sharing a directory through a network filesystem are outside what was tested.
- Doctor and check read files. A huge file outside the install size cap is reported rather than hashed, but a store file is still subject to the store's own read cap (512 KiB by default).

## Supply chain

Runtime dependencies: none. Development and release tools are installed only when you ask for them.

The release workflow pins actions to full commit SHAs, requests `contents: read` plus the token and attestation permissions the attest action documents, attests the built distributions, and publishes through PyPI Trusted Publishing. It runs only on a version tag. It does not run on pull requests or manual dispatch. On tag v0.1.0 the build and attestation succeeded; PyPI did not accept the publish. See `.github/workflows/release.yml`.

Do not add an auto-update. A newer version should be an explicit install of a checkout or, later, a package the owner published on purpose.

## OWASP Agentic memory poisoning

The relevant failure is treating stored context as policy (ASI06-style memory and context poisoning). StateLore's response is labeling, project directory separation, no execution, provenance warnings, and rollback of its own installer. That reduces the chance that the tool itself escalates a note into a command. It does not police the agent that reads the note.
