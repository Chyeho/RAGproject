# -*- coding: utf-8 -*-
'''多轮追问的检索查询改写

「那成都呢」「还有别的吗」这类追问，直接拿去检索几乎召不回东西：它省略了主语和条件，
而这些信息只存在于对话历史里。生成阶段有历史兜底，所以回答还能对上；但**检索**没有，
于是多轮对话的召回质量明显低于首轮。

这里把最新提问改写成**可独立检索**的完整问题，只用于检索（生成仍用原问题 + 历史，
保持口语化）。改写失败一律回退原问题——它只是锦上添花，不该成为新的故障点。
'''
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.utils.logger_handler import logger

#: 没有明显指代也能判定为「需要结合上下文」的长度阈值（汉字计）
SHORT_QUERY_CHARS = 12

#: 出现这些词时认为问题依赖上文（可在配置里覆盖）
DEFAULT_ANAPHORA_HINTS = (
    "那", "它", "这个", "那个", "该", "上述", "上面", "刚才", "前面",
    "呢", "还有", "同样", "那么", "换成", "改成",
)

REWRITE_SYSTEM_PROMPT = """你是企业知识库检索的查询改写器，只做一件事：结合对话历史，把用户的最新提问改写成一个**不依赖上下文也能独立检索**的完整问题。

要求：
1. 只输出改写后的问题本身，不要回答问题、不要解释、不要加引号或前缀；
2. 补全省略的主语与条件（例如「那成都呢」→「成都的住宿标准是多少」）；
3. 不要引入对话历史中不存在的信息，不要编造金额、日期、部门；
4. 如果最新提问本身已经完整，原样输出。"""


def needs_rewrite(query: str, mode: str = "auto", hints=DEFAULT_ANAPHORA_HINTS,
                  short_chars: int = SHORT_QUERY_CHARS) -> bool:
    '''判断是否需要改写

    mode=always 时无条件改写；auto 时「短问题」或「含指代词」才改写。
    启发式宁可多改一次：改写只多花一次模型调用，漏改则检索直接跑偏。
    '''
    text = (query or "").strip()
    if not text:
        return False
    if str(mode).lower() == "always":
        return True
    if len(text) <= short_chars:
        return True
    return any(hint in text for hint in (hints or ()))


def build_history_block(history_messages, max_turns: int = 3, max_chars: int = 200) -> str:
    '''把最近若干轮对话压成「用户：… / 助手：…」文本，超长截断

    只取最近 max_turns 轮：更早的上下文对「那它呢」这类追问几乎没有帮助，
    却会显著增加提示词长度与模型跑偏的概率。
    '''
    if not history_messages:
        return ""

    keep = max(1, int(max_turns or 3)) * 2
    lines: list[str] = []
    for message in history_messages[-keep:]:
        content = getattr(message, "content", "")
        if not isinstance(content, str) or not content.strip():
            continue
        role = "用户" if isinstance(message, HumanMessage) else (
            "助手" if isinstance(message, AIMessage) else ""
        )
        if not role:
            continue
        text = content.strip().replace("\n", " ")
        if len(text) > max_chars:
            text = text[:max_chars] + "…"
        lines.append(f"{role}：{text}")
    return "\n".join(lines)


def rewrite_query(chat_model, query: str, history_messages,
                  max_turns: int = 3, max_chars: int = 200) -> tuple[str, str]:
    '''把追问改写成独立问题

    Returns:
        (用于检索的问题, 状态)。状态取值：
        - `skipped`：没有可用历史，直接用原问题
        - `rewritten`：改写成功且与原问题不同
        - `same`：模型认为原问题已完整，原样返回
        - `failed`：模型异常或输出不可用，回退原问题
    '''
    history_block = build_history_block(history_messages, max_turns, max_chars)
    if not history_block:
        return query, "skipped"

    prompt = f"对话历史：\n{history_block}\n\n最新提问：{query}\n\n改写后的问题："
    try:
        response = chat_model.invoke([
            SystemMessage(content=REWRITE_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
    except Exception as e:                                  # 网络/鉴权/超时：不阻断问答
        logger.warning(f"[改写]调用模型失败，回退原问题：{e}")
        return query, "failed"

    content = getattr(response, "content", response)
    if not isinstance(content, str):
        return query, "failed"

    rewritten = _clean_output(content)
    # 空输出、或长度离谱（模型开始回答问题）都判失败，宁可检索原问题
    if not rewritten or len(rewritten) > max(60, len(query) * 4):
        return query, "failed"
    if rewritten == query.strip():
        return query, "same"

    logger.info(f"[改写]{query!r} → {rewritten!r}")
    return rewritten, "rewritten"


def _clean_output(text: str) -> str:
    '''清理模型输出：去前缀、去引号、只留第一行（防止它顺手把答案也写出来）'''
    value = (text or "").strip()
    value = re.sub(r"^(改写后(的)?问题|改写结果|问题|查询)\s*[:：]\s*", "", value)
    value = value.strip().strip("\"'“”「」『』").strip()
    if not value:
        return ""
    return value.splitlines()[0].strip()
