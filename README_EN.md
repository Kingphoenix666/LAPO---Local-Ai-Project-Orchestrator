# Local AI Project Orchestrator (LAPO) — Documentation
[Main Page](README.md) • [**نسخه فارسی (README_FA.md)**](README_FA.md) • [Security](SECURITY.md) • [Changelog](CHANGELOG.md)
---
## 1. Overview
**Local AI Project Orchestrator (LAPO)** is a cross-platform Python (3.10+) supervisory system that transforms locally hosted language models—primarily **Strata** and any server implementing the OpenAI-compatible Chat Completions API—into structured, unattended, multi-phase engineering agents.
Instead of feeding one massive prompt into a chat window, LAPO manages:
- Explicit, independently verified project milestones
- Confined workspace file operations and a separate read-only `Skills` folder
- Multi-profile terminal execution (`Restricted`, `Approved Full Access`, `Trusted Full Access`) with full JSONL audit logging
- Atomic Phase Milestone, Periodic, and `Stop & Save` snapshots with crash-recoverable Rollback / Roll-Forward
- Automatic KV-cache-preserving context compaction with symbol-aware write receipts
- Application-level SHA-256 locks on finalized files and controlled user-authorized repair
- Live mid-flight user instruction injection (`user_request.json` -> `readed_user_request_<timestamp>.json`) and mid-run hot-reloadable settings
- Checkpoint-aware crash recovery, accurate Read/Think/Write token accounting, and verified model unload
---
## 2. Why LAPO Works Reliably with Local LLMs
1. **Loopback & Private LAN Proxy Bypass:** Requests to `127.0.0.1`, `localhost`, `::1`, and RFC1918 private LAN hosts bypass active OS/VPN proxies automatically so local GPU servers remain reachable.
2. **Explicit UTF-8 SSE Decoding & BOM Safety:** Raw SSE bytes always decode as UTF-8, and JSON state readers use `utf-8-sig` to tolerate Windows UTF-8 BOM files.
3. **Heavy MoE / SSD Offloading Tolerance:** Long configurable read timeout (default `5400s` / 90 minutes), controlled retries, and server lifecycle detection (`ENGINE_FAULT` vs `ENGINE_TERMINATED`).
4. **Dual File-Writing Protocol & Patch Guard:** Accepts both native tool calls and unescaped `<file path="...">...</file>` inline blocks, rejects `patch_file` calls missing `replacement_snippet` so snippets are never silently deleted, and recovers cleanly from truncated JSON payloads.
5. **KV-Cache-Preserving Compaction & Append-Only Hygiene:** Strips reasoning and compacts large file writes into one-line symbol-preserving receipts once per turn without mutating earlier turns, keeping Strata Conversation Cache hit rates high.
---
## 3. Installation
### Prerequisites
- **Python 3.10+**
- A running local LLM server (Strata, `llama-server`, LM Studio, vLLM, etc.)
- On Debian/Ubuntu Linux (GUI only): `sudo apt install python3-tk`
### Option A: Automated Launchers (Recommended)
- **Windows:**
```powershell
.\run_windows.bat
```
- **Linux:**
```bash
chmod +x run_linux.sh
./run_linux.sh
```
### Option B: Manual Virtual Environment / Install
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux:
source .venv/bin/activate
pip install -r requirements.txt
pip install .
# Launch Desktop GUI:
lapo
# Show CLI commands:
lapo --help
```
---
## 4. Desktop GUI Workflow (v1.3.0)
1. **Strata / Local API:** Enter your server URL (e.g., `http://127.0.0.1:47831/v1`), click **Fetch Models**, and pick an `[ACTIVE]` or `[API ONLY]` model.
2. **Workspace & Skills:** Select your target **Workspace** folder and optional read-only **Skills** directory. Workspace settings are auto-loaded from `.orchestrator/project_settings.json`.
3. **Settings (Tabbed & Live-Reloadable):** Click **Settings** to configure:
   - **General & Engine:** Context ceiling (`auto` or `32K`–`1M`), Strata HotRod profiles, Watchdog, execution budgets, and Primary/Fallback proxy routing.
   - **Terminal & Security:** `Restricted`, `Approved Full Access`, or `Trusted Full Access`, shell (`auto`, `powershell`, `pwsh`, `cmd`, `bash`), timeout, secret redaction, and locked-file policy (`quarantine`, `auto_restore`, `warn`).
   - **Backup & Rollback:** Phase milestones, periodic interval, storage location (`lapo_data` outside workspace recommended, `workspace`, or `custom`), retention caps, and exclusions.
   - While running, **Settings** stays open in **Live Mid-Run Mode** so you can hot-reload proxies, terminal profiles, timeouts, and backup policies without stopping execution.
4. **Phase Builder:** Add independent milestones with **+ Add Phase**, define prompts and optional verification commands, and click **Finish Phases Input**.
5. **Backups / Rollback Manager:** Click **Backups / Rollback** at any time (read-only inspector while running; full Restore/Delete when stopped). Features sortable, Zebra-striped, Excel-auto-fit tables with content-aware horizontal scrolling, exact file-diff previews, **Rollback Only**, **Rollback & Resume**, and multi-select cleanup.
6. **Start, Live Requests & Recover / Resume:** Click **Start** to run, send mid-flight instructions via **Send Live Request**, stop cleanly with **Stop & Save** (creates a `Latest Active [Stop & Save]` snapshot), or click **Recover / Resume** to choose between resuming the current workspace or restoring any saved checkpoint.
---
## 5. CLI Reference (Windows & Headless Linux)
| Command | Description |
| :--- | :--- |
| `lapo models --url <URL>` | Discover installed Strata models and active API models |
| `lapo profiles` | Display built-in Strata-HotRod performance profiles |
| `lapo init-config --directory <DIR>` | Create a starter `project.json` template |
| `lapo run --config <FILE>` | Execute a multi-phase run defined in a JSON config |
| `lapo run --workspace <DIR> --interactive-phases` | Launch the interactive terminal phase wizard |
| `lapo resume --workspace <DIR> --url <URL> --model <ID>` | Resume an interrupted session with plan-identity validation |
| `lapo request --workspace <DIR> --phase <ID> --prompt "..."` | Publish a live `user_request.json` instruction |
| `lapo status --workspace <DIR>` | Inspect active phase, terminal profile, backup count, and SHA-256 locks |
| `lapo backups --workspace <DIR>` | List snapshots with auto-parsed Phase, Date, Time, Type, and size |
| `lapo rollback --workspace <DIR> --snapshot <ID>` | Preview or execute journaled Rollback / Roll-Forward |
| `lapo delete-backup --workspace <DIR> --snapshot <ID>` | Permanently remove one or more snapshots |
| `lapo audit --workspace <DIR> --limit 20` | Inspect JSONL terminal approval & execution audit records |
| `lapo unlock --workspace <DIR> --file <REL_PATH>` | Authorize controlled repair on a finalized file |
| `lapo run --workspace <DIR> --url <URL> --smoke-test` | Run a live connectivity, tokenization, and streaming smoke test |
---
## 6. Workspace State Layout
All orchestration metadata is isolated inside `Workspace/.orchestrator/` (strictly blocked from model tool edits), while project snapshots default to the external LAPO data directory (`%LOCALAPPDATA%/LAPO/backups/` on Windows, `~/.local/share/lapo/backups/` on Linux):
```text
Workspace/
├── user_request.json                 # Consumed once -> renamed to readed_user_request_<ts>.json
└── .orchestrator/
    ├── phase_execution_plan.json     # Authoritative phase manifest & plan_id
    ├── project_settings.json         # Per-workspace Terminal, Backup & Engine settings
    ├── state.json                    # Machine-verified snapshot + continuation report
    ├── journal.json                  # Atomic conversation history for crash recovery
    ├── locks.json                    # SHA-256 locked files & dependency graph
    ├── pending_requests.json         # Persistent routed live user requests
    ├── repair_queue.json             # User-authorized unlock/repair obligations
    ├── restore_journal.json          # Crash-recovery journal for Rollback / Roll-Forward
    ├── usage.json                    # Non-double-counted Read/Think/Write ledger
    ├── logs/                         # terminal_audit.jsonl & truncated terminal_*.log outputs
    ├── backups/                      # Per-file pre-overwrite backups
    ├── requests/                     # Audit archive of consumed live requests
    └── reports/                      # final_report.json & final_report.md
```
---
## 7. Automated Testing
Run the full **100-test** unit & deterministic end-to-end integration suite (powered by `tests/mock_strata_server.py`):
```bash
python -m pytest -q
# or
python -m unittest discover -s tests -v
```
---
## 8. Troubleshooting
| Issue | Resolution |
| :--- | :--- |
| **Cannot reach `127.0.0.1:<port>` while VPN is ON** | LAPO bypasses proxies automatically for loopback and private LAN addresses. Verify the exact active port in **API URL**. |
| **Model shows `[INSTALLED - NOT LOADED]`** | Load the model in Strata first, then click **Fetch Models** so its status becomes `[ACTIVE]`. |
| **Rollback target says `Project Finished`** | The final phase's milestone snapshot captures the completed state (`Completed: N/N`). Select an earlier periodic/stop-save checkpoint or an intermediate phase milestone to resume. |
| **Headless Linux server fails to open GUI** | Pass CLI subcommands (e.g., `./run_linux.sh run --config project.json`). GUI requires an X11/Wayland display and `python3-tk`. |
| **Automatic Unload could not be confirmed** | Not all OpenAI-compatible servers expose an HTTP unload endpoint. Unload directly in your server UI/CLI if HTTP 404/501 is returned. |
---
## 9. Release Highlights & Verified Benchmarks
### What's New in v1.3.2
- **Verification Cache Safety:** Restricts default caching to recognized local runners, rejects external/integration commands without opt-in, verifies pre/post-command fingerprints, and keys runner identity.
- **Visual Evidence Integrity & Decode Tracking:** Records visual evidence only on meaningful completed replies with sanitized endpoint + model ID (no credentials), and records local `IMAGE_DECODE_ERROR` in unverified visual checks and final reports.
- **Strict Vision Model Matching & Resume Modal Focus:** Keeps capability `UNKNOWN` on `/v1/models` ID mismatch and wires the Resume picker cleanly to shared modal focus helpers (**129 passing tests**).
### What's New in v1.3.1
- **Windows 11 Modal Focus & Minimized-Root Recovery (`lapo/ui/window_focus.py`):** Restores minimized windows using explicit 64-bit Win32 `ctypes` calls, rescues `-32000` coordinates, and focuses `Final Review`, `Manual Approval`, and `Terminal Approval` dialogs cleanly above active apps.
- **Auto Vision Detection, Local Decode Guard & Smart 400/422 Handling:** Detects vision strictly from `/props` and `/v1/models` metadata, validates images locally before API calls, eliminates 5×20s blind retries on deterministic 4xx errors, preserves images in `journal.json` for vision resume, and logs skipped visual steps under `Unverified Visual Checks` in the final report.
- **Fingerprint Verification Cache & Targeted Intermediate Verification:** Caches verified passes in `.orchestrator/verification_cache.json` (invalidated on any source/test/config edit) and defers full project-wide regression suites to the final phase.
- **Intelligent Handoff, Test Inventory & Visual Evidence Reuse:** Injects `Runtime Capabilities`, `Test Inventory`, and `Visual Evidence` (`(SHA-256 + task + model)` cache with `force_recheck=true`) into Phase Handoffs alongside a non-blocking `[TEST GUARD ADVISORY]`.
- **Automated Test Suite:** Expanded to **119 passing tests** (`+20` new `v1.3.1` tests) with full backward compatibility for `v1.3.0` saved plans and backups.
### What's New in v1.3.0
- **Multi-Profile Terminal Engine (`Restricted`, `Approved Full Access`, `Trusted Full Access`)** with per-phase LOW-risk auto-approve shortcut, Windows Job Object / POSIX process-tree cleanup, secret redaction, locked-file `quarantine`/`auto_restore`, and JSONL audit (`lapo audit`).
- **Atomic Snapshots & Journaled Rollback / Roll-Forward** with Phase Milestones (ready to resume at step 0 of the next phase), Periodic diffs, `Latest Active [Stop & Save]` checkpoints, automatic `pre_rollback` safety snapshots, and one-click **Rollback & Resume**.
- **Tabbed Settings & Live Mid-Run Hot-Reload** (`ProjectOrchestrator.apply_live_settings`) plus read-only mid-run backup inspection.
- **Upgraded Desktop GUI Ergonomics:** Single `Backups / Rollback` button, native Maximize on dialogs, checkpoint picker in `Recover / Resume`, and shared `TreeviewEnhancer` (Zebra striping, sorting, Excel Auto-Fit, content-aware horizontal scroll).
- **Core Safeguards:** `patch_file` missing-replacement guard (`PATCH_MISSING_REPLACEMENT`), symbol-preserving compaction receipts, terminal-log read exemption from Stall Guard, and UTF-8 BOM JSON resilience.
### Verified Strata Engine Benchmarks (RTX 4070 12GB · Windows 11)
| Run / Profile | Engine | Phases & Outcome | Prompt Reuse | Draft Accept | Compactions | Unit Tests |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **LAPO v1.3.0 Real-World Run (512K)** | `qwen3.8-flash-next-gyro-gyro-m` | 3 phases · `exit 0` (21 audited shell cmds, 26 snapshots, Live Request + Rollback & Resume) | High (Append-Only) | — | **0** | **243 / 243 (app) · 100 / 100 (LAPO)** |
| **LAPO v1.2.0 Long-Horizon (`Version3`, 512K)** | `qwen3.8-flash-next-gyro-gyro-m` | Multi-phase · **86.7h** (`2,439` reqs, `2,788` tools, `6.88M` chars compacted, 0 retries) | High (Append-Only) | — | **0** | **60 / 60 OK** |
| **LAPO v1.1.0 Live Check (`gyro_m_256k_native`)** | `0.1.67` | 2 phases · `exit 0` (23 reqs, 0 err, 19.9K chars compacted) | **88.83%** | **83.4%** (`DFlash2`) | **0** | **100% OK** |
| **Baseline Reference (`Gyro-M 512K`, `mini_kv`)** | `0.1.64` | 3 phases · `exit 0` (110 reqs, 156 min) | **98.83%** | **84.43%** (`DFlash2`) | **0** | **199 / 199 OK** |