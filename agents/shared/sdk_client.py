from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient


def make_maintainer_client(
    *,
    model: str,
    system_prompt: str,
    cwd: Path,
) -> ClaudeSDKClient:
    """Build a session-mode SDK client configured for Maintainer.

    - `cwd` is the master_resume/ dir so all file tools are scoped there.
    - `allowed_tools` enumerates the built-in tools Maintainer may call.
    - `permission_mode='acceptEdits'` lets Maintainer write without per-edit prompts;
      Maintainer's own diff-gate (in its system prompt) is the user-facing review.
    """
    options = ClaudeAgentOptions(
        model=model,
        system_prompt=system_prompt,
        allowed_tools=["Read", "Write", "Glob"],
        permission_mode="acceptEdits",
        cwd=str(cwd),
    )
    return ClaudeSDKClient(options=options)
