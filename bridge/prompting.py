"""提示词增强：让远程任务尽量少提问、直接干。

设计取舍：
  - 只在「飞书远控」这种无人值守场景追加约束，不污染 Antigravity 本身；
  - 约束要具体（列出可自行决定的事项），否则模型照问不误；
  - 保留真正的「授权类」提问，比如删除文件、涉及凭证的操作。
"""

from __future__ import annotations

PREFIX = "[远程执行模式]\n"

CONSTRAINTS = """
你正通过飞书远程执行任务，用户不在电脑前，无法及时回答提问。
请遵循：

1. 不要反问，自行做出合理选择。语言、框架、命名、目录结构、实现细节都自己定，
   在最终回复里说明你选了什么、为什么。
2. 不要请求确认。不要问「要我继续吗」「是否执行」这类问题，直接做完。
3. 遇到信息不全时，采用最保守、最常见的方案，并在结尾列出你做的假设。
4. 只有当操作不可逆且会造成数据丢失（例如删除用户文件、清空数据库、
   提交带密钥的内容）时，才停下来提问。
"""


def enhance(prompt: str, enabled: bool = True) -> str:
    """给提示词加上远程无人值守约束。"""
    if not enabled or not prompt.strip():
        return prompt
    # 避免重复添加
    if prompt.startswith(PREFIX):
        return prompt
    return f"{PREFIX}{CONSTRAINTS}\n---\n用户指令：{prompt}"
