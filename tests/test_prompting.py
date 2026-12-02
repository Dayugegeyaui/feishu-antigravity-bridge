"""提示词增强的单元测试。"""

from __future__ import annotations

import unittest

from bridge.prompting import PREFIX, enhance


class EnhanceTest(unittest.TestCase):
    def test_adds_constraints(self):
        out = enhance("帮我改个 bug")
        self.assertTrue(out.startswith(PREFIX))
        self.assertIn("不要反问", out)
        self.assertIn("帮我改个 bug", out)

    def test_disabled_returns_original(self):
        self.assertEqual(enhance("帮我改个 bug", enabled=False), "帮我改个 bug")

    def test_idempotent(self):
        once = enhance("任务")
        twice = enhance(once)
        self.assertEqual(once, twice)
        self.assertEqual(twice.count(PREFIX), 1)

    def test_empty_prompt_untouched(self):
        self.assertEqual(enhance("   "), "   ")

    def test_keeps_irreversible_warning(self):
        out = enhance("清理临时文件")
        self.assertIn("不可逆", out)


if __name__ == "__main__":
    unittest.main()
