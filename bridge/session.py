"""会话映射与任务队列：飞书会话 <-> Antigravity conversationId。

设计要点：
  - 同一飞书 chat 的请求串行执行，避免 Antigravity 并发写同一项目冲突；
  - 每个飞书会话保留最近一次 conversationId，实现多轮上下文；
  - 使用 asyncio.Queue 做任务编排。
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

STORE = Path.home() / ".feishu-antigravity-bridge" / "sessions.json"


@dataclass
class SessionState:
    chat_id: str
    conversation_id: str = ""
    user_open_id: str = ""
    turns: int = 0
    # 正在等待用户确认的问题（非空表示当前会话卡在确认环节）
    pending_questions: list = field(default_factory=list)


class SessionStore:
    def __init__(self) -> None:
        self._data: dict[str, SessionState] = {}
        self._load()

    def _load(self) -> None:
        if not STORE.exists():
            return
        try:
            raw = json.loads(STORE.read_text())
        except (OSError, ValueError):
            return
        for chat_id, item in (raw.get("sessions") or {}).items():
            self._data[chat_id] = SessionState(
                chat_id=chat_id,
                conversation_id=item.get("conversation_id", ""),
                user_open_id=item.get("user_open_id", ""),
                turns=int(item.get("turns", 0)),
            )

    def save(self) -> None:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "sessions": {
                cid: {
                    "conversation_id": s.conversation_id,
                    "user_open_id": s.user_open_id,
                    "turns": s.turns,
                }
                for cid, s in self._data.items()
            }
        }
        STORE.write_text(json.dumps(payload, ensure_ascii=False, indent=2))

    def get(self, chat_id: str) -> SessionState:
        st = self._data.get(chat_id)
        if st is None:
            st = SessionState(chat_id=chat_id)
            self._data[chat_id] = st
        return st

    def reset(self, chat_id: str) -> None:
        st = self.get(chat_id)
        st.conversation_id = ""
        st.turns = 0
        st.pending_questions = []
        self.save()

    def set_pending(self, chat_id: str, questions: list) -> None:
        st = self.get(chat_id)
        st.pending_questions = questions or []
        self.save()

    def update(self, chat_id: str, conversation_id: str, user_open_id: str = "") -> None:
        st = self.get(chat_id)
        if conversation_id:
            st.conversation_id = conversation_id
        if user_open_id:
            st.user_open_id = user_open_id
        st.turns += 1
        self.save()


class ChatQueue:
    """每个飞书 chat 一个串行 worker。"""

    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue] = {}
        self._workers: dict[str, asyncio.Task] = {}

    def _ensure(self, chat_id: str) -> asyncio.Queue:
        q = self._queues.get(chat_id)
        if q is None:
            q = asyncio.Queue()
            self._queues[chat_id] = q
        return q

    async def submit(self, chat_id: str, job: Any, handler) -> None:
        q = self._ensure(chat_id)
        await q.put(job)
        if chat_id not in self._workers or self._workers[chat_id].done():
            self._workers[chat_id] = asyncio.create_task(self._run(chat_id, handler))

    async def _run(self, chat_id: str, handler) -> None:
        q = self._ensure(chat_id)
        while True:
            try:
                job = q.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                await handler(job)
            except Exception:
                log.exception("处理任务失败 chat=%s", chat_id)
            finally:
                q.task_done()

    async def join(self, chat_id: str) -> None:
        q = self._queues.get(chat_id)
        if q is not None:
            await q.join()
