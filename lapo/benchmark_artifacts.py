"""Deterministic, read-only benchmark artifact validator for LAPO.
Validates published benchmark run directories or standalone HTML deliverables
without executing PowerShell scripts, generated project code, or untrusted commands.
Example:
    python -m lapo.benchmark_artifacts validate --run-dir examples/qwen4-strata-benchmark/run_c_dflash2
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse
REQUIRED_USAGE_KEYS = (
    "active_model",
    "started_at",
    "ended_at",
    "elapsed_seconds",
    "prompt_tokens",
    "completion_tokens",
    "request_count",
)
def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
def _extract_importmap_blocks(html_text: str) -> List[str]:
    return re.findall(
        r"<script\b[^>]*\btype\s*=\s*[\"']importmap[\"'][^>]*>(.*?)</script>",
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
def _extract_module_scripts(html_text: str) -> List[Dict[str, Optional[str]]]:
    matches = re.finditer(
        r"<script\b([^>]*\btype\s*=\s*[\"']module[\"'][^>]*)>(.*?)</script>",
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    scripts: List[Dict[str, Optional[str]]] = []
    for m in matches:
        attrs = m.group(1) or ""
        body = m.group(2) or ""
        src_m = re.search(r"\bsrc\s*=\s*[\"']([^\"']+)[\"']", attrs, flags=re.IGNORECASE)
        scripts.append({"src": src_m.group(1).strip() if src_m else None, "body": body})
    return scripts
def _classify_references(html_text: str, importmap_obj: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    external: set[str] = set()
    local_refs: set[str] = set()
    if isinstance(importmap_obj, dict) and isinstance(importmap_obj.get("imports"), dict):
        for val in importmap_obj["imports"].values():
            if isinstance(val, str):
                v = val.strip()
                if v.startswith(("http://", "https://")):
                    external.add(v)
                elif v and not v.startswith(("data:", "blob:", "#")):
                    local_refs.add(v)
    for attr_val in re.findall(r"\b(?:src|href)\s*=\s*[\"']([^\"']+)[\"']", html_text, flags=re.IGNORECASE):
        v = attr_val.strip()
        if not v or v.startswith(("#", "data:", "blob:", "javascript:", "mailto:")):
            continue
        parsed = urlparse(v)
        if parsed.scheme in ("http", "https"):
            external.add(v)
        elif not parsed.scheme:
            local_refs.add(v.split("?", 1)[0].split("#", 1)[0])
    return {
        "external_dependencies": sorted(external),
        "local_references": sorted(r for r in local_refs if r),
    }
def _check_js_syntax_with_node(module_code: str, timeout_s: float = 10.0) -> Dict[str, Any]:
    """Optional syntax-only check via `node --check` (NOT a browser/WebGL runtime test)."""
    node_bin = shutil.which("node")
    if not node_bin:
        return {
            "status": "missing_evidence",
            "check_type": "js_syntax_check_only",
            "reason": "node_not_found",
            "detail": "Node.js not found; syntax check skipped (note: even when present, node --check is syntax-only and not a browser/WebGL runtime test).",
        }
    with tempfile.TemporaryDirectory() as tmp:
        mjs = Path(tmp) / "extracted_module.mjs"
        mjs.write_text(module_code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [node_bin, "--check", str(mjs)],
                shell=False,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "failed",
                "check_type": "js_syntax_check_only",
                "reason": "node_check_timeout",
                "detail": f"node --check exceeded {timeout_s}s timeout.",
            }
        except Exception as exc:
            return {
                "status": "failed",
                "check_type": "js_syntax_check_only",
                "reason": "node_check_error",
                "detail": str(exc)[:200],
            }
        if proc.returncode == 0:
            return {
                "status": "passed",
                "check_type": "js_syntax_check_only",
                "reason": "ok",
                "detail": "node --check passed (syntax-only check; does not verify browser/WebGL runtime).",
            }
        err_preview = (proc.stderr or proc.stdout or "").strip().splitlines()[:3]
        return {
            "status": "failed",
            "check_type": "js_syntax_check_only",
            "reason": f"node_check_exit_{proc.returncode}",
            "detail": " | ".join(err_preview)[:300],
        }
def validate_benchmark_run(
    *,
    run_dir: Optional[Path] = None,
    html_file: Optional[Path] = None,
    skip_usage: bool = False,
    expected_phases: Optional[int] = None,
    check_js_syntax: bool = False,
    cited_files: Sequence[str] = (),
) -> Dict[str, Any]:
    """Validate a benchmark run directory or standalone HTML file without executing untrusted code."""
    checks_passed: List[str] = []
    checks_failed: List[str] = []
    missing_evidence: List[str] = []
    base_dir = Path(run_dir).resolve() if run_dir is not None else (Path(html_file).resolve().parent if html_file is not None else Path(".").resolve())
    # 1. Validate usage.json (unless --skip-usage for mid-run Phase 9 standalone HTML verification)
    usage_summary: Optional[Dict[str, Any]] = None
    if not skip_usage:
        usage_path = base_dir / "usage.json"
        if not usage_path.is_file():
            checks_failed.append("usage.json is missing.")
        else:
            try:
                usage_obj = json.loads(usage_path.read_text(encoding="utf-8"))
                if not isinstance(usage_obj, dict):
                    checks_failed.append("usage.json root is not a JSON object.")
                    usage_obj = None
            except Exception as exc:
                checks_failed.append(f"usage.json failed to parse as JSON: {exc}")
                usage_obj = None
            if isinstance(usage_obj, dict):
                missing_keys = [k for k in REQUIRED_USAGE_KEYS if k not in usage_obj or usage_obj.get(k) is None]
                if missing_keys:
                    checks_failed.append(f"usage.json missing required fields: {', '.join(missing_keys)}")
                else:
                    checks_passed.append("usage.json parsed with required run metadata.")
                phase_tels = usage_obj.get("phase_engine_telemetry")
                phase_count = len(phase_tels) if isinstance(phase_tels, list) else 0
                completed_count = (
                    sum(1 for p in phase_tels if isinstance(p, dict) and p.get("phase_status") == "completed")
                    if isinstance(phase_tels, list)
                    else 0
                )
                non_completed = [
                    p.get("phase_name") or p.get("phase_id")
                    for p in (phase_tels if isinstance(phase_tels, list) else [])
                    if isinstance(p, dict) and p.get("phase_status") != "completed"
                ]
                if expected_phases is not None:
                    if phase_count != expected_phases:
                        checks_failed.append(f"Expected {expected_phases} phases in usage.json, found {phase_count}.")
                    else:
                        checks_passed.append(f"Phase count matches expected ({phase_count}).")
                if non_completed:
                    checks_failed.append(f"Non-completed phases in usage.json: {non_completed}")
                elif phase_count > 0:
                    checks_passed.append(f"All {completed_count}/{phase_count} phases recorded status='completed'.")
                else:
                    missing_evidence.append("No phase_engine_telemetry entries found in usage.json.")
                if usage_obj.get("strata_telemetry_delta") is None:
                    missing_evidence.append("Strata /metrics telemetry delta is unavailable in usage.json.")
                if usage_obj.get("system_hardware_snapshot") is None:
                    missing_evidence.append("System hardware snapshot is unavailable in usage.json.")
                elapsed = usage_obj.get("elapsed_seconds")
                comp_toks = usage_obj.get("completion_tokens")
                e2e_tok_s = (
                    round(float(comp_toks) / float(elapsed), 2)
                    if isinstance(elapsed, (int, float)) and elapsed > 0 and isinstance(comp_toks, (int, float))
                    else None
                )
                usage_summary = {
                    "active_model": usage_obj.get("active_model"),
                    "engine_version": usage_obj.get("engine_version"),
                    "elapsed_seconds": elapsed,
                    "completion_tokens": comp_toks,
                    "end_to_end_completion_tok_s": e2e_tok_s,
                    "phase_count": phase_count,
                    "completed_phases": completed_count,
                }
    # 2. Locate and validate HTML artifact
    resolved_html: Optional[Path] = None
    if html_file is not None:
        cand = Path(html_file)
        resolved_html = cand if cand.is_absolute() else (base_dir / cand if not cand.exists() else cand.resolve())
        if not resolved_html.is_file():
            checks_failed.append(f"Specified HTML artifact not found: {html_file}")
            resolved_html = None
    else:
        htmls = sorted(base_dir.glob("*.html"))
        if not htmls:
            checks_failed.append("No standalone .html deliverable found in run directory.")
        else:
            preferred = [h for h in htmls if "flower" in h.name.lower()] or htmls
            resolved_html = preferred[0]
    html_report: Dict[str, Any] = {
        "file": resolved_html.name if resolved_html else None,
        "size_bytes": None,
        "sha256": None,
        "external_dependencies": [],
        "local_references": [],
        "offline_self_contained": None,
        "js_syntax_check": None,
    }
    if resolved_html is not None:
        html_bytes = resolved_html.read_bytes()
        html_text = html_bytes.decode("utf-8", errors="replace")
        actual_sha = _sha256_file(resolved_html)
        html_report["size_bytes"] = len(html_bytes)
        html_report["sha256"] = actual_sha
        checks_passed.append(f"HTML artifact present ({resolved_html.name}, {len(html_bytes)} bytes).")
        low = html_text.lower()
        shell_ok = all(tag in low for tag in ("<!doctype html>", "<html", "<head", "<body", "</html>"))
        if shell_ok:
            checks_passed.append("HTML document shell valid (<!DOCTYPE html>, <html>, <head>, <body>).")
        else:
            checks_failed.append("HTML document shell is incomplete.")
        importmaps = _extract_importmap_blocks(html_text)
        importmap_obj: Optional[Dict[str, Any]] = None
        if not importmaps:
            checks_failed.append("Missing <script type=\"importmap\"> block in HTML.")
        else:
            try:
                parsed_im = json.loads(importmaps[0].strip())
                if isinstance(parsed_im, dict) and isinstance(parsed_im.get("imports"), dict) and parsed_im["imports"]:
                    importmap_obj = parsed_im
                    checks_passed.append("HTML importmap parses as valid JSON with non-empty 'imports'.")
                else:
                    checks_failed.append("HTML importmap JSON does not contain a non-empty 'imports' object.")
            except json.JSONDecodeError as exc:
                checks_failed.append(f"HTML importmap failed to parse as JSON: {exc}")
        modules = _extract_module_scripts(html_text)
        inline_modules = [m for m in modules if not m["src"] and (m["body"] or "").strip()]
        if not modules:
            checks_failed.append("Missing <script type=\"module\"> block in HTML.")
        elif not inline_modules:
            checks_failed.append("Expected non-empty inline <script type=\"module\"> in standalone HTML.")
        else:
            checks_passed.append(f"Inline ES module script present ({len(inline_modules)} block(s)).")
        refs = _classify_references(html_text, importmap_obj)
        html_report["external_dependencies"] = refs["external_dependencies"]
        html_report["local_references"] = refs["local_references"]
        html_report["offline_self_contained"] = len(refs["external_dependencies"]) == 0
        missing_locals = [r for r in refs["local_references"] if not (resolved_html.parent / r).exists()]
        if missing_locals:
            checks_failed.append(f"Missing local referenced assets: {missing_locals}")
        elif refs["local_references"]:
            checks_passed.append(f"All {len(refs['local_references'])} local referenced assets exist.")
        if check_js_syntax and inline_modules:
            js_res = _check_js_syntax_with_node("\n\n".join(m["body"] or "" for m in inline_modules))
            html_report["js_syntax_check"] = js_res
            if js_res["status"] == "passed":
                checks_passed.append("Optional Node.js syntax check passed (syntax-only; not browser/WebGL verified).")
            elif js_res["status"] == "failed":
                checks_failed.append(f"Optional Node.js syntax check failed: {js_res['detail']}")
            else:
                missing_evidence.append(js_res["detail"])
        # 3. Verify SHA-256 against artifact_hashes.json or benchmark_evidence.json if present
        expected_sha: Optional[str] = None
        manifest_source: Optional[str] = None
        for cand_name in ("artifact_hashes.json", "benchmark_evidence.json"):
            cand_p = base_dir / cand_name
            if not cand_p.is_file():
                continue
            try:
                doc = json.loads(cand_p.read_text(encoding="utf-8"))
                entries = doc.get("artifacts") if cand_name == "artifact_hashes.json" else doc.get("artifact_hashes")
                if isinstance(entries, list):
                    for item in entries:
                        if isinstance(item, dict) and Path(str(item.get("file") or "")).name == resolved_html.name:
                            if item.get("sha256"):
                                expected_sha = str(item["sha256"]).strip().lower()
                                manifest_source = cand_name
                                break
            except Exception as exc:
                checks_failed.append(f"Failed to parse {cand_name}: {exc}")
            if expected_sha:
                break
        if expected_sha is not None:
            if actual_sha.lower() == expected_sha:
                checks_passed.append(f"SHA-256 matches {manifest_source} ({actual_sha[:16]}...).")
            else:
                checks_failed.append(
                    f"SHA-256 mismatch against {manifest_source}: expected {expected_sha}, got {actual_sha}."
                )
        elif not skip_usage:
            missing_evidence.append("No artifact_hashes.json or benchmark_evidence.json SHA-256 manifest found in run directory.")
    # 4. Check benchmark_evidence.json hardware evidence presence (for full run directory validation)
    if not skip_usage:
        ev_path = base_dir / "benchmark_evidence.json"
        if not ev_path.is_file():
            missing_evidence.append("No benchmark_evidence.json capture manifest present (external hardware/Strata evidence not captured).")
        else:
            try:
                ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
                hw = ev_doc.get("hardware_sampling") if isinstance(ev_doc, dict) else None
                if isinstance(hw, dict) and hw.get("status") == "available" and (hw.get("sample_count") or 0) > 0:
                    checks_passed.append(f"External hardware evidence present ({hw.get('sample_count')} samples).")
                else:
                    missing_evidence.append("Hardware sampling in benchmark_evidence.json is unavailable.")
            except Exception as exc:
                checks_failed.append(f"benchmark_evidence.json failed to parse: {exc}")
    # 5. Verify any explicitly cited files exist (e.g. test scripts cited in docs)
    for cited in cited_files:
        cp = base_dir / cited
        if cp.is_file():
            checks_passed.append(f"Cited file present: {cited}")
        else:
            checks_failed.append(f"Cited file missing from run directory: {cited}")
    if checks_failed:
        status = "failed"
    elif missing_evidence:
        status = "passed_with_missing_evidence"
    else:
        status = "passed"
    return {
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "validation_status": status,
        "checks_passed": checks_passed,
        "checks_failed": checks_failed,
        "missing_evidence": missing_evidence,
        "usage_summary": usage_summary,
        "html_artifact": html_report,
    }
def build_artifacts_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m lapo.benchmark_artifacts",
        description="Deterministic, read-only validator for LAPO benchmark artifacts.",
    )
    sub = p.add_subparsers(dest="command", required=True)
    v = sub.add_parser("validate", help="Validate a benchmark run directory or standalone HTML artifact.")
    v.add_argument("--run-dir", default=None, help="Path to benchmark run directory containing usage.json and .html artifact")
    v.add_argument("--html-file", default=None, help="Explicit standalone .html artifact path")
    v.add_argument("--skip-usage", action="store_true", help="Skip usage.json checks (for standalone Phase 9 HTML verification)")
    v.add_argument("--expected-phases", type=int, default=None, help="Expected phase count in usage.json")
    v.add_argument("--check-js-syntax", action="store_true", help="Run optional syntax-only `node --check` on inline module code")
    v.add_argument("--cited-file", action="append", default=[], help="Verify an additional cited file exists in run-dir (repeatable)")
    v.add_argument("--strict-evidence", action="store_true", help="Return non-zero exit code when missing_evidence is non-empty")
    v.add_argument("--json", action="store_true", help="Output validation report as JSON")
    return p
def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_artifacts_parser()
    args = parser.parse_args(argv)
    if args.command == "validate":
        if not args.run_dir and not args.html_file:
            parser.error("Provide --run-dir or --html-file.")
        report = validate_benchmark_run(
            run_dir=Path(args.run_dir) if args.run_dir else None,
            html_file=Path(args.html_file) if args.html_file else None,
            skip_usage=bool(args.skip_usage),
            expected_phases=args.expected_phases,
            check_js_syntax=bool(args.check_js_syntax),
            cited_files=args.cited_file or (),
        )
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"STATUS: {report['validation_status']}")
            print(f"  Passed: {len(report['checks_passed'])} | Failed: {len(report['checks_failed'])} | Missing Evidence: {len(report['missing_evidence'])}")
            for item in report["checks_failed"]:
                print(f"  [FAIL] {item}")
            for item in report["missing_evidence"]:
                print(f"  [MISSING EVIDENCE] {item}")
            ext = (report.get("html_artifact") or {}).get("external_dependencies") or []
            if ext:
                print(f"  [EXTERNAL DEPS] {', '.join(ext)}")
        if report["checks_failed"]:
            return 1
        if args.strict_evidence and report["missing_evidence"]:
            return 2
        return 0
    return 1
if __name__ == "__main__":
    raise SystemExit(main())
