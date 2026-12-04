<div align="center">
# LAPO — Local AI Project Orchestrator
**Long-horizon, phase-gated autonomous coding orchestrator for local OpenAI-compatible LLMs**
[![Version](https://img.shields.io/badge/Release-v1.4.2-2563EB?style=flat-square)]([https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator)/releases/tag/v1.4.2)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Tests](https://img.shields.io/badge/Tests-152%20passed-16A34A?style=flat-square)](tests/)
[![Interface](https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-0F766E?style=flat-square)](#quick-start)
**English** | **[فارسی (Persian)](README.fa.md)** | **[Changelog](CHANGELOG.md)**
</div>
---
## Overview
**LAPO** turns local OpenAI-compatible inference servers (such as **Strata Engine**, **llama.cpp**, **Ollama**, and **LM Studio**) into dependable, multi-phase engineering agents capable of unattended multi-hour sessions on real codebases.
Instead of letting a local model overwrite large files, drift out of context, or declare victory without passing builds, LAPO enforces **phased execution plans**, **atomic multi-hunk patching**, **verification gates**, **file locking**, and **snapshot rollbacks**.
---
## Core Capabilities
| Area | What LAPO Provides |
| :--- | :--- |
| **Phased Execution & Gates** | Executes structured multi-phase plans (`phase_execution_plan.json`), verifies each phase via `run_checks` (e.g. `tsc`, `eslint`, `pytest`), and locks completed files atomically (`locks.json`) upon `complete_phase`. |
| **Large-File Safe Editing** | Supports `patch_file`, `multi_patch_file` (atomic multi-hunk edits on 50–100 KB+ files), and `append_file`, backed by a **Large-File Rewrite Guard**, **Shrink Guard**, and per-file backups in `.orchestrator/backups/`. |
| **Context Hygiene & Guards** | Strips reasoning traces from past history, compacts large file writes into explicit status receipts (`WRITE STATUS: PENDING` / `SUCCESS`) with symbol summaries, and runs **Thought Watchdog**, **Anti-Thrashing**, and **Read/Probe Stall** guards. |
| **Read-Only Skills System** | Provides `list_skills` and `read_skill` with chunked line reading, uniform `read_paths`, safe unique-filename fallback, ambiguity `candidates`, and strict path-traversal blocking. |
| **Terminal Security & Proxy** | Three explicit terminal profiles (`restricted`, `approved_full_access`, `trusted_full_access`), locked-file protection (`auto_restore` / `warn_only` / `quarantine`), Windows UTF-8 PowerShell wrapping, log offloading, and primary/fallback proxy failover with local LAN/loopback bypass. |
| **Snapshots & Rollback** | Automatic Phase Milestone snapshots plus periodic timed snapshots (default every 30 min), with instant rollback/rollforward and an automatic `pre_rollback` safety copy. |
| **Strata HotRod Profiles** | Built-in inference presets (`gyro_m_256k_native`, `gyro_m_512k`, `coder_iq1_m_128k`, `coder_iq1_m_64k`, `coder_iq1_m_64k_mtp_int8`) with live engine telemetry. |
---
## What's New in v1.4.2
- **Configurable Write Compaction Threshold (`write_compaction_min_chars`, default `4000`):** Keeps small written files intact in assistant history to avoid redundant follow-up `read_file` calls, without changing global context compaction (`compaction_threshold_pct`).
- **Structured Parameter Validation:** Replaces raw Python `KeyError` outputs with consistent structured JSON errors (`missing_required_parameter`, `invalid_parameter_type`, `invalid_parameter_value`) across file and skill tools.
- **Uniform `list_skills` / `read_skill` Paths:** Always emits `read_skill`-ready `read_paths` (including at the skills root), resolves `skills_root` reliably for unique bare-filename lookups, lists `candidates` on collisions, and blocks path traversal.
- **Includes v1.4.1 Hardening:** Accurate `WRITE STATUS: PENDING` / `SUCCESS` compaction receipts, post-green worktree fingerprint checks, probe hash tracking, and UI `report_paths` persistence.
---
## Quick Start
### 1. Install from Source
```bash
git clone [https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator).git
cd LAPO---Local-Ai-Project-Orchestrator
pip install -e .
```
Or install a prebuilt `.whl` directly from [GitHub Releases]([https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator)/releases/tag/v1.4.2).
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
Both the Desktop GUI and CLI share a single validated configuration model (`lapo/config.py`) persisted per workspace in `.orchestrator/project_settings.json` (secrets/API keys are never saved to disk):
| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `context_setting` | `"auto"` | Auto-detected engine context ceiling or explicit token budget (e.g. `64K`, `256K`, `512K`). |
| `compaction_threshold_pct` | `0.75` | Triggers full conversation compaction when active context reaches 75% of ceiling. |
| `write_compaction_min_chars` | `4000` | Minimum written file length before compacting `write_file` / `<file>` payloads in history. |
| `large_file_rewrite_min_bytes` / `min_lines` | `15360` / `300` | Threshold above which full `write_file` rewrites are guarded in favor of `multi_patch_file`. |
| `max_same_file_edits` / `max_read_probe_streak` | `4` / `6` | Anti-thrashing and read/probe stall guard thresholds. |
| `terminal.profile` | `"restricted"` | Execution policy: `restricted`, `approved_full_access`, or `trusted_full_access`. |
| `terminal.locked_file_policy` | `"auto_restore"` | Handling of locked-file mutations during terminal commands (`auto_restore`, `warn_only`, `quarantine`). |
| `backup.periodic_interval_value` | `30` min | Interval for periodic workspace snapshots alongside mandatory phase milestones. |
| `primary_proxy` / `fallback_proxy` | `None` | Automatic TCP-probed proxy failover for subprocesses while bypassing loopback/private LAN API hosts. |
---
## Workspace State Layout
LAPO keeps all orchestration metadata isolated inside `.orchestrator/` in your target workspace:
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
Works with any **OpenAI-compatible `/v1/chat/completions` endpoint**, including:
- **Strata Engine** (with native telemetry & HotRod profile presets)
- **llama.cpp server**
- **Ollama**
- **LM Studio**
