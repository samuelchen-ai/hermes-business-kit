"""Hermes plugin: do not let "Let me check the files..." be the final answer.

Some models occasionally end a turn by announcing what they are about to do
and then doing nothing. The person asking gets a paragraph of intentions and
no answer. Hermes' built-in stall guards do not catch the form this takes
here (a long reply, after a tool has already run, ending in "Let me ...").

When a reply looks like that, this plugin:

1. replaces it with one short holding line, and
2. queues a follow-up turn in the same conversation telling the assistant to
   do what it announced and give the final answer.

It nudges at most once per conversation in any two-minute window, so it can
never loop. If the follow-up cannot be queued, the original reply is left
untouched.

Checked on 2026-12-03 in a live Slack chat (Hermes v0.23.5, qwen-plus) with a
stall that was asked for on purpose: the reply was replaced, Hermes admitted
the queued turn, and the answer with its source arrived about nine seconds
later. Not yet observed on a stall that happened by itself.

Needs this in the profile's config.yaml, because queuing a turn is a
permission Hermes does not grant by default:

    plugins:
      enabled: [finish-answer]
      entries:
        finish-answer:
          allow_gateway_injection: true
"""

from __future__ import annotations

import logging
import re
import threading
import time

logger = logging.getLogger(__name__)

NUDGE = (
    "You stopped before answering. Your last message only said what you were about to do. "
    "Do it now: call the tools you need, and then reply with the final answer only. "
    "Do not describe your steps."
)
HOLDING = "Still checking the documents - one moment."
HOLDING_ZH = "還在查詢文件，請稍候。"
COOLDOWN_SECONDS = 120

_SOURCE = re.compile(r"(?im)^.*\b(?:source|sources)\s*:|^.*(?:來源|来源)\s*[:：]")
_INTENT = re.compile(r"(?i)\b(?:let me|i['’]ll|i will|i need to|i['’]m going to|now i|next,? i|first,? i)\b")
# The announced step has to be about looking something up. Without this, ordinary
# closing sentences ("I'll act only after your confirmation") would be caught.
_LOOKUP = re.compile(
    r"(?i)\b(?:list|read|open|check|search|look|locate|find|review|load|scan|examine|go through)\w*\b"
    r".{0,80}\b(?:files?|folders?|directory|directories|documents?|docs|documentation|polic(?:y|ies)|faq|skill|resources?)\b"
)
_NUMBERED_TAIL = re.compile(r"^\s*\d+[.)]\s+\S")
_SENTENCES = re.compile(r"(?<=[.!?。！？])\s+|\n+")


def looks_unfinished(text: str) -> bool:
    """True when a reply ends on an announced next step instead of an answer."""
    t = (text or "").strip()
    if not t or len(t) > 2500:
        return False
    if _SOURCE.search(t):
        return False                      # a cited answer is finished
    parts = [s for s in _SENTENCES.split(t) if s.strip()]
    last = parts[-1].strip()
    if last.endswith(("?", "？")):
        return False                      # asking the person something is a legitimate stop
    if _INTENT.search(last) and _LOOKUP.search(last):
        return True
    # "Let me do both: 1. First ... 2. Then ..." - a plan, not an answer.
    lines = [line for line in t.splitlines() if line.strip()]
    if len(lines) >= 2 and _NUMBERED_TAIL.match(lines[-1]) and _INTENT.search("\n".join(lines[-4:])):
        tail = " ".join(lines[-4:]).lower()
        return bool(re.search(r"\b(first|then|next|after that)\b", tail))
    return False


def _mostly_chinese(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum("一" <= c <= "鿿" for c in letters) / len(letters) > 0.4


class _Nudger:
    def __init__(self, inject, session_key, clock=time.monotonic):
        self._inject = inject            # callable(text, session_key) -> bool
        self._session_key = session_key  # callable() -> str
        self._clock = clock
        self._last: dict = {}
        self._lock = threading.Lock()

    def on_output(self, response_text: str = "", platform: str = "", **kwargs):
        """transform_llm_output: return replacement text, or None to leave the reply alone."""
        try:
            if not looks_unfinished(response_text):
                return None
            key = self._session_key()
            if not key:
                return None              # no routable conversation (for example a one-shot CLI run)
            now = self._clock()
            with self._lock:
                if now - self._last.get(key, -1e9) < COOLDOWN_SECONDS:
                    return None          # already nudged this conversation: let the reply through
                self._last[key] = now
                for old in [k for k, ts in self._last.items() if now - ts > 3600]:
                    del self._last[old]
            if not self._inject(NUDGE, key):
                with self._lock:
                    self._last.pop(key, None)
                logger.warning("finish-answer: could not queue a follow-up turn; is allow_gateway_injection set?")
                return None
            logger.info("finish-answer: reply ended on an announced step; follow-up queued (platform=%s)", platform)
            return HOLDING_ZH if _mostly_chinese(response_text) else HOLDING
        except Exception:
            logger.exception("finish-answer hook failed")
            return None


def _current_session_key() -> str:
    try:
        from gateway.session_context import get_session_env
        return str(get_session_env("HERMES_SESSION_KEY") or "")
    except Exception:
        return ""


def register(ctx) -> None:
    def inject(text: str, session_key: str) -> bool:
        return bool(ctx.inject_message(text, role="user", session_key=session_key))

    ctx.register_hook("transform_llm_output", _Nudger(inject, _current_session_key).on_output)
