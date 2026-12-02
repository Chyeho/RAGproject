# -*- coding: utf-8 -*-
'''请求级可回放 trace：路由、每轮 thought/action/observation、阶段耗时、工具耗时、降级、总耗时

设计约束：
- 不记录敏感文档全文：observation 中字符串按 OBS_TEXT_MAX_CHARS 截断
- 内存缓存供调试接口快速查询；JSONL 落盘供跨进程回放
- LOG_TRACE_LEVEL=off 时不落盘；summary 落盘不含 steps；full 落盘含 steps
- spans（阶段耗时）与日志级别无关，始终落盘——瀑布图依赖它，丢掉就没法画

阶段耗时怎么采：
    orchestrator 里 bind_trace(trace) 之后，任意深度的业务代码都可以
        with span("检索"): ...
    或
        t0 = time.monotonic(); ...; record_span("检索", t0, meta={...})
    采集失败（抛异常）只丢该段耗时，绝不影响问答本身。
'''
import contextvars
import json
import os
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.utils.config_handler import hybrid_conf
from app.utils.logger_handler import logger
from app.utils.path_tool import get_abs_path


def _resolve_dir(path: str) -> str:
    return path if os.path.isabs(path) else get_abs_path(path)


# 列表默认展示今天 + 昨天（跨零点时昨天的记录仍在眼前）
LIST_SCAN_DAYS = 2
# 详情查询覆盖的天数：必须 >= LIST_SCAN_DAYS，否则「列表看得到、点开说没有」
DETAIL_SCAN_DAYS = 7
# 详情在每个文件里倒序最多查多少行，避免超大文件拖慢单条查询
DETAIL_SCAN_LINES = 2000


def _truncate(value, max_chars: int):
    '''递归截断长字符串，避免 trace 记录文档全文'''
    if isinstance(value, str):
        if len(value) <= max_chars:
            return value
        return value[:max_chars] + "...(truncated)"
    if isinstance(value, dict):
        return {k: _truncate(v, max_chars) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_truncate(v, max_chars) for v in value]
    return value


@dataclass
class Trace:
    '''单次请求 trace（由编排器创建并逐步填充）'''
    query: str
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    route: str = "rag_direct"
    route_reason: str = ""
    matched_rules: list[str] = field(default_factory=list)
    route_score: int = 0
    steps: list[dict] = field(default_factory=list)
    spans: list[dict] = field(default_factory=list)
    tool_calls: int = 0
    rewritten_query: str | None = None
    abstain: bool = False
    abstain_reason: str | None = None
    abstain_score: float | None = None
    fallback: bool = False
    fallback_reason: str | None = None
    answer_source: str = "rag_direct"
    total_ms: int = 0
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="milliseconds"))
    _start_monotonic: float = field(default_factory=time.monotonic, repr=False)

    def set_route(self, decision) -> None:
        '''写入路由决策（支持 RouteDecision 或 dict）'''
        if hasattr(decision, "to_dict"):
            decision = decision.to_dict()
        self.route = decision.get("route", "rag_direct")
        self.route_reason = decision.get("reason", "")
        self.matched_rules = list(decision.get("matched_rules", []))
        self.route_score = int(decision.get("score", 0) or 0)

    def add_step(self, step: int, thought: str, action: str, action_input: dict,
                 observation: dict | None = None, elapsed_ms: int = 0) -> None:
        self.steps.append({
            "step": step,
            "thought": thought,
            "action": action,
            "action_input": action_input or {},
            "observation": observation or {},
            "elapsed_ms": int(elapsed_ms),
        })

    def add_tool_call(self, count: int = 1) -> None:
        self.tool_calls += count

    def add_span(self, name: str, start_ms: int, duration_ms: int, meta: dict | None = None) -> None:
        '''记录一个阶段（供瀑布图按时间轴绘制）

        Args:
            name: 阶段名，如「路由判定」「检索」「精排」「生成」
            start_ms: 相对本次请求开始的偏移（毫秒）
            duration_ms: 该阶段耗时（毫秒）
            meta: 附加信息（模型名、条数、是否命中缓存等），会按文本上限截断
        '''
        self.spans.append({
            "name": name,
            "start_ms": max(0, int(start_ms)),
            "duration_ms": max(0, int(duration_ms)),
            "meta": meta or {},
        })

    def add_span_since(self, name: str, started_monotonic: float,
                       duration_ms: int | None = None, meta: dict | None = None) -> None:
        '''按 "开始的 monotonic 时间戳" 记录阶段，自动换算 start_ms'''
        start_ms = int((started_monotonic - self._start_monotonic) * 1000)
        if duration_ms is None:
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
        self.add_span(name, start_ms, duration_ms, meta)

    def mark_fallback(self, reason: str, elapsed_ms: int | None = None) -> None:
        self.fallback = True
        self.fallback_reason = reason
        if elapsed_ms is not None:
            self.total_ms = int(elapsed_ms)

    def finish(self, answer_source: str, elapsed_ms: int | None = None) -> None:
        self.answer_source = answer_source
        if elapsed_ms is None:
            elapsed_ms = int((time.monotonic() - self._start_monotonic) * 1000)
        self.total_ms = int(elapsed_ms)

    def to_dict(self, include_steps: bool = True, max_text_chars: int = 200) -> dict:
        data = {
            "trace_id": self.trace_id,
            "query": self.query,
            "route": self.route,
            "route_reason": self.route_reason,
            "matched_rules": self.matched_rules,
            "route_score": self.route_score,
            "tool_calls": self.tool_calls,
            "rewritten_query": self.rewritten_query,
            "abstain": self.abstain,
            "abstain_reason": self.abstain_reason,
            "abstain_score": self.abstain_score,
            "fallback": self.fallback,
            "fallback_reason": self.fallback_reason,
            "answer_source": self.answer_source,
            "total_ms": self.total_ms,
            "started_at": self.started_at,
            # 阶段耗时与日志级别无关：瀑布图依赖它
            "spans": _truncate(self.spans, max_text_chars),
        }
        if include_steps:
            data["steps"] = _truncate(self.steps, max_text_chars)
        return data


# ----------------------------------------------------------------------
# 阶段耗时采集：用 contextvar 传递当前 trace，避免把 trace 对象一层层透传
#
# 为什么不用显式参数：检索/生成埋在 RAG 服务与工具层，签名一路改下去会污染
# 公共 API；contextvar 由编排器在入口绑定一次，深层代码按需取用即可。
# asyncio.to_thread 会自动复制上下文，因此 ReAct 在子线程里也能记录。
# ----------------------------------------------------------------------
_current_trace: contextvars.ContextVar[Trace | None] = contextvars.ContextVar(
    "current_trace", default=None
)


def bind_trace(trace: Trace) -> None:
    '''绑定当前请求的 trace（由编排器/路由入口调用）'''
    _current_trace.set(trace)


def current_trace() -> Trace | None:
    return _current_trace.get()


def clear_trace() -> None:
    _current_trace.set(None)


def record_span(name: str, started_monotonic: float, meta: dict | None = None) -> None:
    '''记录一段耗时；没有活动 trace 或采集异常时静默忽略（绝不影响问答）'''
    trace = _current_trace.get()
    if trace is None:
        return
    try:
        trace.add_span_since(name, started_monotonic, meta=meta)
    except Exception:  # pragma: no cover - 埋点失败不应影响业务
        pass


@contextmanager
def span(name: str, **meta):
    '''with span("检索", top_k=5): ... —— 退出时自动记录耗时（含异常路径）'''
    started = time.monotonic()
    try:
        yield
    finally:
        record_span(name, started, meta=meta or None)


class TraceRecorder:
    '''trace 创建、缓存与落盘'''
    def __init__(self, trace_dir: str | None = None, log_level: str | None = None,
                 text_max_chars: int | None = None, cache_size: int = 200):
        self.trace_dir = _resolve_dir(trace_dir or str(hybrid_conf.get("OBS_TRACE_DIR", "logs/traces")))
        self.log_level = (log_level or str(hybrid_conf.get("LOG_TRACE_LEVEL", "summary"))).lower()
        self.text_max_chars = int(text_max_chars or hybrid_conf.get("OBS_TEXT_MAX_CHARS", 200))
        self.cache_size = max(1, int(cache_size))
        self._cache: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()

    def start(self, query: str) -> Trace:
        return Trace(query=query)

    def finish(self, trace: Trace, answer_source: str) -> dict:
        '''结束 trace：计算总耗时、缓存、按级别落盘；返回对外 dict（含 steps）'''
        trace.finish(answer_source)
        full = trace.to_dict(include_steps=True, max_text_chars=self.text_max_chars)
        if self.log_level != "off":
            with self._lock:
                self._cache[trace.trace_id] = full
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
            self._persist(trace, include_steps=self.log_level == "full")
        logger.info(
            f"[trace]id={trace.trace_id} route={trace.route} source={trace.answer_source} "
            f"tools={trace.tool_calls} fallback={trace.fallback} total_ms={trace.total_ms} "
            f"spans={len(trace.spans)}"
        )
        # 一段请求结束，解绑上下文，避免同任务后续请求误记到旧 trace
        clear_trace()
        return full

    def _persist(self, trace: Trace, include_steps: bool) -> None:
        try:
            os.makedirs(self.trace_dir, exist_ok=True)
            path = os.path.join(self.trace_dir, f"{datetime.now().strftime('%Y%m%d')}.jsonl")
            payload = trace.to_dict(include_steps=include_steps, max_text_chars=self.text_max_chars)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.warning(f"[trace]落盘失败（不影响请求）：{e}")

    def get(self, trace_id: str) -> dict | None:
        '''按 trace_id 查询：先内存缓存，再按「近期多天」倒序扫描 JSONL

        为什么不能只查今天：列表接口会同时展示今天与昨天的记录（跨零点时
        昨天最后几条仍在眼前），若详情只查当天文件，点开昨天的记录必然报
        「trace 不存在或已过期」。这里与列表口径对齐，并再多覆盖几天，
        让历史记录也能回看。
        '''
        with self._lock:
            if trace_id in self._cache:
                return self._cache[trace_id]
        if self.log_level == "off":
            return None
        for path in _recent_paths(self.trace_dir, days=DETAIL_SCAN_DAYS):
            if not os.path.exists(path):
                continue
            try:
                for line in reversed(_tail_lines(path, max_lines=DETAIL_SCAN_LINES)):
                    line = line.strip()
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("trace_id") == trace_id:
                        return data
            except Exception as e:
                logger.warning(f"[trace]查询失败 {os.path.basename(path)}：{e}")
        return None


_recorder_lock = threading.Lock()
_default_recorder: TraceRecorder | None = None


def get_trace_recorder() -> TraceRecorder:
    global _default_recorder
    if _default_recorder is None:
        with _recorder_lock:
            if _default_recorder is None:
                _default_recorder = TraceRecorder()
    return _default_recorder


def get_trace(trace_id: str) -> dict | None:
    return get_trace_recorder().get(trace_id)


def _recent_paths(trace_dir: str, days: int = 2) -> list[str]:
    '''最近 days 天的 JSONL 路径（新的在前）

    列表与详情共用同一口径，避免出现「列表能看到的记录点开却查不到」。
    '''
    today = datetime.now()
    return [
        os.path.join(trace_dir, f"{(today - timedelta(days=offset)).strftime('%Y%m%d')}.jsonl")
        for offset in range(max(1, int(days)))
    ]


def _tail_lines(path: str, max_lines: int = 500) -> list[str]:
    '''读文件末尾若干行：小文件整读，大文件只 seek 尾部，避免列表接口拖慢服务'''
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8") as f:
            if size <= 2 * 1024 * 1024:
                return f.readlines()[-max_lines:]
            f.seek(max(0, size - 512 * 1024))
            f.readline()                       # 丢弃可能被截断的首行
            return f.readlines()[-max_lines:]
    except FileNotFoundError:
        return []
    except Exception as e:
        logger.warning(f"[trace]读取 JSONL 失败：{e}")
        return []


_LIST_FIELDS = (
    "trace_id", "query", "route", "route_reason", "answer_source",
    "fallback", "tool_calls", "total_ms", "started_at",
)


def list_traces(page: int = 1, size: int = 20, keyword: str = "", route: str = "") -> dict:
    '''按天从 JSONL 汇总 trace 列表（倒序），供前端列表使用

    只回轻量字段，不含 spans / steps —— 详情走 get_trace(trace_id)。
    默认读今天与昨天的文件：跨零点时昨天最后几条仍在眼前。
    '''
    recorder = get_trace_recorder()
    if recorder.log_level == "off":
        return {"list": [], "total": 0, "page": page, "size": size}

    paths = _recent_paths(recorder.trace_dir, days=LIST_SCAN_DAYS)

    rows: list[dict] = []
    for path in paths:
        for line in _tail_lines(path):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except Exception:
                continue
            rows.append({k: data.get(k) for k in _LIST_FIELDS})

    rows.reverse()                              # 新的在前

    keyword = (keyword or "").strip().lower()
    if keyword:
        rows = [r for r in rows if keyword in str(r.get("query", "")).lower()]
    if route:
        rows = [r for r in rows if r.get("route") == route]

    total = len(rows)
    page = max(1, int(page))
    size = min(100, max(1, int(size)))
    start = (page - 1) * size
    return {"list": rows[start:start + size], "total": total, "page": page, "size": size}
