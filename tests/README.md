# 单元测试说明文档

## 测试结构

> **为什么测试文件不分子目录？**
>
> Python / pytest 社区的标准实践是 tests 目录保持扁平结构。分子目录会引入额外复杂度：
> - 每个子目录需要 `__init__.py`
> - `conftest.py` 的作用域和 fixture 共享会变得复杂
> - 跨模块导入路径需要额外配置
>
> 当前平铺结构已通过**命名约定**（`test_{模块名}.py`）清晰地标识了每个测试文件的被测模块。

## 测试目录一览

```
tests/
├── __init__.py
├── conftest.py                  # 共享 fixtures（路径配置、临时文件、anyio backend）
│
├── test_path_tool.py            # 工具层 · 路径计算工具
├── test_config_handler.py       # 工具层 · YAML 配置加载与校验（含 Qdrant 配置）
├── test_file_handler.py         # 工具层 · MD5、文件读写、目录遍历
├── test_logger_handler.py       # 工具层 · 日志器创建与管理
├── test_prompt_loader.py        # 工具层 · 提示词模板加载
├── test_env_loader.py           # 工具层 · 模型环境变量白名单加载器（parse/load/默认文件）
├── test_preview_locate.py       # 工具层 · 引用片段定位（精确/忽略空白/前缀降级/窗口裁剪）+ 预览接口契约
├── test_multimodal_ocr.py       # 工具层 · 多模态 OCR（图片格式白名单/表格行还原/图片分块与前缀/预览提示与高亮）
│
├── test_factory.py              # 模型层 · 模型工厂双模式（remote/local）+ 嵌入模型封装
├── test_models.py               # 模型层 · SQLModel 六张表定义（用户/文档/分块/会话/消息/审计）
│
├── test_security.py             # 核心层 · bcrypt 密码哈希 + JWT 签发/解析 + 随机密码生成/强度校验
├── test_response.py             # 核心层 · 统一响应 {code, message, data}
├── test_permissions.py          # 核心层 · 权限矩阵（admin / L1 / L2 / L3 → 权限集合 + API 键映射）
├── test_db.py                   # 数据层 · 连接串 / get_session / init_db 建表
├── test_dependencies.py         # 依赖层 · get_current_user 认证 + require_permission 鉴权
│
├── test_history_store.py        # 服务层 · 对话历史存储（含删除/清空会话时的历史文件清理）
├── test_vector_store.py         # 服务层 · Qdrant 向量库（P1 改造：确定性 chunk ID + metadata 合并 + chunking 接入）
├── test_rag_service.py          # 服务层 · RAG 总结服务（含多会话历史隔离）
├── test_chunking.py             # 服务层 · 格式感知分块（P1：strategy 路由/智能切分/五格式 chunker，样例动态生成全离线）
├── test_bm25_retriever.py       # 服务层 · BM25 稀疏检索器（P2：内存索引全离线，rebuild 用 mock 数据源）
├── test_rrf.py                  # 服务层 · RRF 多路召回融合（P2：纯函数，无外部依赖）
├── test_hybrid.py               # 服务层 · 混合检索/精排包装/链路工厂（P2：稠密路与精排器全 mock）
├── test_rerank.py               # 服务层 · 精排器工厂（P2：remote/local 构造与 rank 全 mock，不触网不下载模型）
├── test_query_enhancer.py       # 服务层 · 查询优化器（P3：mode 路由/多查询改写/HyDE/fuse_then_rerank）
├── test_registry.py             # 服务层 · RAG 服务注册表单例（P4：线程安全懒加载 + 配置变更重建）
├── test_citations.py            # 服务层 · 引用同源拼装（P4：build_citations_from_docs，回答与引用同一次检索）
├── test_answer_cache.py         # 服务层 · 答案缓存（TTL 过期 / LRU 淘汰 / 版本号失效 / 查询归一化）
├── test_ttl_cache.py            # 服务层 · 通用 TTL 缓存（命中/过期/清空/容量淘汰/命中率）
├── test_embedding_cache.py      # 服务层 · 嵌入向量缓存（命中/模型隔离/TTL/工厂接线）
├── test_retrieval_cache.py      # 服务层 · 检索结果缓存（Document 重建/版本隔离/空结果不缓存/retrieve 接线）
├── test_cache_jitter.py         # 服务层 · TTL 抖动（取值范围/零值边界/四个缓存是否真的生效）
├── test_abstain.py              # 服务层 · 拒答阈值（判定逻辑/三条放行规则/同步链路行为）
├── test_query_rewrite.py        # 服务层 · 多轮查询改写（启发式/输出清洗/失败回退/trace 记录）
│
├── test_auth_router.py          # 路由层 · /api/auth 认证接口（登录/退出/me/改密，TestClient + mock 会话）
├── test_settings_router.py      # 路由层 · /api/settings RAG 参数读写（P4：全参数读写 + 热更新重建 + 审计日志）
├── test_admin_users.py          # 路由层 · /api/admin 账号管理（鉴权拦截/4004/4005/建号规则）
├── test_cache_stats.py          # 路由层 · 缓存指标聚合与 /api/statistics/cache 返回结构
├── test_debug_router.py         # 路由层 · /api/debug 链路追踪（开关/详情/列表结构/跨天查询）
├── test_eval_router.py          # 路由层 · /api/eval 评测中心（列表摘要/分页/未命中过滤/路径穿越）
│
├── test_agent_tools.py          # Agent 层 · 工具注册
├── test_middleware.py           # Agent 层 · 中间件（监控、日志）
├── test_react_agent.py          # Agent 层 · ReAct Agent 主体
├── test_agent_tools_mcp.py      # Agent 层 · kb_stats 工具 / MCP 风格清单 / 工具清单接口 / ReAct 工具回放
│
├── test_rule_router.py          # 混合架构层 · 窄规则路由 + 混合配置加载（P5）
├── test_business_intent.py      # 混合架构层 · 非业务问题识别（问候/自我介绍/使用咨询直达）
├── test_trace.py                # 混合架构层 · trace 记录、阶段耗时 spans、列表接口数据源（P5）
├── test_react_parser.py         # 混合架构层 · ReAct JSON 决策解析（P5）
├── test_rag_search_tool.py      # 混合架构层 · rag_search 工具契约与参数钳制（P5）
├── test_compare_calc_tool.py    # 混合架构层 · compare_calc 对比/差异/求和/条件判断（P5）
├── test_simple_react.py         # 混合架构层 · 极简 ReAct 循环与降级（P5）
├── test_hybrid_orchestrator.py  # 混合架构层 · 开关/路由/降级/历史写入编排（P5）
├── test_stream_answer.py        # 混合架构层 · 流式问答事件序列（直调/非业务/ReAct/降级）
│
├── test_eval_metrics.py         # 评测层 · 确定性检索指标（归一化/2-gram 重叠/命中判定/聚合）
├── test_eval_llm_judge.py       # 评测层 · LLM 裁判（分数解析/忠实度/相关性/聚合）
├── test_eval_dataset.py         # 评测层 · 评测集构建（5 格式段落提取/QA 解析/均衡采样/加载校验）
├── test_corpus_v2.py            # 评测层 · v2 语料生成器（EV2：10 主题 × 6 实体、跨实体近似干扰）
├── test_eval_runner.py          # 评测编排 + 报告生成/对比（全 mock，不连 Qdrant/MySQL）
└── test_hybrid_eval.py          # 评测层 · 复杂集筛选/补充 + A/B 对照评测与报告（P5，全 mock）
```

### 测试覆盖层级

| 层级 | 测试文件 | 说明 |
|------|---------|------|
| **工具层** | `test_path_tool` ~ `test_env_loader`、`test_preview_locate`、`test_multimodal_ocr`（8 个，85 用例） | 纯函数、无外部依赖，最快、最稳定；含模型环境变量白名单加载器、运行时可写配置路径解析、预览片段定位（含分块合成前缀剥离与窗口裁剪）、多模态 OCR（表格行还原 / 图片分块前缀 / 预览提示与高亮） |
| **模型层** | `test_factory.py`、`test_models.py`（73 用例） | 模型工厂双模式分发（`MODEL_MODE` remote/local）、DashScope 嵌入封装、Ollama 模型自动拉取；SQLModel 六张表定义（含账号模块新增字段与 `audit_log`） |
| **核心层** | `test_security.py`、`test_response.py`、`test_permissions.py`（31 用例） | 密码哈希/JWT/随机密码与强度校验、统一响应包裹、admin / L1 / L2 / L3 权限矩阵与 API 权限键映射（纯函数） |
| **数据/依赖层** | `test_db.py`、`test_dependencies.py`（16 用例） | 连接串与建表、JWT 认证依赖（禁用/软删/无凭证统一 401）与 `require_permission` 拦截（mock 会话） |
| **服务层** | `test_history_store` ~ `test_citations`、`test_answer_cache`、`test_ttl_cache`、`test_embedding_cache`、`test_retrieval_cache`、`test_cache_jitter`、`test_abstain`、`test_query_rewrite`（18 个，215 用例） | 文件读写与历史文件清理、Qdrant 向量库（P1：uuid5 确定性 ID/metadata 合并）、RAG 链与历史隔离；格式感知分块（P1：22 用例全离线）；检索链路（P2：BM25/RRF/hybrid/精排工厂，P3：查询优化器）；P4：服务注册表单例重建 + 引用同源拼装；答案缓存（TTL/LRU/版本号失效）、通用 TTL 缓存（统计接口）、嵌入向量缓存（查询去重）、检索结果缓存、TTL 抖动（防同时过期）、拒答阈值判定、多轮查询改写（启发式触发/输出清洗/失败回退）、多轮答案缓存（历史指纹） |
| **路由层** | `test_auth_router.py`、`test_settings_router.py`、`test_admin_users.py`、`test_cache_stats.py`、`test_debug_router.py`、`test_eval_router.py`（45 用例） | FastAPI TestClient + dependency_overrides（不连真实 DB）；认证/改密契约、P4 settings 全参数读写与热更新重建、账号管理鉴权与建号规则、缓存指标聚合（命中率/条目数）与 /api/statistics/cache 契约、/api/debug 链路追踪接口（含跨天详情查询）、/api/eval 评测报告接口 |
| **Agent 层** | `test_agent_tools` ~ `test_react_agent`、`test_agent_tools_mcp`（4 个，27 用例） | Agent 初始化、工具注册、流式输出；kb_stats 统计工具（含 Decimal 结果转 JSON 原生类型）、MCP 风格工具描述、/api/debug/tools 接口与 ReAct 工具调用回放 |
| **混合架构层** | `test_rule_router` ~ `test_hybrid_orchestrator`、`test_stream_answer`（9 个，81 用例，P5 新增 / 后补 spans、列表、拒答与改写） | 规则路由（强/弱规则 + 阈值）、非业务问题直达识别、trace 落盘、ReAct JSON 解析、两个工具契约、极简 ReAct 循环（含工具用尽后的收尾总结）、混合编排与降级、流式问答事件序列 |
| **评测层** | `test_eval_metrics` ~ `test_hybrid_eval`（6 个，95 用例，P0 新增 / EV2 补语料生成 / P5 补 A/B） | 检索指标纯函数、LLM 裁判、评测集构建（样例自包含生成）、v2 语料生成器、评测编排与报告、复杂集筛选/补充与 A/B 对照（全 mock） |

> 异步测试（`test_db`、`test_dependencies` 中带 `@pytest.mark.anyio` 的用例）由 anyio 的 pytest 插件执行，backend 统一使用 asyncio（见 conftest.py 的 `anyio_backend` fixture）。

## 运行测试

**注意事项（重要）**

- 如果在虚拟环境下跑测试命令，则需要在命令前加`.\.venv\Scripts\python.exe -m`
- 如果在虚拟环境下并且使用uv作为包管理器跑测试命令，则需要在命令前加`uv run`

### 前置条件

```powershell
# 1. 确保在正确的目录
cd backend

# 2. 确认 pytest 已安装
pytest --version
# 或：.\.venv\Scripts\python.exe -m pytest --version
# 或：uv run pytest --version
# 后面的类似
```

### 常用命令

```powershell
# ─── 运行全部测试 ──────────────────────────────
pytest ..\tests\ -v                       # 详细输出
pytest ..\tests\ -v --tb=short            # 详细 + 简洁错误回溯
pytest ..\tests\ -q                       # 安静模式（只显示结果）


# ─── 按层级运行 ────────────────────────────────
# 工具层
pytest ..\tests\test_path_tool.py ..\tests\test_config_handler.py ..\tests\test_file_handler.py ..\tests\test_logger_handler.py ..\tests\test_prompt_loader.py ..\tests\test_env_loader.py ..\tests\test_preview_locate.py ..\tests\test_multimodal_ocr.py -v

# 模型层
pytest ..\tests\test_factory.py ..\tests\test_models.py -v

# 核心/数据/依赖层
pytest ..\tests\test_security.py ..\tests\test_response.py ..\tests\test_permissions.py ..\tests\test_db.py ..\tests\test_dependencies.py -v

# 服务层
pytest ..\tests\test_history_store.py ..\tests\test_vector_store.py ..\tests\test_rag_service.py ..\tests\test_chunking.py ..\tests\test_bm25_retriever.py ..\tests\test_rrf.py ..\tests\test_hybrid.py ..\tests\test_rerank.py ..\tests\test_query_enhancer.py ..\tests\test_registry.py ..\tests\test_citations.py ..\tests\test_answer_cache.py ..\tests\test_ttl_cache.py ..\tests\test_embedding_cache.py ..\tests\test_retrieval_cache.py ..\tests\test_cache_jitter.py ..\tests\test_abstain.py ..\tests\test_query_rewrite.py -v

# 路由层
pytest ..\tests\test_auth_router.py ..\tests\test_settings_router.py ..\tests\test_admin_users.py ..\tests\test_cache_stats.py ..\tests\test_debug_router.py ..\tests\test_eval_router.py -v

# Agent 层
pytest ..\tests\test_agent_tools.py ..\tests\test_middleware.py ..\tests\test_react_agent.py ..\tests\test_agent_tools_mcp.py -v

# 混合架构层（P5：路由 / 非业务直达 / trace / ReAct / 工具 / 编排）
pytest ..\tests\test_rule_router.py ..\tests\test_business_intent.py ..\tests\test_trace.py ..\tests\test_react_parser.py ..\tests\test_rag_search_tool.py ..\tests\test_compare_calc_tool.py ..\tests\test_simple_react.py ..\tests\test_hybrid_orchestrator.py ..\tests\test_stream_answer.py -v

# 评测层
pytest ..\tests\test_eval_metrics.py ..\tests\test_eval_llm_judge.py ..\tests\test_eval_dataset.py ..\tests\test_corpus_v2.py ..\tests\test_eval_runner.py ..\tests\test_hybrid_eval.py -v


# ─── 运行单个文件 ──────────────────────────────
pytest ..\tests\test_factory.py -v


# ─── 运行单个测试类 ────────────────────────────
pytest ..\tests\test_factory.py::TestDashScopeTextEmbeddingsCallApi -v


# ─── 运行单个测试方法 ──────────────────────────
pytest ..\tests\test_factory.py::TestDashScopeTextEmbeddingsCallApi::test_batch_splits_when_exceeds_max -v


# ─── 运行匹配关键词的测试 ─────────────────────
pytest ..\tests\ -v -k "history"          # 所有包含 "history" 的测试
pytest ..\tests\ -v -k "config"           # 所有包含 "config" 的测试


# ─── 输出测试覆盖率报告 ────────────────────────
uv add --dev pytest-cov
pytest ..\tests\ --cov=app --cov-report=term-missing


# ─── 失败时立即停止 ────────────────────────────
pytest ..\tests\ -v -x                    # 第一个失败就停
pytest ..\tests\ -v --maxfail=3           # 最多 3 个失败就停


# ─── 只运行上次失败的测试 ─────────────────────
pytest ..\tests\ --lf                     # --last-failed

# ─── 先运行上次失败的，再运行全部 ─────────────
pytest ..\tests\ --ff                     # --failed-first
```

### 持续集成（CI）中的等价命令

仓库的 `.github/workflows/ci.yml` 在推送 / PR 到 `main`、`front_dev` 时自动执行，两个 job 与本地命令一一对应：

```bash
# 后端（工作目录 backend/）
uv sync --frozen
uv run --frozen python -m pytest ../tests -q -p no:cacheprovider

# 前端（工作目录 frontend/）
npm ci
npm run type-check   # tsc --noEmit，检查 .ts 核心模块与共享类型
npm run build
```

- 前端类型检查只覆盖 `.ts` 文件与类型声明；`.vue` 单文件组件由 `vite build` 编译验证，不纳入 `tsc --noEmit`；
- `--frozen` / `npm ci` 表示严格按 `uv.lock` / `package-lock.json` 安装，锁文件与清单不一致直接失败，避免「本地能过、CI 挂」；
- CI 环境**没有** `docker/env/.env.dev`（含真实 Key 的文件不入库），但 `parse_env_file()` 对缺失文件静默返回空、测试又全 mock 外部依赖，已实测移除该文件后 668 个用例仍全部通过，无需在 workflow 里注入 Key；
- 两个 job 都不连 MySQL / Qdrant / DashScope，也不跑离线评测（需真实模型 Key 且耗时）；同分支连续推送会取消上一轮，可在 Actions 页手动触发。

## 已知警告说明

运行全部测试时会出现 **1 条警告**（第三方库内部问题，**不影响测试结果**，无需处理）：

```
DeprecationWarning: datetime.datetime.utcfromtimestamp() is deprecated
  _EPOCH_DATETIME_NAIVE = datetime.datetime.utcfromtimestamp(0)
```

**来源**：`protobuf`（项目依赖）使用了 Python 3.12+ 已弃用的 `utcfromtimestamp()` API，发生在模块导入阶段（早于任何测试代码执行）。

**如需手动抑制**（可选）：

```powershell
pytest ..\tests\ -q -W "ignore::DeprecationWarning"
```

---

## 测试设计原则

1. **不修改业务代码**：所有测试只读被测模块，通过 mock 隔离外部依赖（DashScope API、Qdrant、MySQL、ChatOpenAI / ChatOllama / Ollama）
2. **快速执行**：避免网络调用和磁盘 I/O 密集型操作，使用 `tempfile` 和 `unittest.mock`；路由测试使用 TestClient + `dependency_overrides`，不连接真实数据库
3. **独立性**：每个测试独立运行，不依赖其他测试的执行顺序或副作用
4. **清晰命名**：测试方法名精确描述被测行为和预期结果

## 当前测试统计

> CI（`.github/workflows/ci.yml`）使用同一套命令在 Ubuntu runner 上做回归；本地已按 CI 命令在**移除 `.env.dev`** 的等价环境下复跑通过（668 passed，16.41s），详见上文「持续集成（CI）中的等价命令」。

### 标准环境：已启动 Qdrant 容器

最近一次验证：**2026-12-01**（全量 `pytest ..\tests\ -q`，17.04s）

```
platform: win32
python:   3.13.14（backend/.venv）
pytest:   9.1.1
tests:    668 passed, 0 failed
```

输出中的 `1 warning` 为 `protobuf` 库内部告警（见上文「已知警告说明」），不影响测试结果。用例演进：改造前 432 个 → P5 新增 73 个（混合架构层 65 个 + 评测层 8 个）→ 账号管理重构新增 14 个（权限矩阵 6 个、账号管理接口与服务 8 个）并改写认证/依赖用例 → 补 16 个（`audit_log` 与用户表新增字段 7 个、随机密码生成与强度校验 6 个、运行时可写配置路径 3 个）→ 补 2 个（会话历史文件清理）→ 再补 15 个（流式问答事件序列 4 个、答案缓存 11 个）→ 再补 6 个（通用 TTL 缓存）→ 再补 6 个（嵌入向量缓存）→ 再补 7 个（检索结果缓存）→ 再补 4 个（缓存指标接口）→ 再补 6 个（TTL 抖动）→ 再补 10 个（阶段耗时 spans 6 个、链路追踪接口 4 个）→ 再补 12 个（拒答阈值判定 11 个、流式拒答 1 个）→ 再补 5 个（评测中心接口）→ 再补 11 个（引用定位）→ 再补 25 个（多轮查询改写 20 个、编排接入 5 个）→ 再补 4 个（多轮缓存历史指纹）→ 再补 7 个（前端 TypeScript 化不改测试数；多模态 OCR 7 个：格式白名单/表格行还原/图片分块与前缀/预览提示与高亮）→ 再补 9 个（Agent 工具/MCP：kb_stats 4 个、解析器与 ReAct 回放 2 个、工具描述 1 个、调试接口 2 个）→ 再补 2 个（链路追踪跨天详情查询回归：昨日记录可查、未知 id 不误报）→ 再补 2 个（kb_stats 返回 Decimal 的 JSON 序列化：整数转 int、小数转 float），当前共 668 个。

### 未启动 Qdrant 容器时

**实测同样全绿**（2026-10-26，停掉 `privrag-qdrant` 后跑 `pytest ..\tests\ -q`，26.68s）。P5 新增用例均为纯 mock，同样不依赖 Qdrant / MySQL / 外部模型。

P2 检索链路与 P4 服务注册表单例的单测均已 mock Qdrant 访问，此前文档记录的 10 个 Agent 层真实依赖用例（`test_agent_tools` 4 个、`test_react_agent` 6 个）现已全部隔离，无需 Qdrant 服务即可通过。

如需按标准环境复现（可选）：

```powershell
# 在项目根目录执行（--env-file 避免 MYSQL_DATABASE 等变量未设置的警告）
docker compose --env-file docker/env/.env.dev up -d qdrant
docker compose --env-file docker/env/.env.dev ps    # 确认 privrag-qdrant 状态为 Up
```

> 全部 668 个用例均通过 mock 隔离外部依赖（MySQL / DashScope / ChatOpenAI / ChatOllama / Ollama / Qdrant），实测 Qdrant 停止时仍全绿（其中评测层 95 个、混合架构层 65 个、P1 分块 22 个、P2/P3 检索链路 69 个、P4 热更新与引用 10 个，见上表「混合架构层」「评测层」「服务层」）。
