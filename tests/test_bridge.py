"""离线单元测试：不依赖飞书网络和 Antigravity 运行。"""

from __future__ import annotations

import json
import unittest

from bridge.cards import answer_card, error_card, help_card, progress_card
from bridge.channels.feishu import parse_message_event


def _event(text: str = "hello", message_type: str = "text", mentions=None) -> dict:
    return {
        "header": {"event_id": "ev-1"},
        "event": {
            "message": {
                "message_id": "om-1",
                "chat_id": "oc-1",
                "chat_type": "p2p",
                "message_type": message_type,
                "content": json.dumps({"text": text}, ensure_ascii=False),
                "mentions": mentions or [],
            },
            "sender": {"sender_id": {"open_id": "ou-user"}},
        },
    }


class ParseEventTest(unittest.TestCase):
    def test_plain_text(self):
        msg = parse_message_event(_event("你好"))
        self.assertIsNotNone(msg)
        self.assertEqual(msg.text, "你好")
        self.assertEqual(msg.chat_id, "oc-1")
        self.assertEqual(msg.sender_open_id, "ou-user")
        self.assertEqual(msg.event_id, "ev-1")

    def test_mention_is_stripped(self):
        msg = parse_message_event(_event("@_user_1 帮我看下", mentions=[{"key": "@_user_1"}]))
        self.assertIsNotNone(msg)
        self.assertEqual(msg.text, "帮我看下")
        self.assertTrue(msg.is_mention)

    def test_non_text_is_ignored(self):
        self.assertIsNone(parse_message_event(_event(message_type="image")))

    def test_empty_text_is_ignored(self):
        self.assertIsNone(parse_message_event(_event("   ")))

    def test_broken_json_content(self):
        body = _event()
        body["event"]["message"]["content"] = "not-json"
        self.assertIsNone(parse_message_event(body))


class CardTest(unittest.TestCase):
    def test_progress_card_has_header_and_elements(self):
        card = progress_card("T", ["a", "b"])
        self.assertIn("header", card)
        self.assertTrue(card["elements"])
        self.assertEqual(card["header"]["template"], "blue")

    def test_progress_card_done_is_green(self):
        self.assertEqual(progress_card("T", ["a"], done=True)["header"]["template"], "green")

    def test_answer_card_truncates_long_text(self):
        card = answer_card("T", "x" * 9000, ["s"])
        body = card["elements"][0]["text"]["content"]
        self.assertLess(len(body), 4100)
        self.assertIn("截断", body)

    def test_error_card_is_red(self):
        self.assertEqual(error_card("E", "boom")["header"]["template"], "red")

    def test_help_card_lists_commands(self):
        body = help_card()["elements"][0]["text"]["content"]
        for cmd in ("/new", "/status", "/help"):
            self.assertIn(cmd, body)


if __name__ == "__main__":
    unittest.main()
