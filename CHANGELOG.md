# Changelog

All notable changes to **LAPO (Local AI Project Orchestrator)** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.4.0] - 2026-12-03

### Added
- **Atomic File Editing Tools:**
  - `multi_patch_file`: Apply multiple non-overlapping targeted patches in a single atomic call with ambiguity/overlap validation and optional `expected_sha256` optimistic concurrency protection.
  - `append_file`: Safely append content to existing or new files with `ensure_newline` handling, safety checks, and automatic backups.
- **Large-File Rewrite Guard:** Prevents unintended full-file rewrites on large existing files unless `allow_full_rewrite=true` (with `rewrite_reason`) is explicitly supplied, nudging models toward `multi_patch_file`, `patch_file`, or `append_file`.
- **Terminal Log Offloading:** Long `run_terminal` outputs are truncated cleanly in tool payloads while writing complete output to `.orchestrator/logs/terminal_*.log`, readable via `read_file`.
- **Smart Skills Path Resolution (`lapo/tools/skill_manager.py`):**
  - `list_skills` now includes `read_paths` for subdirectories so models immediately see full paths ready for `read_skill`.
  - `read_skill` now supports safe unique-filename fallback resolution inside `skills_root` (and returns explicit `candidates` if multiple files share a name).
- **Modular `lapo/tools/` Architecture:**
  - Extracted `lapo/tools/file_edit_tools.py` for mutating file operations, inline `<file>` writes, and backup/restore management.
  - Extracted `lapo/tools/vision_tools.py` for multimodal `inspect_image` handling, SHA-256 visual evidence caching, and pending attachment queueing.
  - Extracted `lapo/tools/skill_manager.py` for read-only skills browsing and chunked file reading.
- **Legacy Live Request Migration Test:** Added unit test coverage verifying legacy root `user_request.json` files are consumed and archived cleanly into `.orchestrator/requests/`.

### Changed
- **Clean Workspace Live Requests (`lapo/core/live_request_manager.py`):**
  - `publish_live_request_file` now writes `user_request.json` directly to `.orchestrator/requests/user_request.json` instead of the target workspace root.
  - `LiveRequestManager.poll_once` moves consumed requests directly to `.orchestrator/requests/readed_user_request_<timestamp>.json` (eliminating duplicate copies and keeping target repository `git status` and `worktree_fingerprint` untouched).
  - Maintained automatic fallback support for manually placed `Workspace/user_request.json` files.
- **Refactored `lapo/tools/workspace_tools.py`:** Streamlined from 1,000+ lines down to a focused ~330-line dispatcher with 100% backward-compatible method delegation.
- **Updated E2E & Live Request Tests:** Aligned `tests/test_integration_e2e.py` and `tests/test_live_requests.py` to assert clean workspace root behavior alongside `.orchestrator/requests/` archiving.

### Fixed
- **Missing Type Import:** Added missing `Tuple` import in `lapo/core/live_request_manager.py`.
- **Flaky Windows Tkinter Test Skips:** Stabilized `tests/test_v130_final_polish.py` by flushing `update_idletasks()` on teardown and adding a bounded retry helper (`_new_tk_root`) for rapid consecutive `tk.Tk()` initializations on Windows (`142 passed, 0 skipped`).

---

## [1.3.2] - Prior Release

### Highlights
- Hardened phase-mode read-only enforcement (`audit` and `verify` modes with `report_paths` allowlist and terminal mutation detection).
- Improved desktop Treeview UX (`TreeviewEnhancer` zebra striping, natural sorting, column autofit) and UTF-8 BOM-safe JSON loading.
- Added vision capability probing (`props.modalities.vision`), graceful text-only visual skip logging, and SHA-256 visual evidence reuse.