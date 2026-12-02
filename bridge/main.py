"""主程序：把飞书消息转发给 Antigravity，并把执行进度实时推回飞书。

运行：python3 -m bridge.main
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

from .antigravity_client import AntigravityClient, AntigravityError, HubInfo, Turn
from .cards import answer_card, error_card, help_card, progress_card, question_card
from .channels.feishu import (
    FeishuAPI,
    FeishuLongConnection,
    IncomingMessage,
    ensure_domestic_bypass,
)
from .config import Config, bypass_proxy_for_domestic
from .prompting import enhance as enhance_prompt
from .question_flow import build_continuation_prompt, format_questions
from .session import SessionStore

log = logging.getLogger("bridge")


@dataclass
class Job:
    msg: IncomingMessage


class Bridge:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.sessions = SessionStore()
        self.api = FeishuAPI(cfg.feishu.app_id, cfg.feishu.app_secret)
        self._queues: dict[str, queue.Queue] = {}
        self._workers: dict[str, threading.Thread] = {}
        self._qlock = threading.Lock()
        self._ag: AntigravityClient | None = None

    # ---------- Antigravity 客户端（惰性 + 自动重连） ----------

    def ag(self) -> AntigravityClient:
        if self._ag is None or not self._ag.health():
            self._ag = AntigravityClient(HubInfo.discover(), model=self.cfg.bridge.model)
        return self._ag

    # ---------- 入口 ----------

    def _is_allowed(self, msg: IncomingMessage) -> bool:
        """白名单校验：未配置则放行，配置了则必须命中。"""
        allowed = self.cfg.feishu.allowed_open_ids
        return (not allowed) or msg.sender_open_id in allowed

    def on_message(self, msg: IncomingMessage) -> None:
        if not self._is_allowed(msg):
            log.warning("拒绝未授权用户 %s", msg.sender_open_id)
            self.api.reply_text(msg.message_id, "没有权限使用该机器人。")
            return
        with self._qlock:
            q = self._queues.get(msg.chat_id)
            if q is None:
                q = queue.Queue()
                self._queues[msg.chat_id] = q
            q.put(Job(msg=msg))
            w = self._workers.get(msg.chat_id)
            if w is None or not w.is_alive():
                t = threading.Thread(target=self._worker, args=(msg.chat_id, q), daemon=True)
                self._workers[msg.chat_id] = t
                t.start()

    def _worker(self, chat_id: str, q: queue.Queue) -> None:
        while True:
            try:
                job = q.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle(job)
            except Exception:
                log.exception("处理失败 chat=%s", chat_id)
            finally:
                q.task_done()

    # ---------- 单条消息处理 ----------

    def _resolve_pending(self, chat_id: str, text: str) -> bool:
        """如果该会话正在等待确认，把这条消息当成回答回传给 Antigravity。

        支持两种形式：
          - 序号（如 "1"）→ 映射到对应选项文本
          - 任意文字 → 原样回传
        返回 True 表示已作为回答处理，不再当作新指令。
        """
        st = self.sessions.get(chat_id)
        if not st.conversation_id or not st.pending_questions:
            return False
        answer = text.strip()
        questions = st.pending_questions or []
        if questions and answer.isdigit():
            idx = int(answer) - 1
            opts = getattr(questions[0], "options", []) or []
            if 0 <= idx < len(opts):
                answer = str(getattr(opts[idx], "text", answer))
        try:
            client = self.ag()
        except Exception as exc:
            log.error("连接 Antigravity 失败: %s", exc)
            return False

        # 路径一：官方交互通道（当前版本不可用，保留以备上游开放）
        try:
            client.answer_question(st.conversation_id, [answer])
            st.pending_questions = []
            self.sessions.save()
            log.info("已通过交互通道回传选择: %s", answer[:60])
            return True
        except Exception as exc:
            log.debug("交互通道不可用（%s），改用续接方式", str(exc)[:80])

        # 路径二：降级为「带上下文的续接」
        try:
            prompt = build_continuation_prompt(questions, answer)
            client.send_message(st.conversation_id, prompt, title=prompt[:40])
            st.pending_questions = []
            self.sessions.save()
            log.info("已通过续接方式提交选择: %s", answer[:60])
            return True
        except Exception as exc:
            log.error("提交选择失败: %s", exc)
            st.pending_questions = []
            self.sessions.save()
            return False

    def _handle(self, job: Job) -> None:
        msg = job.msg
        text = msg.text.strip()
        low = text.lower()

        if low in ("/help", "help", "帮助"):
            self.api.send_card(msg.chat_id, help_card())
            return
        if low in ("/new", "新会话"):
            self.sessions.reset(msg.chat_id)
            self.api.reply_text(msg.message_id, "已开启新会话，上下文已清空。")
            return
        if low in ("/turbo", "极速"):
            client = self.ag()
            on = client.turbo_enabled()
            self.api.reply_text(
                msg.message_id,
                "当前权限预设：" + (client.get_permission_preset() or "未知")
                + ("\n\n✅ 已处于极速模式，任务会自动执行" if on else
                   "\n\n要在 Antigravity 里手动切换：设置 → Agent → 权限预设 → 极速"),
            )
            return
        if low in ("/status", "状态"):
            st = self.sessions.get(msg.chat_id)
            parts = ["当前会话: " + (st.conversation_id or "（还没有）")]
            if st.pending_questions:
                parts.append(f"⚠️ 有 {len(st.pending_questions)} 个待确认问题，直接回复序号或文字即可")
            self.api.reply_text(msg.message_id, "\n".join(parts))
            return

        # 正在等待确认时，这条消息就是答复
        if self._resolve_pending(msg.chat_id, text):
            self.api.reply_text(msg.message_id, "已收到你的选择，继续执行…")
            return

        started = time.time()
        st = self.sessions.get(msg.chat_id)
        reuse = bool(st.conversation_id)

        # 先发一张进度卡，用它做后续原地更新
        card_id = self.api.send_card(
            msg.chat_id,
            progress_card("Antigravity" + ("（继续会话）" if reuse else "（新会话）"), ["收到指令，正在启动…"]),
        )

        try:
            client = self.ag()
            # 确认当前处于极速模式；不是就提示用户去设置里切
            if self.cfg.bridge.turbo and not client.turbo_enabled():
                if client.ensure_turbo():
                    log.info("已启用极速模式（TURBO）")
                else:
                    log.warning(
                        "当前不是极速模式，任务可能需要确认。"
                        "请在 Antigravity 设置 → Agent 里把权限预设改为「极速」"
                    )

            # 远程无人值守：追加「少问、直接干」约束
            effective = enhance_prompt(text, enabled=self.cfg.bridge.autonomous)

            if reuse:
                try:
                    client.send_message(st.conversation_id, effective, title=text[:40])
                    cid = st.conversation_id
                except AntigravityError:
                    cid = client.new_conversation(effective, title=text[:40])
            else:
                cid = client.new_conversation(effective, title=text[:40])

            self.sessions.update(msg.chat_id, cid, msg.sender_open_id)

            last_push = [0.0]

            asked = [False]

            def on_update(turn: Turn) -> None:
                now = time.time()
                if turn.waiting and turn.questions and not asked[0]:
                    # 一次性把待确认问题推成卡片，并记录等待状态
                    asked[0] = True
                    self.sessions.set_pending(msg.chat_id, turn.questions)
                    self.api.patch_card(
                        card_id,
                        question_card("Antigravity 需要你确认", turn.questions, conv=cid),
                    )
                    log.info("会话 %s 等待用户确认（%d 个问题）", cid, len(turn.questions))
                    return
                if now - last_push[0] < self.cfg.bridge.progress_interval and not turn.finished:
                    return
                last_push[0] = now
                self.api.patch_card(
                    card_id,
                    progress_card("Antigravity", turn.progress_lines, done=turn.finished,
                                  elapsed=now - started),
                )

            turn = client.poll_turn(
                cid,
                on_update=on_update,
                interval=self.cfg.bridge.progress_interval,
                max_wait=self.cfg.bridge.max_turn_wait,
            )
            elapsed = time.time() - started
            if turn.failed:
                self.api.patch_card(
                    card_id,
                    error_card("Antigravity 执行失败", _friendly_error(turn.error_text)),
                )
            elif turn.final_text:
                self.api.patch_card(card_id, answer_card("Antigravity", turn.final_text, turn.progress_lines, elapsed))
            else:
                self.api.patch_card(
                    card_id,
                    progress_card("Antigravity", turn.progress_lines, done=True, elapsed=elapsed),
                )
        except AntigravityError as exc:
            log.error("Antigravity 调用失败: %s", exc)
            self.api.patch_card(card_id, error_card("Antigravity 不可用", str(exc)))
        except Exception as exc:
            log.exception("执行出错")
            self.api.patch_card(card_id, error_card("执行出错", str(exc)))

    # ---------- 启动 ----------

    def run(self) -> None:
        if not self.cfg.feishu.app_id or not self.cfg.feishu.app_secret:
            log.error("缺少 feishu.app_id / app_secret，请先填 config/config.json")
            sys.exit(2)
        # 启动前确认 Antigravity 可用
        try:
            hub = HubInfo.discover()
            ok = AntigravityClient(hub).health()
            log.info("Antigravity hub=%s health=%s", hub.addr, ok)
            if not ok:
                log.warning("Antigravity 健康检查失败，稍后会自动重试")
        except AntigravityError as exc:
            log.warning("暂时连不上 Antigravity: %s", exc)

        conn = FeishuLongConnection(self.cfg.feishu.app_id, self.cfg.feishu.app_secret, self.on_message)
        log.info("bridge ready")
        conn.start()


def _friendly_error(raw: str) -> str:
    """把底层报错翻译成用户能看懂的说明。"""
    text = (raw or "").strip()
    low = text.lower()
    if "location is not supported" in low:
        return (
            "**Google 拒绝了这个地区**\n\n"
            "Antigravity 调用 Gemini 时google判断当前网络位置不受支持。\n"
            "请检查代理是否生效（本机出口应在美国），或稍后重试。\n\n"
            f"原始信息：{text[:200]}"
        )
    if "deadline" in low or "timeout" in low:
        return f"**请求超时**\n\n{text[:300]}"
    if "quota" in low or "rate" in low:
        return f"**额度或频率受限**\n\n{text[:300]}"
    return f"**执行失败**\n\n{text[:400] or '未知错误'}"


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    bypass_proxy_for_domestic()
    ensure_domestic_bypass()
    cfg = Config.load()
    setup_logging(cfg.bridge.log_level)
    Bridge(cfg).run()


if __name__ == "__main__":
    main()
