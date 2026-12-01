"""飞书卡片构建：用于实时展示 Antigravity 的执行进度。

卡片通过 PATCH /im/v1/messages/{message_id} 原地更新，
实现"思考中 -> 读文件 -> 跑命令 -> 完成"的流式效果。
"""

from __future__ import annotations

from typing import Any

MAX_BODY = 4000


def _truncate(text: str, limit: int = MAX_BODY) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 30] + "\n\n…（内容过长已截断）"


def progress_card(title: str, lines: list[str], done: bool = False, elapsed: float = 0.0) -> dict[str, Any]:
    """执行中/完成的进度卡片。"""
    header_tpl = "green" if done else "blue"
    status_txt = "✅ 已完成" if done else "⏳ 执行中"
    if elapsed:
        status_txt += f" · {elapsed:.0f}s"

    shown = lines[-12:] if len(lines) > 12 else lines
    body = "\n".join(f"- {ln}" for ln in shown) if shown else "- 正在启动…"

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": header_tpl,
            "title": {"tag": "plain_text", "content": title[:60] or "Antigravity"},
        },
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": f"**{status_txt}**\n{body}"}},
        ],
    }


def answer_card(title: str, answer: str, steps: list[str], elapsed: float = 0.0) -> dict[str, Any]:
    """最终答复卡片：正文 + 执行过程摘要。"""
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": "green",
            "title": {"tag": "plain_text", "content": title[:60] or "Antigravity"},
        },
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": _truncate(answer or "（没有返回内容）")}},
            {"tag": "hr"},
            {
                "tag": "note",
                "elements": [
                    {"tag": "plain_text", "content": f"耗时 {elapsed:.0f}s · 经过 {len(steps)} 步 · 来自 Antigravity"},
                ],
            },
        ],
    }


def error_card(title: str, message: str) -> dict[str, Any]:
    return {
        "config": {"wide_screen_mode": True},
        "header": {"template": "red", "title": {"tag": "plain_text", "content": title[:60] or "出错"}},
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": _truncate(message)}},
        ],
    }


def help_card() -> dict[str, Any]:
    body = (
        "**直接发消息即可**，我会转给 Mac 上的 Antigravity 执行。\n\n"
        "**指令**：\n"
        "- /new 开一个新会话（清空上下文）\n"
        "- /status 查看当前会话\n"
        "- /help 显示本帮助"
    )
    return {
        "config": {"wide_screen_mode": True},
        "header": {"template": "turquoise", "title": {"tag": "plain_text", "content": "Antigravity 飞书桥"}},
        "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": body}}],
    }
