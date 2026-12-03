<div align="center">

<img src="assets/lapo-logo.svg" alt="LAPO Logo" width="128" height="128" />

# LAPO — Local AI Project Orchestrator

**Autonomous, multi-phase software engineering orchestrator built for local LLMs.**  
*KV-cache-preserving compaction · Atomic file locks · Mid-flight live requests · Verification gates*

[!\[Release](https://img.shields.io/badge/release-v1.4.0-6366f1?style=for-the-badge&logo=github)](RELEASE\_NOTES\_v1.4.0.md)
[!\[Tests](https://img.shields.io/badge/tests-142%20passed-10b981?style=for-the-badge&logo=pytest)](#testing--verification)
[!\[Python](https://img.shields.io/badge/python-3.10+-3b82f6?style=for-the-badge&logo=python&logoColor=white)](#quick-start)
[!\[Interface](https://img.shields.io/badge/UI-Desktop%20GUI%20+%20CLI-0ea5e9?style=for-the-badge)](#quick-start)
[!\[License](https://img.shields.io/badge/license-MIT-f59e0b?style=for-the-badge)](LICENSE)

[Quick Start](#-quick-start) · [Interactive Architecture](#-architecture--execution-loop) · [Tool Suite](#-modular-tool-suite) · [Live Requests](#-mid-flight-live-requests) · [Release Notes](RELEASE_NOTES_v1.4.0.md) · [Changelog](CHANGELOG.md)

</div>

\---

> \\\[!IMPORTANT]
> \\\*\\\*What's New in v1.4.0:\\\*\\\* Clean `.orchestrator/requests/` workspace isolation for live requests, smart skill path resolution (`list\\\_skills` `read\\\_paths` + unique filename fallback in `read\\\_skill`), atomic `multi\\\_patch\\\_file` \\\& `append\\\_file` editing tools, full terminal log offloading, and a modular `lapo/tools/` architecture with \\\*\\\*142/142 passing tests (0 flaky skips)\\\*\\\*.

\---

## ✨ Why LAPO?

Running long-horizon coding tasks on local models (via `llama.cpp`, Strata, or any OpenAI-compatible local server) breaks down quickly without deterministic guardrails. **LAPO** wraps your local LLM in a disciplined, phase-gated engineering runtime:

|Capability|How LAPO Solves It|
|-|-|
|**Multi-Phase Execution**|Breaks complex builds or audits into ordered phases with `implement`, `audit`, and `verify` modes.|
|**KV-Cache-Preserving Compaction**|Triggers in-stream JSON continuation summaries before context overflow—**without stripping `TOOLS\\\_SCHEMA`**—so KV-cache stays hot and execution remains on the active phase.|
|**Deterministic Safety \& Locks**|Enforces workspace confinement, symlink-escape blocking, file locks (`auto\\\_restore` policy), shrink guards, large-file rewrite guards, and automatic per-file backups.|
|**Mid-Flight Live Requests**|Dedicated background watcher ingests user instructions even during long reasoning streams and gates `complete\\\_phase` until every request ID is acknowledged.|
|**Read-Only Skills \& Vision**|Supplies domain skills safely from a read-only directory and gracefully handles multimodal `inspect\\\_image` (with SHA-256 evidence caching and text-only fallback).|
|**Stop \& Save / Rollforward**|Periodic + per-phase workspace snapshots allow safe pausing, resuming, and deterministic rollback at any point.|

\---

## 🧭 Architecture \& Execution Loop

```mermaid
flowchart TD
    U\\\[User Plan \\\& Phases<br/>GUI or CLI] --> O\\\[ProjectOrchestrator]
    LR\\\[Background Watcher<br/>.orchestrator/requests/user\\\_request.json] -->|Atomic Consume \\\& Archive| O
    O --> M\\\[Local LLM Engine<br/>Direct Loopback / OpenAI-Compatible SSE]
    M -->|Tool Calls \\\& Inline \\\&lt;file\\\&gt;| WT\\\[WorkspaceTools Dispatcher]

    WT --> FE\\\[file\\\_edit\\\_tools.py<br/>write / patch / multi\\\_patch / append / backups]
    WT --> SM\\\[skill\\\_manager.py<br/>list\\\_skills / read\\\_skill]
    WT --> VT\\\[vision\\\_tools.py<br/>inspect\\\_image + SHA-256 cache]
    WT --> SEC\\\[workspace\\\_security.py<br/>Confinement · Locks · Guards]

    WT --> V\\\[VerificationManager<br/>run\\\_checks · run\\\_terminal]
    V -->|Offload Long Logs| LOG\\\[.orchestrator/logs/]
    O -->|Context >= Trigger| C\\\[In-Stream Compaction<br/>TOOLS\\\_SCHEMA Preserved]
    C --> O
    V -->|All Checks Pass + Requests Acked| P\\\[Lock Phase Files \\\& Advance Phase]
    P -->|Final Phase Approved| R\\\[JSON + Markdown Reports \\\& Verified Model Unload]
```

\---

## 🚀 Quick Start

### 1\. Prerequisites

* **Python 3.10+** (with `tkinter` for the Desktop GUI)
* A running OpenAI-compatible local LLM server (e.g., `llama-server`, Strata, LM Studio, or Ollama)

### 2\. Installation

```bash
git clone https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator.git
cd LAPO---Local-Ai-Project-Orchestrator
python -m venv .venv

# Windows (PowerShell)
.\\\\.venv\\\\Scripts\\\\Activate.ps1

# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### 3\. Launch LAPO

```bash
# Launch Desktop GUI
python -m lapo

# Or verify the full test suite first
pytest -q
```

> \\\[!TIP]
> \\\*\\\*Direct Loopback Bypass:\\\*\\\* LAPO automatically routes local LLM traffic directly over loopback while letting you configure primary/fallback proxies separately for subprocess terminal commands.

\---

## 🧰 Modular Tool Suite

Click any section below to explore LAPO's tools, safety guards, and internal module map:

<details>
<summary><strong>📦 Explore the 16 Built-In Agent Tools</strong></summary>

|Category|Tools|Key Highlights|
|-|-|-|
|**Workspace Inspection**|`list\\\_dir`, `read\\\_file`, `search\\\_text`|Numbered `read\\\_file` lines (`N \| ...`), chunked reading, regex/text search, read-only inspection of `.orchestrator/logs/terminal\\\_\\\*.log`.|
|**Safe Editing \& Backups**|`write\\\_file`, `patch\\\_file`, `multi\\\_patch\\\_file`, `append\\\_file`, `delete\\\_file`, `list\\\_backups`, `restore\\\_backup`|Atomic multi-hunk patching with overlap \& `expected\\\_sha256` verification, large-file rewrite guard, shrink guard, auto-backups before mutation.|
|**Skills (Read-Only)**|`list\\\_skills`, `read\\\_skill`|Returns ready-to-use `read\\\_paths` for subdirectories and resolves unambiguous bare filenames automatically.|
|**Vision**|`inspect\\\_image`|Auto-detects `props.modalities.vision`, caches verified inspections by SHA-256, and logs unverified skips cleanly on text-only models.|
|**Verification \& Phase Control**|`lock\\\_file`, `run\\\_checks`, `run\\\_terminal`, `complete\\\_phase`|Command allowlists or Trusted Full Access, locked-file auto-restore after shell runs, audit-mode write violation detection, and live-request acknowledgment gating.|

</details>

<details>
<summary><strong>🛡️ Explore Safety \\\& Integrity Guardrails</strong></summary>

* **Phase-Mode Read-Only Enforcement:** In `audit` and `verify` phases, mutating tools and terminal commands are restricted to configured `report\\\_paths`; unauthorized workspace edits trigger immediate violation reports.
* **Large-File Rewrite Guard:** Prevents models from lazily rewriting large existing files via `write\\\_file`, guiding them toward `multi\\\_patch\\\_file`, `patch\\\_file`, or `append\\\_file` unless `allow\\\_full\\\_rewrite=true` with a `rewrite\\\_reason` is provided.
* **Shrink Guard:** Blocks accidental output truncations when an overwrite drops file size beyond the configured threshold (unless `allow\\\_shrink=true` is explicitly set).
* **Atomic File Locks:** Locked phase outputs cannot be overwritten or deleted by later phases; terminal mutations are caught via pre/post snapshots and restored automatically under `lock\\\_policy=auto\\\_restore`.
* **Clean Target Repository:** All runtime state, snapshots, terminal logs, backups, and live request archives live strictly under `.orchestrator/`.

</details>

<details>
<summary><strong>🗂️ Explore Modular Codebase Structure (v1.4.0)</strong></summary>

```text
lapo/
├── config.py                     # RuntimeConfig, paths, thresholds \\\& policies
├── events.py                     # EventBus \\\& structured lifecycle events
├── models.py                     # Data models, atomic JSON/text I/O, hashing
├── core/
│   ├── orchestrator.py           # Multi-phase loop, compaction \\\& final review
│   ├── live\\\_request\\\_manager.py   # Background watcher \\\& .orchestrator/requests/ queue
│   ├── multimodal.py             # Vision capability detection \\\& image encoding
│   ├── terminal\\\_runner.py        # Cross-platform shell routing \\\& log offloading
│   ├── verification\\\_cache.py     # Verification caching \\\& worktree fingerprinting
│   └── worktree\\\_inspector.py     # Workspace snapshot diffing for audit mode
└── tools/
    ├── workspace\\\_tools.py        # Core WorkspaceTools dispatcher \\\& read-only tools
    ├── file\\\_edit\\\_tools.py        # Mutating file edits, inline <file>, backups
    ├── vision\\\_tools.py           # inspect\\\_image handler \\\& attachment queue
    ├── skill\\\_manager.py          # Read-only skills listing \\\& smart path reader
    ├── workspace\\\_security.py     # Path confinement, symlink \\\& lock guards
    ├── inline\\\_file\\\_writer.py     # <file path="..."> parser
    └── tool\\\_schemas.py           # OpenAI tool schemas \\\& guard constants
```

</details>

\---

## 📨 Mid-Flight Live Requests

Need to steer the model mid-phase without restarting? Publish a live request via the GUI, CLI (`lapo request`), or directly to `.orchestrator/requests/user\\\_request.json`.

<details>
<summary><strong>See Live Request JSON Format \\\& Lifecycle</strong></summary>

```json
{
  "request\\\_id": "req-20261203-01",
  "phase": "active",
  "prompt": "Keep public DTO response keys unchanged while patching validation.",
  "timestamp": "2026-12-03T21:00:00Z"
}
```

1. `LAPO-LiveRequestWatcher` polls `.orchestrator/requests/user\\\_request.json` independently of SSE streaming (legacy `Workspace/user\\\_request.json` is also automatically consumed and migrated).
2. The file is atomically moved to `.orchestrator/requests/readed\\\_user\\\_request\\\_<timestamp>.json`—never polluting your project root or invalidating `worktree\\\_fingerprint`.
3. The instruction is injected into the matching phase (`"active"`, `"\\\*"`, or a specific phase number).
4. `complete\\\_phase` refuses to close the phase until the model explicitly lists the `request\\\_id` in `resolved\\\_request\\\_ids`.

</details>

\---

## 🧪 Testing \& Verification

LAPO ships with a comprehensive offline test suite including a deterministic `MockStrataServer` end-to-end integration harness:

```bash
# Run full test suite (142 tests)
pytest -q

# Verify zero skipped tests with verbose skip reporting
pytest -q -rs
```

> \\\[!NOTE]
> \\\*\\\*Verified on v1.4.0:\\\*\\\* `142 passed, 0 failed, 0 skipped` — covering two-phase E2E orchestration, KV-cache-preserving compaction, live request gating, file locks, multi-patching, skills resolution, and Windows Tkinter UI helpers.

\---

## 🤝 Contributing \& Branding

* Looking for the LAPO vector logo, GitHub banner, and Desktop icon setup? See [**docs/LOGO\_ASSETS.md**](docs/LOGO_ASSETS.md).
* Review recent updates in [**CHANGELOG.md**](CHANGELOG.md) and [**RELEASE\_NOTES\_v1.4.0.md**](RELEASE_NOTES_v1.4.0.md).
* Pull requests are welcome—please ensure `pytest -q` passes with zero failures before submitting.

\---

<div align="center">
<sub>Built for disciplined, local-first AI software engineering.</sub>
</div>

