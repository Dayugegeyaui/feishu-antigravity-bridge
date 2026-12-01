"""飞书通道：基于 lark-oapi 长连接接收消息，用 REST 发送/更新卡片。

要点：
  - 使用 WebSocket 长连接（不需要公网回调地址），适合家用/内网部署；
  - 连接 feishu.cn 时强制直连（NO_PROXY），不走机场；
  - 消息去重（同一 event_id 只处理一次）。
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)

OPEN_API = "https://open.feishu.cn/open-apis"


@dataclass
class IncomingMessage:
    event_id: str
    message_id: str
    chat_id: str
    chat_type: str
    sender_open_id: str
    text: str
    is_mention: bool = False


def parse_message_event(body: dict[str, Any]) -> IncomingMessage | None:
    header = body.get("header") or {}
    event = body.get("event") or {}
    msg = event.get("message") or {}
    sender = event.get("sender") or {}
    if msg.get("message_type") != "text":
        return None
    try:
        content = json.loads(msg.get("content") or "{}")
    except ValueError:
        content = {}
    text = (content.get("text") or "").strip()
    if not text:
        return None
    mentions = msg.get("mentions") or []
    is_mention = bool(mentions)
    for m in mentions:
        key = m.get("key") or ""
        if key:
            text = text.replace(key, "").strip()
    return IncomingMessage(
        event_id=header.get("event_id", ""),
        message_id=msg.get("message_id", ""),
        chat_id=msg.get("chat_id", ""),
        chat_type=msg.get("chat_type", ""),
        sender_open_id=(sender.get("sender_id") or {}).get("open_id", ""),
        text=text,
        is_mention=is_mention,
    )


class FeishuAPI:
    """轻量 REST 封装，显式绕过代理。"""

    def __init__(self, app_id: str, app_secret: str) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self._token = ""
        self._expire_at = 0.0
        self._lock = threading.Lock()

    def _opener(self):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, method: str, path: str, body: dict | None = None,
                 token: str | None = None) -> dict[str, Any]:
        url = OPEN_API + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json; charset=utf-8")
        req.add_header("Authorization", "Bearer " + (token if token is not None else self.tenant_token()))
        with self._opener().open(req, timeout=20) as resp:
            return json.loads(resp.read().decode())

    def tenant_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._expire_at - 60:
                return self._token
            data = self._request(
                "POST",
                "/auth/v3/tenant_access_token/internal",
                {"app_id": self.app_id, "app_secret": self.app_secret},
                token="",
            )
            if data.get("code") != 0:
                raise RuntimeError("获取 tenant_access_token 失败: " + str(data.get("msg")))
            self._token = data["tenant_access_token"]
            self._expire_at = time.time() + int(data.get("expire", 7200))
            return self._token

    def send_card(self, chat_id: str, card: dict[str, Any]) -> str:
        data = self._request(
            "POST",
            "/im/v1/messages?receive_id_type=chat_id",
            {"receive_id": chat_id, "msg_type": "interactive",
             "content": json.dumps(card, ensure_ascii=False)},
        )
        if data.get("code") != 0:
            raise RuntimeError("发送卡片失败: " + str(data.get("msg")))
        return (data.get("data") or {}).get("message_id", "")

    def patch_card(self, message_id: str, card: dict[str, Any]) -> bool:
        try:
            data = self._request(
                "PATCH",
                "/im/v1/messages/" + message_id,
                {"content": json.dumps(card, ensure_ascii=False)},
            )
            return data.get("code") == 0
        except Exception as exc:
            log.debug("更新卡片失败: %s", exc)
            return False

    def reply_text(self, message_id: str, text: str) -> bool:
        try:
            data = self._request(
                "POST",
                "/im/v1/messages/" + message_id + "/reply",
                {"msg_type": "text", "content": json.dumps({"text": text}, ensure_ascii=False)},
            )
            return data.get("code") == 0
        except Exception as exc:
            log.debug("回复消息失败: %s", exc)
            return False


class FeishuLongConnection:
    """用 lark-oapi 的 WebSocket 客户端订阅 im.message.receive_v1。"""

    def __init__(self, app_id: str, app_secret: str,
                 on_message: Callable[[IncomingMessage], None]) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self.on_message = on_message
        self._seen: set[str] = set()
        self._client = None

    def _to_body(self, data: Any) -> dict[str, Any] | None:
        try:
            from lark_oapi.api.im.v1 import P2ImMessageReceiveV1
        except Exception:
            return None
        if not isinstance(data, P2ImMessageReceiveV1):
            log.warning("非消息事件: %s", type(data).__name__)
            return None
        ev = data.event
        msg = ev.message
        sender = ev.sender
        open_id = ""
        if sender and sender.sender_id:
            open_id = sender.sender_id.open_id or ""
        return {
            "header": {"event_id": data.header.event_id if data.header else ""},
            "event": {
                "message": {
                    "message_id": msg.message_id,
                    "chat_id": msg.chat_id,
                    "chat_type": msg.chat_type,
                    "message_type": msg.message_type,
                    "content": msg.content,
                    "mentions": [{"key": m.key} for m in (msg.mentions or [])],
                },
                "sender": {"sender_id": {"open_id": open_id}},
            },
        }

    def _handle(self, data: Any) -> None:
        log.info("收到原始事件: %s", type(data).__name__)
        try:
            log.info("事件内容: %s", str(data)[:500])
        except Exception:
            pass
        body = self._to_body(data)
        if not body:
            return
        parsed = parse_message_event(body)
        if not parsed:
            return
        if parsed.event_id and parsed.event_id in self._seen:
            return
        if parsed.event_id:
            self._seen.add(parsed.event_id)
            if len(self._seen) > 5000:
                self._seen = set(list(self._seen)[-2000:])
        try:
            self.on_message(parsed)
        except Exception:
            log.exception("处理飞书消息失败")

    def start(self) -> None:
        import lark_oapi as lark

        handler = (
            lark.EventDispatcherHandler.builder("", "")
            .register_p2_im_message_receive_v1(self._handle)
            .build()
        )
        self._client = lark.ws.Client(
            self.app_id,
            self.app_secret,
            event_handler=handler,
            log_level=lark.LogLevel.INFO,
        )
        log.info("飞书长连接启动中…")
        self._client.start()


def ensure_domestic_bypass() -> None:
    hosts = ["open.feishu.cn", "feishu.cn", "localhost", "127.0.0.1"]
    cur = os.environ.get("NO_PROXY", "")
    parts = [p.strip() for p in cur.split(",") if p.strip()]
    for h in hosts:
        if h not in parts:
            parts.append(h)
    val = ",".join(parts)
    os.environ["NO_PROXY"] = val
    os.environ["no_proxy"] = val
