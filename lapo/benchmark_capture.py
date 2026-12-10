"""Standalone, read-only benchmark evidence capture utility for LAPO.
This module is strictly outside the core orchestration loop and never modifies
inference behavior, GPU settings, Strata configuration, or workspace files.
Example (Windows PowerShell):
    python -m lapo.benchmark_capture ^
      --output-dir .\benchmark-evidence\run_c_dflash2 ^
      --label run_c_dflash2 ^
      --model-id qwen4-35b-a3b-gsq-rco-iq3_xxs ^
      --declared-loop-mode off ^
      --declared-drafting-mode dflash2 ^
      --interval-seconds 1
Example (Linux):
    python3 -m lapo.benchmark_capture \
      --output-dir ./benchmark-evidence/run_c_dflash2 \
      --label run_c_dflash2 \
      --model-id qwen4-35b-a3b-gsq-rco-iq3_xxs \
      --declared-loop-mode off \
      --declared-drafting-mode dflash2 \
      --interval-seconds 1
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from lapo import __version__ as LAPO_VERSION
SCHEMA_VERSION = "1.0"
NVIDIA_SMI_QUERY_FIELDS = (
    "index",
    "name",
    "driver_version",
    "temperature.gpu",
    "power.draw",
    "utilization.gpu",
    "memory.used",
    "memory.total",
)
SAFE_STRATA_MODEL_KEYS = (
    "arch",
    "architecture",
    "engine_family",
    "model_source",
    "backend",
    "effort",
    "drafting",
    "qwen4_mtp_mode",
    "thinking",
    "loop",
)
USAGE_SCALAR_ALLOWLIST = (
    "active_model",
    "detected_context_capacity",
    "engine_version",
    "started_at",
    "ended_at",
    "elapsed_seconds",
    "prompt_tokens",
    "prompt_tokens_read",
    "prompt_tokens_reused",
    "completion_tokens",
    "reasoning_tokens",
    "reasoning_tokens_estimated",
    "reasoning_included_in_completion",
    "total_tokens",
    "request_count",
    "tool_call_count",
    "inline_files_written",
    "compaction_count",
    "retry_count",
    "error_count",
    "thought_watchdog_triggers",
    "history_chars_compacted",
)
COMPONENT_VERSION_ALLOWLIST = (
    "app",
    "control",
    "engine",
    "service",
    "engine_family",
    "engine_version_source",
)
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
def _parse_optional_float(raw: str) -> Optional[float]:
    cleaned = (raw or "").strip()
    if not cleaned or cleaned.lower() in ("n/a", "[n/a]", "[not supported]", "not supported", "none", "null"):
        return None
    try:
        val = float(cleaned)
        return val if math.isfinite(val) else None
    except ValueError:
        return None
def _parse_optional_int(raw: str) -> Optional[int]:
    fv = _parse_optional_float(raw)
    if fv is None:
        return None
    return int(round(fv))
def parse_nvidia_smi_csv(stdout: str, sampled_at: Optional[str] = None) -> List[Dict[str, Any]]:
    """Parse `nvidia-smi --query-gpu=... --format=csv,noheader,nounits` output safely."""
    ts = sampled_at or utc_now_iso()
    rows: List[Dict[str, Any]] = []
    if not stdout or not stdout.strip():
        return rows
    reader = csv.reader(io.StringIO(stdout.strip()))
    for row in reader:
        if not row or len(row) < len(NVIDIA_SMI_QUERY_FIELDS):
            continue
        idx = _parse_optional_int(row[0])
        name = row[1].strip() or None
        driver = row[2].strip()
        if not driver or driver.lower() in ("n/a", "[n/a]"):
            driver_val: Optional[str] = None
        else:
            driver_val = driver
        rows.append(
            {
                "timestamp": ts,
                "gpu_index": idx,
                "gpu_name": name,
                "driver_version": driver_val,
                "temperature_c": _parse_optional_float(row[3]),
                "power_draw_w": _parse_optional_float(row[4]),
                "utilization_pct": _parse_optional_float(row[5]),
                "vram_used_mib": _parse_optional_float(row[6]),
                "vram_total_mib": _parse_optional_float(row[7]),
            }
        )
    return rows
def sample_nvidia_smi(timeout_s: float = 5.0) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Run a single read-only `nvidia-smi` sample with `shell=False` and bounded timeout."""
    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi:
        return [], "nvidia_smi_not_found"
    cmd = [
        nvsmi,
        f"--query-gpu={','.join(NVIDIA_SMI_QUERY_FIELDS)}",
        "--format=csv,noheader,nounits",
    ]
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return [], "nvidia_smi_not_found"
    except subprocess.TimeoutExpired:
        return [], "nvidia_smi_timeout"
    except Exception:
        return [], "nvidia_smi_error"
    if proc.returncode != 0:
        return [], f"nvidia_smi_exit_{proc.returncode}"
    parsed = parse_nvidia_smi_csv(proc.stdout or "")
    if not parsed:
        return [], "nvidia_smi_empty_output"
    return parsed, None
def summarize_hardware_samples(
    samples: Sequence[Dict[str, Any]],
    *,
    interval_seconds: float,
    unavailable_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute explicitly named sampled statistics (never claiming uncaptured absolute peaks)."""
    if not samples:
        return {
            "status": "unavailable",
            "reason": unavailable_reason or "no_samples_captured",
            "source": "nvidia-smi",
            "sampling_interval_seconds": interval_seconds,
            "sample_count": 0,
            "gpus": [],
            "max_sampled_gpu_temp_c": None,
            "max_sampled_gpu_power_w": None,
            "avg_sampled_gpu_util_pct": None,
            "max_sampled_vram_used_mib": None,
        }
    by_gpu: Dict[str, List[Dict[str, Any]]] = {}
    for s in samples:
        key = str(s.get("gpu_index") if s.get("gpu_index") is not None else "unknown")
        by_gpu.setdefault(key, []).append(s)
    def _max_opt(vals: List[Optional[float]]) -> Optional[float]:
        nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
        return round(max(nums), 2) if nums else None
    def _avg_opt(vals: List[Optional[float]]) -> Optional[float]:
        nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
        return round(sum(nums) / len(nums), 2) if nums else None
    gpu_summaries: List[Dict[str, Any]] = []
    for gpu_key in sorted(by_gpu.keys(), key=lambda x: (0, int(x)) if x.isdigit() else (1, x)):
        g_rows = by_gpu[gpu_key]
        first = g_rows[0]
        gpu_summaries.append(
            {
                "gpu_index": first.get("gpu_index"),
                "gpu_name": first.get("gpu_name"),
                "driver_version": first.get("driver_version"),
                "sample_count": len(g_rows),
                "max_sampled_gpu_temp_c": _max_opt([r.get("temperature_c") for r in g_rows]),
                "avg_sampled_gpu_temp_c": _avg_opt([r.get("temperature_c") for r in g_rows]),
                "max_sampled_gpu_power_w": _max_opt([r.get("power_draw_w") for r in g_rows]),
                "avg_sampled_gpu_power_w": _avg_opt([r.get("power_draw_w") for r in g_rows]),
                "avg_sampled_gpu_util_pct": _avg_opt([r.get("utilization_pct") for r in g_rows]),
                "max_sampled_gpu_util_pct": _max_opt([r.get("utilization_pct") for r in g_rows]),
                "max_sampled_vram_used_mib": _max_opt([r.get("vram_used_mib") for r in g_rows]),
                "vram_total_mib": _max_opt([r.get("vram_total_mib") for r in g_rows]),
            }
        )
    all_temps = [s.get("temperature_c") for s in samples]
    all_power = [s.get("power_draw_w") for s in samples]
    all_util = [s.get("utilization_pct") for s in samples]
    all_vram = [s.get("vram_used_mib") for s in samples]
    unique_timestamps = {s.get("timestamp") for s in samples if s.get("timestamp")}
    return {
        "status": "available",
        "reason": None,
        "source": "nvidia-smi",
        "sampling_interval_seconds": interval_seconds,
        "sample_count": len(unique_timestamps) or len(samples),
        "total_gpu_rows": len(samples),
        "gpus": gpu_summaries,
        "max_sampled_gpu_temp_c": _max_opt(all_temps),
        "max_sampled_gpu_power_w": _max_opt(all_power),
        "avg_sampled_gpu_util_pct": _avg_opt(all_util),
        "max_sampled_vram_used_mib": _max_opt(all_vram),
        "note": "Values are sampled maxima/averages at the recorded interval, not continuous absolute hardware peaks.",
    }
def parse_strata_version_output(text: str) -> Dict[str, Optional[str]]:
    versions: Dict[str, Optional[str]] = {"app": None, "control": None}
    out = (text or "").strip()
    if not out:
        return versions
    m_app = re.search(r"strata\s+([0-9]+\.[0-9]+\.[0-9A-Za-z._-]+)", out, re.IGNORECASE)
    if m_app:
        versions["app"] = m_app.group(1)
    m_ctrl = re.search(r"(?:build|control)\s+([0-9]+\.[0-9]+\.[0-9A-Za-z._-]+)", out, re.IGNORECASE)
    if m_ctrl:
        versions["control"] = m_ctrl.group(1)
    return versions
def parse_strata_engines_output(text: str) -> Dict[str, Dict[str, Any]]:
    engines: Dict[str, Dict[str, Any]] = {}
    if not text:
        return engines
    current_section: Optional[str] = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("`") or stripped.lower().startswith("engines on this computer"):
            continue
        if not raw_line.startswith((" ", "\t")):
            current_section = stripped.lower()
            continue
        if not current_section:
            continue
        m = re.match(r"^([0-9]+\.[0-9]+\.[0-9A-Za-z._-]+)\s+(.+)$", stripped)
        if not m:
            continue
        ver = m.group(1)
        rest = m.group(2)
        in_use = "in use" in rest.lower()
        backend = None
        for bk in ("cuda", "hip", "rocm", "metal", "sycl"):
            if bk in rest.lower():
                backend = "hip" if bk == "rocm" else bk
                break
        entry = {"version": ver, "backend": backend, "in_use": in_use}
        if in_use or current_section not in engines:
            engines[current_section] = entry
    return engines
def parse_strata_model_inspect_output(text: str, model_id: str) -> Dict[str, Any]:
    """Extract only allowlisted safe fields from `strata models inspect` (never persists file paths)."""
    safe: Dict[str, Any] = {}
    if not text:
        return safe
    cfg_path_str: Optional[str] = None
    key_map = {
        "architecture": "architecture",
        "arch": "arch",
        "engine family": "engine_family",
        "engine_family": "engine_family",
        "source": "model_source",
        "model_source": "model_source",
        "backend": "backend",
        "drafting": "drafting",
        "thinking": "thinking",
        "effort": "effort",
        "loop": "loop",
    }
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9 _-]+?)\s*:\s*(.+?)\s*$", line)
        if not m:
            continue
        raw_k = m.group(1).strip().lower()
        raw_v = m.group(2).strip()
        if raw_k == "config":
            cfg_path_str = raw_v
            continue
        if raw_k in key_map and raw_v:
            safe[key_map[raw_k]] = raw_v
    # Optional read-only inspection of the referenced model config JSON for allowlisted fields ONLY
    # (never stores cfg_path_str or non-allowlisted fields).
    if cfg_path_str:
        try:
            cfg_path = Path(cfg_path_str)
            if cfg_path.is_file():
                raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                if isinstance(raw_cfg, dict) and str(raw_cfg.get("model_name") or "").strip() == model_id:
                    for k in SAFE_STRATA_MODEL_KEYS:
                        val = raw_cfg.get(k)
                        if isinstance(val, bool):
                            safe[k] = val
                        elif isinstance(val, str) and val.strip():
                            safe[k] = val.strip()
        except Exception:
            pass
    return safe
def _run_readonly_cmd(args: Sequence[str], timeout_s: float = 6.0) -> Tuple[Optional[str], Optional[str]]:
    try:
        proc = subprocess.run(
            list(args),
            shell=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return None, "command_not_found"
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except Exception:
        return None, "exec_error"
    if proc.returncode != 0:
        return None, f"exit_{proc.returncode}"
    return (proc.stdout or proc.stderr or ""), None
def capture_strata_metadata(model_id: Optional[str] = None, timeout_s: float = 6.0) -> Dict[str, Any]:
    """Capture sanitized read-only Strata CLI metadata (never starts/stops/modifies Strata)."""
    ts = utc_now_iso()
    strata_bin = shutil.which("strata")
    if not strata_bin:
        return {
            "captured_at": ts,
            "status": "unavailable",
            "reason": "strata_cli_not_found",
            "versions": {"app": None, "control": None},
            "engines": {},
            "selected_model": None,
        }
    ver_out, ver_err = _run_readonly_cmd([strata_bin, "--version"], timeout_s=timeout_s)
    eng_out, eng_err = _run_readonly_cmd([strata_bin, "components", "engines"], timeout_s=timeout_s)
    versions = parse_strata_version_output(ver_out or "") if ver_out else {"app": None, "control": None}
    engines = parse_strata_engines_output(eng_out or "") if eng_out else {}
    model_meta: Optional[Dict[str, Any]] = None
    model_err: Optional[str] = None
    if model_id:
        m_out, model_err = _run_readonly_cmd([strata_bin, "models", "inspect", str(model_id)], timeout_s=timeout_s)
        if m_out:
            parsed_m = parse_strata_model_inspect_output(m_out, str(model_id))
            model_meta = {"model_id": str(model_id), **parsed_m} if parsed_m else {"model_id": str(model_id)}
    any_ok = bool(versions.get("app") or versions.get("control") or engines or model_meta)
    return {
        "captured_at": ts,
        "status": "available" if any_ok else "unavailable",
        "reason": None if any_ok else (ver_err or eng_err or model_err or "no_parseable_output"),
        "versions": versions,
        "engines": engines,
        "selected_model": model_meta,
    }
def sanitize_usage_json(raw: Any) -> Optional[Dict[str, Any]]:
    """Copy strictly allowlisted non-sensitive fields from a finished LAPO `usage.json`."""
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {"lapo_version": LAPO_VERSION}
    for k in USAGE_SCALAR_ALLOWLIST:
        if k in raw:
            out[k] = raw.get(k)
    cv = raw.get("component_versions")
    if isinstance(cv, dict):
        out["component_versions"] = {
            k: cv.get(k) for k in COMPONENT_VERSION_ALLOWLIST if k in cv
        }
    else:
        out["component_versions"] = None
    mf = raw.get("strata_metrics_fetch")
    if isinstance(mf, dict):
        out["strata_metrics_fetch"] = {
            k: mf.get(k)
            for k in ("status", "reason", "content_type", "http_status", "endpoint", "checked_at")
            if k in mf
        }
    else:
        out["strata_metrics_fetch"] = None
    phases_raw = raw.get("phase_engine_telemetry")
    if isinstance(phases_raw, list):
        clean_phases: List[Dict[str, Any]] = []
        for item in phases_raw:
            if not isinstance(item, dict):
                continue
            clean_phases.append(
                {
                    "phase_id": item.get("phase_id"),
                    "phase_name": item.get("phase_name"),
                    "phase_status": item.get("phase_status"),
                    "started_at": item.get("started_at"),
                    "ended_at": item.get("ended_at"),
                    "telemetry_status": item.get("telemetry_status"),
                }
            )
        out["phases"] = clean_phases
    else:
        out["phases"] = []
    return out
def extract_observed_runtime_mode(usage_raw: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str], str]:
    """Return `(observed_runtime_mode, observation_source, observation_status)` strictly from authoritative runtime data."""
    if isinstance(usage_raw, dict):
        norm_end = usage_raw.get("normalized_metrics_end")
        if isinstance(norm_end, dict) and isinstance(norm_end.get("engine"), dict):
            eng = norm_end["engine"]
            obs = {}
            for k in ("drafting", "drafter", "loop", "loop_enabled", "loop_passes"):
                if k in eng and eng[k] is not None:
                    obs[k] = eng[k]
            if obs:
                return obs, "usage.normalized_metrics_end.engine", "observed"
        mf = usage_raw.get("strata_metrics_fetch")
        if isinstance(mf, dict) and mf.get("status") == "unavailable":
            return None, f"strata_metrics_fetch:{mf.get('reason') or 'unavailable'}", "unavailable"
    return None, None, "unavailable"
def compute_artifact_hashes(artifact_paths: Sequence[Path], base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Compute SHA-256 hashes and byte sizes for delivered benchmark files without leaking absolute paths."""
    records: List[Dict[str, Any]] = []
    for raw_p in artifact_paths:
        p = Path(raw_p)
        if base_dir is not None:
            try:
                rel_name = p.resolve().relative_to(base_dir.resolve()).as_posix()
            except Exception:
                rel_name = p.name
        else:
            rel_name = p.name
        if not p.is_file():
            records.append(
                {
                    "file": rel_name,
                    "status": "missing",
                    "size_bytes": None,
                    "sha256": None,
                }
            )
            continue
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        records.append(
            {
                "file": rel_name,
                "status": "ok",
                "size_bytes": p.stat().st_size,
                "sha256": h.hexdigest(),
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "computed_at": utc_now_iso(),
        "artifacts": records,
    }
def _load_existing_samples(jsonl_path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not jsonl_path.is_file():
        return rows
    for line in jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows
def build_evidence_manifest(
    *,
    label: str,
    model_id: Optional[str],
    declared_loop_mode: Optional[str],
    declared_drafting_mode: Optional[str],
    interval_seconds: float,
    started_at: str,
    ended_at: str,
    hardware_summary: Dict[str, Any],
    strata_before: Optional[Dict[str, Any]],
    strata_after: Optional[Dict[str, Any]],
    usage_raw: Optional[Dict[str, Any]],
    artifact_hashes: Dict[str, Any],
) -> Dict[str, Any]:
    observed_mode, obs_source, obs_status = extract_observed_runtime_mode(usage_raw)
    return {
        "schema_version": SCHEMA_VERSION,
        "lapo_version": LAPO_VERSION,
        "label": label,
        "model_id": model_id,
        "capture_started_at": started_at,
        "capture_ended_at": ended_at,
        "host_os": platform.system(),
        "operator_declared_mode": {
            "loop_mode": declared_loop_mode,
            "drafting_mode": declared_drafting_mode,
        },
        "observed_runtime_mode": observed_mode,
        "observation_source": obs_source,
        "observation_status": obs_status,
        "hardware_sampling": hardware_summary,
        "strata_metadata": {
            "before_status": strata_before.get("status") if isinstance(strata_before, dict) else "unavailable",
            "after_status": strata_after.get("status") if isinstance(strata_after, dict) else "unavailable",
            "versions": (strata_after or strata_before or {}).get("versions") if isinstance(strata_after or strata_before, dict) else None,
            "engines": (strata_after or strata_before or {}).get("engines") if isinstance(strata_after or strata_before, dict) else None,
            "selected_model": (strata_after or strata_before or {}).get("selected_model") if isinstance(strata_after or strata_before, dict) else None,
        },
        "lapo_run": sanitize_usage_json(usage_raw) if usage_raw is not None else None,
        "artifact_hashes": artifact_hashes.get("artifacts", []),
    }
def run_capture_session(
    *,
    output_dir: Path,
    label: str,
    model_id: Optional[str] = None,
    declared_loop_mode: Optional[str] = None,
    declared_drafting_mode: Optional[str] = None,
    interval_seconds: float = 1.0,
    max_samples: Optional[int] = None,
    usage_json_path: Optional[Path] = None,
    artifact_paths: Sequence[Path] = (),
    finalize_only: bool = False,
) -> Dict[str, Any]:
    """Execute or finalize a read-only benchmark evidence capture session."""
    if interval_seconds <= 0 or not math.isfinite(interval_seconds):
        raise ValueError("interval_seconds must be a finite number > 0.")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    samples_path = out_dir / "hardware_samples.jsonl"
    before_path = out_dir / "strata_before.json"
    after_path = out_dir / "strata_after.json"
    hashes_path = out_dir / "artifact_hashes.json"
    manifest_path = out_dir / "benchmark_evidence.json"
    started_at = utc_now_iso()
    all_samples: List[Dict[str, Any]] = []
    unavailable_reason: Optional[str] = None
    if finalize_only:
        all_samples = _load_existing_samples(samples_path)
        strata_before = json.loads(before_path.read_text(encoding="utf-8")) if before_path.is_file() else None
        strata_after = json.loads(after_path.read_text(encoding="utf-8")) if after_path.is_file() else capture_strata_metadata(model_id=model_id)
        if not after_path.is_file():
            _atomic_write_json(after_path, strata_after)
        if manifest_path.is_file():
            try:
                prev = json.loads(manifest_path.read_text(encoding="utf-8"))
                started_at = str(prev.get("capture_started_at") or started_at)
                if not all_samples:
                    unavailable_reason = (prev.get("hardware_sampling") or {}).get("reason")
            except Exception:
                pass
    else:
        strata_before = capture_strata_metadata(model_id=model_id)
        _atomic_write_json(before_path, strata_before)
        stop_requested = False
        def _handle_signal(_signum, _frame):
            nonlocal stop_requested
            stop_requested = True
        prev_sigterm = None
        try:
            prev_sigterm = signal.signal(signal.SIGTERM, _handle_signal)
        except (ValueError, AttributeError):
            prev_sigterm = None
        count = 0
        try:
            with samples_path.open("a", encoding="utf-8") as fh:
                while not stop_requested:
                    if max_samples is not None and count >= max_samples:
                        break
                    rows, err = sample_nvidia_smi()
                    if err is not None:
                        unavailable_reason = err
                        if err == "nvidia_smi_not_found":
                            break
                    else:
                        for r in rows:
                            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                            all_samples.append(r)
                        fh.flush()
                    count += 1
                    if max_samples is not None and count >= max_samples:
                        break
                    time.sleep(interval_seconds)
        except KeyboardInterrupt:
            pass
        finally:
            if prev_sigterm is not None:
                try:
                    signal.signal(signal.SIGTERM, prev_sigterm)
                except (ValueError, AttributeError):
                    pass
        strata_after = capture_strata_metadata(model_id=model_id)
        _atomic_write_json(after_path, strata_after)
    usage_raw: Optional[Dict[str, Any]] = None
    if usage_json_path is not None and Path(usage_json_path).is_file():
        loaded_u = json.loads(Path(usage_json_path).read_text(encoding="utf-8"))
        if isinstance(loaded_u, dict):
            usage_raw = loaded_u
    hw_summary = summarize_hardware_samples(
        all_samples,
        interval_seconds=interval_seconds,
        unavailable_reason=unavailable_reason,
    )
    hashes_doc = compute_artifact_hashes(artifact_paths, base_dir=out_dir)
    _atomic_write_json(hashes_path, hashes_doc)
    ended_at = utc_now_iso()
    manifest = build_evidence_manifest(
        label=label,
        model_id=model_id,
        declared_loop_mode=declared_loop_mode,
        declared_drafting_mode=declared_drafting_mode,
        interval_seconds=interval_seconds,
        started_at=started_at,
        ended_at=ended_at,
        hardware_summary=hw_summary,
        strata_before=strata_before,
        strata_after=strata_after,
        usage_raw=usage_raw,
        artifact_hashes=hashes_doc,
    )
    _atomic_write_json(manifest_path, manifest)
    return manifest
def build_capture_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m lapo.benchmark_capture",
        description="Read-only benchmark hardware & Strata metadata evidence capture utility.",
    )
    p.add_argument("--output-dir", required=True, help="Directory to write benchmark evidence files")
    p.add_argument("--label", required=True, help="Benchmark run label (e.g. run_b_loop2step)")
    p.add_argument("--model-id", default=None, help="Exact model ID being benchmarked")
    p.add_argument("--declared-loop-mode", default=None, help="Operator-declared loop mode (not proof of runtime observation)")
    p.add_argument("--declared-drafting-mode", default=None, help="Operator-declared drafting mode (not proof of runtime observation)")
    p.add_argument("--interval-seconds", type=float, default=1.0, help="Hardware sampling interval in seconds (default: 1.0)")
    p.add_argument("--max-samples", type=int, default=None, help="Optional maximum number of polling ticks (default: run until Ctrl+C)")
    p.add_argument("--usage-json", default=None, help="Optional finished .orchestrator/usage.json path to join allowlisted run fields")
    p.add_argument("--artifact", action="append", default=[], help="Delivered benchmark artifact path to SHA-256 hash (repeatable)")
    p.add_argument("--finalize-only", action="store_true", help="Skip live sampling and finalize manifest from existing samples + usage.json/artifacts")
    return p
def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_capture_parser()
    args = parser.parse_args(argv)
    manifest = run_capture_session(
        output_dir=Path(args.output_dir),
        label=args.label,
        model_id=args.model_id,
        declared_loop_mode=args.declared_loop_mode,
        declared_drafting_mode=args.declared_drafting_mode,
        interval_seconds=args.interval_seconds,
        max_samples=args.max_samples,
        usage_json_path=Path(args.usage_json) if args.usage_json else None,
        artifact_paths=[Path(a) for a in (args.artifact or [])],
        finalize_only=bool(args.finalize_only),
    )
    hw = manifest.get("hardware_sampling") or {}
    print(
        f"[BENCHMARK EVIDENCE] Saved {Path(args.output_dir) / 'benchmark_evidence.json'} "
        f"(hardware={hw.get('status')}, samples={hw.get('sample_count')}, "
        f"observation_status={manifest.get('observation_status')})"
    )
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
