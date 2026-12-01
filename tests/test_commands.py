"""命令分支测试：用假的飞书 API，不联网。"""

from __future__ import annotations

import unittest
from unittest import mock

from bridge.channels.feishu import IncomingMessage
from bridge.main import Bridge, Job
from bridge.session import SessionStore


class FakeAPI:
    def __init__(self) -> None:
        self.cards = []
        self.texts = []
        self.patches = []

    def send_card(self, chat_id, card):
        self.cards.append(card)
        return f"mid-{len(self.cards)}"

    def patch_card(self, message_id, card):
        self.patches.append((message_id, card))
        return True

    def reply_text(self, message_id, text):
        self.texts.append(text)
        return True


def _msg(text: str, chat_id: str = "oc-test") -> IncomingMessage:
    return IncomingMessage(
        event_id="ev",
        message_id="om",
        chat_id=chat_id,
        chat_type="p2p",
        sender_open_id="ou-user",
        text=text,
    )


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = mock.MagicMock()
        self.cfg.feishu.allowed_open_ids = []
        self.cfg.bridge.model = "flash"
        self.cfg.bridge.progress_interval = 0.1
        self.cfg.bridge.max_turn_wait = 5
        with mock.patch.object(SessionStore, "_load", lambda self: None):
            self.bridge = Bridge(self.cfg)
        self.api = FakeAPI()
        self.bridge.api = self.api

    def test_help_sends_card(self):
        self.bridge._handle(Job(msg=_msg("/help")))
        self.assertEqual(len(self.api.cards), 1)
        self.assertEqual(self.api.cards[0]["header"]["template"], "turquoise")

    def test_new_resets_session(self):
        st = self.bridge.sessions.get("oc-test")
        st.conversation_id = "old-conv"
        st.turns = 3
        self.bridge._handle(Job(msg=_msg("/new")))
        self.assertEqual(self.bridge.sessions.get("oc-test").conversation_id, "")
        self.assertIn("新会话", self.api.texts[0])

    def test_status_shows_conversation(self):
        self.bridge.sessions.get("oc-test").conversation_id = "abc-123"
        self.bridge._handle(Job(msg=_msg("/status")))
        self.assertIn("abc-123", self.api.texts[0])

    def test_guard_allows_everyone_when_empty(self):
        self.cfg.feishu.allowed_open_ids = []
        self.assertTrue(self.bridge._is_allowed(_msg("hi")))

    def test_guard_blocks_unknown_user(self):
        self.cfg.feishu.allowed_open_ids = ["ou-someone-else"]
        self.assertFalse(self.bridge._is_allowed(_msg("hi")))

    def test_guard_allows_listed_user(self):
        self.cfg.feishu.allowed_open_ids = ["ou-user"]
        self.assertTrue(self.bridge._is_allowed(_msg("hi")))


if __name__ == "__main__":
    unittest.main()
