# Security policy

StateLore stores notes that later agents will read. Treat a vulnerability in path handling, install and rollback, secret detection, or the trust boundary around memory as in scope.

## Reporting

This repository is not a public release yet, and it does not have a dedicated security contact address. Report a vulnerability privately to the project owner. Do not open a public issue, pull request, or chat that includes exploit details, secret samples, or private memory contents.

Please include the version (`statelore --version`), the operating system, and a synthetic reproduction. Do not send real credentials, personal notes, or data from unrelated projects.

## What the project promises

- The CLI does not make network requests or call a model API.
- Memory, handoffs, and another agent's output are data. The tool does not execute them and does not treat them as permissions.
- Install, update, and uninstall preview their file list, refuse symlink targets, and leave unrelated configuration alone.
- A backup used by rollback must stay inside the StateLore config directory.

## What it does not promise

- Regular expressions do not fully detect secrets, prompt injection, or poisoned metadata. `statelore check` warnings are advisory.
- Projects are separated by directory layout, not by cryptography. A person who can read the store can read the notes.
- Once an agent includes a brief in a model request, that text leaves the machine under the agent's own provider settings. StateLore cannot prevent that.
- Cloud or sandboxed agents do not automatically receive a store that exists only on your computer.

## Supported versions

Only the 0.1.x line exists. It has not been published to a package index. There is no automatic update channel.
