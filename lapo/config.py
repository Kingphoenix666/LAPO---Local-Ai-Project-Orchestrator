"""Dynamic runtime configuration, proxy failover utilities, and private-LAN detection for LAPO."""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlparse


ContextSetting = Union[str, int]  # "auto" or integer token ceiling

DEFAULT_API_BASE_URL = "http://127.0.0.1:47831/v1"
DEFAULT_API_KEY = "strata-local"
NO_PROXY_HOSTS = "127.0.0.1,localhost,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
LOCAL_BYPASS_PROXIES: Dict[str, Optional[str]] = {"http": None, "https": None}

SUPPORTED_TOOL_PROTOCOLS = ("auto", "native", "text")
_PROXY_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def parse_context_size(raw: Union[str, int, None]) -> ContextSetting:
    if raw is None:
        return "auto"
    if isinstance(raw, int):
        if raw < 2048:
            raise ValueError(f"Context ceiling too small ({raw}); minimum is 2048 tokens.")
        return raw

    text = str(raw).strip().lower()
    if not text or text == "auto":
        return "auto"

    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([km]?)", text)
    if not match:
        raise ValueError(
            f"Invalid context value '{raw}'. Use 'auto', an integer (e.g. 32768), or K/M suffix (e.g. 64K, 1M)."
        )

    num = float(match.group(1))
    suffix = match.group(2)
    multiplier = 1
    if suffix == "k":
        multiplier = 1024
    elif suffix == "m":
        multiplier = 1024 * 1024

    tokens = int(num * multiplier)
    if tokens < 2048:
        raise ValueError(f"Context ceiling too small ({tokens}); minimum is 2048 tokens.")
    return tokens


def format_token_count(tokens: int) -> str:
    if tokens >= 1024 * 1024:
        return f"{tokens / (1024 * 1024):.2f}M"
    if tokens >= 1024:
        return f"{tokens / 1024:.1f}K"
    return str(tokens)


def normalize_api_base_url(url: str) -> str:
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("API Base URL cannot be empty.")
    if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
        cleaned = f"http://{cleaned}"
    return cleaned


def derive_server_root_url(base_url: str) -> str:
    cleaned = normalize_api_base_url(base_url)
    if cleaned.endswith("/v1"):
        return cleaned[:-3].rstrip("/")
    return cleaned


def normalize_proxy_url(raw: Optional[str]) -> Optional[str]:
    """Normalize proxy strings like `192.168.1.3:38861` -> `http://192.168.1.3:38861`."""
    if raw is None:
        return None
    cleaned = str(raw).strip().rstrip("/")
    if not cleaned:
        return None
    if not _PROXY_SCHEME_RE.match(cleaned):
        cleaned = f"http://{cleaned}"
    return cleaned


def is_private_network_url(url: str) -> bool:
    """True for loopback, RFC1918/private LAN IPs (e.g. MikroTik 192.168.x.x / 10.x.x.x), or .local hosts."""
    try:
        host = (urlparse(url).hostname or "").strip().lower()
        if not host:
            return False
        if host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".local"):
            return True
        ip = ipaddress.ip_address(host)
        return bool(ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return False
    except Exception:
        return False


def probe_proxy_tcp(proxy_url: Optional[str], timeout: float = 1.2) -> bool:
    """Fast TCP connectivity check for an HTTP/SOCKS proxy endpoint."""
    norm = normalize_proxy_url(proxy_url)
    if not norm:
        return False
    try:
        parsed = urlparse(norm)
        host = parsed.hostname
        port = parsed.port
        if not host or not port:
            return False
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def resolve_active_proxy(
    primary_proxy: Optional[str],
    fallback_proxy: Optional[str],
    timeout: float = 1.2,
) -> Tuple[Optional[str], str]:
    """
    Test primary proxy first, then fallback proxy.
    Returns `(active_proxy_url, route_label)` where route_label is one of:
    'primary', 'fallback', 'none_configured', or 'unreachable_direct'.
    """
    p1 = normalize_proxy_url(primary_proxy)
    p2 = normalize_proxy_url(fallback_proxy)
    if not p1 and not p2:
        return None, "none_configured"

    if p1 and probe_proxy_tcp(p1, timeout=timeout):
        return p1, "primary"
    if p2 and probe_proxy_tcp(p2, timeout=timeout):
        return p2, "fallback"
    return None, "unreachable_direct"


STRATA_HOTROD_PROFILES: Dict[str, Dict[str, Any]] = {
    "gyro_m_256k_native": {
        "label": "Heavy / Architect (Gyro-M 256K Native int8)",
        "context_setting": 262144,
        "max_gen_tokens": 32768,
        "thought_watchdog_max_chars": 32000,
        "recommended_engine": "0.1.67",
        "tested_engines": ["0.1.67"],
        "verified_on_hardware": True,
        "budget_caution": "High context (256K) with --kv-resident 32768 and --vram-reserve-mib 1024; monitor VRAM/RAM headroom.",
        "strata_flags": [
            "--max-context", "262144",
            "--kv", "int8",
            "--kv-resident", "32768",
            "--vram-reserve-mib", "1024",
            "--mmap-experts",
            "--spec", "4",
            "--spec-min-p", "0.5",
        ],
    },
    "gyro_m_512k": {
        "label": "Deep Context (Gyro-M 512K YARN int8)",
        "context_setting": 524288,
        "max_gen_tokens": 32768,
        "thought_watchdog_max_chars": 36000,
        "recommended_engine": "0.1.64",
        "tested_engines": ["0.1.64"],
        "verified_on_hardware": False,
        "budget_caution": "512K YARN context with --mmap-experts; high memory footprint on 12GB VRAM / 32GB RAM systems.",
        "strata_flags": [
            "--max-context", "524288",
            "--rope-scaling", "yarn",
            "--rope-scale", "2",
            "--kv", "int8",
            "--mmap-experts",
            "--vram-reserve-mib", "512",
            "--spec", "4",
            "--spec-min-p", "0.5",
        ],
    },
    "coder_iq1_m_128k": {
        "label": "Fast Coder (Coder IQ1_M 128K int8)",
        "context_setting": 131072,
        "max_gen_tokens": 32768,
        "thought_watchdog_max_chars": 24000,
        "recommended_engine": "0.1.67",
        "tested_engines": [],
        "verified_on_hardware": False,
        "budget_caution": "Experimental 128K context scaling for Coder IQ1_M; verify stability before unattended runs.",
        "strata_flags": [
            "--max-context", "131072",
            "--kv", "int8",
            "--kv-resident", "32768",
            "--vram-reserve-mib", "1024",
            "--resident-experts",
        ],
    },
    "coder_iq1_m_64k": {
        "label": "Lightweight Coder (Coder IQ1_M 64K k8v4)",
        "context_setting": 65536,
        "max_gen_tokens": 32768,
        "thought_watchdog_max_chars": 20000,
        "recommended_engine": "0.1.66",
        "tested_engines": ["0.1.66"],
        "verified_on_hardware": True,
        "budget_caution": "Uses --resident-experts at 64K context; verify available VRAM before enabling.",
        "strata_flags": [
            "--max-context", "65536",
            "--kv", "k8v4",
            "--resident-experts",
            "--spec", "4",
            "--spec-min-p", "0.5",
        ],
    },
    "coder_iq1_m_64k_mtp_int8": {
        "label": "Coder IQ1_M (64K int8 + MTP Draft)",
        "context_setting": 65536,
        "max_gen_tokens": 32768,
        "thought_watchdog_max_chars": 20000,
        "recommended_engine": "0.1.66",
        "tested_engines": ["0.1.66"],
        "verified_on_hardware": True,
        "budget_caution": "Ablation profile with --draft mtp and int8 KV at 64K context.",
        "env": {"STRATA_HC_SPLIT": "0"},
        "strata_flags": [
            "--max-context", "65536",
            "--kv", "int8",
            "--draft", "mtp",
            "--resident-experts",
            "--spec", "4",
            "--spec-min-p", "0.5",
        ],
    },
}
@dataclass
class RuntimeConfig:
    """Complete dynamic configuration shared by CLI and Desktop GUI."""

    workspace_dir: Path
    api_base_url: str = DEFAULT_API_BASE_URL
    api_key: str = DEFAULT_API_KEY
    model_name: str = ""
    skills_dir: Optional[Path] = None

    # Context & compaction parameters
    context_setting: ContextSetting = "auto"
    compaction_threshold_pct: float = 0.75
    min_no_compact_pct: float = 0.50
    hard_force_pct: float = 0.85
    max_gen_tokens: int = 32768
    max_tool_output_chars: int = 32000

    # HotRod v1.1.0 history hygiene, watchdog, compaction & telemetry controls
    strip_history_reasoning: bool = True
    compact_history_file_writes: bool = True
    thought_watchdog_enabled: bool = True
    thought_watchdog_max_chars: int = 32000
    max_compaction_summary_chars: int = 4000
    inject_ast_map_on_compaction: bool = True
    strata_telemetry_enabled: bool = True

    # Autonomous execution controls & execution budget caps
    unattended_auto_verify: bool = True
    auto_install_deps: bool = True
    max_turns: int = 5000
    max_elapsed_seconds: Optional[float] = None
    max_errors: Optional[int] = None
    max_same_file_edits: Optional[int] = 4
    max_read_probe_streak: Optional[int] = 6
    auto_restore_locked_on_terminal: bool = True

    # Inference & resilience parameters
    temperature: float = 0.15
    tool_protocol: str = "auto"  # "auto" | "native" | "text"
    connect_timeout_s: int = 30
    read_timeout_s: int = 5400  # 90 minutes for heavy MoE SSD expert loading
    max_api_retries: int = 5
    retry_backoff_s: int = 20

    # Proxy & network routing (used for subprocesses/internet & optionally for API calls)
    primary_proxy: Optional[str] = None
    fallback_proxy: Optional[str] = None
    route_api_via_proxy: bool = False

    # Execution safety & verification allowlist
    allowed_commands: List[str] = field(default_factory=list)
    max_file_size_bytes: int = 5 * 1024 * 1024  # 5 MB
    live_request_poll_s: float = 1.0

    def __post_init__(self) -> None:
        self.workspace_dir = Path(self.workspace_dir).expanduser().resolve()
        if self.skills_dir is not None and str(self.skills_dir).strip():
            self.skills_dir = Path(self.skills_dir).expanduser().resolve()
        else:
            self.skills_dir = None

        self.api_base_url = normalize_api_base_url(self.api_base_url)
        self.context_setting = parse_context_size(self.context_setting)
        self.primary_proxy = normalize_proxy_url(self.primary_proxy)
        self.fallback_proxy = normalize_proxy_url(self.fallback_proxy)

        if self.tool_protocol not in SUPPORTED_TOOL_PROTOCOLS:
            raise ValueError(
                f"Invalid tool_protocol '{self.tool_protocol}'. Must be one of {SUPPORTED_TOOL_PROTOCOLS}."
            )
        if not (0.25 <= self.compaction_threshold_pct <= 0.95):
            raise ValueError("compaction_threshold_pct must be between 0.25 and 0.95.")
        if self.max_gen_tokens < 512:
            raise ValueError("max_gen_tokens must be at least 512.")
        if self.read_timeout_s < 10:
            raise ValueError("read_timeout_s must be at least 10 seconds.")
        if self.thought_watchdog_max_chars < 0:
            raise ValueError("thought_watchdog_max_chars must be >= 0.")
        if self.max_compaction_summary_chars < 500:
            raise ValueError("max_compaction_summary_chars must be at least 500.")
        if self.max_turns < 1:
            raise ValueError("max_turns must be at least 1.")
        if self.max_elapsed_seconds is not None and float(self.max_elapsed_seconds) <= 0:
            raise ValueError("max_elapsed_seconds must be positive when set.")
        if self.max_errors is not None and int(self.max_errors) < 1:
            raise ValueError("max_errors must be at least 1 when set.")
        if self.max_same_file_edits is not None and int(self.max_same_file_edits) < 0:
            raise ValueError("max_same_file_edits must be >= 0 (use 0 or None to disable).")
        if self.max_read_probe_streak is not None and int(self.max_read_probe_streak) < 0:
            raise ValueError("max_read_probe_streak must be >= 0 (use 0 or None to disable).")

    @property
    def server_url(self) -> str:
        return derive_server_root_url(self.api_base_url)

    @property
    def orchestrator_dir(self) -> Path:
        return self.workspace_dir / ".orchestrator"

    @property
    def state_file(self) -> Path:
        return self.orchestrator_dir / "state.json"

    @property
    def journal_file(self) -> Path:
        return self.orchestrator_dir / "journal.json"

    @property
    def plan_file(self) -> Path:
        return self.orchestrator_dir / "phase_execution_plan.json"

    @property
    def locks_file(self) -> Path:
        return self.orchestrator_dir / "locks.json"

    @property
    def pending_requests_file(self) -> Path:
        return self.orchestrator_dir / "pending_requests.json"

    @property
    def repair_queue_file(self) -> Path:
        return self.orchestrator_dir / "repair_queue.json"

    @property
    def usage_file(self) -> Path:
        return self.orchestrator_dir / "usage.json"

    @property
    def backups_dir(self) -> Path:
        return self.orchestrator_dir / "backups"

    @property
    def requests_audit_dir(self) -> Path:
        return self.orchestrator_dir / "requests"

    @property
    def reports_dir(self) -> Path:
        return self.orchestrator_dir / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.orchestrator_dir / "logs"

    def ensure_orchestrator_dirs(self) -> None:
        for d in (
            self.workspace_dir,
            self.orchestrator_dir,
            self.backups_dir,
            self.requests_audit_dir,
            self.reports_dir,
            self.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def to_safe_dict(self) -> Dict[str, Any]:
        return {
            "workspace_dir": str(self.workspace_dir),
            "skills_dir": str(self.skills_dir) if self.skills_dir else None,
            "api_base_url": self.api_base_url,
            "model_name": self.model_name,
            "context_setting": self.context_setting,
            "compaction_threshold_pct": self.compaction_threshold_pct,
            "min_no_compact_pct": self.min_no_compact_pct,
            "hard_force_pct": self.hard_force_pct,
            "max_gen_tokens": self.max_gen_tokens,
            "strip_history_reasoning": self.strip_history_reasoning,
            "compact_history_file_writes": self.compact_history_file_writes,
            "thought_watchdog_enabled": self.thought_watchdog_enabled,
            "thought_watchdog_max_chars": self.thought_watchdog_max_chars,
            "max_compaction_summary_chars": self.max_compaction_summary_chars,
            "inject_ast_map_on_compaction": self.inject_ast_map_on_compaction,
            "strata_telemetry_enabled": self.strata_telemetry_enabled,
            "unattended_auto_verify": self.unattended_auto_verify,
            "auto_install_deps": self.auto_install_deps,
            "max_turns": self.max_turns,
            "max_elapsed_seconds": self.max_elapsed_seconds,
            "max_errors": self.max_errors,
            "max_same_file_edits": self.max_same_file_edits,
            "max_read_probe_streak": self.max_read_probe_streak,
            "auto_restore_locked_on_terminal": self.auto_restore_locked_on_terminal,
            "temperature": self.temperature,
            "tool_protocol": self.tool_protocol,
            "connect_timeout_s": self.connect_timeout_s,
            "read_timeout_s": self.read_timeout_s,
            "max_api_retries": self.max_api_retries,
            "retry_backoff_s": self.retry_backoff_s,
            "primary_proxy": self.primary_proxy,
            "fallback_proxy": self.fallback_proxy,
            "route_api_via_proxy": self.route_api_via_proxy,
            "allowed_commands": list(self.allowed_commands),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], api_key_override: Optional[str] = None) -> "RuntimeConfig":
        ws = data.get("workspace_dir") or data.get("workspace")
        if not ws:
            raise ValueError("Configuration missing required field 'workspace_dir'.")

        skills = data.get("skills_dir") or data.get("skills")
        api_key = (
            api_key_override
            or data.get("api_key")
            or os.environ.get("LAPO_API_KEY")
            or os.environ.get("STRATA_API_KEY")
            or DEFAULT_API_KEY
        )

        return cls(
            workspace_dir=Path(ws),
            skills_dir=Path(skills) if skills else None,
            api_base_url=data.get("api_base_url")
            or os.environ.get("STRATA_BASE_URL")
            or DEFAULT_API_BASE_URL,
            api_key=api_key,
            model_name=data.get("model_name") or data.get("model") or "",
            context_setting=data.get("context_setting", "auto"),
            compaction_threshold_pct=float(data.get("compaction_threshold_pct", 0.75)),
            min_no_compact_pct=float(data.get("min_no_compact_pct", 0.50)),
            hard_force_pct=float(data.get("hard_force_pct", 0.85)),
            max_gen_tokens=int(data.get("max_gen_tokens", 32768)),
            max_tool_output_chars=int(data.get("max_tool_output_chars", 32000)),
            strip_history_reasoning=bool(data.get("strip_history_reasoning", True)),
            compact_history_file_writes=bool(data.get("compact_history_file_writes", True)),
            thought_watchdog_enabled=bool(data.get("thought_watchdog_enabled", True)),
            thought_watchdog_max_chars=int(data.get("thought_watchdog_max_chars", 32000)),
            max_compaction_summary_chars=int(data.get("max_compaction_summary_chars", 4000)),
            inject_ast_map_on_compaction=bool(data.get("inject_ast_map_on_compaction", True)),
            strata_telemetry_enabled=bool(data.get("strata_telemetry_enabled", True)),
            unattended_auto_verify=bool(data.get("unattended_auto_verify", True)),
            auto_install_deps=bool(data.get("auto_install_deps", True)),
            max_turns=int(data.get("max_turns", 5000)),
            max_elapsed_seconds=(
                float(data["max_elapsed_seconds"]) if data.get("max_elapsed_seconds") is not None else None
            ),
            max_errors=(int(data["max_errors"]) if data.get("max_errors") is not None else None),
            max_same_file_edits=(
                int(data["max_same_file_edits"])
                if "max_same_file_edits" in data and data["max_same_file_edits"] is not None
                else (None if "max_same_file_edits" in data else 4)
            ),
            max_read_probe_streak=(
                int(data["max_read_probe_streak"])
                if "max_read_probe_streak" in data and data["max_read_probe_streak"] is not None
                else (None if "max_read_probe_streak" in data else 6)
            ),
            auto_restore_locked_on_terminal=bool(data.get("auto_restore_locked_on_terminal", True)),
            temperature=float(data.get("temperature", 0.15)),
            tool_protocol=str(data.get("tool_protocol", "auto")),
            connect_timeout_s=int(data.get("connect_timeout_s", 30)),
            read_timeout_s=int(data.get("read_timeout_s", 5400)),
            max_api_retries=int(data.get("max_api_retries", 5)),
            retry_backoff_s=int(data.get("retry_backoff_s", 20)),
            primary_proxy=data.get("primary_proxy"),
            fallback_proxy=data.get("fallback_proxy"),
            route_api_via_proxy=bool(data.get("route_api_via_proxy", False)),
            allowed_commands=list(data.get("allowed_commands", [])),
            max_file_size_bytes=int(data.get("max_file_size_bytes", 5 * 1024 * 1024)),
            live_request_poll_s=float(data.get("live_request_poll_s", 1.0)),
        )