"""
Cross-platform Process Tree termination (Win32 Job Object / POSIX killpg) and
shell resolution with automatic Windows UAC elevation fallback (`WinError 740`).
"""

from __future__ import annotations

import ctypes
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, List, Optional, Set, Tuple


_ELEVATION_BLOCKED_EXES: Set[str] = set()

_PS_UTF8_PREAMBLE = (
    "$__lapoUtf8 = New-Object System.Text.UTF8Encoding $false; "
    "try { [Console]::InputEncoding = $__lapoUtf8 } catch {}; "
    "try { [Console]::OutputEncoding = $__lapoUtf8 } catch {}; "
    "$OutputEncoding = $__lapoUtf8; "
    "$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'; "
    "$PSDefaultParameterValues['Set-Content:Encoding'] = 'utf8'; "
)


class _WindowsJobObject:
    """
    Wraps a Win32 Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
    Assigning a spawned subprocess ensures `terminate()` kills the entire process
    tree (parent shell + all child/grandchild processes) atomically.
    """

    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_TERMINATE = 0x0001

    def __init__(self) -> None:
        self._handle: Optional[int] = None
        self._kernel32: Any = None
        if sys.platform != "win32":
            return

        from ctypes import wintypes

        class _IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        self._kernel32 = kernel32
        job_handle = kernel32.CreateJobObjectW(None, None)
        if not job_handle:
            return

        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            job_handle,
            self.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            kernel32.CloseHandle(job_handle)
            return

        self._handle = int(job_handle)

    @property
    def is_available(self) -> bool:
        return self._handle is not None and self._kernel32 is not None

    def assign_pid(self, pid: int) -> bool:
        if not self.is_available or pid <= 0:
            return False
        proc_handle = self._kernel32.OpenProcess(
            self.PROCESS_SET_QUOTA | self.PROCESS_TERMINATE,
            False,
            int(pid),
        )
        if not proc_handle:
            return False
        try:
            return bool(self._kernel32.AssignProcessToJobObject(self._handle, proc_handle))
        finally:
            self._kernel32.CloseHandle(proc_handle)

    def terminate(self, exit_code: int = 1) -> bool:
        if not self.is_available:
            return False
        return bool(self._kernel32.TerminateJobObject(self._handle, int(exit_code)))

    def close(self) -> None:
        if self._handle is not None and self._kernel32 is not None:
            try:
                self._kernel32.CloseHandle(self._handle)
            finally:
                self._handle = None


def kill_process_tree(proc: subprocess.Popen[Any], win_job: Optional[_WindowsJobObject] = None) -> bool:
    """
    Terminates `proc` and ALL of its child/grandchild processes reliably on both
    Windows (Job Object -> taskkill /F /T fallback) and POSIX (killpg SIGTERM -> SIGKILL).
    """
    killed = False
    if sys.platform == "win32":
        if win_job is not None and win_job.is_available:
            try:
                killed = win_job.terminate(exit_code=1) or killed
            except Exception:
                pass
        if proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    shell=False,
                )
                killed = True
            except Exception:
                try:
                    proc.kill()
                    killed = True
                except Exception:
                    pass
    else:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
            killed = True
            deadline = time.monotonic() + 1.5
            while proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            if proc.poll() is None:
                os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                proc.kill()
                killed = True
            except Exception:
                pass

    try:
        proc.wait(timeout=3)
    except Exception:
        pass
    return killed


def _build_powershell_argv(exe: str, command: str) -> List[str]:
    wrapped = (
        f"{_PS_UTF8_PREAMBLE}"
        "$global:LASTEXITCODE = 0; "
        f"{command}\n"
        "$__lapoOk = $?; "
        "if ($null -ne $LASTEXITCODE -and $LASTEXITCODE -ne 0) { exit $LASTEXITCODE } "
        "elseif (-not $__lapoOk) { exit 1 } "
        "else { exit 0 }"
    )
    return [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", wrapped]


def resolve_shell_candidates(shell_pref: str, command: str) -> List[Tuple[List[str], str]]:
    """
    Returns an ordered list of `(argv, shell_name)` candidates.
    On Windows, `powershell` tries `pwsh` then `powershell.exe` (skipping any executable
    previously observed to require UAC elevation / WinError 740), and `auto` also includes
    `cmd.exe` as a final non-elevated fallback.
    """
    pref = (shell_pref or "auto").strip().lower()
    candidates: List[Tuple[List[str], str]] = []
    seen_exes: Set[str] = set()

    def _add(exe: Optional[str], argv_builder: Callable[[str], List[str]], label: Optional[str] = None) -> None:
        if not exe:
            return
        norm = str(Path(exe).resolve()).lower()
        if norm in seen_exes:
            return
        seen_exes.add(norm)
        candidates.append((argv_builder(exe), label or Path(exe).stem.lower()))

    def _add_powershell_candidates() -> None:
        pwsh_exe = shutil.which("pwsh")
        winps_exe = shutil.which("powershell") or shutil.which("powershell.exe")
        if pwsh_exe and str(Path(pwsh_exe).resolve()).lower() not in _ELEVATION_BLOCKED_EXES:
            _add(pwsh_exe, lambda e: _build_powershell_argv(e, command))
        if winps_exe and str(Path(winps_exe).resolve()).lower() not in _ELEVATION_BLOCKED_EXES:
            _add(winps_exe, lambda e: _build_powershell_argv(e, command))
        if not candidates:
            _add(pwsh_exe, lambda e: _build_powershell_argv(e, command))
            _add(winps_exe, lambda e: _build_powershell_argv(e, command))

    def _add_cmd_candidate() -> None:
        cmd_exe = os.environ.get("COMSPEC") or shutil.which("cmd") or shutil.which("cmd.exe")
        _add(cmd_exe, lambda e: [e, "/d", "/s", "/c", command], label="cmd")

    if pref == "auto":
        if sys.platform == "win32":
            _add_powershell_candidates()
            _add_cmd_candidate()
        else:
            _add(shutil.which("bash"), lambda e: [e, "-lc", command], label="bash")
            _add(shutil.which("zsh"), lambda e: [e, "-lc", command], label="zsh")
            _add(shutil.which("sh") or "/bin/sh", lambda e: [e, "-c", command], label="sh")
    elif pref == "powershell":
        _add_powershell_candidates()
        if not candidates:
            raise FileNotFoundError("PowerShell (`pwsh` / `powershell`) not found in PATH.")
    elif pref == "cmd":
        _add_cmd_candidate()
        if not candidates:
            raise FileNotFoundError("Windows `cmd.exe` not found in PATH.")
    elif pref == "bash":
        _add(shutil.which("bash"), lambda e: [e, "-lc", command], label="bash")
        if not candidates:
            raise FileNotFoundError("`bash` not found in PATH.")
    elif pref == "zsh":
        _add(shutil.which("zsh"), lambda e: [e, "-lc", command], label="zsh")
        if not candidates:
            raise FileNotFoundError("`zsh` not found in PATH.")
    else:
        _add(shutil.which("sh") or "/bin/sh", lambda e: [e, "-c", command], label="sh")

    if not candidates:
        raise FileNotFoundError(f"No usable shell found for preference '{shell_pref}'.")
    return candidates


def resolve_shell_argv(shell_pref: str, command: str) -> Tuple[List[str], str]:
    """Returns the top-priority `(argv, resolved_shell_name)` for the requested shell preference."""
    return resolve_shell_candidates(shell_pref, command)[0]