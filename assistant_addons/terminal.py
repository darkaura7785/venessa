"""Restricted local command runner. No shell, admin commands, or arbitrary cwd."""
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1].resolve()
WRITE_COMMANDS = {"npm install", "npm ci", "pip install", "python -m pip install"}
ALLOWED = {"python", "node", "npm", "git"}
DENY = {"del", "erase", "rmdir", "rd", "format", "diskpart", "reg", "shutdown", "taskkill", "powershell", "pwsh", "cmd", "bash", "sh"}


def _safe_cwd(cwd):
    path = Path(cwd or ROOT).resolve()
    if path != ROOT and ROOT not in path.parents:
        raise PermissionError("Command working directory must stay inside the approved assistant project.")
    return path


def run_command(command, cwd=None, approved=False, timeout=120):
    if not approved:
        return {"needs_confirmation": True, "reason": "Running a local command can modify project files."}
    if isinstance(command, str):
        parts = shlex.split(command, posix=False)
    else:
        parts = list(command)
    if not parts:
        raise ValueError("Command is empty")
    executable = Path(parts[0].strip('"')).name.lower().removesuffix(".exe").removesuffix(".cmd")
    if executable not in ALLOWED or executable in DENY:
        raise PermissionError(f"'{executable}' is outside the command allowlist.")
    flat = " ".join(parts).lower()
    if any(token in flat for token in ("&&", "||", ">", "<", "|", ";", "remove-item", "invoke-expression")):
        raise PermissionError("Shell operators and chained commands are disabled.")
    if executable == "python" and any(arg.lower() in {"-c", "--command"} for arg in parts[1:]):
        raise PermissionError("Inline Python code is disabled; save the script in the approved project workspace first.")
    if executable == "node" and any(arg.lower() in {"-e", "--eval", "-p", "--print"} for arg in parts[1:]):
        raise PermissionError("Inline Node.js code is disabled; save the script in the approved project workspace first.")
    if executable == "git" and any(arg.lower() in {"reset", "clean", "push", "checkout", "merge", "commit"} for arg in parts[1:]):
        return {"needs_confirmation": True, "reason": "This Git operation changes repository state and requires separate approval."}
    process = subprocess.run(parts, cwd=str(_safe_cwd(cwd)), capture_output=True, text=True,
                             timeout=max(1, min(int(timeout), 300)), shell=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"returncode": process.returncode, "stdout": process.stdout[-12000:], "stderr": process.stderr[-12000:]}
