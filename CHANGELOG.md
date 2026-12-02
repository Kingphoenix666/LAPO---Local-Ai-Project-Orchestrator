# Changelog

All notable changes to **Local AI Project Orchestrator (LAPO)** are documented in this file.

## [1.3.2] - 2026-12-02
### Fixed
- **Verification Cache Safety (`lapo/core/verification_cache.py`, `lapo/core/verification_manager.py`):** Restricts default caching to explicitly recognized local, reproducible runners, rejects shell chaining/redirection and integration/external commands without opt-in, recomputes `worktree_fingerprint` both before and after execution (skipping cache reuse when a command mutates the workspace), and includes test runner identity in the cache key.
- **Visual Evidence Integrity (`lapo/core/orchestrator.py`, `lapo/core/verification_cache.py`):** Records visual evidence only after completed, non-interrupted turns with meaningful final text content (eliminating fallback placeholders), and keys model identity by sanitized API endpoint + exact model ID + optional revision/quantization metadata without credentials.
- **Unverified Image Decode Tracking (`lapo/tools/workspace_tools.py`):** Routes local `IMAGE_DECODE_ERROR` failures through unverified visual task tracking (`unverified_image_decode_error`) into `unverified_visual_checks.json` and final JSON/Markdown reports without marking vision unavailable.
- **Resume Modal Focus (`lapo/ui/session_controller.py`):** Connects the Resume checkpoint picker to `center_window_safely` and `focus_modal_window`, removes duplicate `grab_set()`, and restores root only when `iconic` or `withdrawn`.
- **Strict Vision Metadata Matching (`lapo/adapters/strata_adapter.py`):** Prevents falling back to the first `/v1/models` entry when the configured model ID does not match, keeping capability `UNKNOWN` unless authoritative metadata matches.
### Added
- **v1.3.2 Regression Tests:** Added 5 focused regression test suites (`test_v132_cache_safety.py`, `test_v132_visual_evidence.py`, `test_v132_unverified_decode.py`, `test_v132_resume_modal_focus.py`, `test_v132_vision_metadata_matching.py`), bringing automated tests to **129 passed**.
## [1.3.1] - 2026-12-02
### Added
- **Multimodal Vision Tool (`inspect_image`) & Visual Evidence Reuse:** Added `lapo/core/multimodal.py` and `VisualEvidenceStore` (`.orchestrator/visual_evidence.json`) to attach resized workspace/skills images safely, validate PNG/JPEG/WEBP structure locally before API calls, and reuse verified visual evidence keyed by `(image SHA-256 + inspection task + model)` with a `force_recheck=true` escape hatch.
- **Automatic Vision Capability Detection & Honest Reporting:** Probes `/props`, `/props?model=...`, and `/v1/models` metadata in `StrataAdapter` without guessing from model names. On text-only models, visual checks are logged in red (`[VISION UNAVAILABLE]`), recorded in `.orchestrator/unverified_visual_checks.json` and the final JSON/Markdown report, and skipped without halting non-visual execution.
- **Conservative Fingerprint Verification Cache & Targeted Intermediate Verification:** Added `lapo/core/verification_cache.py` (`.orchestrator/verification_cache.json`) to reuse passed command results only when exact command, full worktree fingerprint, and Python runtime match. Intermediate phases now run targeted syntax/test checks and defer full project-wide regression to the final phase.
- **Intelligent Phase Handoff & Soft Test Reuse Guard:** Injects `Runtime Capabilities`, `Test Inventory & Verification Cache`, `Verified Visual Evidence`, and `Unverified Visual Checks` into Phase Handoffs, adds `TEST REUSE & VERIFICATION EFFICIENCY POLICY` to the system prompt, and emits a non-blocking `[TEST GUARD ADVISORY]` when new test files are created alongside existing locked tests.
- **Windows 11 64-bit Modal Focus & Minimized-Root Recovery (`lapo/ui/window_focus.py`):** Explicitly typed 64-bit Win32 `ctypes` restoration (`SW_RESTORE`, off-screen `-32000` rect rescue, `AttachThreadInput`, `HWND_TOPMOST -> HWND_NOTOPMOST`) wired into `_BaseModal`, `TerminalApprovalDialog`, and all thread-safe modal bridges in `session_controller.py`.
- **v1.3.1 Regression Suite:** Added 20 new automated tests covering modal focus/minimize recovery, multimodal `inspect_image`, vision reliability & HTTP 400/422 classification, fingerprint cache invalidation, intermediate vs. final phase verification, soft test guard, visual evidence reuse, and v1.3.0 plan backward compatibility (**119** total passing tests).
### Fixed
- **Minimized Window + Popup Deadlock on Windows 11:** Fixed background modal popups (`Final Project Review`, `Manual Approval`, `Terminal Approval`) opening hidden behind other apps or locking taskbar clicks when LAPO was minimized.
- **Eliminated Blind 5x20s Retries on Deterministic HTTP 400/422 Errors:** Introduced `NonRetryableAPIError` and 4xx payload classification (`vision_rejected`, `image_decode_error`, `bad_request`) with non-destructive API-only image sanitization so original images stay intact in `journal.json` for vision-capable resume.
## [1.3.0] - 2026-11-30
### Added
- **Multi-Profile Terminal Execution Engine (`terminal_runner.py`, `terminal_security.py`, `process_tree.py`, `terminal_approval_dialog.py`):**
  - Three terminal profiles shared across GUI and CLI: `restricted` (default allowlist), `approved_full_access` (real PowerShell/CMD/Bash with fail-closed approval dialog, `LOW`/`MEDIUM`/`HIGH` risk analysis, and per-phase **Approve + Auto LOW (Phase)** shortcut), and `trusted_full_access` (explicit opt-in unattended execution).
  - Process-tree isolation and cleanup (Windows Job Objects + `taskkill` fallback / POSIX process groups), automatic `WinError 740` shell fallback, secret redaction, locked-file guard (`quarantine`, `auto_restore`, `warn`), and append-only JSONL audit logging (`.orchestrator/logs/terminal_audit.jsonl`) with `lapo audit`.
- **Atomic Phase Milestone, Periodic & `Stop & Save` Snapshots + Journaled Rollback / Roll-Forward (`backup_manager.py`, `backup_models.py`, `backup_restore.py`, `rollback_dialog.py`):**
  - Safe-boundary automatic snapshots at phase milestones (saving a clean next-phase journal so intermediate milestones resume at step 0 of the next phase), configurable periodic snapshots (skipped when unchanged), and dedicated **`Latest Active [Stop & Save]`** checkpoints on manual stop.
  - Crash-recoverable journaled **Rollback / Roll-Forward** (`restore_journal.json`) with automatic `pre_rollback` safety snapshots, SHA-256 verification, exact file-diff preview, integrated **`Rollback & Resume`** button, external default storage (`lapo_data`), and permanent single/multi-snapshot cleanup (`lapo backups`, `lapo rollback`, `lapo delete-backup`).
- **Tabbed Settings, Live Mid-Run Hot-Reload & Upgraded Desktop GUI (`settings_dialog.py`, `main_window.py`, `window_config_helpers.py`, `session_controller.py`, `treeview_helpers.py`):**
  - Unified tabbed Settings dialog (General/Engine, Terminal & Security, Backup & Rollback) backed by `.orchestrator/project_settings.json`.
  - **Live Mid-Run Settings (`ProjectOrchestrator.apply_live_settings`)** to hot-reload proxies, timeouts, watchdog/hygiene flags, terminal profiles, and backup schedules mid-run, plus read-only mid-run backup inspection.
  - Unified **`Backups / Rollback`** button, native **Maximize** on Settings and Backup Manager windows, checkpoint picker in **`Recover / Resume`** prioritizing `Latest Active [Stop & Save]`, and shared **`TreeviewEnhancer`** (Zebra striping, empty-space deselect, smart column sorting, Excel-like Auto-Fit, and content-aware horizontal scrolling).
- **Automated Test Suite (`tests/test_v130_*.py`):** Expanded from 60 to **100 passing automated tests**.
### Fixed
- **Silent Deletion Guard in `patch_file` (`workspace_tools.py`):** Rejects missing/null `replacement_snippet` (`PATCH_MISSING_REPLACEMENT`) instead of silently deleting `target_snippet`.
- **Symbol-Preserving Compaction Stubs & Stall Guard Exemption (`orchestrator_guards.py`, `turn_executor.py`):** Embeds top-level symbols (`__all__`, `class`, `def`, constants) in append-only write receipts and exempts `.orchestrator/logs/` reads from `READ/PROBE STALL GUARD`.
- **UTF-8 BOM JSON & Launcher Ergonomics (`models.py`, `activity_monitor.py`, `run_windows.bat`):** Uses `utf-8-sig` in `read_json_safe`, prevents split-screen `Clear Logs`/status clipping, and pauses `run_windows.bat` on non-zero exit.
### Verified Real-World 3-Phase Run (Windows 11 · `qwen3.8-flash-next-gyro-gyro-m` · 512K Context)
- Completed an end-to-end 3-phase build & verification run (**243** generated unit tests passing, **13** SHA-256 locked files, **21** audited Full Access terminal commands, **26** snapshots, mid-flight `user_request.json` injection, Rollback & Resume recovery, and HTTP 200 model unload).
## [1.2.0] - 2026-11-29
### Added
- **Strata `0.2.23` Compatibility & Split Component Versions (`strata_adapter.py`, `usage_ledger.py`):** Added `component_versions` (`app`, `control`, `engine`, `service`) while keeping `engine_version` for backward compatibility, improved custom local model (`--model-path`) discovery, and added actionable port/endpoint guidance when unreachable.
- **Granular Telemetry & HotRod Profile Alignment (`usage_ledger.py`, `config.py`, `cli.py`):** Separated delta counters from gauge/ratio metrics, recorded `expert_tier_activity`, `conversation_cache`, and `system_resource_usage` snapshots, and aligned HotRod profile presets with tested hardware/engine flags.
- **Execution Budget Caps, `max_same_file_edits` & Read/Probe Stall Guard (`config.py`, `orchestrator.py`, `cli.py`):** Added `--max-turns`, `--max-elapsed-seconds`, and `--max-errors` budget limits; wired `max_same_file_edits` (`--max-same-file-edits`; `0`/`None` disables) into the Anti-Thrashing Guard; and added Read/Probe Stall Guard (`--max-read-probe-streak`, default `6`, tightened to `3` after passing `run_checks`).
- **Terminal Locked-File Guard, Full Truncated Output Logs & UTF-8 PowerShell (`verification_manager.py`, `workspace_tools.py`, `cli.py`):** Added pre/post `run_terminal` SHA-256 verification and automatic byte-for-byte restore for locked files (`--no-auto-restore-locked-on-terminal`), persisted full truncated stdout/stderr to `.orchestrator/logs/terminal_*.log` with `full_output_path` and read-only `read_file` access, and enforced UTF-8 I/O plus accurate exit-status propagation in PowerShell/`pwsh`.
- **Automated v1.2.0 Test Suite (`tests/test_v120_improvements.py`):** Added 7 targeted tests bringing the automated suite to **60 passed**.
### Fixed
- **Single-File `search_text` (`workspace_tools.py`):** Fixed `search_text` when `path` targets a single file instead of a directory.
- **Anti-Mimicry Compaction Stubs & Inline `<file>` Safeguards (`orchestrator.py`, `workspace_tools.py`, `inline_file_writer.py`, `phase_manager.py`):** Added explicit no-re-read and anti-imitation wording to `[compacted from history: ORCHESTRATOR COMPACTED ...]` stubs, blocked stub text from being written or patched to disk, ignored empty/inline-code/placeholder `<file>` blocks, and exempted `.lapo-command/` from anti-thrashing streaks.
- **Windows File-Replacement Retries & Non-Fatal Ledger Save (`models.py`, `usage_ledger.py`):** Added unique temp filenames and retry backoff on transient Windows `os.replace` locks (`WinError 5` / `WinError 32`), and made `usage.json` save failures non-fatal.
- **Engine Fault Separation (`strata_adapter.py`):** Distinguished `ENGINE_FAULT` (including access violations and non-OOM crashes) from `ENGINE_TERMINATED` and OOM conditions.
### Verified Long-Horizon Run (Windows 11 · i5-13600K · RTX 4070 12GB · `qwen3.8-flash-next-gyro-gyro-m`)
- **Multi-Phase `Version3` Execution (512K context):** Completed **5,202.37 min (~86.7 hours)** across **2,439** model requests, **2,788** tool calls, **6,886,050** history chars compacted, **0** context compactions, **0** retries, and **0** thought watchdog triggers (`2026-11-25` to `2026-11-29`).
## [1.1.0] - 2026-11-25
### Added
- **Strata Engine 0.1.67 Native Integration & Telemetry (`strata_adapter.py`, `usage_ledger.py`, `orchestrator.py`):**
  - Auto-inspects `/v1/status` to detect `engine_version` (e.g., `0.1.67`) and `cache_max_tokens` (e.g., `262144`).
  - Polls Strata `/metrics` at session start/end to record exact delta telemetry in `final_report.json` and `final_report.md`: `prompt_tokens_read`, `prompt_tokens_reused`, `prompt_reuse_pct`, `weighted_decode_tok_s`, and `drafts_accepted / drafts_offered` (`DFlash2` / `MTP`).
  - Adds an explicit engine lifecycle state machine (`ENGINE_STARTING`, `ENGINE_READY`, `ENGINE_REQUEST_FAILED`, `ENGINE_RESTARTING`, `ENGINE_TERMINATED`) with `EngineTerminatedError` so LAPO halts cleanly when Strata 0.1.67 hits its 3-crash restart limit.
- **Append-Only History Hygiene (`orchestrator.py`, `config.py`):** Strips `reasoning_content` and compacts large `write_file` / inline `<file>` bodies into one-line receipts **once upon turn insertion** (leaving earlier turns byte-identical to preserve Strata 0.1.67 Conversation Cache prefix reuse), and adjusts post-flight context accounting to prevent false compactions.
- **Live Thought Watchdog (`strata_adapter.py`, `orchestrator.py`):** Monitors SSE streams live and cleanly interrupts runaway reasoning (default `32,000` chars with 0 output and 0 tool calls) to redirect the model toward direct file/tool output without polluting history.
- **Bounded Compaction JSON & Python AST Symbol Map (`compaction_manager.py`, `phase_manager.py`):** Strictly caps continuation JSON size (`max_compaction_summary_chars=4000`) and injects an automated `python_ast_map` (classes, methods, function signatures) into the Machine-Verified Snapshot to eliminate post-reset re-read loops.
- **Safe, Lock-Aware `delete_file` Tool (`workspace_tools.py`, `file_lock_manager.py`):** Allows deleting unlocked scratch/temporary workspace files with automatic `.orchestrator/backups` backup while strictly rejecting locked files, repair-queue files, directories, and out-of-workspace paths.
- **Verified Strata-HotRod Profiles in CLI & Desktop GUI (`config.py`, `cli.py`, `main_window.py`):** Added `lapo profiles`, `--profile` (`gyro_m_256k_native`, `gyro_m_512k`, `coder_iq1_m_128k`, `coder_iq1_m_64k`), granular watchdog/hygiene CLI flags, and a HotRod Profile & Controls bar in the Tkinter GUI.
- **Expanded Automated Test Suite (`tests/test_v110_hotrod.py`):** Added 8 new tests covering all v1.1.0 features (39 total automated tests passing).
### Verified Live Benchmarks (Windows 11 · i5-13600K · RTX 4070 12GB · Strata Engine 0.1.67)
- **LAPO v1.1.0 Live 2-Phase Integration (`gyro_m_256k_native`, `0.1.67` without `STRATA_HC_SPLIT=0`):** `exit_code=0`, 23 requests, 32 tool calls, 0 errors/retries/compactions, **88.83%** prompt cache reuse (`140,848` reused / `17,719` newly read), **83.4%** DFlash2 draft acceptance, **19,917** history chars compacted, `delete_file` scratch cleanup & 5 locked outputs verified.
## [1.0.3] - 2026-11-23
### Fixed
- **Universal Thinking Stream Parsing (`lapo/adapters/strata_adapter.py`):** Added support for the `thinking` delta/message field alongside `reasoning_content` and `reasoning`, plus an incremental `_InlineThinkSplitter` to separate inline `<think>...</think>` and `<thought>...</thought>` tags (including tags split across SSE chunks and non-streaming responses) into the live Thinking Stream tab.

## [1.0.2] - 2026-11-19
### Added
- **GUI & CLI Proxy Failover Controls (`main_window.py`, `cli.py`, `config.py`):** Added Primary/Fallback proxy fields (`Proxy 1`, `Proxy 2`), a live TCP **Test** button, and an **API via Proxy** toggle for remote or tunneled endpoints.
- **Automatic Private LAN / MikroTik Bypass (`strata_adapter.py`, `config.py`):** Automatically bypasses system/VPN proxies for RFC1918 private LAN IPs (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`, `.local`) in addition to loopback so local LAN GPU servers remain reachable.
- **Trusted Pre-Flight Dependency Bootstrap (`verification_manager.py`, `orchestrator.py`):** Automatically runs `npm install` via the active Primary/Fallback proxy on Start when `package.json` exists and `node_modules/` is missing (controlled by the `Auto-Install Deps` option).
- **Expanded Test Suite:** Added 5 new unit tests in `tests/test_proxy_and_bootstrap.py` (31 total automated tests).

### Fixed
- **GUI Config Persistence (`main_window.py`):** `Load Config` and `Save Config` now preserve `primary_proxy`, `fallback_proxy`, `route_api_via_proxy`, `auto_install_deps`, and `allowed_commands`.

## [1.0.1] - 2026-11-19
### Improved
- **Live Tool Argument Telemetry (`strata_adapter.py`):** Streaming heartbeats now report `ToolCalls: N (Args: X chars)` so long tool-call payloads show real-time generation progress instead of looking stalled.
- **Smarter Truncated JSON Recovery & Anti-Loop Escalation (`orchestrator.py`):** Tailors recovery instructions per tool (`patch_file` advises short 5–15 line snippets; `write_file` redirects to `<file path="...">` blocks), logs received truncated byte lengths, and escalates automatically if truncated JSON happens consecutively so runs self-correct without manual intervention.
- **Clean Verification Logs (`verification_manager.py`):** Automatically strips terminal ANSI escape/color codes from test runner outputs (such as Vitest/Jest/pytest) for cleaner GUI Activity logs and lower token overhead.
- **Expanded Automated Test Suite:** Added dedicated unit and end-to-end tests in `tests/test_v101_improvements.py` (26 total automated tests).

## [1.0.0] - 2026-11-19
### Added
- Shared cross-platform orchestration engine (`lapo/core/`) powering both Desktop GUI (`Tkinter`/`ttk`) and headless Terminal CLI (`lapo`).
- Dynamic Strata / OpenAI-compatible adapter (`lapo/adapters/strata_adapter.py`) supporting arbitrary host/port configuration, automatic loopback proxy bypass, Strata CLI + `/v1/models` discovery, exact `POST /tokenize` counting, long-timeout UTF-8 SSE streaming (`reasoning_content`, `content`, fragmented `tool_calls`), and verified model unload.
- Explicit multi-phase execution protocol (`phase_execution_plan.json`) with orchestrator-only phase transitions and strict phase isolation handoffs.
- Dual file-writing protocol: native OpenAI tool calls + unescaped inline `<file path="...">...</file>` auto-writer + truncated tool-call JSON recovery.
- KV-cache-preserving in-stream context compaction (retaining tool schemas in API payloads while locking tools Python-side) with schema validation and deterministic machine-state fallback.
- Unattended Smart Auto-Verify mode (Python `py_compile` / `unittest`, JSON validation, TypeScript/Vitest/Go/Rust auto-detection) so multi-hour runs never stall waiting for manual approval popups.
- Application-level SHA-256 file lock manager with dependency synchronization and controlled user-authorized Unlock & repair re-verification.
- Background live user request watcher (`user_request.json` -> `readed_user_request_<timestamp>.json`) with phase routing and pre-closure acknowledgment enforcement.
- Atomic crash recovery (`state.json`, `journal.json`) with `plan_id` verification and archive-on-fresh-start support.
- Non-double-counted token ledger (Read / Think / Write) generating JSON and Markdown final reports.
- Cross-platform launchers (`run_windows.bat`, `run_linux.sh`), `pyproject.toml`, and 22 automated unit & end-to-end integration tests.