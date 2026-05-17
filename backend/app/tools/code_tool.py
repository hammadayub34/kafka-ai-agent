"""Sandboxed Python code execution tool.

Runs user-provided Python code in a subprocess with timeout enforcement,
output truncation, and a blocklist of dangerous operations.

NOTE: a regex blocklist is NOT a real sandbox — it raises the bar against
casual misuse but a determined attacker can still escape. Run this only on
hosts you'd be willing to throw away (or behind gVisor / a container with
no network and no shared filesystem). Treat the blocklist as defence-in-depth,
not the primary boundary.
"""

import re
import subprocess
import sys

# Patterns that are never allowed in submitted code. Greatly expanded from the
# original list — small-model code often round-trips through __builtins__,
# importlib, or attribute access to reach disallowed APIs.
_BLOCKED_PATTERNS = [
    # Direct dangerous-module references
    r"\bos\b",
    r"\bsys\b",
    r"\bshutil\b",
    r"\bsubprocess\b",
    r"\bsocket\b",
    r"\bctypes\b",
    r"\bmultiprocessing\b",
    r"\bthreading\b",
    r"\bpathlib\b",
    r"\bpickle\b",
    r"\bmarshal\b",
    r"\bshelve\b",
    r"\bplatform\b",
    r"\bsignal\b",
    r"\bresource\b",
    r"\bfcntl\b",

    # Imports / dynamic loading
    r"\b__import__\b",
    r"\bimportlib\b",
    r"\bimport\s+\w+",
    r"\bfrom\s+\w+\s+import\b",

    # Exec / eval / compile
    r"\beval\s*\(",
    r"\bexec\s*\(",
    r"\bcompile\s*\(",

    # Reflection escapes commonly used to break out of restricted scopes
    r"\b__builtins__\b",
    r"\b__globals__\b",
    r"\b__class__\b",
    r"\b__bases__\b",
    r"\b__subclasses__\b",
    r"\b__mro__\b",
    r"\b__getattribute__\b",
    r"\bgetattr\s*\(",
    r"\bsetattr\s*\(",
    r"\bdelattr\s*\(",
    r"\bvars\s*\(",
    r"\bglobals\s*\(",
    r"\blocals\s*\(",

    # File I/O
    r"\bopen\s*\(",
    r"\bfile\s*\(",
    r"\binput\s*\(",

    # Common escape gadgets
    r"\bpopen\b",
    r"\bspawn\w*\b",
    r"\bsystem\s*\(",
    r"\bexecv\w*\b",
    r"\bfork\b",
    r"\bkill\b",
]

_BLOCKED_REGEX = re.compile("|".join(_BLOCKED_PATTERNS))

_MAX_TIMEOUT = 30
_MAX_OUTPUT = 5000
_MAX_CODE_LEN = 10_000


def _check_blocked(code: str) -> str | None:
    """Return an error message if the code contains a blocked pattern, else None."""
    match = _BLOCKED_REGEX.search(code)
    if match:
        return (
            "Code execution rejected: forbidden operation detected "
            f"(token: {match.group(0)!r}). The sandbox blocks imports, "
            "file I/O, reflection escapes (getattr, __class__, __builtins__), "
            "and OS/process modules."
        )
    return None


def _truncate(text: str, limit: int = _MAX_OUTPUT) -> str:
    """Truncate text to a character limit, appending a notice if trimmed."""
    if len(text) > limit:
        return text[:limit] + "\n... (output truncated)"
    return text


def run_code(code: str, timeout: int = 10) -> str:
    """Execute Python code in a sandboxed subprocess.

    Args:
        code: The Python source code to execute.
        timeout: Maximum execution time in seconds (default 10, max 30).

    Returns:
        A formatted string showing the code snippet and its output or error.
    """
    try:
        # Validate inputs
        if not code or not code.strip():
            return "No code provided to execute."
        if len(code) > _MAX_CODE_LEN:
            return f"Code is too long (max {_MAX_CODE_LEN} characters)."

        timeout = max(1, min(int(timeout), _MAX_TIMEOUT))

        # Security check
        violation = _check_blocked(code)
        if violation:
            return violation

        # Build a short preview of the code for the response
        code_lines = code.strip().splitlines()
        if len(code_lines) > 10:
            preview = "\n".join(code_lines[:10]) + "\n... (truncated)"
        else:
            preview = "\n".join(code_lines)

        # Execute in subprocess with -I (isolated mode: ignore PYTHON* env
        # vars and don't add the cwd to sys.path) and use the same interpreter
        # the server runs under, so behaviour is predictable.
        result = subprocess.run(
            [sys.executable, "-I", "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        # Format output
        header = f"```python\n{preview}\n```\n"

        if result.returncode == 0:
            stdout = result.stdout.strip()
            if not stdout:
                return header + "Code executed successfully (no output)."
            return header + "Output:\n" + _truncate(stdout)
        else:
            stderr = result.stderr.strip()
            return header + "Error:\n" + _truncate(stderr)

    except subprocess.TimeoutExpired:
        return f"Code execution timed out after {timeout} seconds."
    except Exception as e:
        return f"Code execution failed: {str(e)}"
