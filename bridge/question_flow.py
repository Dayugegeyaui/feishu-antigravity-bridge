"""让「等待确认」时，用户至少能看到问题，并能用新会话给出答案。

背景：Antigravity 的 ask_question 步骤处于 WAITING 状态时，
官方 app 内部走的是编辑器的交互通道（需要精确的 proto 结构）。
我们已能 100% 读到问题与选项，但回传通道的请求格式尚未破解。

因此采用降级策略：把问题原样发给用户，并在同一会话上「开新对话继续」，
把用户的回答作为新的 user_input 送进去，让模型自行接续。
"""

def format_questions(questions) -> str:
    lines = []
    for i, q in enumerate(questions, start=1):
        prefix = f"{i}. " if len(questions) > 1 else ""
        lines.append(f"{prefix}{q.prompt}")
        for j, o in enumerate(q.options, start=1):
            lines.append(f"   {j}) {o.text}")
    return "\n".join(lines)


def build_continuation_prompt(questions, answer: str) -> str:
    """把用户的回答包装成让模型继续的指令。"""
    body = format_questions(questions)
    return (
        "之前你问了我以下问题：\n"
        f"{body}\n\n"
        f"我的选择/回答是：{answer}\n\n"
        "请按这个回答继续执行，不要再重复提问。"
    )
