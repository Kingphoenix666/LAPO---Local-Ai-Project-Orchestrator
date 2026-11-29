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

## What's New in v1.2.0
LAPO `1.2.0` is a major milestone uniting **Strata `0.2.23`** compatibility, **HotRod** profile & telemetry upgrades, execution budget/stall guards, and field-hardened terminal & Windows reliability.
### Core Upgrades
- **Strata `0.2.23` & Engine Fault Separation:** Captures split `component_versions` (`app`, `control`, `engine`, `service`) alongside `engine_version`, improves custom `--model-path` discovery and unreachable-endpoint guidance, and cleanly distinguishes `ENGINE_FAULT` from `ENGINE_TERMINATED` and OOM.
- **HotRod Profiles & Granular Telemetry:** Aligns HotRod presets (`gyro_m_256k_native`, `gyro_m_512k`, `coder_iq1_m_128k`, `coder_iq1_m_64k`) with verified hardware/engine flags, separates delta counters from gauge/ratio metrics, and records `expert_tier_activity`, `conversation_cache`, and `system_resource_usage` snapshots.
- **Budget Caps, Anti-Thrashing & Read/Probe Stall Guard:** Enforces `--max-turns`, `--max-elapsed-seconds`, and `--max-errors`; wires `--max-same-file-edits` (`0`/`None` to disable) while exempting `.lapo-command/`; and adds `--max-read-probe-streak` (default `6`, tightened to `3` post-verification) to stop endless read/probe loops.
- **Hardened `run_terminal` & UTF-8 PowerShell:** Verifies locked files via SHA-256 before/after shell commands with automatic byte-for-byte restore (`--no-auto-restore-locked-on-terminal`), persists full truncated outputs to `.orchestrator/logs/terminal_*.log` (readable via `read_file`), and enforces UTF-8 I/O + accurate exit codes in PowerShell/`pwsh`.
- **Tool, Compaction & Windows Reliability:** Fixes single-file `search_text`, upgrades compaction stubs with anti-mimicry wording and disk write/patch blocking, ignores empty/inline-code `<file>` blocks, adds retry backoff for Windows `WinError 5/32` file locks, and makes `usage.json` saves non-fatal.
### New CLI Controls in v1.2.0
| Flag | Purpose |
| :--- | :--- |
| `--max-turns` / `--max-elapsed-seconds` / `--max-errors` | Hard execution budget caps for unattended runs |
| `--max-same-file-edits` | Caps consecutive edits to the same file (`0` disables) |
| `--max-read-probe-streak` | Breaks consecutive read/list/search stalls without edits |
| `--no-auto-restore-locked-on-terminal` | Disables automatic byte-for-byte locked-file restore after `run_terminal` |
> **Verified Long-Horizon Stability:** **60/60** automated tests passing (`python -m pytest -q`), validated on a multi-phase `Version3` 512K run (**86.7 hours** / `5,202.37 min`, **2,439** requests, **2,788** tool calls, **6.88M** history chars compacted, **0** compactions, **0** retries).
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

### Run Automated Test Suite (60 Tests)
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
