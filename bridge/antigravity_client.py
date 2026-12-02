"""Antigravity 适配器：通过本地 RPC + agentapi 驱动对话。

已验证接口（Antigravity 2.35.2）：
  - hub 端口与 csrfToken: ~/.gemini/antigravity/daemon/hub_<port>.json
  - 创建会话: agentapi new-conversation --model=<m> --title=<t> <prompt>
  - 发送消息: agentapi send-message <conversation_id> <content>
  - 读取步骤: POST /exa.language_server_pb.LanguageServerService/GetCascadeTrajectorySteps
                body {"cascadeId": "<conversation_id>"}
                header x-codeium-csrf-token: <token>
                -> {"steps":[{"type","status","plannerResponse":{"response"}}]}
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

AGENTAPI = Path.home() / ".gemini" / "antigravity" / "bin" / "agentapi"
DAEMON_DIR = Path.home() / ".gemini" / "antigravity" / "daemon"
RPC_BASE = "http://{addr}/exa.language_server_pb.LanguageServerService/{method}"

# 步骤类型 -> 给用户看的一行文案
STEP_LABELS = {
    "CORTEX_STEP_TYPE_USER_INPUT": "💬 收到指令",
    "CORTEX_STEP_TYPE_PLANNER_RESPONSE": "🧠 思考",
    "CORTEX_STEP_TYPE_CODE_ACTION": "📝 改代码",
    "CORTEX_STEP_TYPE_VIEW_FILE": "📖 读文件",
    "CORTEX_STEP_TYPE_RUN_COMMAND": "⌨️ 执行命令",
    "CORTEX_STEP_TYPE_LIST_DIRECTORY": "📂 列目录",
    "CORTEX_STEP_TYPE_GREP_SEARCH": "🔍 搜索",
    "CORTEX_STEP_TYPE_SEARCH_WEB": "🌐 联网搜索",
    "CORTEX_STEP_TYPE_MCP_TOOL": "🔧 调用工具",
    "CORTEX_STEP_TYPE_TERMINAL": "⌨️ 终端",
    "CORTEX_STEP_TYPE_ASK_QUESTION": "❓ 提问",
    "CORTEX_STEP_TYPE_ERROR_MESSAGE": "❌ 出错",
}


@dataclass
class QuestionOption:
    id: str
    text: str


@dataclass
class Question:
    """Antigravity 抛给用户的一个待回答的问题。"""

    index: int
    prompt: str
    options: list[QuestionOption] = field(default_factory=list)
    multi_select: bool = False
    allow_freeform: bool = True

    def to_card_lines(self) -> list[str]:
        lines = [self.prompt]
        for i, opt in enumerate(self.options, start=1):
            lines.append(f"{i}. {opt.text}")
        return lines


@dataclass
class Step:
    type: str
    status: str
    index: int
    response: str = ""
    detail: str = ""
    error: str = ""
    questions: list[Question] = field(default_factory=list)

    @property
    def label(self) -> str:
        base = STEP_LABELS.get(self.type, self.type.replace("CORTEX_STEP_TYPE_", "").lower())
        if self.detail:
            return f"{base} · {self.detail}"
        return base

    @property
    def done(self) -> bool:
        return self.status in ("CORTEX_STEP_STATUS_DONE", "CORTEX_STEP_STATUS_ERROR")

    @property
    def waiting_for_user(self) -> bool:
        """这一步是否在等用户输入。"""
        return self.status in (
            "CORTEX_STEP_STATUS_WAITING",
            "CORTEX_STEP_STATUS_WAITING_FOR_USER",
            "CORTEX_STEP_STATUS_PENDING",
        )


@dataclass
class Turn:
    conversation_id: str
    steps: list[Step] = field(default_factory=list)
    final_text: str = ""
    error_text: str = ""
    finished: bool = False
    waiting: bool = False
    questions: list[Question] = field(default_factory=list)

    @property
    def progress_lines(self) -> list[str]:
        return [s.label for s in self.steps]

    @property
    def failed(self) -> bool:
        return bool(self.error_text)


class AntigravityError(RuntimeError):
    pass


class HubInfo:
    """读取正在运行的 Antigravity language server 的地址与 token。"""

    def __init__(self, addr: str, token: str) -> None:
        self.addr = addr
        self.token = token

    @classmethod
    def discover(cls, verify: bool = True) -> "HubInfo":
        """找到当前真正在运行的 Antigravity 语言服务器。

        目录里可能残留多个 hub_*.json（历史进程留下的），
        所以默认逐个探测 /healthz，只返回真正活着的那个。
        """
        if not DAEMON_DIR.is_dir():
            raise AntigravityError(
                f"未找到 Antigravity 数据目录：{DAEMON_DIR}\n"
                "请确认已安装并至少启动过一次 Antigravity。"
            )
        files = sorted(DAEMON_DIR.glob("hub_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            raise AntigravityError(
                "没有找到 hub_*.json。\n"
                "这通常表示 Antigravity 没有在运行——请先打开 Antigravity 并登录。"
            )
        stale: list[str] = []
        for f in files:
            try:
                data = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            port = data.get("httpPort")
            token = data.get("csrfToken")
            if not (port and token):
                continue
            info = cls(f"127.0.0.1:{port}", token)
            if not verify or info.alive():
                return info
            stale.append(str(port))
        if stale:
            raise AntigravityError(
                "找到了 Antigravity 的端口记录，但服务没有响应："
                + ", ".join(stale)
                + "\n请重启 Antigravity 后再试。"
            )
        raise AntigravityError("hub 文件里没有可用的 httpPort / csrfToken")

    def alive(self, timeout: float = 3.0) -> bool:
        """探测这个端口上是否真的有语言服务器在跑。"""
        import urllib.request

        url = f"http://{self.addr}/healthz"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(url, timeout=timeout) as resp:
                return resp.status == 200
        except Exception:
            return False


class AntigravityClient:
    def __init__(self, hub: HubInfo | None = None, model: str = "flash") -> None:
        self.hub = hub or HubInfo.discover()
        self.model = model

    # ---------- 低层 ----------

    def _rpc(self, method: str, payload: dict[str, Any], timeout: int = 20) -> dict[str, Any]:
        import urllib.request

        url = RPC_BASE.format(addr=self.hub.addr, method=method)
        body = json.dumps(payload).encode()
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("x-codeium-csrf-token", self.hub.token)
        # 本机回环必须直连，不能被机场代理接管
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())

    def _agentapi(self, args: list[str], timeout: int = 120) -> dict[str, Any]:
        env = dict(os.environ)
        env["ANTIGRAVITY_LS_ADDRESS"] = self.hub.addr
        env["ANTIGRAVITY_CSRF_TOKEN"] = self.hub.token
        env["NO_PROXY"] = "localhost,127.0.0.1,::1"
        env["no_proxy"] = "localhost,127.0.0.1,::1"
        proc = subprocess.run(
            [str(AGENTAPI), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        out = (proc.stdout or "").strip()
        if not out:
            raise AntigravityError(f"agentapi 无输出: {proc.stderr.strip()[:200]}")
        try:
            return json.loads(out)
        except ValueError as exc:
            raise AntigravityError(f"agentapi 返回非 JSON: {out[:200]}") from exc

    # ---------- 高层 ----------

    # 权限预设：TURBO 即界面上的「极速模式」，不再弹确认
    PRESET_TURBO = "AGENT_PERMISSION_PRESET_TURBO"
    PRESET_AUTO = "AGENT_PERMISSION_PRESET_AUTO"
    PRESET_DEFAULT = "AGENT_PERMISSION_PRESET_DEFAULT"

    def get_permission_preset(self) -> str:
        try:
            data = self._rpc("GetPermissionSettings", {})
            return str(data.get("globalPreset") or "")
        except Exception:
            return ""

    def set_permission_preset(self, preset: str) -> bool:
        """尝试设置全局权限预设。

        实测：语言服务器没有暴露可写的 HTTP 接口
        （SetPermissionPreset / UpdatePermissionSettings 均返回 404 或静默无效），
        该设置由 Antigravity 桌面端在「设置 → Agent」里维护。
        因此这里只做「尽力尝试 + 读回校验」，失败不抛异常。
        """
        for method, body in (
            ("UpdatePermissionSettings", {"globalPreset": preset}),
            ("SetPermissionPreset", {"preset": preset}),
        ):
            try:
                self._rpc(method, body)
            except Exception:
                continue
            if self.get_permission_preset() == preset:
                return True
        return self.get_permission_preset() == preset

    def turbo_enabled(self) -> bool:
        """当前是否处于极速模式（TURBO）。"""
        return self.get_permission_preset() == self.PRESET_TURBO

    def ensure_turbo(self) -> bool:
        """确保处于极速模式；返回 True 表示当前确实是极速模式。"""
        if self.turbo_enabled():
            return True
        return self.set_permission_preset(self.PRESET_TURBO)

    def health(self) -> bool:
        try:
            self._rpc("GetAllCascadeTrajectories", {})
            return True
        except Exception:
            return False

    def new_conversation(self, prompt: str, title: str = "") -> str:
        args = ["new-conversation", f"--model={self.model}"]
        if title:
            args.append(f"--title={title}")
        args.append(prompt)
        data = self._agentapi(args)
        conv = (data.get("response") or {}).get("newConversation") or {}
        cid = conv.get("conversationId")
        if not cid:
            raise AntigravityError(f"未拿到 conversationId: {json.dumps(data)[:200]}")
        return cid

    def send_message(self, conversation_id: str, content: str, title: str = "") -> None:
        args = ["send-message"]
        if title:
            args.append(f"--title={title}")
        args += [conversation_id, content]
        self._agentapi(args)

    def answer_question(self, conversation_id: str, answers: list[str],
                        step_index: int | None = None) -> dict[str, Any]:
        """把用户的选择回传给等待中的 ask_question 步骤。

        走 HandleCascadeUserInteraction，实测 body 需要 cascadeId + interaction。
        """
        payload: dict[str, Any] = {
            "cascadeId": conversation_id,
            "interaction": {
                "askQuestion": {
                    "answers": [{"text": a} for a in answers],
                }
            },
        }
        if step_index is not None:
            payload["stepIndex"] = step_index
        try:
            return self._rpc("HandleCascadeUserInteraction", payload)
        except Exception as exc:
            # 不同版本字段名略有差异，回退再试一次
            alt = {
                "cascadeId": conversation_id,
                "userQuestionsResponse": {
                    "answers": [{"text": a} for a in answers],
                },
            }
            try:
                return self._rpc("HandleCascadeUserInteraction", alt)
            except Exception:
                raise AntigravityError(f"回传选择失败：{exc}") from exc

    def pending_questions(self, conversation_id: str) -> list[Question]:
        """取出当前正在等待用户回答的问题。"""
        for step in reversed(self.get_steps(conversation_id)):
            if step.type == "CORTEX_STEP_TYPE_ASK_QUESTION" and step.waiting_for_user and step.questions:
                return step.questions
        return []

    def get_steps(self, conversation_id: str) -> list[Step]:
        data = self._rpc("GetCascadeTrajectorySteps", {"cascadeId": conversation_id})
        raw = data.get("steps") or []
        out: list[Step] = []
        for i, s in enumerate(raw):
            pr = s.get("plannerResponse") or {}
            detail = _step_detail(s)
            err = _step_error(s)
            out.append(
                Step(
                    type=s.get("type", ""),
                    status=s.get("status", ""),
                    index=i,
                    response=(pr.get("response") or "").strip(),
                    detail=detail,
                    error=err,
                    questions=_step_questions(s),
                )
            )
        return out

    def poll_turn(self, conversation_id: str, on_update=None, interval: float = 1.5,
                  max_wait: float = 900.0) -> Turn:
        """轮询直到出现终态回复；on_update(turn) 用于流式推送。"""
        import time

        turn = Turn(conversation_id=conversation_id)
        deadline = time.time() + max_wait
        last_sig = None
        while time.time() < deadline:
            steps = self.get_steps(conversation_id)
            turn.steps = steps
            replies = [s.response for s in steps if s.type == "CORTEX_STEP_TYPE_PLANNER_RESPONSE" and s.response]
            if replies:
                turn.final_text = replies[-1]
            errors = [s.error for s in steps if s.type == "CORTEX_STEP_TYPE_ERROR_MESSAGE" and s.error]
            if errors:
                turn.error_text = errors[-1]
            pending = [s for s in steps if s.type == "CORTEX_STEP_TYPE_ASK_QUESTION" and s.waiting_for_user]
            if pending:
                turn.questions = [q for s in pending for q in s.questions]
                turn.waiting = True
                if on_update:
                    on_update(turn)
                # 等用户选择期间不要超时退出
                deadline = time.time() + max_wait
                time.sleep(interval)
                continue

            sig = (len(steps), tuple(s.status for s in steps), turn.final_text)
            if sig != last_sig:
                last_sig = sig
                if on_update:
                    on_update(turn)
            if (turn.final_text or turn.error_text) and _is_settled(steps):
                turn.finished = True
                break
            time.sleep(interval)
        if on_update:
            on_update(turn)
        return turn


def _step_questions(step: dict[str, Any]) -> list[Question]:
    """从 ask_question 步骤里抽出发给用户的问题与选项。

    实测结构：
      requestedInteraction.askQuestion.questions[] = {
        "question": "...",
        "options": [{"id": "1", "text": "TypeScript"}, ...],
      }
    """
    node = step.get("requestedInteraction") or step.get("askQuestion") or {}
    ask = node.get("askQuestion") or node
    raw = ask.get("questions") or []
    out: list[Question] = []
    for i, q in enumerate(raw):
        if not isinstance(q, dict):
            continue
        opts = []
        for o in q.get("options") or []:
            if isinstance(o, dict):
                opts.append(QuestionOption(id=str(o.get("id", "")), text=str(o.get("text", o.get("label", "")))))
            elif isinstance(o, str):
                opts.append(QuestionOption(id=str(len(opts) + 1), text=o))
        out.append(
            Question(
                index=i,
                prompt=str(q.get("question") or q.get("prompt") or "").strip(),
                options=opts,
                multi_select=bool(q.get("is_multi_select") or q.get("multiSelect")),
                allow_freeform=bool(q.get("allowFreeform", True)),
            )
        )
    return out


def _step_error(step: dict[str, Any]) -> str:
    """抽取错误步骤里的可读原因。"""
    node = step.get("errorMessage") or {}
    err = node.get("error") or {}
    for key in ("userErrorMessage", "modelErrorMessage", "shortError", "message"):
        val = err.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:500]
    return ""


def _step_detail(step: dict[str, Any]) -> str:
    """从各类型步骤里抽一句人类可读的细节（文件名/命令等）。"""
    for key in ("codeAction", "viewFile", "runCommand", "listDirectory", "grepSearch", "terminal"):
        node = step.get(key)
        if isinstance(node, dict):
            for field_name in ("absolutePath", "filePath", "path", "command", "commandLine", "query", "pattern"):
                val = node.get(field_name)
                if isinstance(val, str) and val:
                    return Path(val).name if "/" in val else val[:60]
    return ""


def _is_settled(steps: list[Step]) -> bool:
    if not steps:
        return False
    return all(s.done for s in steps)
