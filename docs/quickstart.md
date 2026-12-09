# StateLore quickstart

Python 3.11+ and Git are required. You don't need an agent, an API key, or project-level configuration. Try `uvx --from statelore==0.3.0 statelore --version`; to keep the CLI installed, use the commands below.

```console
pipx install statelore==0.3.0
statelore --version
```

## Observe a checkpoint and a stale checkpoint

Run these commands in Bash or PowerShell. Use a new directory, not an existing project.

```console
mkdir statelore-demo
cd statelore-demo
git init
python -c "from pathlib import Path; Path('working.txt').write_text('draft A', encoding='utf-8')"
git add working.txt
git -c user.name=Demo -c user.email=demo@example.invalid commit -m "Initial file"
python -c "from pathlib import Path; Path('working.txt').write_text('draft B', encoding='utf-8')"
statelore handoff --task invoice-import --summary "Parser drafted" --next-step "Check empty CSV handling" --path working.txt
statelore --format json resume-context --task invoice-import
statelore --format json resume-context --task another-task
python -c "from pathlib import Path; Path('working.txt').write_text('draft C', encoding='utf-8')"
statelore --format json resume-context --task invoice-import
statelore resume-check --task invoice-import
```

The first query contains the saved task and `"grants_authorization":false`. Both later queries return `{}`: one names an unknown task, and the other sees a changed file despite the same commit and Git status. Text mode prints nothing in those cases. A zero exit means the query completed, not that it found usable context. The last command reports that the worktree requires review; it doesn't run the next step.

If you committed after the checkpoint, the revision check can refuse recovery even if you changed no tracked bytes. Review the current checkout and save a new handoff after committing, before the pause. The unreleased `resume-context --task invoice-import --explain` reports a revision or file change in one command without returning stale content; installed 0.3.0 users can run `resume-check`.

Use `statelore brief --task invoice-import` to inspect the historical checkpoint. In a real project, compare it with current files and save a new handoff when you have updated evidence. To remove the demo from the memory store, copy the handoff ID printed by the save command and run `statelore delete HANDOFF_ID --yes` from the demo repository. Then remove the disposable directory. This does not affect a real project.

## Optional agent setup

For one test project only:

```console
statelore install --scope project --targets portable
statelore install --scope project --yes PLAN_ID
```

Replace `PLAN_ID` with the printed ID. Open a new local agent session in the project and ask to continue the named task. The skill is best-effort: if the host does not read it or allow CLI execution, do not relax permissions to get it to work. Use the direct CLI or native resume instead. User-level zero-hook setup, update and removal are covered in [Install](install.md) and [Uninstall](update-uninstall.md).
