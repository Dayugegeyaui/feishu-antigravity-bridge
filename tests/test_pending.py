"""等待确认流程的测试：不改网络，用假的客户端。"""

from __future__ import annotations

import unittest
from unittest import mock

from bridge.antigravity_client import Question, QuestionOption
from bridge.channels.feishu import IncomingMessage
from bridge.main import Bridge, Job
from bridge.session import SessionStore


class FakeAPI:
    def __init__(self):
        self.cards = []
        self.texts = []
        self.patches = []

    def send_card(self, chat_id, card):
        self.cards.append(card)
        return f"mid-{len(self.cards)}"

    def patch_card(self, mid, card):
        self.patches.append((mid, card))
        return True

    def reply_text(self, mid, text):
        self.texts.append(text)
        return True


class FakeClient:
    def __init__(self):
        self.answers = []
        self.messages = []
        self.turbo = True

    def health(self):
        return True

    def turbo_enabled(self):
        return self.turbo

    def ensure_turbo(self):
        return self.turbo

    def get_permission_preset(self):
        return "AGENT_PERMISSION_PRESET_TURBO" if self.turbo else "AGENT_PERMISSION_PRESET_DEFAULT"

    def answer_question(self, cid, answers, step_index=None):
        self.answers.append((cid, answers))
        return {}

    def send_message(self, cid, content, title=""):
        self.messages.append((cid, content))


def _msg(text, chat="oc-1"):
    return IncomingMessage(event_id="e", message_id="m", chat_id=chat,
                           chat_type="p2p", sender_open_id="ou-u", text=text)


class PendingAnswerTest(unittest.TestCase):
    def setUp(self):
        self.cfg = mock.MagicMock()
        self.cfg.feishu.allowed_open_ids = []
        self.cfg.bridge.model = "flash"
        self.cfg.bridge.autonomous = False
        with mock.patch.object(SessionStore, "_load", lambda s: None):
            self.bridge = Bridge(self.cfg)
        self.api = FakeAPI()
        self.client = FakeClient()
        self.bridge.api = self.api
        self.bridge._ag = self.client

    def test_no_pending_returns_false(self):
        self.assertFalse(self.bridge._resolve_pending("oc-1", "1"))

    def test_numeric_answer_maps_to_option_text(self):
        st = self.bridge.sessions.get("oc-1")
        st.conversation_id = "c1"
        st.pending_questions = [Question(
            index=0, prompt="选一个",
            options=[QuestionOption("1", "TypeScript"), QuestionOption("2", "Python")],
        )]
        ok = self.bridge._resolve_pending("oc-1", "2")
        self.assertTrue(ok)
        self.assertEqual(self.client.answers[0][1], ["Python"])
        self.assertEqual(self.bridge.sessions.get("oc-1").pending_questions, [])

    def test_freeform_answer_passes_through(self):
        st = self.bridge.sessions.get("oc-1")
        st.conversation_id = "c1"
        st.pending_questions = [Question(index=0, prompt="?", options=[])]
        self.assertTrue(self.bridge._resolve_pending("oc-1", "用 Rust 写"))
        self.assertEqual(self.client.answers[0][1], ["用 Rust 写"])

    def test_out_of_range_number_passes_through(self):
        st = self.bridge.sessions.get("oc-1")
        st.conversation_id = "c1"
        st.pending_questions = [Question(index=0, prompt="?", options=[QuestionOption("1", "A")])]
        self.assertTrue(self.bridge._resolve_pending("oc-1", "9"))
        self.assertEqual(self.client.answers[0][1], ["9"])

    def test_turbo_command_reports_state(self):
        self.bridge._handle(Job(msg=_msg("/turbo")))
        self.assertTrue(any("TURBO" in t for t in self.api.texts))


if __name__ == "__main__":
    unittest.main()
