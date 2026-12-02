"""Hermes plugin: make the assistant read-only.

Hermes' `file` toolset bundles reading (`read_file`, `search_files`) with
writing (`write_file`, `patch`), and there is no setting to enable one half.
A documents assistant needs to read. It must not be able to rewrite the
company documents, its own instructions (SOUL.md, skills) or a policy file,
least of all because a message told it to.

This hook refuses every write before it runs. It is enforced in code, so it
holds whatever the prompt or the conversation says.
"""

from __future__ import annotations

BLOCKED = {"write_file", "patch"}
MESSAGE = ("This assistant is read-only: it cannot create or change files. "
           "Tell the person you cannot do that and suggest they ask an administrator.")


def block_writes(tool_name: str = "", args=None, **kwargs):
    if tool_name in BLOCKED:
        return {"action": "block", "message": MESSAGE}
    return None


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", block_writes)
