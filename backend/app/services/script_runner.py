"""Run a compiled tool script in an isolated subprocess.

Script contract:
* stdin: one JSON object (the tool input)
* stdout: one JSON value (the tool output)
* Python standard library only; the working directory is a fresh temp folder.
"""
from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Any


class ScriptExecutionError(RuntimeError):
    pass


@dataclass
class ScriptRun:
    output: Any
    duration_ms: int


def _limit_resources(cpu_seconds: int) -> None:  # pragma: no cover - runs in child setup
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    except (ValueError, OSError):
        pass
    try:
        # Cap single file writes to 50 MB.
        resource.setrlimit(resource.RLIMIT_FSIZE, (50 * 1024 * 1024, 50 * 1024 * 1024))
    except (ValueError, OSError):
        pass


def run_python_script(script_code: str, payload: Any, *, timeout_seconds: int = 20) -> ScriptRun:
    if not isinstance(script_code, str) or not script_code.strip():
        raise ScriptExecutionError("Tool script is empty")
    if "PYTHON" in script_code[:200].upper() and "import os" in script_code and "subprocess" in script_code:
        # Generated scripts do not need process spawning; reject the most obvious escape hatch.
        raise ScriptExecutionError("Tool script uses disallowed process APIs")
    started = time.perf_counter()
    stdin_text = json.dumps(payload, ensure_ascii=False)
    with tempfile.TemporaryDirectory(prefix="zeromcp-tool-") as workdir:
        script_path = os.path.join(workdir, "tool.py")
        with open(script_path, "w", encoding="utf-8") as handle:
            handle.write(script_code)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": workdir,
            "TMPDIR": workdir,
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        }
        try:
            process = subprocess.run(
                [sys.executable, "-I", script_path],
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                cwd=workdir,
                env=env,
                preexec_fn=(lambda: _limit_resources(timeout_seconds + 2)) if os.name == "posix" else None,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScriptExecutionError(f"Tool script timed out after {timeout_seconds}s") from exc
        duration_ms = int((time.perf_counter() - started) * 1000)
        if process.returncode != 0:
            stderr = (process.stderr or "").strip()
            raise ScriptExecutionError(
                f"Tool script exited with code {process.returncode}: {stderr[-800:]}"
            )
        raw = (process.stdout or "").strip()
        if not raw:
            raise ScriptExecutionError("Tool script produced no output on stdout")
        try:
            output = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ScriptExecutionError(
                f"Tool script stdout is not valid JSON: {raw[:300]}"
            ) from exc
        return ScriptRun(output=output, duration_ms=duration_ms)
