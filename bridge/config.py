"""配置：优先环境变量，其次 config/config.json。

关键点：连接飞书开放平台必须绕过机场代理（国内直连），
连接 Antigravity 本机回环同样必须直连。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config" / "config.json"

# 走国内直连、绝不经过代理的域名
DOMESTIC_HOSTS = (
    "open.feishu.cn",
    "open.larksuite.com",
    "feishu.cn",
    "larksuite.com",
    "dingtalk.com",
    "localhost",
    "127.0.0.1",
)


@dataclass
class FeishuConfig:
    app_id: str = ""
    app_secret: str = ""
    verification_token: str = ""
    encrypt_key: str = ""
    # 允许使用该机器人的用户 open_id 白名单；留空表示不限制
    allowed_open_ids: list[str] = field(default_factory=list)


@dataclass
class BridgeConfig:
    model: str = "flash"
    # 是否强制「极速模式」（自动执行，不弹确认）
    turbo: bool = True
    # 是否追加「少问、直接干」的提示词约束（远程无人值守场景）
    autonomous: bool = True
    # 每个飞书会话允许的最大并发任务
    max_concurrent: int = 2
    # 卡片刷新间隔（秒）
    progress_interval: float = 2.0
    # 单轮最长等待（秒）
    max_turn_wait: float = 1800.0
    # 工作目录（Antigravity 建会话时的默认项目）
    workspace: str = str(Path.home() / "Desktop" / "project")
    log_level: str = "INFO"


@dataclass
class Config:
    feishu: FeishuConfig = field(default_factory=FeishuConfig)
    bridge: BridgeConfig = field(default_factory=BridgeConfig)

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        if CONFIG_FILE.exists():
            try:
                raw = json.loads(CONFIG_FILE.read_text())
            except ValueError:
                raw = {}
            f = raw.get("feishu") or {}
            cfg.feishu = FeishuConfig(
                app_id=f.get("app_id", ""),
                app_secret=f.get("app_secret", ""),
                verification_token=f.get("verification_token", ""),
                encrypt_key=f.get("encrypt_key", ""),
                allowed_open_ids=f.get("allowed_open_ids", []) or [],
            )
            b = raw.get("bridge") or {}
            cfg.bridge = BridgeConfig(
                model=b.get("model", cfg.bridge.model),
                turbo=bool(b.get("turbo", cfg.bridge.turbo)),
                autonomous=bool(b.get("autonomous", cfg.bridge.autonomous)),
                max_concurrent=int(b.get("max_concurrent", cfg.bridge.max_concurrent)),
                progress_interval=float(b.get("progress_interval", cfg.bridge.progress_interval)),
                max_turn_wait=float(b.get("max_turn_wait", cfg.bridge.max_turn_wait)),
                workspace=b.get("workspace", cfg.bridge.workspace),
                log_level=b.get("log_level", cfg.bridge.log_level),
            )
        # 环境变量优先（方便 Docker / CI）
        cfg.feishu.app_id = os.environ.get("FEISHU_APP_ID", cfg.feishu.app_id)
        cfg.feishu.app_secret = os.environ.get("FEISHU_APP_SECRET", cfg.feishu.app_secret)
        cfg.feishu.verification_token = os.environ.get("FEISHU_VERIFICATION_TOKEN", cfg.feishu.verification_token)
        cfg.feishu.encrypt_key = os.environ.get("FEISHU_ENCRYPT_KEY", cfg.feishu.encrypt_key)
        return cfg


def bypass_proxy_for_domestic() -> None:
    """把国内域名写进 NO_PROXY，保证飞书长连接不被机场接管。

    这是本项目能在国内网络稳定工作的前提：
    飞书 -> 本机（国内直连），本机 -> Antigravity（回环直连），
    只有 Antigravity 自己访问 Google 时才走代理。
    """
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    parts = [p.strip() for p in existing.split(",") if p.strip()]
    for host in DOMESTIC_HOSTS:
        if host not in parts:
            parts.append(host)
    joined = ",".join(parts)
    os.environ["NO_PROXY"] = joined
    os.environ["no_proxy"] = joined
