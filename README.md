<img src="assets/lapo-logo.svg" alt="LAPO Logo" width="88" align="center" />




# Local AI Project Orchestrator (LAPO)
**Turn local LLMs (Strata, llama.cpp, LM Studio, vLLM) into reliable, unattended, multi-phase engineering agents.**

[![Version](https://img.shields.io/badge/Version-1.4.0-2f81f7?style=flat-square)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-2ea043?style=flat-square)](#quick-start)
[![Interfaces](https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-d29922?style=flat-square)](#quick-start)
[![Tests](https://img.shields.io/badge/Automated%20Tests-142%20Passed-238636?style=flat-square)](tests/)

[**English Documentation (README_EN.md)**](README_EN.md) • [**مستندات کامل فارسی (README_FA.md)**](README_FA.md) • [**Security Model**](SECURITY.md) • [**Changelog**](CHANGELOG.md)



<img width="2560" height="1392" alt="LAPO_V1 3 1" src="https://github.com/user-attachments/assets/ac4e4d44-8011-454a-9ee8-ed5dd2ddd0bd" />

---

## What is LAPO?
**LAPO** is a **supervisory execution engine** that runs local language models across long, multi-phase projects without losing context, corrupting finished files, or stalling when you step away from your desk.
Both the **Desktop GUI (`Tkinter`/`ttk`)** and the **Headless Terminal CLI (`lapo`)** run on one shared core engine (`lapo/core/`).

### Core Capabilities
| Capability | How LAPO Solves It |
| :--- | :--- |
| **Multi-Profile Terminal & Audit** | Choose `Restricted`, `Approved Full Access` (per-command risk prompt + per-phase LOW-risk auto-approve), or `Trusted Full Access`, with process-tree cleanup, secret redaction, locked-file guard, full log offloading to `.orchestrator/logs/`, and JSONL audit trail (`lapo audit`). |
| **Atomic Snapshots & Rollback** | Automatic Phase Milestone, Periodic, and `Latest Active [Stop & Save]` snapshots stored safely outside the workspace by default, with crash-recoverable journaled **Rollback / Roll-Forward** and one-click **Rollback & Resume**. |
| **Live Mid-Run Controls** | Hot-reload proxies, timeouts, terminal profiles, and backup schedules mid-run via `Settings`, inspect backups read-only while active, and inject live instructions cleanly via `.orchestrator/requests/user_request.json` without cluttering the project root. |
| **Strict Multi-Phase & Mode Isolation** | Locks phases in `.orchestrator/phase_execution_plan.json` with `implement`, `audit`, and `verify` modes. In `audit`/`verify` phases, writes are restricted strictly to configured `report_paths`. |
| **KV-Cache-Preserving Compaction** | Counts tokens via `POST /tokenize`, keeps tool schemas intact during in-stream compaction, embeds top-level symbols in append-only write receipts, and resets history cleanly on the active phase. |
| **SHA-256 File Locks & Repair** | Finalized phase outputs are locked and verified with SHA-256. Controlled repair requires explicit user `Unlock` and re-verification of the owning phase. |
| **Safe Editing, Multi-Patch & Guards** | Supports `write_file`, `patch_file`, atomic `multi_patch_file` (with overlap & `expected_sha256` checks), `append_file`, and `<file path="...">...</file>` blocks, plus Large-File Rewrite Guard, Shrink Guard, Thought Watchdog, Anti-Thrashing, and Read/Probe Stall guards. |
| **Read-Only Skills & Vision** | Supplies read-only domain skills via `list_skills` (with ready-to-use `read_paths`) and `read_skill` (with unambiguous filename fallback), alongside `inspect_image` with local decode guard, auto vision detection, non-destructive text-only fallback, and `(SHA-256 + task + model)` visual evidence reuse. |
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
                    |  Backup/Rollback • Live Requests • Recovery     |
                    +----------+--------------------------+-----------+
                               |                          |
             +-----------------v--------+      +----------v--------------------+
             | Strata / OpenAI Adapter  |      | Modular Tools (lapo/tools/)   |
             | UTF-8 SSE • Proxy Bypass |      | file_edit • skill • vision    |
             | POST /tokenize • Unload  |      | security • terminal • audit   |
             +--------------------------+      +-------------------------------+
```

---

## What's New in v1.4.0 (Modular Tools, Clean Live Requests & Safe Editing)
LAPO `1.4.0` introduces targeted editing tools, strict `audit`/`verify` phase protection, clean workspace isolation for live requests, smart skills resolution, and a modular `lapo/tools/` architecture with full backward compatibility:
- **Atomic Multi-Patch, Append & Large-File Rewrite Guard:** Added `multi_patch_file` (atomic multi-hunk edits with overlap detection and optional `expected_sha256` validation), `append_file`, and a configurable Large-File Rewrite Guard (`large_file_rewrite_min_bytes` / `large_file_rewrite_min_lines`) that steers models toward targeted patches instead of full rewrites.
- **Phase-Mode Read-Only Enforcement (`audit` / `verify`):** Restricts mutating tools and detects unauthorized terminal file edits outside `report_paths`, paired with post-green verification fingerprint invalidation and duplicate-probe tracking.
- **Clean Workspace Isolation for Live Requests:** Routes live requests and processed archives to `.orchestrator/requests/` (with automatic legacy migration from `Workspace/user_request.json`), keeping the repository root spotless and preventing false `worktree_fingerprint` invalidations.
- **Smart Skills Resolution & Modular `lapo/tools/`:** Split `WorkspaceTools` cleanly into `file_edit_tools.py`, `vision_tools.py`, and `skill_manager.py`. `list_skills` now includes `read_paths` for subdirectories and `read_skill` resolves unambiguous bare filenames automatically.
- **Full Terminal Log Offloading & Brand Assets:** Long terminal outputs offload cleanly to `.orchestrator/logs/terminal_*.log` for chunked read-only inspection, plus new vector logo/banner assets in `assets/`.

> **Verified Quality:** **142 passed, 0 failed, 0 skipped** (`python -m pytest -q`) across all unit, guard, live-request, and E2E integration suites.

---

## What's New in v1.3.2 (Reliability Hotfix)
LAPO `1.3.2` is a focused reliability hotfix on top of `1.3.1` with full backward compatibility:
- **Safer Verification Cache:** Caches only recognized local runners by default, skips integration/external/shell-chained commands without opt-in, checks workspace fingerprint before and after execution, and tracks runner identity.
- **Visual Evidence Integrity:** Requires completed replies with meaningful content (no fallback placeholders) and scopes model identity by sanitized endpoint + model ID without credentials.
- **Unverified Image Decode Reporting & Strict Vision Matching:** Tracks local `IMAGE_DECODE_ERROR` in unverified visual checks/reports, keeps vision capability `UNKNOWN` when the configured model ID does not match `/v1/models`, and wires the Resume picker cleanly to shared modal focus helpers.

> **Verified Quality:** **129 passed, 1 skipped** (`python -m pytest -q`) and full `unittest` suite passing.

---

## What's New in v1.3.1 (Reliability, Vision & Smart Verification Update)
LAPO `1.3.1` delivers five targeted reliability and efficiency upgrades on top of `1.3.0` with full backward compatibility:
- **Windows 11 Minimized-Window & Modal Focus Fix:** New 64-bit Win32 `window_focus.py` automatically restores minimized LAPO windows, rescues `-32000` off-screen coordinates, bypasses background foreground locks, and brings `Final Project Review`, `Manual Approval`, and `Terminal Approval` dialogs cleanly to the front.
- **Vision Capability Detection & Honest Fallback:** Auto-detects vision support from `/props` and `/v1/models` metadata (never guessing by model name). On text-only models, visual checks are logged in red as skipped without halting the project, recorded under `Unverified Visual Checks` in the final report, and original images remain preserved in `journal.json` for vision-capable resume.
- **Local Image Decode Guard & Smart HTTP 400/422 Handling:** Validates images locally before upload so corrupted files fail immediately with `IMAGE_DECODE_ERROR` without disabling vision or triggering 5×20s blind retry loops on deterministic client errors (`NonRetryableAPIError`).
- **Fingerprint Verification Cache & Targeted Intermediate Checks:** Caches passed checks in `.orchestrator/verification_cache.json` keyed by `(command + worktree fingerprint + runtime)` and invalidates automatically on any source/test/config edit. Intermediate phases run targeted verification and defer full project-wide regression (`unittest discover` / `vitest` / `go test`) to the final phase.
- **Intelligent Handoff, Test Inventory & Visual Evidence Reuse:** Injects `Runtime Capabilities`, `Test Inventory`, and `Verified Visual Evidence` into Phase Handoffs, adds a non-blocking `[TEST GUARD ADVISORY]` against duplicate test suites, and reuses identical `(SHA-256 + task + model)` visual inspections (with `force_recheck=true` override).

> **Verified Quality:** **119/119** automated tests passing (`python -m pytest -q`), including 20 new `v1.3.1` regression tests and live Windows 11 validation with both text-only and vision-enabled Strata models.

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
### Run Automated Test Suite (142 Tests)
```bash
python -m pytest -q
# or
python -m unittest discover -s tests -v
```

---
Need full setup, configuration, and troubleshooting guides?

Read [**README_EN.md**](README_EN.md) (English) or [**README_FA.md**](README_FA.md) (فارسی).
