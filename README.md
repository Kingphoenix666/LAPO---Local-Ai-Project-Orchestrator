<div align="center">

# Local AI Project Orchestrator (LAPO)

**Turn local LLMs (Strata, llama.cpp, LM Studio, vLLM) into reliable, unattended, multi-phase engineering agents.**

[![Version](https://img.shields.io/badge/Version-1.2.0-2f81f7?style=flat-square)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-2ea043?style=flat-square)](#quick-start)
[![Interfaces](https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-d29922?style=flat-square)](#quick-start)
[![Tests](https://img.shields.io/badge/Automated%20Tests-60%20Passed-238636?style=flat-square)](tests/)

<br>

[**English Documentation (README_EN.md)**](README_EN.md) &nbsp;•&nbsp;
[**مستندات کامل فارسی (README_FA.md)**](README_FA.md) &nbsp;•&nbsp;
[**Security Model**](SECURITY.md) &nbsp;•&nbsp;
[**Changelog**](CHANGELOG.md)

</div>


<img width="1650" height="1008" alt="LAPO_V1 2 0" src="https://github.com/user-attachments/assets/b4d50133-79a2-4935-a64e-5b5da3ec840d" />




---

## What is LAPO?

**LAPO** is not a chat window—it is a **supervisory execution engine** that runs local language models across long, multi-phase projects without losing context, corrupting finished files, or stalling when you step away from your desk.

Both the **Desktop GUI (`Tkinter`/`ttk`)** and the **Headless Terminal CLI (`lapo`)** run on one shared core engine (`lapo/core/`).

### Core Capabilities

| Capability | How LAPO Solves It |
| :--- | :--- |
| **Dynamic Server & Model Discovery** | Connect to any host/port (no hardcoded ports). Combines Strata CLI inventory with `GET /v1/models` to tag `[ACTIVE]`, `[INSTALLED - NOT LOADED]`, and `[API ONLY]` models. |
| **Strict Multi-Phase Isolation** | Locks phases in `.orchestrator/phase_execution_plan.json`. Only the Orchestrator can advance phases—models cannot skip milestones. |
| **Unattended Smart Auto-Verify** | Runs custom verification commands (`shell=False`) or auto-verifies syntax & detected test suites (`unittest`, `tsc`, `vitest`, `go test`, `cargo check`) with zero manual blocking. |
| **KV-Cache-Preserving Compaction** | Counts tokens via `POST /tokenize`, keeps tool schemas intact during in-stream compaction so server KV-cache stays warm, resets history cleanly, and stays on the exact active phase. |
| **Dual File-Writing Protocol** | Supports native tool calls (`write_file`, `patch_file`) **and** unescaped `<file path="...">...</file>` inline blocks to eliminate JSON-escaping truncation on large files. |
| **SHA-256 File Locks & Repair** | Finalized phase outputs are locked and read-only to model tools. Controlled repair requires explicit user `Unlock` and re-verification of the owning phase. |
| **Live Mid-Flight Instructions** | Independent watcher thread ingests `Workspace/user_request.json` once, renames it to `readed_user_request_<timestamp>.json`, and enforces resolution before phase closure. |
| **Crash Recovery & Token Ledger** | Atomic state/journal persistence with `plan_id` checks, non-double-counted Read/Think/Write token reports (`JSON` + `Markdown`), and verified model unload. |

---

## Architecture Overview

```text
                    +-------------------------------------------+
                    |   Desktop GUI (Tkinter)  |  Headless CLI  |
                    +--------------------+-----+----------------+
                                         |  Thread-Safe EventBus
                    +--------------------v----------------------+
                    |     Shared Core Engine (lapo/core/)       |
                    |  PhaseManager • Context/Compaction • Locks|
                    |  Auto-Verify • Live Requests • Recovery   |
                    +--------+------------------------+---------+
                             |                        |
            +----------------v---------+    +---------v------------------+
            |  Strata / OpenAI Adapter |    |  Confined Workspace Tools  |
            |  UTF-8 SSE • Proxy Bypass|    |  <file> Writer • Read-Only |
            |  POST /tokenize • Unload |    |  Skills • shell=False      |
            +--------------------------+    +----------------------------+
```

---

## What's New in v1.2.0 (Major Strata, HotRod & Runtime Guard Release)

LAPO `1.2.0` unifies **Strata** integration updates, **HotRod** profile/budget/telemetry controls, and field-tested runtime guards:

- **Strata Compatibility & Telemetry (`strata_adapter.py`, `usage_ledger.py`):** Added split `component_versions` (`app`, `control`, `engine`, `service`) while keeping `engine_version`, improved custom `--model-path` discovery and unreachable-port guidance, separated delta counters from gauge/ratio metrics, and recorded `expert_tier_activity`, `conversation_cache`, and `system_resource_usage` snapshots.
- **HotRod Profiles & Budget/Loop/Stall Controls (`config.py`, `cli.py`, `orchestrator.py`):** Aligned HotRod profile presets with tested hardware/engine flags, added `--max-turns`, `--max-elapsed-seconds`, and `--max-errors` budget caps, wired `max_same_file_edits` (`--max-same-file-edits`; `0` or `None` disables), and added Read/Probe Stall Guard (`--max-read-probe-streak`, default `6`, tightened to `3` post-verification).
- **Hardened `run_terminal`, Truncated Output Logs & UTF-8 PowerShell (`verification_manager.py`, `workspace_tools.py`, `cli.py`):** Verifies locked files before/after `run_terminal` and auto-restores altered locked files byte-for-byte (`--no-auto-restore-locked-on-terminal`), saves full truncated output to `.orchestrator/logs/terminal_*.log` with `full_output_path` and read-only `read_file` support, and enforces UTF-8 I/O plus accurate exit status in PowerShell/pwsh.
- **Single-File `search_text` & Anti-Mimicry Compaction Stubs (`workspace_tools.py`, `orchestrator.py`, `phase_manager.py`):** Supports searching individual files directly, clarifies compaction stubs with explicit no-re-read and anti-imitation rules, and blocks stub strings in `write_file`/`patch_file`.
- **Verified Test Suite & Long-Horizon Stability (`tests/test_v120_improvements.py`):** All **60/60** automated tests pass (`python -m pytest -q`), verified across multi-phase runs including a **5,202.37-minute** (`2,439` requests, `2,788` tool calls, `0` compactions/retries) `Version3` run.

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
python lapo_app.py models --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1)

# Run an interactive multi-phase project
python lapo_app.py run --workspace ./my_workspace --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1) --interactive-phases

# Send a live instruction to Phase 2 while the model is running
python lapo_app.py request --workspace ./my_workspace --phase 2 --prompt "Add boundary validation"
```

### Run Automated Test Suite
```bash
python -m unittest discover -s tests -v
```

---

<div align="center">

Need full setup, configuration, and troubleshooting guides?  
Read [**README_EN.md**](README_EN.md) (English) or [**README_FA.md**](README_FA.md) (فارسی).

</div>
