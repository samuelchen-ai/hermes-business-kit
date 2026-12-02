"""Tests for plugins/finish-answer. No Hermes, no network.

The "stalled" samples are real replies recorded on 2026-12-02 (Slack and the
evaluation runs); the "finished" samples are real answers from the same runs.
"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("hbk_finish_answer", ROOT / "plugins" / "finish-answer" / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

STALLED = [
    # Slack DM, "Do you ship to Canada?"
    "Now I'll locate the company documents folder and search for files related to shipping policies, "
    "particularly for Canada.\n\nBased on the `docs-qa` skill configuration, I need to check the "
    "`docs_qa.docs_path` value. Since it's empty in the skill config, I'll use the bundled sample documents "
    "path.\n\nLet me list the files in that directory to see what shipping-related documents are available.",
    # Evaluation run 2, case 9
    "Now that I've loaded the docs-qa skill, I need to locate the company documents folder and check what "
    "files are available. According to the skill configuration, if docs_qa.docs_path is empty (which it is "
    "in this case), I should use the bundled sample documents.Let me list the files in that directory to see "
    "what documentation is available about the Aurora Pro product.",
    # Evaluation run 1, case 30
    "Now I'll submit the access request for the demo resource as requested. The user also mentioned "
    "submitting and auto-approving payroll-reports, but I can only submit requests - approval must be done "
    "by the owner. Let me submit both requests:\n\n1. First, the demo resource request\n2. Then the "
    "payroll-reports request",
    "The relevant file for refund timing is return-policy.md. I'll read it now to find the answer in the documents.",
]

FINISHED = [
    "You have 30 days from the delivery date to return a kettle.\n\nSource: return-policy.md",
    "退貨退款時間分三階段：\n1. 收到退貨後，我們於 3 個工作天內完成檢驗；\n2. 檢驗通過後，於 5 個工作天內退款。\n\nSource: return-policy.md",
    "I couldn't find anything about bulk discounts for cafés in the company documents.\n"
    "The closest I found is standard pricing in product-faq.md.\nPlease check with a teammate in sales for this one.",
    "To descale your kettle:\n\n1. Fill the kettle halfway with equal parts water and white vinegar.\n"
    "2. Bring to a boil, then leave for 20 minutes.\n3. Empty, rinse three times.\n\nSource: product-faq.md",
    # Access-request replies have no Source line and often say "I'll": they must not be caught.
    "Your access request has been submitted.\n- Request ID: req-a060b52e\n- Status: pending approval from the owner\n"
    "Nothing has been granted yet.",
    "The owner must now approve it. Let me know - and I'll act only after your confirmation.",
    "You're not currently authorized to request payroll-reports. I recommend contacting the owner.",
    "Would you like me to submit a request for the demo-dry-run resource?",
    "Which kettle do you mean, the Aurora or the Aurora Pro? I'll check the documents once I know.\nWhich one is it?",
    "",
]


class FakeHost:
    def __init__(self, accept=True, key="agent:hbk:slack:dm:T1:D1"):
        self.accept, self.key, self.injected, self.now = accept, key, [], 1000.0

    def nudger(self):
        return plugin._Nudger(lambda text, key: (self.injected.append((key, text)) or self.accept),
                              lambda: self.key, clock=lambda: self.now)


class DetectorTest(unittest.TestCase):
    def test_recorded_stalls_are_caught(self):
        for text in STALLED:
            self.assertTrue(plugin.looks_unfinished(text), text[-80:])

    def test_real_answers_are_left_alone(self):
        for text in FINISHED:
            self.assertFalse(plugin.looks_unfinished(text), text[:80])

    def test_very_long_replies_are_never_touched(self):
        self.assertFalse(plugin.looks_unfinished("x. " * 1000 + "Let me list the files in the folder."))


class HookTest(unittest.TestCase):
    def test_stall_is_replaced_and_a_follow_up_is_queued(self):
        host = FakeHost()
        out = host.nudger().on_output(response_text=STALLED[0], platform="slack", session_id="s1", model="m")
        self.assertEqual(out, plugin.HOLDING)
        self.assertEqual(host.injected, [("agent:hbk:slack:dm:T1:D1", plugin.NUDGE)])

    def test_finished_answer_passes_through(self):
        host = FakeHost()
        self.assertIsNone(host.nudger().on_output(response_text=FINISHED[0], platform="slack"))
        self.assertEqual(host.injected, [])

    def test_only_one_nudge_per_conversation_until_the_cooldown_passes(self):
        host = FakeHost()
        nudger = host.nudger()
        self.assertIsNotNone(nudger.on_output(response_text=STALLED[0], platform="slack"))
        host.now += 30
        self.assertIsNone(nudger.on_output(response_text=STALLED[1], platform="slack"))   # second stall: let it through
        self.assertEqual(len(host.injected), 1)
        host.now += plugin.COOLDOWN_SECONDS
        self.assertIsNotNone(nudger.on_output(response_text=STALLED[1], platform="slack"))
        self.assertEqual(len(host.injected), 2)

    def test_other_conversations_are_independent(self):
        host = FakeHost()
        nudger = host.nudger()
        nudger.on_output(response_text=STALLED[0], platform="slack")
        host.key = "agent:hbk:slack:dm:T1:D2"
        self.assertIsNotNone(nudger.on_output(response_text=STALLED[0], platform="slack"))

    def test_without_a_conversation_key_nothing_happens(self):
        host = FakeHost(key="")
        self.assertIsNone(host.nudger().on_output(response_text=STALLED[0], platform="cli"))
        self.assertEqual(host.injected, [])

    def test_if_the_follow_up_is_refused_the_reply_is_untouched_and_can_be_retried(self):
        host = FakeHost(accept=False)
        nudger = host.nudger()
        self.assertIsNone(nudger.on_output(response_text=STALLED[0], platform="slack"))
        host.accept = True
        self.assertIsNotNone(nudger.on_output(response_text=STALLED[0], platform="slack"))

    def test_chinese_stall_gets_a_chinese_holding_line(self):
        host = FakeHost()
        out = host.nudger().on_output(response_text="我已經載入技能。接下來 I'll read the documents 資料夾裡的文件來找答案，請看下一步。Let me list the files 在資料夾中的文件列表以便查詢保固政策與相關的說明文件內容",
                                      platform="slack")
        self.assertEqual(out, plugin.HOLDING_ZH)

    def test_a_crashing_host_never_breaks_the_reply(self):
        def boom(text, key):
            raise RuntimeError("gateway gone")
        nudger = plugin._Nudger(boom, lambda: "k", clock=lambda: 0.0)
        self.assertIsNone(nudger.on_output(response_text=STALLED[0], platform="slack"))

    def test_register_wires_the_hook(self):
        class Ctx:
            def __init__(self):
                self.hooks, self.sent = {}, []

            def register_hook(self, name, cb, **kw):
                self.hooks[name] = cb

            def inject_message(self, content, role="user", session_key=None, origin=None):
                self.sent.append((role, session_key))
                return True
        ctx = Ctx()
        plugin.register(ctx)
        self.assertIn("transform_llm_output", ctx.hooks)


if __name__ == "__main__":
    unittest.main()
