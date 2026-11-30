<div align="center">
# Local AI Project Orchestrator (LAPO)
**Turn local LLMs (Strata, llama.cpp, LM Studio, vLLM) into reliable, unattended, multi-phase engineering agents.**
[![Version](https://img.shields.io/badge/Version-1.3.0-2f81f7?style=flat-square)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-2ea043?style=flat-square)](#quick-start)
[![Interfaces](https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-d29922?style=flat-square)](#quick-start)
[![Tests](https://img.shields.io/badge/Automated%20Tests-100%20Passed-238636?style=flat-square)](tests/)
<br>
[**English Documentation (README_EN.md)**](README_EN.md) &nbsp;•&nbsp;
[**مستندات کامل فارسی (README_FA.md)**](README_FA.md) &nbsp;•&nbsp;
[**Security Model**](SECURITY.md) &nbsp;•&nbsp;
[**Changelog**](CHANGELOG.md)
</div>
<img width="1650" height="1008" alt="LAPO" src="https://github.com/user-attachments/assets/b4d50133-79a2-4935-a64e-5b5da3ec840d" />
---
## What is LAPO?
**LAPO** is a **supervisory execution engine** that runs local language models across long, multi-phase projects without losing context, corrupting finished files, or stalling when you step away from your desk.
Both the **Desktop GUI (`Tkinter`/`ttk`)** and the **Headless Terminal CLI (`lapo`)** run on one shared core engine (`lapo/core/`).
### Core Capabilities
| Capability | How LAPO Solves It |
| :--- | :--- |
| **Multi-Profile Terminal & Audit** | Choose `Restricted`, `Approved Full Access` (per-command risk prompt + per-phase LOW-risk auto-approve), or `Trusted Full Access`, with process-tree cleanup, secret redaction, locked-file guard, and JSONL audit trail (`lapo audit`). |
| **Atomic Snapshots & Rollback** | Automatic Phase Milestone, Periodic, and `Latest Active [Stop & Save]` snapshots stored safely outside the workspace by default, with crash-recoverable journaled **Rollback / Roll-Forward** and one-click **Rollback & Resume**. |
| **Live Mid-Run Controls** | Hot-reload proxies, timeouts, terminal profiles, and backup schedules mid-run via `Settings`, inspect backups read-only while active, and inject live instructions via `user_request.json`. |
| **Strict Multi-Phase Isolation** | Locks phases in `.orchestrator/phase_execution_plan.json`. Only the Orchestrator can advance phases—models cannot skip milestones. |
| **KV-Cache-Preserving Compaction** | Counts tokens via `POST /tokenize`, keeps tool schemas intact during in-stream compaction, embeds top-level symbols in append-only write receipts, and resets history cleanly on the active phase. |
| **SHA-256 File Locks & Repair** | Finalized phase outputs are locked and verified with SHA-256. Controlled repair requires explicit user `Unlock` and re-verification of the owning phase. |
| **Dual File-Writing & Guards** | Supports native tool calls (`write_file`, `patch_file` with missing-replacement guard) and unescaped `<file path="...">...</file>` blocks, plus Thought Watchdog, Anti-Thrashing, and Read/Probe Stall guards. |
| **Crash Recovery & Token Ledger** | Checkpoint-aware `Recover / Resume` picker, non-double-counted Read/Think/Write reports (`JSON` + `Markdown`), Strata `/metrics` telemetry, and verified model unload. |
---
## Architecture Overview
```text
                    +-------------------------------------------------+
                    |    Desktop GUI (Tkinter)   |    Headless CLI    |
                    +---------------------+------+--------------------+
                                          |  Thread-Safe EventBus
                    +---------------------v---------------------------+
                    |        Shared Core Engine (lapo/core/)          |
                    |  PhaseManager • Context/Compaction • File Locks |
                    |  Backup/Rollback • Live Settings • Recovery     |
                    +----------+--------------------------+-----------+
                               |                          |
             +-----------------v--------+      +----------v--------------------+
             | Strata / OpenAI Adapter  |      | Workspace Tools & Terminal    |
             | UTF-8 SSE • Proxy Bypass |      | <file> Writer • Patch Guard   |
             | POST /tokenize • Unload  |      | 3 Profiles • JobObj • Audit   |
             +--------------------------+      +-------------------------------+
```
---
## What's New in v1.3.0 (Major Update)
LAPO `1.3.0` is a major platform upgrade introducing **Multi-Profile Terminal Execution**, **Atomic Snapshots with Journaled Rollback / Roll-Forward**, **Live Mid-Run Settings**, and an **upgraded Desktop GUI**.
- **3-Profile Terminal Engine & JSONL Audit:** Run real PowerShell/CMD/Bash commands under `approved_full_access` (interactive risk dialog + per-phase `Approve + Auto LOW`) or `trusted_full_access`, with Windows Job Object / POSIX process-group tree termination, secret redaction, locked-file `quarantine`/`auto_restore`, and `lapo audit`.
- **Atomic Snapshots, `Stop & Save` & Journaled Rollback / Roll-Forward:** Captures Phase Milestones (ready to resume at step 0 of the next phase), periodic diffs, and `Latest Active [Stop & Save]` checkpoints; restores workspace + phase plan + SHA-256 locks atomically with an automatic `pre_rollback` safety snapshot and one-click **Rollback & Resume**.
- **Tabbed Settings & Live Mid-Run Hot-Reload:** Unified Settings window (General/Engine, Terminal & Security, Backup & Rollback) that stays accessible mid-run to hot-reload proxies, terminal profiles, timeouts, and backup policies in place.
- **Upgraded Desktop GUI & Smart Tables:** Unified `Backups / Rollback` button, native Maximize on Settings/Backup Manager windows, checkpoint picker in `Recover / Resume`, and shared `TreeviewEnhancer` (Zebra striping, column sorting, Excel-like Auto-Fit, empty-space deselect, and content-aware horizontal scrolling).
- **Core Hardening:** Silent-deletion guard in `patch_file`, top-level symbol summaries in compaction receipts, terminal-log read exemption from Stall Guard, and UTF-8 BOM JSON resilience.
### New CLI Commands in v1.3.0
| Command | Purpose |
| :--- | :--- |
| `lapo backups --workspace <DIR>` | List Phase Milestone, Periodic, `Stop & Save`, and `pre_rollback` snapshots |
| `lapo rollback --workspace <DIR> --snapshot <ID>` | Preview or execute crash-recoverable Rollback / Roll-Forward |
| `lapo delete-backup --workspace <DIR> --snapshot <ID>` | Permanently remove obsolete snapshots from disk |
| `lapo audit --workspace <DIR> --limit 20` | Inspect structured JSONL terminal execution & approval audit logs |
> **Verified Quality:** **100/100** automated tests passing (`python -m pytest -q`), validated on a live 3-phase project run (243 generated tests passing, 21 audited terminal commands, 26 snapshots, live mid-flight request injection, and Rollback & Resume verification).
---
## Quick Start
### Windows
Double-click **`run_windows.bat`** or run in PowerShell:
```powershell
.\run_windows.bat
```
### Linux (Desktop & Headless Server)
```bash
chmod +x run_linux.sh
./run_linux.sh
```
### CLI Examples
```bash
# List installed Strata models & active API models
python lapo_app.py models --url http://127.0.0.1:47831/v1
# Run an interactive multi-phase project
python lapo_app.py run --workspace ./my_workspace --url http://127.0.0.1:47831/v1 --interactive-phases
# Inspect backups and terminal audit records
python lapo_app.py backups --workspace ./my_workspace
python lapo_app.py audit --workspace ./my_workspace --limit 20
# Send a live instruction to Phase 2 while the model is running
python lapo_app.py request --workspace ./my_workspace --phase 2 --prompt "Add boundary validation"
```
### Run Automated Test Suite (100 Tests)
```bash
python -m pytest -q
# or
python -m unittest discover -s tests -v
```
---
<div align="center">
Need full setup, configuration, and troubleshooting guides?  
Read [**README_EN.md**](README_EN.md) (English) or [**README_FA.md**](README_FA.md) (فارسی).
</div>