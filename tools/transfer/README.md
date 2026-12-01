# Dual AI Project Transfer kit (Claude Code ⇄ ChatGPT)

Moves a project between Claude Code and standard ChatGPT (chat with file upload/download) with GitHub as the single
source of truth. No OpenAI API, no Codex, no mandatory cross-review. Works on Windows PowerShell 5.1 and PowerShell 7
(Windows, Linux, macOS) and in GitHub Actions, so the owner can use either a PC or only a browser.

## Files
| File | What it does |
|---|---|
| `Export-Project.ps1` | Builds `PROJECT_TRANSFER.zip`: source (tracked + new untracked files, i.e. unfinished work), managed documents, `TRANSFER_MANIFEST.json` (version, branch, base commit, SHA-256 of every file, open tasks, excluded files) and `TEST_RESULTS.json`. Leaves out credentials, keys, `.env`, databases, caches, dependencies, build output, binaries and any file whose content looks like a secret. `-RunTests` runs the project tests first. |
| `Import-Project.ps1` | Applies `CHATGPT_UPDATE.zip` safely: zip-slip-safe unpack → validation (paths, protected paths, excluded types, secrets, size, JSON/PowerShell syntax) → conflict detection (base SHA-256 per file + files changed on GitHub since the base commit) → backup → apply on a new `chatgpt/import-<time>` branch → project tests → commit (and `-Push`). Any failure restores the previous state. `-DryRun` checks only; `-Rollback <id>` undoes an import (deletes the branch, or reverts the commit if it was merged). Never merges into the default branch, never deploys. |
| `Save-Progress.ps1` | Milestone checkpoint: refreshes the managed documents, refuses secrets, commits everything and pushes. `-Unfinished` (or failing `-RunTests`) puts the work on a `wip/<date>-<topic>` branch so unfinished work never reaches the default branch. |
| `Install-Transfer.ps1` | Installs/updates the kit in another project: copies `tools/transfer`, detects test commands, version file and default branch into `transfer.config.json`, adds the GitHub workflow, `.gitignore` entries, `transfer/inbox/`, and the managed documents (existing files are kept; only AUTO blocks are added). |
| `TransferKit.psm1` | Shared functions. |
| `templates/` | `PROTOCOL.md` (RESUME/HANDOVER protocol inserted into CLAUDE.md and CHATGPT.md), `CHATGPT.md`, `HANDOVER.md`, `TASKS.md`, `PROJECT_STATUS.md`, `transfer.yml` (workflow). |
| `tests/Test-Transfer.ps1` | 65 checks on throw-away git repositories (export exclusions, unfinished work, valid import, rollback, conflicts, failing tests, protected paths, secrets, `.env`, path traversal, invalid JSON, dry run, full-tree packages, Save-Progress, installer). Runs in CI on Linux (PowerShell 7) and Windows (PowerShell 5.1). |

## Managed documents (in the project root)
`PROJECT_REQUIREMENTS.md` (generated from `requirements_sources`), `PROJECT_STATUS.md`, `HANDOVER.md`, `TASKS.md`,
`CLAUDE.md`, `CHATGPT.md`. Text between `<!-- AUTO:BEGIN x -->` and `<!-- AUTO:END x -->` is regenerated on every
export, import and checkpoint; everything else is written by the assistants and kept.

## Owner commands (one line each)
See the AUTO block "Owner commands" in `CLAUDE.md` / `CHATGPT.md` (generated with this project's repository and folder).
Browser-only alternative: the *Transfer* workflow builds the `PROJECT_TRANSFER` artifact after every CI run on the
default branch; uploading `CHATGPT_UPDATE.zip` into `transfer/inbox/` on GitHub makes the workflow import it into a
`chatgpt/import-*` branch and start CI for it.

## What ChatGPT returns
`CHATGPT_UPDATE.zip` = `CHATGPT_UPDATE.json` + `files/<path>` (full contents of added/changed files; deletions listed in
the JSON with their base SHA-256). A full project tree that still contains `TRANSFER_MANIFEST.json` is accepted too
(changed files are detected by SHA-256; deletions only via `DELETED.txt`). Details: `templates/CHATGPT.md`.

## Install in another project
From a checkout of a project that has the kit:
```powershell
pwsh tools/transfer/Install-Transfer.ps1 -Target ../other-project -Project "Other Project" -Repository owner/other-project -Commit
```
Review `transfer.config.json` (test commands, protected paths, requirement sources), push, and the workflow starts
working after the next CI run.

## Configuration (`transfer.config.json`)
`project`, `slug` (folder name used in the owner commands), `repository`, `default_branch`, `ci_workflow`,
`owner_language`, `requirements_sources`, `version_files` (`path` + regex `pattern`), `test_commands` (`name`, `cwd`,
`unix`, `windows`, `requires` / `requires_unix` / `requires_windows`: commands or repo-relative paths that must exist,
otherwise the test is reported as skipped), `protected_paths`, `exclude`, `keep`, `max_file_kb`.
