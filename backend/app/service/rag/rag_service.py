'''RAG总结服务类（P4：rag_summarize 返回 (answer, retrieved_docs)，检索与引用同源）'''
import time

from langchain_core.retrievers import BaseRetriever

from app.service.rag.retrieval import build_retriever
from app.service.rag.vector_store import VectorStoreService
from app.service.cache import retrieval_cache, retrieval_cache_enabled
from app.utils.prompt_loader import load_rag_prompt
from app.modelFactory.factory import chat_model
from app.service.history.history_store import get_chat_history
from app.service.observability import current_trace, record_span, span
from app.service.rag.query.rewrite import (
    DEFAULT_ANAPHORA_HINTS,
    needs_rewrite,
    rewrite_query,
)
from app.utils.config_handler import rag_conf, retrieval_conf
from app.utils.logger_handler import logger

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.output_parsers import StrOutputParser
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, AIMessage


#: 证据不足时的固定回答（不调用模型，避免编造）
ABSTAIN_ANSWER = (
    "知识库中未找到与该问题相关的资料，无法给出有依据的回答。"
    "建议换一种说法再问一次，或确认相关制度文档是否已经上传到知识库。"
)


def _abstain_setting() -> tuple[bool, float]:
    '''读取拒答开关与阈值（retrieval_config.yml 的 rerank 段，支持热更新）'''
    conf = retrieval_conf.get("rerank", {}) or {}
    return bool(conf.get("abstain_enabled", False)), float(conf.get("abstain_min_score", 0.0) or 0.0)


def format_document(docs: list[Document]) -> str:
    '''检索文档列表 → 提示词上下文字符串（聊天模型需要字符串输入）'''
    if not docs:
        return "无相关资料"
    context = ""
    counter = 0
    for doc in docs:
        counter += 1
        context += f"【参考资料{counter}】：参考资料：{doc.page_content} | 参考元数据：{doc.metadata}\n"
    return context


class RagSummarizeService(object):
    def __init__(self, retriever: BaseRetriever | None = None):
        """初始化rag总结服务类

        Args:
            retriever: 外部注入的检索器（评测 preset / 单测用）；缺省按
                       retrieval_config.yml 开关组装 P2 检索链路（全关等价旧链路）
        """
        self.vertor_service = VectorStoreService()                # 获取向量存储服务类
        self.retriever = retriever if retriever is not None else build_retriever(self.vertor_service)  # 检索链路（P2）
        self.rag_prompt = load_rag_prompt()                       # 加载rag提示词模板
        self.prompt_template = ChatPromptTemplate(
            [
                ("system", self.rag_prompt),
                ("system", "并且我提供用户的对话历史记录，如下："),
                MessagesPlaceholder("history"),
                ("user", "请回答用户提问：{input}")
            ]
        )                                                         # 聊天模型提示词模板（涉及多轮对话）
        self.chat_model = chat_model                              # 聊天模型
        # 生成链（P4：检索显式分离到 rag_summarize，链只负责 上下文+历史 → 回答）
        self.chain = self.prompt_template | self.chat_model | StrOutputParser()

    def retrieve(self, query: str, top_k: int | None = None) -> list[Document]:
        '''只检索不生成：供 ReAct 工具复用现有混合检索 + 精排链路

        带检索结果缓存：同一 query 在 TTL 内直接复用片段列表，跳过
        Qdrant + BM25 + 精排（约 0.8~1.5s）；知识库变更或检索参数热更新后失效。
        注意缓存的是**未截断**的完整结果，top_k 在命中后本地切分，避免
        "top_k=3 和 top_k=5" 各存一份。

        Args:
            query: 检索问题
            top_k: 可选截断条数；不超过当前链路有效输出条数（当前默认 5）
        '''
        started = time.monotonic()
        use_cache = retrieval_cache_enabled()
        docs = retrieval_cache.get(query) if use_cache else None
        cache_hit = docs is not None

        if docs is None:
            docs = self.retriever.invoke(query)
            if use_cache:
                retrieval_cache.set(query, docs)

        if top_k is not None and top_k > 0:
            docs = docs[:top_k]

        record_span("检索", started, meta={"cache_hit": cache_hit, "docs": len(docs)})
        return docs

    def rewrite_for_retrieval(self, query: str, history_messages: list) -> str:
        '''多轮追问 → 可独立检索的问题；不需要或失败时原样返回

        只影响**检索**：生成仍用原问题 + 历史，保持回答的口语与上下文感。
        改写失败不抛异常（提示词/网络问题不该让问答挂掉），只记一条 span 便于排查。
        '''
        conf = retrieval_conf.get("query_rewrite", {}) or {}
        if not bool(conf.get("enabled", False)) or not history_messages:
            return query

        hints = conf.get("anaphora_hints") or DEFAULT_ANAPHORA_HINTS
        if not needs_rewrite(query, mode=str(conf.get("mode", "auto")), hints=hints):
            return query

        started = time.monotonic()
        rewritten, status = rewrite_query(
            self.chat_model,
            query,
            history_messages,
            max_turns=int(conf.get("max_history_turns", 3) or 3),
            max_chars=int(conf.get("max_message_chars", 200) or 200),
        )
        changed = status == "rewritten"
        record_span("查询改写", started, meta={"status": status, "changed": changed})
        if changed:
            trace = current_trace()
            if trace is not None:
                trace.rewritten_query = rewritten
        elif status == "failed":
            logger.warning(f"[改写]未采用改写结果，回退原问题：{query!r}")
        return rewritten

    def evaluate_abstain(self, docs: list[Document], has_history: bool = False) -> dict | None:
        '''判断证据是否足够：返回 None 表示放行，否则返回判定详情

        三条放行规则（宁可漏拒，不可误拒）：
        1. 开关关闭或阈值为 0；
        2. **有对话历史**——「那成都呢」这类追问本身检索不到东西，要靠上文回答，
           硬拦会把正常追问判成拒答；
        3. **分数来源不是精排**——精排降级/关闭时拿到的是 RRF 分数（约 0.01~0.03），
           与阈值不在一个量级，直接比会全量误拒。
        '''
        enabled, threshold = _abstain_setting()
        if not enabled or threshold <= 0:
            return None

        started = time.monotonic()
        decision: dict | None = None
        score: float | None = None

        if has_history:
            action, reason = "skip", "has_history"
        elif not docs:
            action, reason, score = "abstain", "no_docs", 0.0
            decision = {"reason": reason, "score": score, "threshold": threshold}
        else:
            top = max(docs, key=lambda d: float(d.metadata.get("rerank_score", 0.0) or 0.0))
            score = float(top.metadata.get("rerank_score", 0.0) or 0.0)
            source = str(top.metadata.get("score_source") or "")
            if source != "rerank":
                action, reason = "skip", f"score_source={source or 'unknown'}"
            elif score < threshold:
                action, reason = "abstain", "below_threshold"
                decision = {"reason": reason, "score": score, "threshold": threshold}
            else:
                action, reason = "pass", "ok"

        record_span("拒答判定", started,
                    meta={"action": action, "score": score, "threshold": threshold})
        if decision:
            trace = current_trace()
            if trace is not None:
                trace.abstain = True
                trace.abstain_reason = decision["reason"]
                trace.abstain_score = decision["score"]
        return decision

    def _generate(self, query: str, docs: list[Document], history_messages: list) -> str:
        '''基于已检索文档与历史生成回答（检索与生成分离）'''
        with span("生成", mode="sync", docs=len(docs)):
            return self.chain.invoke(
                {"input": query, "history": history_messages, "context": format_document(docs)}
            )

    async def astream_answer(self, query: str, docs: list[Document], session_id: str | None = None,
                             write_history: bool = True):
        '''流式生成回答：逐段 yield 文本增量，结束后统一写回会话历史

        用 chain.astream 替换 invoke，链尾部是 StrOutputParser，因此每段都是 str。
        历史写入放在 finally：即使下游（浏览器）中途断开，已生成的部分也会落历史，
        避免会话里出现"用户问了但助手没回答"的空洞。
        '''
        if not session_id:
            session_id = rag_conf["session_config"]["configurable"]["session_id"]
        history_obj = get_chat_history(session_id)
        history_messages = history_obj.messages

        collected: list[str] = []
        started = time.monotonic()
        try:
            async for piece in self.chain.astream(
                {"input": query, "history": history_messages, "context": format_document(docs)}
            ):
                if piece:
                    collected.append(piece)
                    yield piece
        finally:
            if write_history and collected and history_obj is not None:
                history_obj.add_messages([
                    HumanMessage(content=query),
                    AIMessage(content="".join(collected)),
                ])
            # 生成阶段耗时（流式：从首字请求到最后一段）
            record_span("生成", started, meta={"mode": "stream", "chars": len("".join(collected))})

    def summarize(self, query: str, docs: list[Document], session_id: str | None = None,
                  write_history: bool = False) -> str:
        '''对给定文档生成总结回答（ReAct 工具调用默认不写会话历史）

        Args:
            query: 用户/子查询问题
            docs: 已检索文档
            session_id: 可选会话标识；提供时读取该会话历史
            write_history: 是否把本次问答写回会话历史（默认 False）
        '''
        history_obj = get_chat_history(session_id) if session_id else None
        history_messages = history_obj.messages if history_obj else []
        response = self._generate(query, docs, history_messages)
        if write_history and history_obj is not None:
            history_obj.add_messages([HumanMessage(content=query), AIMessage(content=response)])
        return response

    def rag_summarize(self, query: str, session_id: str | None = None,
                      write_history: bool = True,
                      retrieval_query: str | None = None) -> tuple[str, list[Document]]:
        """
        手动管理对话历史：从文件读取 -> 检索 -> 生成 -> 写回文件

        Args:
            query (str): 用户提问
            session_id (str|None): 会话隔离标识，不同会话使用独立的历史文件；
                                   为 None 时回退到 rag_conf 配置的 session_id（默认 user_001）
            write_history (bool): 是否写回会话历史；ReAct 内部工具调用传 False，
                                  避免子查询污染多轮对话历史（外部默认行为不变）

        Returns:
            (answer, retrieved_docs)：回答与本次命中的文档列表（引用来源同源拼装，P4）
        """
        if not session_id:
            session_id = rag_conf["session_config"]["configurable"]["session_id"]
        history_obj = get_chat_history(session_id)
        history_messages = history_obj.messages

        # 多轮追问：先把问题补全成可独立检索的形式（调用方已改写时直接复用，避免重复调用模型）
        search_query = retrieval_query or self.rewrite_for_retrieval(query, history_messages)

        # 检索（单独执行，结果同时用于生成上下文与引用拼装）
        docs = self.retrieve(search_query)

        # 证据不足：直接回固定话术，不调用模型（省一次调用，也避免无依据编造）
        # 改写成功后问题已可独立检索，可以正常走闸门；改写没生效时仍按「有历史」放行
        standalone = search_query != query
        if self.evaluate_abstain(docs, has_history=bool(history_messages) and not standalone):
            response = ABSTAIN_ANSWER
            docs = []
        else:
            response = self._generate(query, docs, history_messages)

        # 将本次对话追加到历史记录（工具调用可显式关闭）
        if write_history:
            history_obj.add_messages([HumanMessage(content=query), AIMessage(content=response)])

        return response, docs


# if __name__ == '__main__':
#     rag = RagSummarizeService()
#     print(rag.rag_summarize("公司的考勤制度是什么"))
