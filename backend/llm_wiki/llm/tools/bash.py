"""Bash tool — execute shell commands with safety controls."""

from __future__ import annotations

import asyncio
import shlex
from typing import Any

from llm_wiki.llm.tools.base import Tool

# Dangerous commands/patterns that are always blocked
BLOCKED_PATTERNS = [
    "rm -rf /",
    "rm -rf ~",
    ":(){:|:&};:",  # fork bomb
    "mkfs",
    "dd if=/dev/zero",
    "> /dev/sda",
    "chmod 777 /",
    "> /dev/null",
]

# Commands requiring explicit opt-in
DANGEROUS_COMMANDS = ["rm", "mv", "dd", "chmod", "chown", "mkfs"]


class BashTool:
    """Execute bash commands in a controlled environment.

    Safety features:
    - Blocks known dangerous patterns (fork bomb, disk wipe, etc.)
    - Rejects destructive commands unless allow_dangerous=True
    - Enforces timeout (default 30s, max 300s)
    - Truncates oversized output
    - Runs in a configurable working directory
    """

    name = "bash"
    description = (
        "Execute a bash shell command and return its stdout/stderr. "
        "Use this to: list files, search content with grep, read file contents with cat, "
        "run build commands, check git status, count lines of code, etc. "
        "Current working directory defaults to the project root. "
        "Timeout defaults to 30 seconds. Output longer than 10000 chars is truncated."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The bash command to execute.",
            },
            "timeout": {
                "type": "integer",
                "description": "Maximum execution time in seconds (default: 30, max: 300).",
                "minimum": 1,
                "maximum": 300,
                "default": 30,
            },
            "working_dir": {
                "type": "string",
                "description": "Optional working directory (relative to project root).",
            },
        },
        "required": ["command"],
    }

    def __init__(
        self,
        project_root: str | None = None,
        allow_dangerous: bool = False,
    ) -> None:
        self.project_root = project_root or "."
        self.allow_dangerous = allow_dangerous

    async def execute(self, arguments: dict[str, Any]) -> str:
        command = arguments.get("command", "").strip()
        if not command:
            return "Error: empty command"

        # Safety check 1: blocked patterns (substring match)
        lowered = command.lower()
        for pattern in BLOCKED_PATTERNS:
            if pattern.lower() in lowered:
                return f"Error: command blocked for safety: contains '{pattern}'"

        # Safety check 2: dangerous commands
        tokens = shlex.split(command)
        first_token = tokens[0] if tokens else ""
        if first_token in DANGEROUS_COMMANDS and not self.allow_dangerous:
            return (
                f"Error: command '{first_token}' is potentially destructive. "
                "It is blocked by default for autonomous agents. "
                "If you are sure, re-run with allow_dangerous=True."
            )

        timeout = min(arguments.get("timeout", 30), 300)
        working_dir = arguments.get("working_dir", self.project_root)

        # Execute
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=working_dir,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )

            output = ""
            if stdout:
                output += stdout.decode("utf-8", errors="replace")
            if stderr:
                output += "\n[stderr]\n" + stderr.decode("utf-8", errors="replace")

            # Truncate long output
            MAX_OUTPUT = 10000
            if len(output) > MAX_OUTPUT:
                output = (
                    output[:MAX_OUTPUT]
                    + f"\n... truncated ({len(output)} total chars)"
                )

            return output or "(no output)"

        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            return f"Error: command timed out after {timeout}s"

        except Exception as e:
            return f"Error: {type(e).__name__}: {e}"
