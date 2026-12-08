<p align="center"><img src="assets/lapo-banner.svg" alt="LAPO Banner" width="760" /></p>

<h1 align="center">LAPO — Local AI Project Orchestrator</h1>

<p align="center"><strong>Long-horizon, phase-gated autonomous coding orchestrator for local OpenAI-compatible LLMs</strong></p>

<p align="center"><a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.6"><img src="https://img.shields.io/badge/Release-v1.4.6-2563EB?style=flat-square" alt="Release" /></a> <a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml"><img src="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml/badge.svg" alt="CI" /></a> <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" /></a> <a href="tests/"><img src="https://img.shields.io/badge/Tests-187%20passed-16A34A?style=flat-square" alt="Tests" /></a> <a href="#quick-start"><img src="https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-0F766E?style=flat-square" alt="Interface" /></a></p>

<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.fa.md"><strong>فارسی (Persian)</strong></a> &nbsp;|&nbsp; <a href="CHANGELOG.md"><strong>Changelog</strong></a></p>

---

## Overview

**LAPO** turns local OpenAI-compatible inference servers (**Strata Engine**, **llama.cpp**, **Ollama**, **LM Studio**) into dependable, multi-phase engineering agents capable of unattended multi-hour sessions on real codebases.

Instead of letting a local model overwrite large files, drift out of context, or declare victory without passing builds, LAPO enforces **phased execution plans**, **atomic multi-hunk patching**, **verification gates**, **file locking**, and **snapshot rollbacks**.

---

## Core Capabilities

| Area | What LAPO Provides |
| :--- | :--- |
| **Phased Execution & Gates** | Executes structured multi-phase plans (`phase_execution_plan.json`), verifies each phase via `run_checks` (`tsc`, `eslint`, `pytest`), and locks completed files atomically (`locks.json`) upon `complete_phase`. |
| **Large-File Safe Editing** | Supports `patch_file`, `multi_patch_file` (atomic multi-hunk edits on 50-100 KB+ files), and `append_file`, backed by **Large-File Rewrite Guard**, **Shrink Guard**, and per-file backups in `.orchestrator/backups/`. |
| **Context Hygiene & Guards** | Strips reasoning traces from past history, compacts large file writes into explicit status receipts (`WRITE STATUS: PENDING` / `SUCCESS`) with symbol summaries, and runs **Thought Watchdog**, **Anti-Thrashing**, and **Read/Probe Stall** guards. |
| **Read-Only Skills System** | Provides `list_skills` and `read_skill` with chunked line reading, uniform `read_paths`, safe unique-filename fallback, ambiguity `candidates`, and strict path-traversal blocking. |
| **Terminal Security & Proxy** | Three explicit terminal profiles (`restricted`, `approved_full_access`, `trusted_full_access`), locked-file protection (`auto_restore` / `warn_only` / `quarantine`), Windows UTF-8 PowerShell wrapping, log offloading, and primary/fallback proxy failover with LAN/loopback bypass. |
| **Snapshots & Rollback** | Automatic Phase Milestone snapshots plus periodic timed snapshots (default every 30 min), with instant rollback/rollforward and an automatic `pre_rollback` safety copy. |
| **Strata HotRod Profiles** | Built-in inference presets (`gyro_m_256k_native`, `gyro_m_512k`, `coder_iq1_m_128k`, `coder_iq1_m_64k`, `coder_iq1_m_64k_mtp_int8`) with live engine telemetry. |

---

## What's New in v1.4.6
- **Strata 0.2.29 Compatibility & Regression Coverage:** Verified component version separation (`app: 0.2.29`, `control: 0.1.77`, independent per-family `engine` versions, `mtp` and optional `dflash2` drafting, and `hotrod_qwen` `looper.v2`), 128-character custom model IDs, code fences emitted immediately after `</think>`, and `stream_options={"include_usage": True}` fallback.
- **Optional Deterministic `seed` (`RuntimeConfig`, CLI `--seed`, Settings Dialog):** Opt-in sampling seed sent to `/v1/chat/completions` only when explicitly set (never forced on third-party OpenAI-compatible servers), pairing with LAPO's explicit `temperature=0.15` for reproducible tool calls.
- **`search_text` Regex Hint:** Adds a non-breaking hint when a literal search returns 0 matches for a regex-like pattern, preventing wasted exploratory turns while keeping KV cache prefixes immutable.
- **Strata 0.2.29 Operational Notes:** Avoid sending concurrent Vision requests from another chat client to the same NVIDIA engine instance while a response is actively generating; if Strata crashes or is force-closed mid-generation, restart Strata and send one simple message before retrying an app update.
## What's New in v1.4.5
- **Telemetry Correctness & Missing-Counter Safety:** `_counter_delta_opt` never treats missing baselines as `0` and never clamps counter regressions to `0`, while preserving legitimate `0 -> 0` deltas and keeping single missing counters isolated.
- **Explicit Epoch Handling (`matched` / `reset` / `unknown`):** Normalized `strata_metrics_start` snapshots, prevented `None == None` false epoch matches when `since` is absent, and ensured resets never compute deltas against an empty baseline.
- **Accurate Report Status & Zero Hit-Rate Preservation:** Preserved `0.0` `hit_rate` values and normalized `experts_total` in final reports, restricted `availability="complete"` to verified core deltas + hardware telemetry, and added clear observations for `epoch_status=unknown`.
## What's New in v1.4.4
- **Capability-Driven Strata Inspection & Qwen4 Readiness:** Tri-state runtime capability detection (`supported` / `unsupported` / `unknown`) with explicit metadata sources, separate `app`/`control`/`engine`/`service` version reporting, exact-model matching, and Qwen4 OpenAI-API readiness checks without hard-coded context caps.
- **Optional Global & Per-Phase Reasoning Controls:** Validated, capability-gated `reasoning_effort` and `reasoning_budget_tokens` (`0` preserved explicitly, `inherit` omitted) across `RuntimeConfig`, `PhaseDefinition`, Desktop GUI, and CLI (`--reasoning-effort`, `--reasoning-budget-tokens`).
- **HotRod `looper.v2` Metrics & Per-Phase Telemetry:** Defensive JSON `/metrics` normalization, low-overhead phase-boundary telemetry (`phase_engine_telemetry`) with counter `since` reset detection, `Inference Engine & Resource Summary` in final reports, and strict privacy filtering.
- **Honest `LAPO Execution Profile` Presets & Read-Only Model Scan:** Clarified that LAPO profiles govern LAPO-side budgets/safeguards (preserving `STRATA_HOTROD_PROFILES` as an alias and warning when preset context exceeds server capacity), plus explicit user-invoked `Inspect Model Files...` / `lapo scan-model` diagnostics.
## What's New in v1.4.3

- **Full Desktop GUI & Hot-Reload Wiring for `write_compaction_min_chars`:** Added `Write Compact Min` to `SettingsDialog`, preserved custom values through `window_config_helpers.py` (`load` / `build` / `export`), and enabled mid-run hot-reload in `apply_live_settings`.
- **Strict `append_file` Content Validation:** Validates `content` via `_validate_required_str_param(..., allow_empty=True)` so missing, `null`, or non-string payloads return structured JSON errors instead of appending `'None'`.
- **GitHub Actions CI & Boundary Tests:** Added `.github/workflows/ci.yml` (Python 3.10–3.12 on Ubuntu & Windows + isolated wheel install smoke test) and `tests/test_v143_improvements.py` covering exact `4000` vs `4001` write compaction boundaries (`157 passed`).
- **Includes v1.4.2 & v1.4.1 Hardening:** Configurable write compaction threshold, uniform `list_skills`/`read_skill` `read_paths`, structured parameter validation, accurate `WRITE STATUS: PENDING` / `SUCCESS` receipts, and post-green worktree fingerprint checks.

---

## Quick Start

### 1. Install from Source

```bash
git clone https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator.git
cd LAPO---Local-Ai-Project-Orchestrator
pip install -e .
```

Or install a prebuilt `.whl` directly from [GitHub Releases](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.6).

### 2. Launch LAPO

```bash
lapo   # -> lapo_app:main
```

### 3. Run the Test Suite

```bash
pytest -q
```

---

## Key Runtime Configuration (`RuntimeConfig`)

| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `context_setting` | `"auto"` | Auto-detected engine context ceiling or explicit token budget (`64K`, `256K`, `512K`). |
| `compaction_threshold_pct` | `0.75` | Triggers full conversation compaction when active context reaches 75% of ceiling. |
| `write_compaction_min_chars` | `4000` | Minimum written file length before compacting `write_file` / `<file>` payloads in history (configurable in GUI & CLI, hot-reloadable). |
| `large_file_rewrite_min_bytes` / `min_lines` | `15360` / `300` | Threshold above which full `write_file` rewrites are guarded in favor of `multi_patch_file`. |
| `max_same_file_edits` / `max_read_probe_streak` | `4` / `6` | Anti-thrashing and read/probe stall guard thresholds. |
| `terminal.profile` | `"restricted"` | Execution policy: `restricted`, `approved_full_access`, or `trusted_full_access`. |
| `terminal.locked_file_policy` | `"auto_restore"` | Handling of locked-file mutations during terminal commands (`auto_restore`, `warn_only`, `quarantine`). |
| `backup.periodic_interval_value` | `30` min | Interval for periodic workspace snapshots alongside mandatory phase milestones. |
| `primary_proxy` / `fallback_proxy` | `None` | Automatic TCP-probed proxy failover for subprocesses while bypassing loopback/private LAN API hosts. |

---

## Workspace State Layout

```text
<workspace>/
└── .orchestrator/
    ├── project_settings.json       # Per-project runtime settings (no secrets)
    ├── phase_execution_plan.json   # Phase goals, verification commands & status
    ├── locks.json                  # Locked files owned by completed phases
    ├── journal.json                # Resumable conversation history
    ├── state.json                  # Active phase & session checkpoint
    ├── usage.json                  # Token & compaction savings ledger
    ├── backups/                    # Automatic per-file edit backups
    ├── logs/                       # Offloaded long terminal command outputs
    └── reports/                    # Phase verification & audit artifacts
```

---

## Compatibility

Works with any **OpenAI-compatible `/v1/chat/completions` endpoint**, including **Strata Engine**, **llama.cpp server**, **Ollama**, and **LM Studio**.
