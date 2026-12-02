"""
Conservative Fingerprint-Based Verification Cache, Test Inventory Builder, and
Simple Visual Evidence Store for LAPO v1.3.1.
Cache Reuse Rules (Zero False-Pass):
- A cached PASS result is reused ONLY when:
  1) Exact command string matches
  2) Full workspace worktree_fingerprint matches (all source, tests, fixtures, configs, lockfiles)
  3) Runtime fingerprint matches (Python executable + version)
  4) Previous result genuinely passed (passed=True, exit_code=0)
- Any modification to source, tests, fixtures, or configuration invalidates the cache.
"""
from __future__ import annotations
import os
import re
import shlex
import shutil
import sys
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
from typing import Any, Dict, List, Optional
from lapo.core.worktree_inspector import IGNORED_WALK_DIRS
from lapo.models import atomic_write_json, read_json_safe, utc_now_iso
def current_runtime_fingerprint() -> str:
    vi = sys.version_info
    exe_name = Path(sys.executable).name.lower() if sys.executable else "python"
    return f"py{vi.major}.{vi.minor}.{vi.micro}:{exe_name}"

_SHELL_UNSAFE_TOKENS = ("&&", "||", ";", "|", ">", "<", "`", "$(")
_EXTERNAL_OR_INTEGRATION_MARKERS = (
    "integration",
    "e2e",
    "end_to_end",
    "end-to-end",
    "live_test",
    "live-test",
    "docker",
    "compose",
    "http://",
    "https://",
    "curl",
    "wget",
    "psql",
    "postgres",
    "mysql",
    "redis",
    "mongodb",
    "mongo",
    "kafka",
    "kubectl",
    "aws ",
    "gcloud ",
    "ssh ",
)
def is_cacheable_verification_command(
    command: str,
    *,
    allow_custom_cache: bool = False,
) -> tuple[bool, str]:
    """
    Determine whether a verification command is safe to cache by default.
    - Rejects shell chaining/redirection operators.
    - Rejects integration/e2e/external-service commands unless `allow_custom_cache=True`.
    - Allows only explicitly recognized local, reproducible runners by default.
    """
    cmd = (command or "").strip()
    if not cmd:
        return False, "empty_command"
    if any(tok in cmd for tok in _SHELL_UNSAFE_TOKENS):
        return False, "shell_operator_not_cacheable"
    low = cmd.lower()
    if not allow_custom_cache and any(m in low for m in _EXTERNAL_OR_INTEGRATION_MARKERS):
        return False, "external_or_integration_command"
    try:
        parts = shlex.split(cmd, posix=(os.name != "nt"))
    except ValueError:
        parts = cmd.split()
    if not parts:
        return False, "empty_command"
    head = Path(parts[0]).name.lower()
    if head.endswith(".exe"):
        head = head[:-4]
    rest = [p.lower() for p in parts[1:]]
    if head in ("python", "python3", "py"):
        if len(rest) >= 2 and rest[0] == "-m":
            mod = rest[1]
            if mod in ("py_compile", "unittest", "pytest", "mypy", "ruff", "flake8"):
                return True, f"python:{mod}"
        return (True, "custom_opt_in") if allow_custom_cache else (False, "unrecognized_python_command")
    if head in ("pytest", "mypy", "ruff", "flake8"):
        return True, f"runner:{head}"
    if head == "npx" and rest:
        sub = rest[0]
        if sub == "tsc" and "--noemit" in rest:
            return True, "node:tsc"
        if sub == "vitest" and "run" in rest:
            return True, "node:vitest"
        if sub == "jest":
            return True, "node:jest"
        return (True, "custom_opt_in") if allow_custom_cache else (False, "unrecognized_npx_command")
    if head == "tsc" and "--noemit" in rest:
        return True, "node:tsc"
    if head == "vitest" and "run" in rest:
        return True, "node:vitest"
    if head == "jest":
        return True, "node:jest"
    if head == "go" and rest and rest[0] in ("test", "vet"):
        return True, f"go:{rest[0]}"
    if head == "cargo" and rest and rest[0] in ("test", "check"):
        return True, f"cargo:{rest[0]}"
    if allow_custom_cache:
        return True, "custom_opt_in"
    return False, "custom_command_not_cached_by_default"
def runner_runtime_fingerprint(command: str) -> str:
    """Include both Python runtime and the relevant test runner identity in the cache key."""
    base = current_runtime_fingerprint()
    _, runner_id = is_cacheable_verification_command(command, allow_custom_cache=True)
    try:
        parts = shlex.split((command or "").strip(), posix=(os.name != "nt"))
    except ValueError:
        parts = (command or "").strip().split()
    exe_token = parts[0] if parts else ""
    resolved = shutil.which(exe_token) if exe_token else None
    exe_hint = Path(resolved).name.lower() if resolved else Path(exe_token).name.lower()
    return f"{base}|runner={runner_id}|exe={exe_hint}"
def build_model_cache_identity(
    api_base_url: str,
    model_name: str,
    *,
    revision: Optional[str] = None,
    quantization: Optional[str] = None,
) -> str:
    """
    Build a credential-free model identity string including sanitized API endpoint,
    exact model ID, and optional revision/quantization metadata.
    """
    sanitized_endpoint = ""
    raw_url = (api_base_url or "").strip()
    if raw_url:
        try:
            sp = urlsplit(raw_url)
            host = sp.hostname or ""
            port = f":{sp.port}" if sp.port else ""
            path = (sp.path or "").rstrip("/")
            if sp.scheme and host:
                sanitized_endpoint = urlunsplit((sp.scheme.lower(), f"{host.lower()}{port}", path, "", ""))
        except Exception:
            sanitized_endpoint = ""
    parts = [f"model={(model_name or '').strip()}"]
    if sanitized_endpoint:
        parts.insert(0, f"endpoint={sanitized_endpoint}")
    if revision and str(revision).strip():
        parts.append(f"rev={str(revision).strip()}")
    if quantization and str(quantization).strip():
        parts.append(f"quant={str(quantization).strip()}")
    return "|".join(parts)

def is_test_or_mock_path(rel_path: str) -> bool:
    norm = (rel_path or "").replace("\\", "/").strip().lstrip("./").lower()
    if not norm:
        return False
    parts = [p for p in norm.split("/") if p]
    fname = parts[-1]
    if any(p in ("tests", "test", "__tests__", "mocks", "__mocks__") for p in parts[:-1]):
        return True
    if fname.startswith(("test_", "mock_", "mock-")):
        return True
    if fname.endswith(("_test.py", "_test.go", ".test.ts", ".test.tsx", ".test.js", ".test.mjs", ".spec.ts", ".spec.tsx", ".spec.js", ".spec.mjs")):
        return True
    return False
def discover_test_files(workspace_root: Path, max_files: int = 80) -> List[str]:
    found: List[str] = []
    if not workspace_root.is_dir():
        return found
    for root_dir, dirnames, filenames in os.walk(workspace_root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in IGNORED_WALK_DIRS]
        for fname in sorted(filenames):
            p = Path(root_dir) / fname
            try:
                rel = p.relative_to(workspace_root).as_posix()
            except ValueError:
                continue
            if is_test_or_mock_path(rel):
                found.append(rel)
                if len(found) >= max_files:
                    return found
    return found
class VerificationCache:
    """Persists verified command results keyed by exact command + worktree_fingerprint + runtime."""
    def __init__(self, cache_path: Path) -> None:
        self.cache_path = cache_path
        self._data: Dict[str, Any] = self._load()
    def _load(self) -> Dict[str, Any]:
        raw = read_json_safe(self.cache_path, default=None)
        if isinstance(raw, dict) and isinstance(raw.get("commands"), dict):
            return raw
        return {"schema_version": 1, "commands": {}, "updated_at": utc_now_iso()}
    def _save(self) -> None:
        self._data["updated_at"] = utc_now_iso()
        try:
            atomic_write_json(self.cache_path, self._data)
        except Exception:
            pass
    def lookup_command(
        self,
        command: str,
        worktree_fingerprint: str,
        *,
        runtime_fp: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        cmd_key = (command or "").strip()
        if not cmd_key or not worktree_fingerprint:
            return None
        rt = runtime_fp or runner_runtime_fingerprint(cmd_key)
        entry = self._data.get("commands", {}).get(cmd_key)
        if not isinstance(entry, dict):
            return None
        if entry.get("status") != "passed" or entry.get("passed") is not True or int(entry.get("exit_code", -1)) != 0:
            return None
        if entry.get("worktree_fingerprint") != worktree_fingerprint:
            return None
        if entry.get("runtime_fingerprint") != rt:
            return None
        return dict(entry)
    def record_command(
        self,
        command: str,
        worktree_fingerprint: str,
        phase_id: int,
        *,
        passed: bool,
        exit_code: int,
        stdout: str = "",
        stderr: str = "",
        duration_s: float = 0.0,
        runtime_fp: Optional[str] = None,
    ) -> None:
        cmd_key = (command or "").strip()
        if not cmd_key:
            return
        commands = self._data.setdefault("commands", {})
        commands[cmd_key] = {
            "command": cmd_key,
            "status": "passed" if (passed and exit_code == 0) else "failed",
            "passed": bool(passed and exit_code == 0),
            "exit_code": int(exit_code),
            "phase_id": int(phase_id),
            "worktree_fingerprint": worktree_fingerprint,
            "runtime_fingerprint": runtime_fp or runner_runtime_fingerprint(cmd_key),
            "duration_s": round(float(duration_s), 3),
            "stdout_preview": (stdout or "")[:1500],
            "stderr_preview": (stderr or "")[:600],
            "last_verified": utc_now_iso(),
        }
        self._save()
    def list_command_entries(self, current_fingerprint: Optional[str] = None) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        rt = current_runtime_fingerprint()
        for cmd_key in sorted(self._data.get("commands", {}).keys()):
            entry = self._data["commands"][cmd_key]
            if not isinstance(entry, dict):
                continue
            item = {
                "command": cmd_key,
                "status": entry.get("status", "unknown"),
                "phase_id": entry.get("phase_id"),
                "last_verified": entry.get("last_verified"),
            }
            if current_fingerprint is not None:
                is_fresh = (
                    entry.get("status") == "passed"
                    and entry.get("worktree_fingerprint") == current_fingerprint
                    and entry.get("runtime_fingerprint") in (rt, runner_runtime_fingerprint(cmd_key))
                )
                item["cache_valid"] = is_fresh
            out.append(item)
        return out
    def build_test_inventory(
        self,
        workspace_root: Path,
        current_fingerprint: str,
        locked_files: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        locked_map: Dict[str, Dict[str, Any]] = {}
        for lf in locked_files or []:
            if isinstance(lf, dict) and lf.get("path"):
                locked_map[str(lf["path"]).replace("\\", "/")] = lf
        test_files = discover_test_files(workspace_root)
        test_entries: List[Dict[str, Any]] = []
        for rel in test_files:
            lf = locked_map.get(rel)
            test_entries.append(
                {
                    "path": rel,
                    "locked": lf is not None,
                    "owner_phase_id": lf.get("owner_phase_id") if lf else None,
                    "verification_status": lf.get("verification_status") if lf else "unlocked",
                }
            )
        return {
            "worktree_fingerprint": current_fingerprint[:16],
            "existing_test_files": test_entries,
            "verified_commands": self.list_command_entries(current_fingerprint=current_fingerprint),
        }
class VisualEvidenceStore:
    """
    Simple Visual Evidence Reuse store keyed by (Image SHA-256 + Normalized Task + Model Identity).
    Prevents redundant identical re-inspections while never returning false passes on changed
    images, different inspection tasks, or different models.
    """
    def __init__(self, store_path: Path) -> None:
        self.store_path = store_path
        self._entries: List[Dict[str, Any]] = self._load()
    def _load(self) -> List[Dict[str, Any]]:
        raw = read_json_safe(self.store_path, default=[])
        return list(raw) if isinstance(raw, list) else []
    def _save(self) -> None:
        try:
            atomic_write_json(self.store_path, self._entries)
        except Exception:
            pass
    @staticmethod
    def _normalize_task(task: str) -> str:
        return " ".join((task or "").strip().lower().split())
    def lookup(self, sha256: str, task: str, model_name: str) -> Optional[Dict[str, Any]]:
        if not sha256:
            return None
        norm_task = self._normalize_task(task)
        norm_model = (model_name or "").strip()
        for item in reversed(self._entries):
            if (
                item.get("status") == "inspected"
                and item.get("sha256") == sha256
                and self._normalize_task(str(item.get("task") or "")) == norm_task
                and str(item.get("model") or "").strip() == norm_model
            ):
                return dict(item)
        return None
    def record(
        self,
        *,
        phase_id: int,
        source: str,
        path: str,
        sha256: str,
        task: str,
        model_name: str,
        summary: str,
    ) -> Dict[str, Any]:
        norm_task = self._normalize_task(task)
        norm_model = (model_name or "").strip()
        entry = {
            "phase_id": int(phase_id),
            "source": str(source or "workspace"),
            "path": str(path or ""),
            "sha256": str(sha256 or ""),
            "task": (task or "").strip()[:300],
            "model": norm_model,
            "status": "inspected",
            "summary": " ".join((summary or "").strip().split())[:280],
            "verified_at": utc_now_iso(),
        }
        for existing in self._entries:
            if (
                existing.get("sha256") == entry["sha256"]
                and self._normalize_task(str(existing.get("task") or "")) == norm_task
                and str(existing.get("model") or "").strip() == norm_model
            ):
                existing.update(entry)
                self._save()
                return dict(existing)
        self._entries.append(entry)
        self._save()
        return entry
    def list_entries(self, limit: int = 20) -> List[Dict[str, Any]]:
        return [
            {
                "phase_id": e.get("phase_id"),
                "artifact": f"{e.get('source', 'workspace')}:{e.get('path', '')}",
                "sha256": str(e.get("sha256") or "")[:12],
                "task": e.get("task", ""),
                "model": e.get("model", ""),
                "status": e.get("status", "inspected"),
                "summary": e.get("summary", ""),
            }
            for e in self._entries[-limit:]
        ]
    def reset(self) -> None:
        self._entries = []
        self._save()