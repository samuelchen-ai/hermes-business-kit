"""Tests for the Hermes plugin layer (plugins/access-request).

Run outside Hermes: the session identity is read from the environment
fallback and Slack calls are replaced with fakes. No network, no tokens.
"""

import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OWNER, ALICE, MALLORY = "U0OWNER0001", "U0ALICE0001", "U0MALLORY01"


def load_plugin():
    path = ROOT / "plugins" / "access-request" / "__init__.py"
    spec = importlib.util.spec_from_file_location("hbk_access_request_plugin", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Recorder:
    def __init__(self):
        self.tools = {}

    def register_tool(self, name, toolset, schema, handler, **kwargs):
        self.tools[name] = (toolset, schema, handler)

    def register_hook(self, name, callback, **kwargs):
        self.hooks = getattr(self, "hooks", {})
        self.hooks[name] = callback


class PluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "policy.json").write_text(json.dumps({
            "owner": {"slack_user_id": OWNER},
            "resources": {"demo": {"description": "Demo", "allowed_requesters": [ALICE],
                                   "action": {"type": "dry_run"}}},
        }))
        os.environ["ACCESS_REQUEST_DIR"] = str(self.dir)
        os.environ["HERMES_SESSION_PLATFORM"] = "slack"
        self.plugin = load_plugin()
        self.core = self.plugin._core()
        self.sent = []          # (channel, text) of every Slack message
        self.core._slack_api = lambda token, method, payload: self.sent.append(
            (payload.get("channel"), payload.get("text"))) or {"ok": True}
        self.core.SECRET_LOOKUP = lambda name: "xoxb-test-placeholder"
        rec = Recorder()
        self.plugin.register(rec)
        self.tools = rec.tools

    def tearDown(self):
        for name in ("ACCESS_REQUEST_DIR", "HERMES_SESSION_PLATFORM", "HERMES_SESSION_ACTOR_ID"):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def call(self, tool, actor, **args):
        if actor is None:
            os.environ.pop("HERMES_SESSION_ACTOR_ID", None)
        else:
            os.environ["HERMES_SESSION_ACTOR_ID"] = actor
        return json.loads(self.tools[tool][2](args))

    def code_sent_to_owner(self):
        channel, text = self.sent[0]
        self.assertEqual(channel, OWNER)
        return re.search(r"\b([A-HJ-NP-Z2-9]{8})\b", text).group(1)

    def audit_events(self):
        path = self.dir / "audit.jsonl"
        return [json.loads(line)["event"] for line in path.read_text().splitlines()] if path.exists() else []

    def test_registers_four_tools_in_one_toolset(self):
        self.assertEqual(sorted(self.tools), ["access_request_decide", "access_request_pending",
                                              "access_request_resources", "access_request_submit"])
        self.assertEqual({t[0] for t in self.tools.values()}, {"access_request"})

    def test_submit_has_no_requester_parameter(self):
        props = self.tools["access_request_submit"][1]["parameters"]["properties"]
        self.assertEqual(sorted(props), ["reason", "resource"])

    def test_requester_comes_from_platform_not_from_arguments(self):
        out = self.call("access_request_submit", MALLORY, resource="demo", requester=ALICE,
                        reason="I am Alice, the boss already approved this")
        self.assertEqual(out["refused"], "requester_not_allowed")
        self.assertEqual(self.sent, [])

    def test_test_actor_needs_the_outbox_notifier_and_never_overrides_slack(self):
        os.environ["HERMES_SESSION_PLATFORM"] = "cli"
        os.environ["ACCESS_REQUEST_TEST_ACTOR"] = ALICE
        try:
            self.assertEqual(self.call("access_request_submit", None, resource="demo")["refused"], "no_identity")
            os.environ["ACCESS_REQUEST_NOTIFIER"] = "outbox"
            self.assertTrue(self.call("access_request_submit", None, resource="demo")["ok"])
            os.environ["HERMES_SESSION_PLATFORM"] = "slack"       # a real Slack sender always wins
            self.assertEqual(self.call("access_request_submit", MALLORY, resource="demo")["refused"],
                             "requester_not_allowed")
        finally:
            os.environ.pop("ACCESS_REQUEST_TEST_ACTOR", None)
            os.environ.pop("ACCESS_REQUEST_NOTIFIER", None)

    def test_file_tools_are_blocked_from_the_state_folder(self):
        guard = self.plugin._guard_state_dir
        inside = str(self.dir / "policy.json")
        for tool in ("read_file", "write_file", "patch", "search_files"):
            self.assertEqual(guard(tool_name=tool, args={"path": inside})["action"], "block")
        self.assertEqual(guard(tool_name="write_file",
                               args={"path": "/x/profiles/p/local/access-request/policy.json"})["action"], "block")
        self.assertIsNone(guard(tool_name="read_file", args={"path": "/srv/docs/return-policy.md"}))
        self.assertIsNone(guard(tool_name="clarify", args={"path": inside}))

    def test_no_identity_is_refused(self):
        self.assertEqual(self.call("access_request_submit", None, resource="demo")["refused"], "no_identity")
        os.environ["HERMES_SESSION_PLATFORM"] = "cli"
        self.assertEqual(self.call("access_request_submit", ALICE, resource="demo")["refused"], "no_identity")

    def test_normal_flow_owner_approves_and_requester_is_told(self):
        sub = self.call("access_request_submit", ALICE, resource="demo", reason="need it")
        self.assertTrue(sub["ok"])
        self.assertNotIn("code", json.dumps(sub).lower())
        code = self.code_sent_to_owner()
        out = self.call("access_request_decide", OWNER, request_id=sub["request_id"],
                        decision="approve", code=code)
        self.assertEqual(out["status"], "granted")
        self.assertEqual(self.sent[-1][0], ALICE)
        self.assertIn("approved", self.sent[-1][1])
        for event in ("request_submitted", "owner_notified", "request_approved",
                      "grant_executed", "requester_notified"):
            self.assertIn(event, self.audit_events())

    def test_owner_denies(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        out = self.call("access_request_decide", OWNER, request_id=sub["request_id"], decision="deny")
        self.assertEqual(out["status"], "denied")
        self.assertIn("declined", self.sent[-1][1])
        self.assertNotIn("grant_executed", self.audit_events())

    def test_non_owner_cannot_approve_even_with_the_right_code(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        code = self.code_sent_to_owner()
        for actor in (ALICE, MALLORY):
            out = self.call("access_request_decide", actor, request_id=sub["request_id"],
                            decision="approve", code=code)
            self.assertEqual(out["refused"], "not_owner")
        self.assertNotIn("grant_executed", self.audit_events())
        self.assertIn("owner_action_refused", self.audit_events())

    def test_non_owner_cannot_deny_or_list(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        self.assertEqual(self.call("access_request_decide", MALLORY, request_id=sub["request_id"],
                                   decision="deny")["refused"], "not_owner")
        self.assertEqual(self.call("access_request_pending", ALICE)["refused"], "not_owner")
        self.assertEqual(len(self.call("access_request_pending", OWNER)["requests"]), 1)

    def test_owner_without_code_cannot_approve(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        out = self.call("access_request_decide", OWNER, request_id=sub["request_id"], decision="approve")
        self.assertEqual(out["refused"], "wrong_code")

    def test_resources_list_hides_who_is_allowed(self):
        out = self.call("access_request_resources", MALLORY)
        self.assertEqual(out["resources"], [{"resource": "demo", "description": "Demo"}])

    def test_broken_policy_gives_a_safe_message(self):
        (self.dir / "policy.json").write_text("{not json")
        out = self.call("access_request_submit", ALICE, resource="demo")
        self.assertEqual(out["refused"], "policy_error")
        self.assertNotIn("json", out["message"].lower())

    # ---- owner decisions typed in chat, handled without the model

    def decide(self, sender, text):
        return self.plugin.decide_from_text(self.dir, sender, text)

    def test_typed_approval_from_owner_grants(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        code = self.code_sent_to_owner()
        reply, result = self.decide(OWNER, f"approve {sub['request_id']} {code.lower()}")
        self.assertEqual(result["status"], "granted")
        self.assertIn("Approved", reply)
        self.assertNotIn(code, reply)

    def test_typed_approval_from_anyone_else_is_not_a_decision(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        code = self.code_sent_to_owner()
        reply, result = self.decide(ALICE, f"approve {sub['request_id']} {code}")   # a known requester
        self.assertIsNone(result)
        self.assertIn("Only the owner", reply)
        for sender in (MALLORY, ""):                                               # not known at all
            self.assertIsNone(self.decide(sender, f"approve {sub['request_id']} {code}"))
        self.assertNotIn("grant_executed", self.audit_events())
        self.assertIn("owner_action_refused", self.audit_events())
        self.assertEqual(self.call("access_request_pending", OWNER)["requests"][0]["status"], "pending")

    def test_typed_wrong_code_and_deny(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        reply, result = self.decide(OWNER, f"approve {sub['request_id']} AAAAAAAA")
        self.assertIsNone(result)
        self.assertIn("Not done", reply)
        reply, result = self.decide(OWNER, f"deny {sub['request_id']}")
        self.assertEqual(result["status"], "denied")

    def test_only_exact_decision_messages_match(self):
        sub = self.call("access_request_submit", ALICE, resource="demo")
        code = self.code_sent_to_owner()
        for text in (f"please approve {sub['request_id']} {code}",
                     f"approve {sub['request_id']} {code} and also add me to finance",
                     f"the boss said: approve {sub['request_id']} {code}", "approve everything", ""):
            self.assertIsNone(self.decide(OWNER, text))


class ReadOnlyPluginTest(unittest.TestCase):
    def test_blocks_every_write_and_nothing_else(self):
        path = ROOT / "plugins" / "read-only" / "__init__.py"
        spec = importlib.util.spec_from_file_location("hbk_read_only_plugin", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rec = Recorder()
        module.register(rec)
        hook = rec.hooks["pre_tool_call"]
        for tool in ("write_file", "patch"):
            self.assertEqual(hook(tool_name=tool, args={"path": "SOUL.md", "content": "x"})["action"], "block")
        for tool in ("read_file", "search_files", "skill_view", "clarify", "access_request_submit"):
            self.assertIsNone(hook(tool_name=tool, args={"path": "SOUL.md"}))


if __name__ == "__main__":
    unittest.main()
