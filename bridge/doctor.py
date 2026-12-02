"""自检工具：一条命令排查常见故障。

用法：python3 -m bridge.doctor
"""

from __future__ import annotations

import json
import sys
import time

OK = "✅"
BAD = "❌"
WARN = "⚠️"


def _line(icon: str, title: str, detail: str = "") -> None:
    print(f"{icon} {title}" + (f"\n    {detail}" if detail else ""))


def check_network() -> None:
    """网络环境检查：飞书必须直连，Google API 是否可达决定要不要代理。"""
    import socket
    import urllib.request

    print("\n— 网络环境 —")

    try:
        urllib.request.urlopen("https://open.feishu.cn", timeout=8)
        _line(OK, "飞书开放平台可达")
    except Exception:
        try:
            socket.create_connection(("open.feishu.cn", 443), timeout=8)
            _line(OK, "飞书开放平台可达")
        except Exception as exc:
            _line(BAD, "飞书开放平台不可达", str(exc)[:120])
            print("      飞书是本工具的必需通路，请检查网络或 DNS")

    host = "https://generativelanguage.googleapis.com/"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    if _reach(opener, host, 6):
        _line(OK, "Google API 可直连", "当前网络无需代理即可调用模型")
        return

    if _reach(None, host, 8):
        _line(OK, "Google API 经代理可达", _proxy_hint())
        if not _has_proxy_env():
            _line(WARN, "可能启用了 TUN 模式", "TUN 接管全部流量，NO_PROXY 对它无效")
            print("      建议在 TUN 配置里把 feishu.cn 设为直连，否则飞书长连接不稳定")
        return

    _line(BAD, "Google API 直连与代理均失败", "Antigravity 无法调用模型，请先修好代理")
    print("      检查代理是否开启，或节点是否可用")


def _reach(opener, url: str, timeout: float) -> bool:
    """能拿到任意 HTTP 响应就算可达（404 也算）。"""
    import urllib.error

    try:
        if opener is None:
            urllib.request.urlopen(url, timeout=timeout)
        else:
            opener.open(url, timeout=timeout)
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def _has_proxy_env() -> bool:
    import os

    keys = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
    return any(os.environ.get(k) for k in keys)


def _proxy_hint() -> str:
    import os

    keys = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
    for k in keys:
        v = os.environ.get(k)
        if v:
            return f"{k}={v}"
    return "系统代理（未在环境变量中声明）"


def check_config() -> bool:
    from .config import Config

    cfg = Config.load()
    ok = bool(cfg.feishu.app_id and cfg.feishu.app_secret)
    if ok:
        _line(OK, "配置已读取", f"app_id={cfg.feishu.app_id[:12]}… model={cfg.bridge.model}")
    else:
        _line(BAD, "缺少飞书凭证", "请在 config/config.json 填写 app_id / app_secret")
    if not cfg.feishu.allowed_open_ids:
        _line(WARN, "未设置 allowed_open_ids", "任何人都能指挥你的电脑，建议填写自己的 open_id")
    return ok


def check_antigravity() -> bool:
    from .antigravity_client import AntigravityClient, AntigravityError, HubInfo

    try:
        hub = HubInfo.discover()
    except AntigravityError as exc:
        _line(BAD, "找不到 Antigravity", str(exc))
        return False
    _line(OK, "找到 Antigravity", f"语言服务器 {hub.addr}")
    client = AntigravityClient(hub)
    if not client.health():
        _line(BAD, "Antigravity 健康检查失败", "请确认应用正在运行且已登录")
        return False
    _line(OK, "Antigravity 健康检查通过")
    return True


def check_feishu_api() -> bool:
    from .channels.feishu import FeishuAPI
    from .config import Config

    cfg = Config.load()
    if not (cfg.feishu.app_id and cfg.feishu.app_secret):
        return False
    try:
        api = FeishuAPI(cfg.feishu.app_id, cfg.feishu.app_secret)
        token = api.tenant_token()
    except Exception as exc:
        _line(BAD, "飞书鉴权失败", str(exc)[:200])
        return False
    _line(OK, "飞书鉴权通过", f"tenant_access_token 长度 {len(token)}")
    try:
        bot = api._request("GET", "/bot/v3/info")
        info = bot.get("bot") or {}
        status = info.get("activate_status")
        _line(OK, "机器人信息", f"{info.get('app_name')} activate_status={status}")
        if status != 2:
            _line(WARN, "机器人状态异常", "activate_status 应为 2（租户启用）")
    except Exception as exc:
        _line(WARN, "读取机器人信息失败", str(exc)[:160])
    return True


def check_antigravity_reply() -> None:
    """真正跑一次对话，确认模型可用。"""
    from .antigravity_client import AntigravityClient, HubInfo

    print("\n正在做一次真实对话测试（最多 90 秒）…")
    try:
        client = AntigravityClient(HubInfo.discover())
        started = time.time()
        cid = client.new_conversation("reply with exactly: pong", title="doctor")
        turn = client.poll_turn(cid, max_wait=90)
        elapsed = time.time() - started
    except Exception as exc:
        _line(BAD, "对话测试失败", str(exc)[:200])
        return
    if turn.failed:
        _line(BAD, f"模型返回错误（{elapsed:.0f}s）", turn.error_text[:300])
        if "location is not supported" in turn.error_text.lower():
            _line(WARN, "这是 Google 的地区限制", "不是本工具的问题，见 README 故障排查")
    elif turn.final_text:
        _line(OK, f"对话测试通过（{elapsed:.0f}s）", f"回复：{turn.final_text[:60]}")
    else:
        _line(WARN, "对话没有返回内容", f"耗时 {elapsed:.0f}s")


def main() -> int:
    from .config import bypass_proxy_for_domestic
    from .channels.feishu import ensure_domestic_bypass

    bypass_proxy_for_domestic()
    ensure_domestic_bypass()
    print("=" * 56)
    print("Feishu ⇄ Antigravity Bridge 自检")
    print("=" * 56)
    check_network()
    cfg_ok = check_config()
    if cfg_ok:
        check_feishu_api()
    ag_ok = check_antigravity()
    if ag_ok:
        check_antigravity_reply()
    print("\n完成。")
    return 0 if (cfg_ok and ag_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
