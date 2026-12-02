"""测试 ask_question 的解析与卡片渲染。"""

from __future__ import annotations

import unittest

from bridge.antigravity_client import Question, QuestionOption, Step, _step_questions
from bridge.cards import question_card


ASK_STEP = {
    "type": "CORTEX_STEP_TYPE_ASK_QUESTION",
    "status": "CORTEX_STEP_STATUS_WAITING",
    "requestedInteraction": {
        "askQuestion": {
            "questions": [
                {
                    "question": "请选择语言：",
                    "options": [
                        {"id": "1", "text": "TypeScript"},
                        {"id": "2", "text": "Python"},
                    ],
                }
            ]
        }
    },
}


class QuestionParseTest(unittest.TestCase):
    def test_parses_question_and_options(self):
        qs = _step_questions(ASK_STEP)
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0].prompt, "请选择语言：")
        self.assertEqual([o.text for o in qs[0].options], ["TypeScript", "Python"])

    def test_handles_string_options(self):
        step = {"askQuestion": {"questions": [{"question": "q", "options": ["A", "B"]}]}}
        qs = _step_questions(step)
        self.assertEqual([o.text for o in qs[0].options], ["A", "B"])

    def test_empty_step_yields_nothing(self):
        self.assertEqual(_step_questions({}), [])

    def test_waiting_flag(self):
        s = Step(type="CORTEX_STEP_TYPE_ASK_QUESTION", status="CORTEX_STEP_STATUS_WAITING", index=0)
        self.assertTrue(s.waiting_for_user)

    def test_done_step_not_waiting(self):
        s = Step(type="CORTEX_STEP_TYPE_ASK_QUESTION", status="CORTEX_STEP_STATUS_DONE", index=0)
        self.assertFalse(s.waiting_for_user)


class QuestionCardTest(unittest.TestCase):
    @staticmethod
    def _flatten(card: dict) -> str:
        parts = []
        for e in card.get("elements", []):
            text = (e.get("text") or {}).get("content")
            if text:
                parts.append(text)
            for sub in e.get("elements", []) or []:
                if sub.get("content"):
                    parts.append(sub["content"])
        return "\n".join(parts)

    def test_card_lists_options(self):
        q = Question(
            index=0,
            prompt="请选择语言：",
            options=[QuestionOption("1", "TypeScript"), QuestionOption("2", "Python")],
        )
        card = question_card("Antigravity 需要你确认", [q], conv="abc-123")
        body = self._flatten(card)
        self.assertIn("请选择语言", body)
        self.assertIn("1. TypeScript", body)
        self.assertIn("2. Python", body)

    def test_card_has_clickable_buttons_carrying_answer(self):
        q = Question(index=0, prompt="q", options=[QuestionOption("1", "A"), QuestionOption("2", "B")])
        card = question_card("T", [q], conv="c1")
        buttons = [e for e in card["elements"] if e.get("tag") == "button"]
        self.assertEqual(len(buttons), 2)
        self.assertEqual(buttons[0]["value"]["action"], "answer")
        self.assertEqual(buttons[0]["value"]["text"], "A")
        self.assertEqual(buttons[0]["value"]["conv"], "c1")

    def test_no_options_still_renders(self):
        card = question_card("T", [Question(index=0, prompt="随便说点什么")], conv="c2")
        self.assertIn("随便说点什么", self._flatten(card))


if __name__ == "__main__":
    unittest.main()
