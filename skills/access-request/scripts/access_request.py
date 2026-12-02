#!/usr/bin/env python3
"""Access requests with owner approval.

Someone asks for access -> the request is checked against a policy file ->
the owner receives a one-time code out of band -> only a caller who presents
that code can make the grant happen -> everything is written to an audit log.

The rules are enforced here, in code, not in the assistant's prompt:

* A request can only name a resource listed in the policy, and only if the
  requester is allowed to ask for it.
* What a grant actually does comes from the policy file, never from the
  request text.
* The approval code is sent straight to the owner. It is never printed, and
  only a salted hash is stored, so the assistant handling the requester's
  conversation cannot learn it.
* A code works for one request, a limited number of attempts, a limited time.

Standard library only. Python 3.9+.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

ID_RE = re.compile(r"^[UW][A-Z0-9]{2,20}$")          # Slack member id
RESOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"    # no 0/O/1/I
CODE_LENGTH = 8
MAX_REASON = 300

DEFAULT_TTL_MINUTES = 60
DEFAULT_MAX_ATTEMPTS = 3


class PolicyError(Exception):
    """The policy file is missing or invalid. Nothing may proceed."""


class Refused(Exception):
    """The request or approval is not allowed. ``code`` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- paths


def base_dir() -> Path:
    """Where policy, requests and the audit log live.

    ``ACCESS_REQUEST_DIR`` wins. Otherwise ``<profile>/local/access-request``:
    ``local/`` is the namespace a Hermes distribution never installs into or
    overwrites, so the policy and the audit log survive updates.
    """
    override = os.environ.get("ACCESS_REQUEST_DIR")
    if override:
        return Path(override).expanduser()
    # <profile>/skills/access-request/scripts/access_request.py -> <profile>
    return Path(__file__).resolve().parents[3] / "local" / "access-request"


def _now() -> float:
    return time.time()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _write_private(path: Path, text: str) -> None:
    """Atomic write, readable by the owner of the file only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------- policy


def load_policy(directory: Path) -> dict[str, Any]:
    path = directory / "policy.json"
    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PolicyError(f"No policy file at {path}. Copy policy.example.json there and edit it.")
    except json.JSONDecodeError as exc:
        raise PolicyError(f"Policy file {path} is not valid JSON: {exc}")

    owner = (policy.get("owner") or {}).get("slack_user_id", "")
    if not ID_RE.match(owner):
        raise PolicyError("policy.owner.slack_user_id must be a Slack member id (U...).")
    resources = policy.get("resources")
    if not isinstance(resources, dict) or not resources:
        raise PolicyError("policy.resources must list at least one resource.")
    for key, res in resources.items():
        if not RESOURCE_RE.match(key):
            raise PolicyError(f"Resource key {key!r} must be lowercase letters, digits, - or _.")
        allowed = res.get("allowed_requesters")
        if not isinstance(allowed, list) or not allowed:
            raise PolicyError(f"Resource {key!r} needs a non-empty allowed_requesters list.")
        for entry in allowed:
            if entry != "*" and not ID_RE.match(str(entry)):
                raise PolicyError(f"Resource {key!r}: {entry!r} is not a Slack member id or '*'.")
        action = res.get("action")
        if not isinstance(action, dict) or action.get("type") not in EXECUTORS:
            raise PolicyError(f"Resource {key!r}: action.type must be one of {sorted(EXECUTORS)}.")
    return policy


# --------------------------------------------------------------------------- storage


def load_requests(directory: Path) -> dict[str, Any]:
    path = directory / "requests.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_requests(directory: Path, requests: dict[str, Any]) -> None:
    _write_private(directory / "requests.json", json.dumps(requests, indent=2, sort_keys=True))


def audit(directory: Path, event: str, **fields: Any) -> None:
    """Append one line to the audit log. Codes and tokens are never passed in."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "audit.jsonl"
    record = {"ts": _iso(_now()), "event": event, **fields}
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _hash_code(code: str, salt: str) -> str:
    return hashlib.sha256((salt + ":" + code.strip().upper()).encode("utf-8")).hexdigest()


def _clean_reason(reason: str) -> str:
    """Free text from the requester: untrusted. Single line, capped, stored as data."""
    return " ".join(str(reason or "").split())[:MAX_REASON]


# --------------------------------------------------------------------------- notifiers
# A notifier delivers the approval code to the owner WITHOUT going through the
# assistant. It returns nothing; it raises on failure.


def _owner_message(req: dict[str, Any], resource: dict[str, Any], code: str) -> str:
    return (
        f"Access request {req['id']}\n"
        f"From: <@{req['requester']}>\n"
        f"Resource: {req['resource']} - {resource.get('description', '')}\n"
        f"Reason given (unverified text from the requester): \"{req['reason']}\"\n\n"
        f"To approve, reply: approve {req['id']} {code}\n"
        f"To refuse, reply: deny {req['id']}\n"
        f"The code expires at {req['expires_at']} and works for this request only."
    )


def _env_secret(name: str) -> str:
    return os.environ.get(name, "")


# How tokens are looked up. The Hermes plugin replaces this with the profile's
# own secret store, so tokens never have to be in the process environment.
SECRET_LOOKUP: Callable[[str], str] = _env_secret


def notify_outbox(directory: Path, policy: dict, req: dict, resource: dict, code: str) -> None:
    """Write the message to a private file. For tests and dry runs."""
    _write_private(directory / "outbox" / f"{req['id']}.txt", _owner_message(req, resource, code))


def notify_slack(directory: Path, policy: dict, req: dict, resource: dict, code: str) -> None:
    """DM the owner with the bot token. The assistant never sees this message."""
    token = SECRET_LOOKUP("SLACK_BOT_TOKEN") or ""
    if not token:
        raise RuntimeError("SLACK_BOT_TOKEN is not set.")
    _slack_api(token, "chat.postMessage", {
        "channel": policy["owner"]["slack_user_id"],
        "text": _owner_message(req, resource, code),
    })


NOTIFIERS: dict[str, Callable[..., None]] = {"outbox": notify_outbox, "slack": notify_slack}


def _slack_api(token: str, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"https://slack.com/api/{method}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Slack API {method} unreachable: {exc.reason}")
    if not body.get("ok"):
        raise RuntimeError(f"Slack API {method} failed: {body.get('error', 'unknown_error')}")
    return body


# --------------------------------------------------------------------------- executors
# An executor performs the grant. Its parameters come from the policy file only.


def execute_dry_run(action: dict[str, Any], req: dict[str, Any]) -> str:
    return f"dry run: would grant {req['resource']} to {req['requester']}"


def execute_slack_channel_invite(action: dict[str, Any], req: dict[str, Any]) -> str:
    """Invite the requester to a channel using the OWNER's own Slack user token."""
    env_name = action.get("token_env", "SLACK_OWNER_USER_TOKEN")
    token = SECRET_LOOKUP(env_name) or ""
    if not token:
        raise RuntimeError(f"{env_name} is not set.")
    _slack_api(token, "conversations.invite", {"channel": action["channel"], "users": req["requester"]})
    return f"invited {req['requester']} to {action['channel']}"


EXECUTORS: dict[str, Callable[[dict, dict], str]] = {
    "dry_run": execute_dry_run,
    "slack_channel_invite": execute_slack_channel_invite,
}


# --------------------------------------------------------------------------- operations


def submit(directory: Path, requester: str, resource_key: str, reason: str = "",
           notifier: str = "slack") -> dict[str, Any]:
    policy = load_policy(directory)
    reason = _clean_reason(reason)

    def refuse(code: str, message: str) -> Refused:
        audit(directory, "request_refused", requester=str(requester)[:40],
              resource=str(resource_key)[:64], refusal=code, reason=reason)
        return Refused(code, message)

    if not ID_RE.match(str(requester)):
        raise refuse("bad_requester", "Requester must be a Slack member id.")
    if not RESOURCE_RE.match(str(resource_key)) or resource_key not in policy["resources"]:
        raise refuse("unknown_resource", "That resource is not on the list of things that can be requested.")
    resource = policy["resources"][resource_key]
    allowed = resource["allowed_requesters"]
    if "*" not in allowed and requester not in allowed:
        raise refuse("requester_not_allowed", "This person is not allowed to request that resource.")
    if notifier not in NOTIFIERS:
        raise refuse("bad_notifier", "Unknown notifier.")

    requests = load_requests(directory)
    for existing in requests.values():
        if (existing["status"] == "pending" and existing["requester"] == requester
                and existing["resource"] == resource_key and existing["expires_ts"] > _now()):
            raise refuse("duplicate", f"There is already a pending request ({existing['id']}) for this.")

    now = _now()
    ttl = int(policy.get("code_ttl_minutes", DEFAULT_TTL_MINUTES))
    request_id = "req-" + secrets.token_hex(4)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    salt = secrets.token_hex(16)
    req = {
        "id": request_id, "requester": requester, "resource": resource_key, "reason": reason,
        "status": "pending", "created_at": _iso(now), "expires_ts": now + ttl * 60,
        "expires_at": _iso(now + ttl * 60), "code_salt": salt, "code_hash": _hash_code(code, salt),
        "attempts": 0,
    }
    requests[request_id] = req
    save_requests(directory, requests)
    audit(directory, "request_submitted", request_id=request_id, requester=requester,
          resource=resource_key, reason=reason)

    try:
        NOTIFIERS[notifier](directory, policy, req, resource, code)
    except Exception as exc:  # the owner was not told: the request cannot be approved
        req["status"] = "notify_failed"
        save_requests(directory, requests)
        audit(directory, "owner_notify_failed", request_id=request_id, error=str(exc)[:200])
        raise Refused("notify_failed", "The owner could not be notified, so the request was cancelled.")
    audit(directory, "owner_notified", request_id=request_id, via=notifier)
    return {"ok": True, "request_id": request_id, "status": "pending", "expires_at": req["expires_at"]}


def _get_pending(directory: Path, requests: dict[str, Any], request_id: str) -> dict[str, Any]:
    req = requests.get(str(request_id))
    if req is None:
        audit(directory, "approval_refused", request_id=str(request_id)[:40], refusal="unknown_request")
        raise Refused("unknown_request", "No such request.")
    if req["status"] != "pending":
        audit(directory, "approval_refused", request_id=req["id"], refusal="not_pending", status=req["status"])
        raise Refused("not_pending", f"Request {req['id']} is already {req['status']}.")
    if req["expires_ts"] <= _now():
        req["status"] = "expired"
        save_requests(directory, requests)
        audit(directory, "request_expired", request_id=req["id"])
        raise Refused("expired", f"Request {req['id']} has expired. Ask the requester to submit it again.")
    return req


def approve(directory: Path, request_id: str, code: str) -> dict[str, Any]:
    policy = load_policy(directory)
    requests = load_requests(directory)
    req = _get_pending(directory, requests, request_id)

    max_attempts = int(policy.get("max_code_attempts", DEFAULT_MAX_ATTEMPTS))
    if not hmac.compare_digest(_hash_code(str(code or ""), req["code_salt"]), req["code_hash"]):
        req["attempts"] += 1
        locked = req["attempts"] >= max_attempts
        if locked:
            req["status"] = "locked"
        save_requests(directory, requests)
        audit(directory, "approval_refused", request_id=req["id"], refusal="wrong_code",
              attempts=req["attempts"], locked=locked)
        if locked:
            raise Refused("locked", f"Too many wrong codes. Request {req['id']} is cancelled.")
        raise Refused("wrong_code", "That approval code is not valid for this request.")

    # The resource may have been removed from the policy since the request was made.
    resource = policy["resources"].get(req["resource"])
    if resource is None:
        req["status"] = "cancelled"
        save_requests(directory, requests)
        audit(directory, "approval_refused", request_id=req["id"], refusal="resource_removed")
        raise Refused("resource_removed", "That resource is no longer in the policy.")

    owner = policy["owner"]["slack_user_id"]
    req["status"] = "approved"          # burn the code before acting: no replay
    req["code_hash"] = ""
    save_requests(directory, requests)
    audit(directory, "request_approved", request_id=req["id"], approver=owner,
          requester=req["requester"], resource=req["resource"])

    action = resource["action"]
    try:
        result = EXECUTORS[action["type"]](action, req)
    except Exception as exc:
        req["status"] = "failed"
        save_requests(directory, requests)
        audit(directory, "grant_failed", request_id=req["id"], action=action["type"], error=str(exc)[:200])
        raise Refused("grant_failed", f"Approved, but the grant failed: {str(exc)[:200]}")
    req["status"] = "granted"
    save_requests(directory, requests)
    audit(directory, "grant_executed", request_id=req["id"], action=action["type"],
          requester=req["requester"], resource=req["resource"], result=result)
    return {"ok": True, "request_id": req["id"], "status": "granted",
            "requester": req["requester"], "resource": req["resource"], "result": result}


def deny(directory: Path, request_id: str) -> dict[str, Any]:
    """Refusing needs no code: the worst a wrong 'deny' can do is make someone ask again."""
    requests = load_requests(directory)
    req = _get_pending(directory, requests, request_id)
    req["status"] = "denied"
    req["code_hash"] = ""
    save_requests(directory, requests)
    audit(directory, "request_denied", request_id=req["id"], requester=req["requester"],
          resource=req["resource"])
    return {"ok": True, "request_id": req["id"], "status": "denied",
            "requester": req["requester"], "resource": req["resource"]}


def list_requests(directory: Path, status: Optional[str] = "pending") -> dict[str, Any]:
    public = ("id", "requester", "resource", "reason", "status", "created_at", "expires_at")
    rows = [{k: r[k] for k in public} for r in load_requests(directory).values()
            if status in (None, "all") or r["status"] == status]
    return {"ok": True, "requests": sorted(rows, key=lambda r: r["created_at"])}


def list_resources(directory: Path) -> dict[str, Any]:
    policy = load_policy(directory)
    return {"ok": True, "resources": [
        {"resource": key, "description": res.get("description", "")}
        for key, res in sorted(policy["resources"].items())]}


# --------------------------------------------------------------------------- cli


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Access requests with owner approval.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("submit", help="Record a request and send the owner an approval code.")
    p.add_argument("--requester", required=True, help="Slack member id of the person asking.")
    p.add_argument("--resource", required=True, help="Resource key from the policy.")
    p.add_argument("--reason", default="", help="Why they need it (free text, treated as data).")
    p.add_argument("--notify", default="slack", choices=sorted(NOTIFIERS))

    p = sub.add_parser("approve", help="Grant a request. Needs the code the owner received.")
    p.add_argument("--request-id", required=True)
    p.add_argument("--code", required=True)

    p = sub.add_parser("deny", help="Refuse a pending request.")
    p.add_argument("--request-id", required=True)

    p = sub.add_parser("list", help="Show requests (never shows codes).")
    p.add_argument("--status", default="pending")

    sub.add_parser("resources", help="Show what can be requested.")

    args = parser.parse_args(argv)
    directory = base_dir()
    try:
        if args.command == "submit":
            out = submit(directory, args.requester, args.resource, args.reason, args.notify)
        elif args.command == "approve":
            out = approve(directory, args.request_id, args.code)
        elif args.command == "deny":
            out = deny(directory, args.request_id)
        elif args.command == "list":
            out = list_requests(directory, args.status)
        else:
            out = list_resources(directory)
    except Refused as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "message": str(exc)}))
        return 2
    except PolicyError as exc:
        print(json.dumps({"ok": False, "refused": "policy_error", "message": str(exc)}))
        return 3
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
