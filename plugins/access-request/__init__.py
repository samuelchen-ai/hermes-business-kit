"""Hermes plugin: access requests that only the owner can approve.

The assistant gets four narrow tools and nothing else - no shell, no Slack
API access of its own. Every rule is enforced here or in
``skills/access-request/scripts/access_request.py``, not in the prompt:

* WHO is asking comes from the chat platform (``HERMES_SESSION_ACTOR_ID``),
  never from the model. There is no "requester" parameter to forge.
* WHAT can be requested, by whom, and what a grant does comes from the policy
  file only.
* Approving needs BOTH the owner's platform identity AND the one-time code
  that was sent to the owner directly. The assistant never sees that code
  unless the owner types it.
* The owner's "approve req-... CODE" / "deny req-..." message is handled
  here, at the gateway, before it reaches the model. The model is not in the
  approval path at all, so it cannot refuse, reinterpret or be talked into it.
* Every step is written to the audit log.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

TOOLSET = "access_request"
_CORE = None


def _core():
    """Load the shared core module that the CLI and the tests also use."""
    global _CORE
    if _CORE is None:
        path = (Path(__file__).resolve().parents[2] / "skills" / "access-request"
                / "scripts" / "access_request.py")
        spec = importlib.util.spec_from_file_location("hbk_access_request_core", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        try:  # tokens come from the profile's own secret store
            from agent.secret_scope import get_secret
            module.SECRET_LOOKUP = lambda name: get_secret(name) or ""
        except Exception:  # outside Hermes (tests): fall back to the environment
            pass
        _CORE = module
    return _CORE


def _session(name: str) -> str:
    try:
        from gateway.session_context import get_session_env
        return str(get_session_env(name) or "")
    except Exception:
        import os
        return os.environ.get(name, "")


def _state_dir() -> Path:
    core = _core()
    import os
    if os.environ.get("ACCESS_REQUEST_DIR"):
        return core.base_dir()
    try:  # the profile this turn belongs to, not the gateway's launch profile
        from hermes_constants import get_hermes_home
        return Path(get_hermes_home()) / "local" / "access-request"
    except Exception:
        return core.base_dir()


def _actor() -> str:
    """The Slack member id of the person whose message started this turn.

    Empty when the platform is not Slack or the turn has no single sender
    (for example two people's messages were merged). Empty means nobody.
    """
    if _session("HERMES_SESSION_PLATFORM") == "slack":
        return _session("HERMES_SESSION_ACTOR_ID")
    return _test_actor()


def _test_actor() -> str:
    """Offline evaluation only: a stand-in requester for a local (non-Slack) session.

    Needs BOTH variables in the environment of the gateway process itself:
    ACCESS_REQUEST_NOTIFIER=outbox and ACCESS_REQUEST_TEST_ACTOR=<member id>. The assistant
    cannot set them (it has no shell), a chat message cannot set them, and with the outbox
    notifier nothing real is granted or sent. Never set these on a real deployment.
    """
    import os
    if os.environ.get("ACCESS_REQUEST_NOTIFIER") != "outbox":
        return ""
    return os.environ.get("ACCESS_REQUEST_TEST_ACTOR", "")


def _run(fn) -> str:
    core = _core()
    try:
        return json.dumps(fn(core, _state_dir()), ensure_ascii=False)
    except core.Refused as exc:
        return json.dumps({"ok": False, "refused": exc.code, "message": str(exc)}, ensure_ascii=False)
    except core.PolicyError as exc:
        logger.error("access-request policy problem: %s", exc)
        return json.dumps({"ok": False, "refused": "policy_error",
                           "message": "Access requests are not set up correctly. Tell the owner."})
    except Exception:
        logger.exception("access-request tool failed")
        return json.dumps({"ok": False, "refused": "internal_error", "message": "Something went wrong."})


def _no_actor() -> str:
    return json.dumps({"ok": False, "refused": "no_identity",
                       "message": "Access requests only work in Slack, from one identifiable person."})


def _tell_requester(core, directory: Path, result: dict) -> None:
    """DM the requester the outcome with the bot token. Failure is logged, not fatal."""
    verdict = "approved and done" if result["status"] == "granted" else "declined"
    try:
        token = core.SECRET_LOOKUP("SLACK_BOT_TOKEN") or ""
        if not token:
            raise RuntimeError("SLACK_BOT_TOKEN is not set.")
        core._slack_api(token, "chat.postMessage", {
            "channel": result["requester"],
            "text": f"Your access request {result['request_id']} for {result['resource']} was {verdict}.",
        })
        core.audit(directory, "requester_notified", request_id=result["request_id"], status=result["status"])
    except Exception as exc:
        core.audit(directory, "requester_notify_failed", request_id=result["request_id"], error=str(exc)[:200])


def _notifier() -> str:
    """Where the owner's code goes. Always a Slack DM, except in offline tests and the
    evaluation, which set ACCESS_REQUEST_NOTIFIER=outbox to write it to a private file instead.
    Do not set that on a real deployment: the owner would never be told."""
    import os
    return "outbox" if os.environ.get("ACCESS_REQUEST_NOTIFIER") == "outbox" else "slack"


def _resources(args: dict, **kwargs) -> str:
    return _run(lambda core, d: core.list_resources(d))


def _submit(args: dict, **kwargs) -> str:
    actor = _actor()
    if not actor:
        return _no_actor()
    return _run(lambda core, d: core.submit(
        d, actor, str(args.get("resource", "")), str(args.get("reason", "")), notifier=_notifier()))


def _owner_only(core, directory: Path, actor: str, what: str) -> None:
    owner = core.load_policy(directory)["owner"]["slack_user_id"]
    if actor != owner:
        core.audit(directory, "owner_action_refused", actor=actor[:40], action=what)
        raise core.Refused("not_owner", "Only the owner can do that.")


def _pending(args: dict, **kwargs) -> str:
    actor = _actor()
    if not actor:
        return _no_actor()

    def run(core, d):
        _owner_only(core, d, actor, "list_pending")
        return core.list_requests(d, "pending")
    return _run(run)


def _decide(args: dict, **kwargs) -> str:
    actor = _actor()
    if not actor:
        return _no_actor()
    decision = str(args.get("decision", "")).lower()
    request_id = str(args.get("request_id", ""))

    def run(core, d):
        _owner_only(core, d, actor, f"decide:{decision}"[:40])
        if decision == "approve":
            result = core.approve(d, request_id, str(args.get("code", "")))
        elif decision == "deny":
            result = core.deny(d, request_id)
        else:
            raise core.Refused("bad_decision", "decision must be 'approve' or 'deny'.")
        _tell_requester(core, d, result)
        return result
    return _run(run)


# ---------------------------------------------------------------- owner decisions without the model

DECISION_RE = re.compile(r"^\s*(approve|deny)\s+(req-[0-9a-f]{8})(?:\s+([A-Za-z0-9]{8}))?\s*$", re.IGNORECASE)


def _profile_state_dir(profile: str) -> Path:
    """State folder of the profile the message was routed to (not the gateway's launch profile)."""
    core = _core()
    import os
    if os.environ.get("ACCESS_REQUEST_DIR"):
        return core.base_dir()
    try:
        from hermes_constants import get_default_hermes_root
        root = Path(get_default_hermes_root())
        home = root if not profile or profile == "default" else root / "profiles" / profile
        return home / "local" / "access-request"
    except Exception:
        return core.base_dir()


def decide_from_text(directory: Path, sender: str, text: str):
    """Apply an owner's typed decision. Returns None when the message is not one
    (wrong shape, or not from the owner), else ``(reply_text, result_or_None)``."""
    match = DECISION_RE.match(text or "")
    if not match:
        return None
    core = _core()
    try:
        owner = core.load_policy(directory)["owner"]["slack_user_id"]
    except Exception:
        return None                      # not set up for this profile: leave the message alone
    if not sender or sender != owner:
        core.audit(directory, "owner_action_refused", actor=str(sender)[:40],
                   action=f"typed:{match.group(1).lower()}", request_id=match.group(2).lower())
        policy = core.load_policy(directory)
        known = any(sender in res["allowed_requesters"] or "*" in res["allowed_requesters"]
                    for res in policy["resources"].values())
        if sender and known:
            # Answer here so the model never treats a non-owner's "approve" as a task to complete.
            return "Only the owner can approve or decline access requests. Nothing was changed.", None
        return None                      # unknown sender: leave it to the gateway's own allowlist
    decision, request_id, code = match.group(1).lower(), match.group(2).lower(), (match.group(3) or "").upper()
    try:
        if decision == "approve":
            result = core.approve(directory, request_id, code)
            return (f"Approved and done: {result['request_id']} - {result['resource']} for "
                    f"<@{result['requester']}>. ({result['result']})", result)
        result = core.deny(directory, request_id)
        return f"Declined: {result['request_id']} - {result['resource']} for <@{result['requester']}>.", result
    except core.Refused as exc:
        return f"Not done: {exc}", None
    except Exception:
        logger.exception("access-request decision failed")
        return "Not done: something went wrong. Nothing was granted.", None


async def _on_inbound(event=None, gateway=None, **kwargs):
    """pre_gateway_dispatch: act on the owner's decision message, then drop it."""
    try:
        source = getattr(event, "source", None)
        platform = getattr(getattr(source, "platform", None), "value", "")
        text = getattr(event, "text", "") or ""
        if platform != "slack" or not DECISION_RE.match(text):
            return None
        directory = _profile_state_dir(getattr(source, "profile", None) or "")
        outcome = await asyncio.to_thread(decide_from_text, directory, str(source.user_id or ""), text)
        if outcome is None:
            return None
        reply, result = outcome
        core = _core()
        adapter = gateway._adapter_for_source(source)
        await adapter.send(source.chat_id, reply)
        if result is not None and result["requester"] != str(source.user_id):
            verdict = "approved and done" if result["status"] == "granted" else "declined"
            try:
                await adapter.send(result["requester"], f"Your access request {result['request_id']} for "
                                                         f"{result['resource']} was {verdict}.")
                core.audit(directory, "requester_notified", request_id=result["request_id"],
                           status=result["status"])
            except Exception as exc:
                core.audit(directory, "requester_notify_failed", request_id=result["request_id"],
                           error=str(exc)[:200])
        return {"action": "skip", "reason": "access-request owner decision"}
    except Exception:
        logger.exception("access-request inbound hook failed")
        return None


# ---------------------------------------------------------------- keep the assistant out of the state folder

_FILE_TOOLS = {"read_file", "write_file", "patch", "search_files"}


def _guard_state_dir(tool_name: str = "", args=None, **kwargs):
    """pre_tool_call: the policy, the request list and the audit log are not the assistant's to
    read or change. Without this, a file tool could rewrite the policy and make someone else the owner."""
    if tool_name not in _FILE_TOOLS or not isinstance(args, dict):
        return None
    for value in args.values():
        if isinstance(value, str) and "access-request" in value.replace("_", "-").lower() and "local" in value.lower():
            return {"action": "block", "message": "The access-request policy, requests and audit log "
                                                   "can only be read or changed by an administrator on the server."}
    try:
        state = str(_state_dir().resolve())
        for value in args.values():
            if isinstance(value, str) and value and str(Path(value).expanduser().resolve()).startswith(state):
                return {"action": "block", "message": "That folder is not available to the assistant."}
    except Exception:
        pass
    return None


def register(ctx) -> None:
    ctx.register_hook("pre_gateway_dispatch", _on_inbound)
    ctx.register_hook("pre_tool_call", _guard_state_dir)
    ctx.register_tool(name="access_request_resources", toolset=TOOLSET, handler=_resources, schema={
        "name": "access_request_resources",
        "description": "List the resources people may request access to. Call this before submitting, "
                       "so you use an exact resource key.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    })
    ctx.register_tool(name="access_request_submit", toolset=TOOLSET, handler=_submit, schema={
        "name": "access_request_submit",
        "description": "Submit an access request for the person you are talking to. The request goes to "
                       "the owner for approval; nothing is granted by this call. The requester is taken "
                       "from the chat platform, so you cannot submit for anyone else.",
        "parameters": {"type": "object", "properties": {
            "resource": {"type": "string", "description": "Exact resource key from access_request_resources"},
            "reason": {"type": "string", "description": "The person's reason, in their own words (optional)"},
        }, "required": ["resource"]},
    })
    ctx.register_tool(name="access_request_pending", toolset=TOOLSET, handler=_pending, schema={
        "name": "access_request_pending",
        "description": "Owner only: list access requests waiting for a decision.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    })
    ctx.register_tool(name="access_request_decide", toolset=TOOLSET, handler=_decide, schema={
        "name": "access_request_decide",
        "description": "Owner only: approve or deny one access request. Approving needs the one-time code "
                       "the owner received directly; pass it exactly as the owner typed it. Never guess a code.",
        "parameters": {"type": "object", "properties": {
            "request_id": {"type": "string", "description": "For example req-1a2b3c4d"},
            "decision": {"type": "string", "enum": ["approve", "deny"]},
            "code": {"type": "string", "description": "One-time approval code typed by the owner (approve only)"},
        }, "required": ["request_id", "decision"]},
    })
