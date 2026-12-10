<p align="center"><img src="assets/lapo-banner.svg" alt="LAPO Banner" width="760" /></p>

<h1 align="center">LAPO — Local AI Project Orchestrator</h1>

<p align="center"><strong>Long-horizon, phase-gated autonomous coding orchestrator for local OpenAI-compatible LLMs</strong></p>

<p align="center"><a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.7"><img src="https://img.shields.io/badge/Release-v1.4.7-2563EB?style=flat-square" alt="Release" /></a> <a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml"><img src="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml/badge.svg" alt="CI" /></a> <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" /></a> <a href="tests/"><img src="https://img.shields.io/badge/Tests-195%20passed-16A34A?style=flat-square" alt="Tests" /></a> <a href="#quick-start"><img src="https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-0F766E?style=flat-square" alt="Interface" /></a></p>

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

## What's New in v1.4.7
- **Strata `q4_lite` (`>= 0.1.77`) Qwen4 `reasoning_effort` Support:** Detects per-family Strata `q4_lite` engine versions read-only and unlocks validated `reasoning_effort` (`low`/`medium`/`high`/`xhigh`) specifically for exact-matched Strata Qwen4 models without relaxing safety checks for other models or third-party servers.
- **Opt-In Qwen4 Thinking Sampling Profile (GUI, CLI & Config):** Adds `qwen4_sampling_profile` (`--qwen4-sampling-profile`, `--temperature`, and the **Qwen4 Thinking Sampling** checkbox in `SettingsDialog`, off by default) to apply Qwen4 Thinking-mode sampling (`top_p=0.95`, `top_k=20`, `min_p=0.0`, `presence_penalty=0.0`, `repetition_penalty=1.0`) only when requested, while keeping LAPO's default `temperature=0.15` intact.
- **Honest Proxy Telemetry & Regression Coverage:** Keeps `/metrics` telemetry explicitly marked `unavailable` when Strata Desktop's web proxy returns HTML instead of JSON metrics, backed by 8 new compatibility tests (`195 passed`).
- **Real-World Qwen4 Benchmark (`Loop 2-Step` vs. `DFlash2`):** Verified unattended 9-phase builds (`0` errors, `0` retries, `>94%` KV prefix reuse) with raw artifacts under [`examples/qwen4-strata-benchmark/`](examples/qwen4-strata-benchmark/).
---
## Benchmark: Qwen4 on Strata 0.2.29 (`Loop 2-Step` vs. `DFlash2`)
Two controlled, unattended 9-phase builds of an interactive Three.js PBR 3D flower web app + PowerShell single-file bundler (`realistic-3d-flower.html`) were run on identical hardware and LAPO settings:
- **Hardware:** NVIDIA GeForce RTX 4070 (12 GB VRAM), Intel Core i5-13600K, 32 GB RAM
- **Engine & Model:** Strata App `0.2.29` / Control `0.1.78` / Engine `q4_lite 0.1.77` (`cuda`), `qwen4-35b-a3b-gsq-rco-iq3_xxs` (`512K` context)
- **Identical LAPO Config:** `reasoning_effort="xhigh"`, `temperature=1.0`, `seed=42`, `qwen4_sampling_profile=true`, `max_gen_tokens=65536`, `thought_watchdog_max_chars=131072` ([preset JSON](examples/qwen4-strata-benchmark/lapo_qwen4_xhigh_preset.json))
- **Strata Engine Note:** In `q4_lite`, **Loop (2 steps)** and **Speculative Drafting (`DFlash2` / forced `MTP`)** are mutually exclusive.
| Metric | Run B — `Loop (2 steps): On`, `Drafting: Off (MTP auto)` | Run C — `Drafting: DFlash2`, `Loop: Off` | Delta (Run C vs. Run B) |
| :--- | :--- | :--- | :--- |
| **Total Runtime (9 Phases)** | **126.5 min** (`2h 06m 28s`) | **89.7 min** (`1h 29m 42s`) | **-36.8 min (-29.1% / 1.41x faster)** |
| **Effective Output Rate (End-to-End)** | `~65.6 tok/s` | **`~102.2 tok/s`** | **+55.9%** |
| **API Requests / Tool Calls** | `236` / `306` | **`187` / `236`** | -20.8% requests |
| **Completion Tokens (Reasoning / Code)** | `497,464` (`367,320` exact = `73.84%` / `130,144`) | `550,024` (`425,421` est = `77.35%` / `124,603`) | +15.8% reasoning tokens (expected with `Loop: Off`) |
| **Prompt KV Cache Reuse** | **95.86%** (`9.88M / 10.31M`) | **94.63%** (`7.31M / 7.72M`) | Both >94% |
| **Errors / Retries / Compactions** | `0` / `0` / `0` | **`0` / `0` / `0`** | 100% clean completion |
| **Thought Watchdog Triggers** | `0` | `2` (recovered cleanly, `0` errors) | Safe recovery under long `xhigh` chains |
| **Observed Peak GPU Temp / Power** | `~55°C` / `~120W` peak | `~62°C` / `~150W` peak | Higher burst GPU utilization under DFlash2 |
| **Raw Standalone Deliverable** | [`run_b_loop2step/realistic-3d-flower.html`](examples/qwen4-strata-benchmark/run_b_loop2step/realistic-3d-flower.html) (`102.7 KB`, [usage.json](examples/qwen4-strata-benchmark/run_b_loop2step/usage.json)) | [`run_c_dflash2/realistic-3d-flower.html`](examples/qwen4-strata-benchmark/run_c_dflash2/realistic-3d-flower.html) (`108.5 KB`, [usage.json](examples/qwen4-strata-benchmark/run_c_dflash2/usage.json)) | Run C: zero visible bugs + auto-added `test_bundle.py` |
> **Raw Benchmark Integrity:** Both standalone `.html` files are archived completely unedited straight from LAPO's Phase 9 output for fair comparison. In **Run B**, the UI close button hides `#ui-panel` without a floating reopen toggle (refreshing restores the panel) and a few dewdrops clip inside inner petals/bud; in **Run C**, the model anticipated both issues in Phase 1 (`ARCHITECTURE.md`) and produced a clean bundle with no visible defects.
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

Or install a prebuilt `.whl` directly from [GitHub Releases](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.7).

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
