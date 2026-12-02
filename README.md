# 宸甄 PrivRAG 企业私有知识库问答系统

[![CI](https://github.com/Chyeho/RAGproject/actions/workflows/ci.yml/badge.svg?branch=front_dev)](https://github.com/Chyeho/RAGproject/actions/workflows/ci.yml)

## 第一章 项目介绍

企业在日常运营中沉淀了大量非结构化内部文档（制度规范、产品手册、培训资料等），传统文件管理与关键词检索方式查阅效率低下；同时通用大模型无法加载企业私有数据，回答易产生幻觉，而直接调用公有大模型接口又存在数据泄密隐患。

**宸甄 PrivRAG** 是一套面向企业的私有化知识库问答系统。基于 RAG（检索增强生成）技术，将企业私有文档向量化后存入本地向量数据库，问答时先从私有知识库中语义检索相关片段，再交由大模型生成回答，从而实现：

- **私有数据安全**：文档与向量库均部署在企业内网，数据不出域；
- **回答精准可溯源**：基于检索到的文档片段作答，减少幻觉，并提供引用来源；**点引用可直接跳转到原文并高亮该片段**；
- **双模型模式**：支持远程 API（通义/DeepSeek 等）与本地 Ollama 模型一键切换，兼顾性能与数据合规；
- **完整业务闭环**：涵盖用户认证、文档管理、知识入库、多轮问答、会话管理、统计分析、系统设置等全功能。

系统采用前后端分离架构，前端基于 Vue 3 + Element Plus，后端基于 FastAPI + LangChain，数据层使用 MySQL（关系型）与 Qdrant（向量库），并提供 Docker 容器化一键部署能力。

## 第二章 技术架构

### 2.1 项目技术栈

- **前端框架**：Vue 3 + Vite + Element Plus + ECharts + Vue Router + Axios + TypeScript（核心模块与共享类型声明）
- **后端框架**：FastAPI（含认证/会话/文档/统计/设置全部业务接口）
- **关系型数据库**：MySQL 8.4（SQLModel + aiomysql 异步）
- **向量数据库**：Qdrant v1.16
- **本地大模型服务**：Ollama（本地模式下运行聊天与嵌入模型，支持自动拉取）
- **ORM**：SQLModel + SQLAlchemy（异步）
- **AI问答服务框架**：LangChain
- **多模态解析**：RapidOCR（离线，中英模型随包，无需 API Key）
- **测试框架**：pytest + anyio（668 个单元测试，详见 `tests/README.md`）

### 2.2 项目结构

```plaintext
RAGproject_demo/
├── .github/                             # GitHub Actions 工作流
│   └── workflows/
│       └── ci.yml                        # CI：推送/PR 自动跑后端 668 单测 + 前端构建
├── docker/                              # 部署配置（nginx / 环境变量 / 中间件）
│   ├── env/
│   │   ├── .env.dev                     # 开发环境变量
│   │   ├── .env.prod                    # 生产环境变量
│   │   └── *.example                    # 变量模板（仓库内置，供复制使用）
│   ├── middleware/
│   │   ├── my.cnf                       # MySQL 自定义配置
│   │   └── qdrant_config.yaml           # Qdrant 向量库配置
│   └── nginx/
│       ├── conf.d/
│       │   └── default.conf             # Nginx 虚拟主机 & 反向代理规则
│       └── nginx.conf                   # Nginx 主配置
├── backend/                             # 后端（FastAPI + LangChain）
│   ├── Dockerfile                       # 后端容器构建文件
│   ├── app/
│   │   ├── config/                      # 业务配置文件目录
│   │   │   ├── agent_config.yml         # Agent 配置
│   │   │   ├── cache_config.yml         # 缓存配置
│   │   │   ├── multimodal_config.yml    # 多模态 OCR 配置（开关/阈值/页数上限）
│   │   │   ├── prompts_config.yml       # 提示词配置
│   │   │   ├── qdrant_config.yml        # Qdrant 连接与集合配置
│   │   │   ├── rag_config.yml           # 模型配置（聊天 / 嵌入，remote / local 分组）
│   │   │   └── retrieval_config.yml     # 检索链路配置（分块 / hybrid / rerank / 查询优化）
│   │   ├── core/                        # 核心模块
│   │   │   ├── permissions.py           # 权限矩阵（角色/等级 → 权限，唯一判定源）
│   │   │   ├── response.py              # 统一响应 {code, message, data}
│   │   │   └── security.py              # 密码哈希 / JWT 签发与校验 / 随机密码生成
│   │   ├── data/                        # 上传文件落盘目录（文件名前缀时间戳）
│   │   ├── database/                    # 数据库连接层
│   │   │   └── db.py                    # 环境变量连接 / get_session / init_db 建表
│   │   ├── dependencies.py              # 全局依赖（get_current_user / require_permission）
│   │   ├── logs/                        # 运行日志
│   │   ├── modelFactory/                # 模型工厂（本地 / 远程双模式）
│   │   │   ├── factory.py               # 聊天 / 嵌入模型实例化
│   │   │   └── rerank_factory.py        # 精排模型实例化（远端 / 本地，含降级）
│   │   ├── models/                      # SQLModel 数据模型（6 张表）
│   │   │   ├── __init__.py
│   │   │   ├── audit_log.py             # 账号管理操作审计表
│   │   │   ├── chat_conversation.py     # 会话表
│   │   │   ├── chat_message.py          # 消息表（含 citations）
│   │   │   ├── document_chunk.py        # 文档分块表（含章节 / 页码元数据）
│   │   │   ├── documents.py             # 文档表（含 md5 去重）
│   │   │   └── users.py                 # 用户表
│   │   ├── prompts/                     # 提示词模板
│   │   │   ├── rag_summarize.txt        # RAG 总结提示词
│   │   │   ├── system_prompt.txt
│   │   │   ├── multi_query.txt          # 多查询改写（可选链路）
│   │   │   ├── hyde.txt                 # HyDE 假设文档（可选链路）
│   │   │   ├── faithfulness_judge.txt   # 评测：忠实度裁判
│   │   │   └── relevancy_judge.txt      # 评测：相关性裁判
│   │   ├── routers/                     # FastAPI 路由层
│   │   │   ├── admin.py                 # 账号管理（列表/新建/改等级状态/重置密码/软删除，仅管理员）
│   │   │   ├── auth.py                  # 认证（登录/退出/当前用户/改密）
│   │   │   ├── chat.py                  # 会话 CRUD + 问答 + 引用来源
│   │   │   ├── documents.py             # 文档上传/列表/预览/下载/删除
│   │   │   ├── settings.py              # RAG 全参数读写与热更新
│   │   │   ├── statistics.py            # 统计数据查询
│   │   └── eval_report.py           # 评测报告只读陈列（列表 / 详情）
│   │   ├── service/                     # 业务服务层
│   │   │   ├── account_service.py       # 账号服务（管理员初始化/建号/重置密码/审计）
│   │   │   ├── agent/                   # Agent 服务
│   │   │   │   ├── react_agent.py
│   │   │   │   └── tools/               # Agent 工具与中间件
│   │   │   │       ├── rag_search_tool.py   # 知识库检索取证
│   │   │   │       ├── compare_calc_tool.py # 比较/计算纯函数
│   │   │   │       ├── kb_stats_tool.py     # 知识库统计查询工具
│   │   │   │       ├── tool_descriptors.py  # MCP 风格工具清单（name/description/inputSchema）
│   │   │   │       └── tool_registry.py     # 白名单注册 + 超时/异常包装
│   │   │   ├── cache/                   # 缓存层（答案 / 统计 / 嵌入 / 检索）
│   │   │   │   ├── __init__.py
│   │   │   │   ├── answer_cache.py      # 答案缓存（按知识库版本失效）
│   │   │   │   ├── ttl_cache.py         # 通用 TTL+LRU 缓存（统计接口）
│   │   │   │   ├── embedding_cache.py   # 嵌入向量缓存（query 去重）
│   │   │   │   ├── retrieval_cache.py   # 检索结果缓存（跳过向量库+精排）
│   │   │   │   └── jitter.py            # TTL 抖动（防同一秒集体过期）
│   │   │   ├── multimodal/              # 多模态 OCR（离线 RapidOCR）
│   │   │   │   └── ocr.py               # 图片文字/表格识别 + 结果缓存 + 表格按行还原
│   │   │   ├── eval/                    # RAG 评测框架
│   │   │   │   ├── runner.py            # 检索评测运行器（链路组合 / preset）
│   │   │   │   ├── metrics.py           # HitRate / 召回率等指标
│   │   │   │   ├── llm_judge.py         # LLM 裁判
│   │   │   │   ├── dataset.py           # 评测集加载
│   │   │   │   ├── corpus_v2.py         # v2 语料与评测集生成
│   │   │   │   ├── ingest.py            # 评测语料入库
│   │   │   │   ├── report.py            # 报告输出与对比
│   │   │   │   ├── make_samples.py      # 样例文档生成
│   │   │   │   ├── datasets/            # 评测集（v1 80 题 / v2 260 题）与语料
│   │   │   │   └── README.md            # 评测框架使用说明
│   │   │   ├── history/                 # 对话历史管理（按会话隔离）
│   │   │   │   └── history_store.py
│   │   │   └── rag/                     # RAG 问答核心
│   │   │       ├── chunking/            # 格式感知分块（pdf/docx/md/xlsx/txt/图片）
│   │   │       │   ├── strategy.py      # 分块策略入口（按格式分发）
│   │   │       │   ├── pdf_chunker.py
│   │   │       │   ├── docx_chunker.py
│   │   │       │   ├── markdown_chunker.py
│   │   │       │   ├── excel_chunker.py
│   │   │       │   ├── text_chunker.py
│   │   │       │   └── image_chunker.py # 图片 OCR 识别后分块入库
│   │   │       ├── retrieval/           # 检索层
│   │   │       │   ├── bm25_retriever.py    # BM25 稀疏检索
│   │   │       │   ├── rrf.py               # RRF 融合
│   │   │       │   └── hybrid_retriever.py  # 混合检索链路工厂
│   │   │       ├── query/              # 查询处理（改写 / 可选增强）
│   │   │       │   ├── enhancer.py      # 查询增强总入口（multi_query / HyDE，默认关闭）
│   │   │       │   ├── multi_query.py   # 多查询改写
│   │   │       │   ├── hyde.py          # HyDE
│   │   │       │   └── rewrite.py       # 多轮追问改写（补全成可独立检索的问题）
│   │   │       ├── rag_service.py       # RAG 总结服务（检索与生成分离）
│   │   │       ├── registry.py          # RAG 单例注册表（线程安全 + 热更新重建）
│   │   │       ├── rebuild.py           # 存量文档向量重建脚本
│   │   │       └── vector_store.py      # Qdrant 向量库服务
│   │   ├── utils/                       # 工具模块
│   │   │   ├── config_handler.py        # 配置加载器
│   │   │   ├── env_loader.py            # docker/env 环境变量白名单加载
│   │   │   ├── file_handler.py          # 文件 MD5 / 文档读取
│   │   │   ├── logger_handler.py        # 日志配置
│   │   │   ├── path_tool.py             # 路径工具（绝对路径计算）
│   │   │   └── prompt_loader.py         # 提示词模板加载
│   │   └── main.py                      # FastAPI 应用入口（lifespan 建表 + 路由注册）
│   ├── chat_history/                    # 用户对话历史持久化（按会话独立文件）
│   ├── eval_reports/                    # 评测运行输出（JSON / 报告）
│   ├── pyproject.toml                   # 项目依赖配置
│   └── uv.lock
├── frontend/                            # 前端（Vue 3 + Element Plus + ECharts + TypeScript）
│   ├── Dockerfile                       # 前端容器构建文件
│   ├── tsconfig.json                    # TypeScript 严格模式配置（npm run type-check）
│   └── src/
│       ├── api/                         # 接口层（axios 请求，TypeScript + 泛型返回）
│       ├── assets/
│       │   ├── images/                  # Logo 等静态资源
│       │   └── styles/                  # 全局样式（蓝紫渐变设计变量）
│       ├── components/                  # 可复用组件
│       │   └── trace/                   # 链路追踪组件（记录列表 / 阶段耗时瀑布）
│       ├── layout/                      # 主框架布局（顶部导航 + 侧边菜单 + 内容区）
│       ├── router/                      # 路由配置 + 登录守卫（TypeScript）
│       ├── types/                       # 前后端共享类型声明（API 契约条目）
│       ├── utils/                       # 工具模块（登录态 / 格式化 / HTTP 错误文案，TypeScript）
│       ├── env.d.ts                     # .vue 与第三方模块类型声明
│       ├── main.ts                      # 应用入口（TypeScript）
│       └── views/                       # 页面视图（Vue 单文件组件）
│           ├── admin/                   # 账号管理页（仅管理员）
│           ├── chat/                    # Bot 问答页（会话管理 + 引用溯源）
│           ├── knowledge/               # 知识库页（文档表格 + 上传/预览/删除）
│           ├── statistics/              # 统计数据页（ECharts 图表 + 缓存命中卡片）
│           ├── eval/                     # 评测中心页（历史评测报告，仅管理员）
│           ├── traces/                  # 链路追踪页（阶段耗时瀑布，仅管理员）
│           ├── settings/                # 系统设置页（账号信息 + 修改密码 + RAG 参数）
│           └── LoginRegister.vue        # 登录页（不提供自助注册）
├── scripts/                             # 启动与工具脚本
│   ├── start-backend.ps1                # Windows 后端一键启动脚本
│   ├── start-backend.sh                 # Linux 后端一键启动脚本
│   ├── export_tech_doc.py               # 技术文档导出 PDF（md → HTML → 浏览器打印 → 加页码）
│   ├── calibrate_abstain.py             # 拒答阈值标定（正/负样本扫描，输出推荐值）
│   └── abstain_samples.json             # 标定样本（29 正 / 25 负）
├── tests/                               # 单元测试（668 个，运行方式见 tests/README.md）
├── docker-compose.yml                   # Docker Compose 编排文件
├── .dockerignore                        # Docker 构建忽略规则
├── .gitattributes
├── .gitignore
├── docs/                                # 项目文档目录
│   ├── 技术文档.md                       # 项目阶段、创新点说明、期望与部署设计说明
│   ├── 接口JSON契约文档.md                # 前后端接口契约（联调依据）
│   ├── 账号管理说明文档.md                 # 角色/等级权限、管理员初始化、账号运维
│   ├── 常见报错问题解决方案速查.md         # 高频报错与排查速查
│   ├── development_docs/                # 各阶段开发执行文档
│   │   ├── 0_前后端开发执行文档.md
│   │   ├── 1_模型加载双模式改造执行文档.md
│   │   ├── 2_RAG链路升级执行文档.md
│   │   ├── 3_RAG+ReAct混合架构改造执行文档.md
│   │   └── 4_账号管理模块重构执行文档.md
│   ├── demo_corpus/                     # 演示语料（虚构的企业制度文档，用于演示与拒答标定）
│   ├── demo_assets/                     # 演示素材（中文表格截图，用于多模态 OCR 演示）
│   ├── rag_eval_reports/                # RAG 评测实验报告归档
│   ├── 传智杯国赛安排总结.md              # 国赛赛程、提交材料与评分项对照（备赛用）
│   ├── 演示视频脚本.md                    # 演示视频分镜、剪辑原则与避坑清单（备赛用）
│   ├── 演示步骤文字稿.md                  # 录制提词卡：逐步骤操作、口播与自查（备赛用）
│   ├── 演示分段录制清单.md                # 分段录制：10 个单元的起止画面与依赖（备赛用）
│   ├── 演示旁白配音稿.md                  # AI 配音用纯净旁白：13 段、术语读法与时长对齐（备赛用）
│   └── PrivRAG技术文档.pdf               # 技术文档导出物（提交/评审用，由脚本生成）
└── README.md
```

### 2.3 Docker 架构概览

```
互联网用户 → Nginx(:18080) → Frontend Vue(:13000)  静态页面
                          → Backend API(:18000)  数据处理
                                   ↓
                          MySQL(:16686→3306)   关系型数据库
                          Qdrant(:16333→6333)  向量数据库
                          Ollama(:21434→11434) 本地模型服务（MODEL_MODE=local 时使用）
```

> 用高位端口是为了预防端口占用问题，详见文档 [`docs/常见报错问题解决方案速查.md`](docs/常见报错问题解决方案速查.md)。容器内部端口保持不变，仅宿主机映射/本地启动端口改为高位；完整清单见 3.4.4 节。

### 2.4 RAG 检索链路架构

系统经过 P0→P4 五个阶段升级，当前生产链路为「双路召回 → RRF 融合 → 精排截断」，最终只把 **5 个**最相关片段送入大模型生成回答：

```
用户提问
   │
   ▼
[查询优化]  mode=off（multi_query / HyDE 为可选实验开关）
   │
   ├──────────────────┐
   ▼                  ▼
[稠密召回]          [稀疏召回]
Qdrant 向量检索      BM25 倒排索引
dense_topn=20       bm25_topn=20
   └────────┬─────────┘
            ▼
[RRF 融合]  rrf_k=60，两路按排名融合，保留 topn=20
            ▼
[精排]      gte-rerank-v2 逐条打分，取 top_k=5（异常自动降级）
            ▼
[生成]      5 个片段拼入提示词 → 大模型回答 + 引用溯源
```

| 环节 | 关键参数 | 说明 |
|---|---|---|
| 格式感知分块 | `chunk_size=500` / `chunk_overlap=50` | pdf/docx/md/xlsx/txt 分别用专用分块器，保留章节路径与页码 |
| 稠密召回 | `hybrid.dense_topn=20` | Qdrant 语义向量检索 |
| 稀疏召回 | `hybrid.bm25_topn=20` | BM25 关键词检索，文档入库时增量维护索引 |
| RRF 融合 | `hybrid.rrf_k=60` / `hybrid.topn=20` | 两路排名融合去重，作为精排候选 |
| 精排 | `rerank.remote_model=gte-rerank-v2` / `rerank.top_k=5` | 精排不可用时自动降级，链路不中断 |
| 查询优化 | `query_optimize.mode=off` | multi_query / HyDE 已实现，实测无净收益故默认关闭 |
| 证据不足拒答 | `rerank.abstain_min_score=0.18` | top1 精排分数低于阈值时**不调用模型**，直接回固定话术；有对话历史且未改写时跳过判定 |
| 多轮查询改写 | `query_rewrite.mode=auto` | 「那成都呢」这类追问先补全成独立问题再检索，生成仍用原问题 + 历史 |

**四组合链路语义**（可在设置页或 `retrieval_config.yml` 切换）：

| 混合检索 | 精排 | 链路行为 | 最终条数 |
|---|---|---|---|
| 关 | 关 | 纯稠密检索（等价升级前旧链路） | `legacy_k=3` |
| 开 | 关 | dense + bm25 → RRF | `hybrid.topn` |
| 关 | 开 | dense 候选 → 精排 | `rerank.top_k` |
| 开 | 开（**当前默认**） | dense + bm25 → RRF(20) → 精排 | `rerank.top_k=5` |

**评测结论**（retrieval-only，v2 评测集 260 题）：

- v1 集（80 题）：P0 基线因仅 txt 入库、文档级 HitRate 仅 0.2000，逐步升级至 P1 的 0.9250、P2 hybrid+rerank 的 **1.0000**；
- v2 集（68 份高度近似制度文档、260 题）文档级 HitRate **0.8115**、片段级 HitRate **0.7846**、内容召回率 **0.7881**，全程零幻觉；
- multi-query、HyDE 等查询优化在该语料下无净收益，故默认关闭，仅作可选实验变体保留。

> 检索参数支持**热更新**：设置页保存后写入 `retrieval_config.yml`、同步内存配置并重建检索单例，无需重启服务；分块参数在下次上传向量化时生效。

#### 2.4.1 RAG+ReAct 混合架构

在上述检索链路之上增加一层**窄规则路由**：绝大多数问题仍走 RAG 直调（行为与改造前一致），只有命中"多实体对比 / 多步计算"等明确规则的问题才进入 ReAct 复杂通道，失败自动降级回直调。

```
用户提问
   │
   ▼
[规则路由]  config/router_rules.yml（强规则直接命中；弱规则累计 ≥ 阈值 2）
   │
   ├── rag_direct（默认，占绝大多数）──→ [RAG 直调] 见 2.4 检索链路
   │
   └── react_complex（多实体/多步骤/对比计算）
             ▼
       [ReAct Agent] 最多 3 轮工具调用 + 1 次收尾总结（总超时 30s，单工具 10s）
             工具：rag_search（检索 + 片段摘要）
                   compare_calc（compare / diff / sum / condition_check）
                   kb_stats（知识库总览 / 文件类型分布，见 2.13）
             ▼
       成功 → 回答 + 引用来源；失败/超时 → 自动降级 RAG 直调（用户无感）
```

| 配置项（`backend/app/config/hybrid_config.yml`） | 默认值 | 说明 |
|---|---|---|
| `ENABLE_HYBRID_ROUTER` | `true` | 总开关；置 `false` 时全部走 RAG 直调，行为与改造前一致 |
| `REACT_MAX_STEPS` | `3` | ReAct 最大工具轮次（用尽后追加一次纯总结，仍不产生新工具调用） |
| `REACT_TIMEOUT_MS` / `TOOL_TIMEOUT_MS` | `30000` / `10000` | ReAct 总超时 / 单次工具超时 |
| `ENABLE_REACT_FALLBACK` | `true` | ReAct 失败时是否降级回 RAG 直调 |
| `ROUTER_RULES_PATH` | `config/router_rules.yml` | 路由规则文件（强/弱规则、权重、阈值） |
| `LOG_TRACE_LEVEL` | `full` | trace 级别：`off` / `summary` / `full`（full 含每轮 thought/action/observation；阶段耗时 `spans` 始终落盘） |
| `ENABLE_TRACE_API` | `true` | 是否开放 `/api/debug/traces`（列表）、`/api/debug/trace/{id}`（回放）与 `/api/debug/tools`（工具清单），**仅 admin** |

> **一键关闭**：设置环境变量 `ENABLE_HYBRID_ROUTER=false`（优先级高于 YAML）或直接改 YAML，即可完全回到纯 RAG 直调，无需改代码。

### 2.5 缓存层

问答链路里最贵的两段是「检索」和「生成」，缓存针对的是**重复提问**：

- **多轮也缓存，但历史进 key**：缓存键 = 知识库版本 + 归一化问题 + **对话历史指纹**。历史一变 key 就变，既不会答非所问，也让「把同一段多轮脚本再走一遍」能全命中；首轮历史为空时指纹为空串，key 与改造前一致；
- **命中效果**：事件序列变为 `status:cache` → `citations` → 单个 `token`（整段答案）→ `done`，延迟从秒级降到毫秒级；
- **失效方式**：上传或删除文档时知识库版本号 +1，缓存 key 前缀随之变化，旧答案自动失效（无需遍历删除）；
- **存储**：进程内 TTL + LRU，重启即清空；多实例部署时把 `AnswerCache` 内部存储换成 Redis 即可，调用方无需改动。

| 配置项（`backend/app/config/cache_config.yml`） | 默认值 | 说明 |
|---|---|---|
| `ENABLE_ANSWER_CACHE` | `true` | 答案缓存总开关（可用同名环境变量覆盖） |
| `ANSWER_CACHE_TTL_SECONDS` | `1800` | 单条缓存有效期（秒） |
| `ANSWER_CACHE_MAX_ENTRIES` | `500` | 最大条目数，超出淘汰最久未使用 |
| `ENABLE_STATS_CACHE` | `true` | 统计接口缓存总开关 |
| `STATS_CACHE_TTL_SECONDS` | `60` | 统计结果有效期（秒） |
| `ENABLE_EMBED_CACHE` | `true` | 嵌入向量缓存总开关 |
| `EMBED_CACHE_TTL_SECONDS` | `86400` | 向量有效期（秒） |
| `EMBED_CACHE_MAX_ENTRIES` | `500` | 向量缓存条数上限（1024 维约 32KB/条） |
| `ENABLE_RETRIEVAL_CACHE` | `true` | 检索结果缓存总开关 |
| `RETRIEVAL_CACHE_TTL_SECONDS` | `600` | 检索结果有效期（秒） |
| `RETRIEVAL_CACHE_MAX_ENTRIES` | `200` | 检索结果缓存条数上限 |

> 实测：同一问题在两个新会话中分别提问，首次 3.5s 逐 token 输出，二次 **0ms** 返回（`status:cache`）。命中率与条目数在**统计页底部「缓存命中情况」卡片**中展示（数据来自 `GET /api/statistics/cache`，进程内累计，重启归零）。

**统计接口缓存**：`overview` / `file-type-distribution` / `daily-trend` / `vectorization-status` 都是聚合查询，结果在 TTL 内复用；文档上传、删除以及向量化状态变化时会主动清空，不必等过期。实测：首页统计首次返回 1 条 → 插入一条文档后立即查询仍为 1（命中缓存）→ TTL 到期后变为 2。

**嵌入向量缓存**：只缓存**单条查询向量**（`embed_query`），同一文本不再重复调用 DashScope——提问是高频重复动作，每次可省 100~300ms 往返与调用费用。文档批量嵌入不入缓存：同一文件有 md5 去重兜底，且一条文档上百个 chunk 全缓存会占用几十 MB 内存。key 含模型名，切换嵌入模型不会串味。

**检索结果缓存**：`query → 命中片段`，命中即跳过 Qdrant + BM25 + 精排（约 0.8~1.5s）。它服务的是**答案缓存覆盖不到的场景**——有历史的多轮会话、或关闭答案缓存时；因此只缓存未截断的完整结果（`top_k` 命中后本地切分），检索不到的空结果不入缓存。失效点：文档上传、删除、向量化完成，以及检索参数热更新（`registry.rebuild()` 后清空），不会出现「改了参数还在用旧结果」。

**防雪崩**：所有缓存条目的 TTL 都叠加 ±15% 随机抖动（`service/cache/jitter.py`），同一批写入的 key 不会在同一秒集体过期，回源压力被摊平到一个时间窗内；条目数由 `maxEntries` + LRU 硬约束，过期采用惰性删除（读到才删），不额外起后台清理线程。

### 2.6 链路追踪（可观测性）

每次问答都会落一条 trace（`backend/app/logs/traces/YYYYMMDD.jsonl`），记录路由决策、阶段耗时、ReAct 步骤与降级原因。侧边栏的「链路追踪」页把这些数据画成瀑布图，**仅管理员可见**（trace 含提问原文与命中文档片段）。

- **阶段埋点**：路由判定 / 检索 / 生成 / 缓存命中，字段为 `name / start_ms / duration_ms / meta`；段与段之间允许出现空隙（例如提示词组装没有埋点），瀑布图上如实呈现，不做补齐；
- **采集方式**：编排器入口 `bind_trace()` 绑定 contextvar，深层代码用 `with span("检索"):` 记录，无需层层透传对象；埋点异常只丢该段耗时，不影响问答；
- **接口**：`GET /api/debug/traces`（列表，支持关键词与路由过滤、分页）、`GET /api/debug/trace/{id}`（详情，含 spans 与 steps）；
- **配置**：`ENABLE_TRACE_API` 默认 `true`，`LOG_TRACE_LEVEL` 默认 `full`（`summary` 时不落盘 steps，但 **spans 始终落盘**）。

> 实测一次 RAG 直调：总计 **1.41s** = 路由判定 6ms + 检索 688ms + 生成 702ms；命中答案缓存时 `route=cache_hit`，总计 **19ms**，瀑布上只有一根「缓存命中」条——这两个数字放在一起就是缓存价值的直接证据。

### 2.7 评测中心

检索链路的每一次 A/B 对照都由离线脚本（`service/eval/runner.py`）产出 JSON 报告，归档在 `docs/rag_eval_reports/`。评测中心页把这些**历史报告**陈列出来，**不在线触发评测**——一次评测要跑数百次检索与 LLM 判分，不是 HTTP 请求该做的事。

- **接口**：`GET /api/eval/reports`（列表，只回指标）、`GET /api/eval/report/{id}`（详情，支持 `missed_only` 过滤与分页），均仅 admin；
- **页面**：左侧报告列表，右侧指标卡（文档级/片段级 HitRate、内容召回、忠实度）+ 指标趋势 + 题型表现 + A/B 对比 + 单题下钻（可展开看检索片段、标准答案与模型回答）；
- **两处刻意的设计**：
  - **趋势图按题集分开画**——80 题集与 260 题集难度不同，混在一条线上会得出错误结论；
  - **忠实度只在 `mode=full` 的报告里存在**，纯检索评测显示「本次未评测」而不是 0。
- **报告目录**：默认读项目内 `docs/rag_eval_reports`，容器部署可用 `EVAL_REPORT_DIR` 覆盖；目录缺失时接口返回空列表并在页面提示，不报错。

### 2.8 引用定位原文

回答下方的引用条目可点击：抽屉里打开原始文档的纯文本预览，命中片段**黄色高亮并自动滚动到视野中央**，同时显示文档名、章节路径与页码。

- **接口**：`GET /api/documents/{id}/preview?highlight=<片段>`，复用原预览接口，只多一个可选参数；
- **两级定位**：命中点在预览范围内 → 直接高亮；命中点在 10000 字符之后 → 以命中点为中心取窗口再高亮（否则用户打开后要自己滚很久）；
- **片段与原文不完全一致是常态**，服务端按 `exact → normalized（忽略空白）→ prefix（截断）` 逐级降级：检索片段带分块注入的 `[文档 > 章节]` 合成前缀、且只保留前 200 字符，直接精确匹配必然失败；
- **定位失败不报错**：`matched=false` 时照常展示开头预览，前端给一条黄色提示，用户仍可阅读与下载。

### 2.9 多轮查询改写

多轮对话里，**生成**有历史兜底，**检索**没有：用户问「那成都呢」，检索器拿到的就是这五个字，`dense + BM25 + 精排` 全都召不回「成都的住宿标准」。所以多轮追问的召回质量天生低于首轮。

解决办法是在检索前把问题补全：

```
第 1 轮：上海的住宿标准是多少        → 检索「上海的住宿标准是多少」
第 2 轮：那成都呢                    → 检索「成都的住宿标准是多少」（改写）→ 生成仍用原问题 + 历史
```

- **只改检索，不改生成**：回答仍基于原问题与对话历史，语气和上下文感不受影响；
- **启发式触发**（`mode=auto`）：问题较短（≤12 字）或含指代词（那/它/这个/上述/呢…）才改写，完整问题不白跑一次模型调用；`mode=always` 则有历史就改；
- **失败一律回退**：模型超时、鉴权失败、输出为空或长到像在回答问题，都直接用原问题检索——改写是增强项，不能成为新的故障点；
- **改写后闸门生效**：问题已可独立检索，拒答判定不再因为「有历史」而放行，避免多轮场景为了能追问而放弃幻觉控制；
- **可观测**：trace 里有一根独立的「查询改写」span（`status` 为 `rewritten` / `same` / `failed` / `skipped`），改写结果记在 `rewritten_query` 字段，瀑布图上能直接看出这次问答多花了多少时间。

> 实测：`那成都呢` → `成都的住宿标准是多少`，改写耗时约 0.6~0.9s，随后检索 0.9s、生成 3~4s；关闭改写（`enabled: false`）时行为与改造前完全一致。

### 2.10 持续集成（CI）

`.github/workflows/ci.yml` 在推送或 PR 到 `main` / `front_dev` 时自动运行两个并行 job：

| Job | 命令 | 作用 |
|---|---|---|
| 后端单测（pytest） | `uv sync --frozen` → `uv run --frozen python -m pytest ../tests -q -p no:cacheprovider` | 按锁文件装依赖，跑全部 668 个用例 |
| 前端类型检查与构建 | `npm ci` → `npm run type-check` → `npm run build` | 严格模式检查 TS 核心模块与共享类型，再做模板编译 + 打包 |

- **前端 TypeScript 范围**：`api/`、`utils/`、`router/`、`main.ts` 已转为 `.ts`，共享类型集中在 `src/types/api.ts`；`.vue` 单文件组件由 `vite build` 编译验证，不纳入 `tsc --noEmit`；
- **不连外部服务**：测试全 mock（MySQL / Qdrant / DashScope / LLM / Ollama），构建不依赖后端，因此 CI 无需配置 `.env.dev` 或任何 API Key（已实测移除 env 文件后 668 用例仍全绿）；
- **版本对齐**：Python 3.13（`backend/.python-version`）、Node 22，与本地开发一致；`--frozen` / `npm ci` 严格按锁文件安装，锁文件与清单不一致会直接失败；
- **不跑评测**：离线评测需真实模型 Key 且耗时，CI 只做「改坏没改坏」的回归；
- **同分支连续推送**会取消上一轮构建（`concurrency`），也支持在 Actions 页手动触发（`workflow_dispatch`）。

本地等价命令与分层运行方式见 [`tests/README.md`](tests/README.md)。

### 2.11 前端 TypeScript 工程化

为覆盖「前端工程质量」中的 TypeScript 规范使用、组件化架构与性能优化，前端核心模块已完成 TypeScript 化：

| 范围 | 说明 |
|---|---|
| `src/api/*.ts` | 9 个接口模块全部 TS 化；`request.ts` 提供泛型 `request.get/post/...`，返回值直接是业务数据类型，不再需要页面自行断言 |
| `src/utils/*.ts` | 登录态、格式化、HTTP 错误文案、延迟工具全部带参数与返回类型 |
| `src/router/index.ts` | `RouteRecordRaw[]` 约束路由表，扩展 `RouteMeta` 的 `title` / `requiresPermission` 字段类型 |
| `src/types/api.ts` | 集中声明统一响应包装、用户与权限、会话消息、引用、文档预览、统计、Trace、评测报告等共享类型 |
| `src/env.d.ts` | `.vue` 单文件组件与 Element Plus 语言包的类型声明 |

- `tsconfig.json` 开启 `strict`，并纳入 CI：`npm run type-check`（`tsc --noEmit`）与 `npm run build` 双闸门；
- `.vue` 页面保持单文件组件形态，由 `@vitejs/plugin-vue` 编译，不强行改写模板，改动面可控；
- 接口类型使用索引签名保留后端新增字段，避免后端增字段导致前端类型检查失败；
- 性能优化沿用现有实践：接口层统一超时与错误兜底、SSE 流式逐段渲染、缓存命中统计、Vite 构建产物分包提示。

### 2.12 多模态解析（本地 OCR）

在不改动纯文本 RAG 主干的前提下，新增图片输入能力：

| 环节 | 说明 |
|---|---|
| 上传 | 知识库页新增 `png/jpg/jpeg/webp/bmp` 格式，上传后走异步向量化 |
| 识别 | `app/service/multimodal/ocr.py` 使用离线 RapidOCR（中英模型随包），按识别框 y 坐标分行、x 坐标排序，表格截图还原为 `单元格 | 单元格` 形式 |
| 入库 | `image_chunker.py` 把识别文本按常规 `chunk_size` 切块，章节路径写为 `图片识别 · 文件名`，沿用现有 `[章节]` 嵌入增强与确定性 chunk ID |
| 预览 | 图片预览直接展示 OCR 正文并提示「图片内容已通过本地 OCR 识别」；扫描件 PDF 在无文本层时也按页 OCR 兜底（最多 3 页） |
| 缓存 | 同一张图片的识别结果做 LRU 缓存，上传分块与在线预览复用，避免重复识别 |

- 完全离线，不需要额外 API Key；配置项见 `backend/app/config/multimodal_config.yml`（开关、图片大小上限、置信度阈值、扫描页上限）；
- 识别文本与预览共用同一函数，因此点击引用跳转原文时仍能精确高亮命中片段；
- 演示素材：`docs/demo_assets/差旅报销标准示例.png`（中文表格截图）。

### 2.13 Agent 工具调用与 MCP 风格工具清单

ReAct 复杂通道不是「模型自由发挥」，而是**模型选择函数 → 传参 → 工具取证 → 观察回灌 → 自主结束**的闭环：

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `rag_search` | 检索私有知识库片段并生成片段摘要 | `query`、`top_k` |
| `compare_calc` | 对已有证据做比较/差异/求和/条件判断（纯函数） | `operation`、`items`、`criteria` |
| `kb_stats` | 查询知识库元统计：文档总数、大小、向量化成功/失败、文件类型分布 | `metric=overview|file_type_distribution` |

- 模型每轮输出一个 JSON 决策：`{"thought": "...", "action": "工具名", "action_input": {...}}`，即 Function Calling 的函数名与参数；
- `app/service/agent/tools/tool_descriptors.py` 提供 MCP `tools/list` 风格的标准化描述（`name` / `description` / `inputSchema`），管理员可在链路追踪页点击「工具清单」查看；
- `GET /api/debug/tools` 暴露同一份清单；trace 中每步的 `action` / `action_input` / `observation` 就是完整调用回放，对应 MCP `tools/call` 的语义；
- 规则路由新增 `kb_stats` 强规则（如「知识库有多少文档」「文档类型分布」），这类元问题会进入 ReAct 通道，用工具数字作答而不是让模型猜；
- 当前实现是基于现有 JSON 协议的 MCP **风格**封装；若后续接真 MCP Server，只需替换 `tools/call` 的实现，模型决策与 trace 结构可保持不变。

### 2.14 创新点摘要

完整论述（含「常规做法 → 本项目做法 → 可验证证据」）见 [`docs/技术文档.md`](docs/技术文档.md) 的「创新点说明」章与 [`docs/PrivRAG技术文档.pdf`](docs/PrivRAG技术文档.pdf)。

| 类别 | 创新点 | 一句话差异 |
|---|---|---|
| 技术 | 缓存按失效根因分层 | 用知识库版本号 + 对话历史指纹保证正确性，而非只靠 TTL 过期 |
| 技术 | 拒答阈值语料标定 | 54 条真实样本扫描出 0.18，并识别「精排/RRF 分数不可比」陷阱（`score_source`） |
| 技术 | 改写与生成解耦 | 改写只作用于检索，生成仍用原问题，避免改写污染答案 |
| 技术 | 合成前缀 + 三级定位 | 分块注入 `[文档 > 章节]` 提升检索，定位前剔除以保证引用精确高亮 |
| 技术 | ReAct / RAG 可降级双通道 | 复杂题走 Agent、失败无感降级 RAG；工具调用在 trace 中完整回放 |
| 技术 | contextvar 零透传可观测 | 埋点失败只丢耗时不影响问答，纯 CSS 瀑布图无图表库依赖 |
| 技术 | 离线 OCR 旁路 | 不依赖 VLM 授权，本地 RapidOCR 还原表格行结构，可内网部署 |
| 应用 | 「宁可不答」+ 引用可溯源 | 证据不足直接拒答，引用点开定位原文并高亮，形成可审计闭环 |
| 应用 | 零外部多模态依赖的私有化 | 一套 compose 起全栈，适配预算有限、数据不出内网的场景 |
| 应用 | 评测前置 | 改检索参数先跑 260 题 A/B，指标不退化才进默认链路 |

## 第三章 安装运行指南

本章介绍如何在本地快速把项目跑起来。根据使用场景选择以下两种启动方式之一。

### 3.1 环境准备

#### 3.1.1 依赖版本说明

| 依赖 | 版本要求 | 说明 |
|---|---|---|
| Docker Desktop | ≥ 4.x（Windows 需启用 WSL2 后端） | 提供 MySQL / Qdrant / 完整容器化部署的运行环境；镜像源可配置加速 |
| Python | ≥ 3.10（推荐 3.12+） | 方式二本地运行后端所需；项目已提供 `pyproject.toml` / `uv.lock` |
| uv | 最新版（推荐安装） | **推荐的 Python 包管理器**：统一管理虚拟环境与依赖，支持 `uv sync` / `uv run`；安装见 [uv 官方文档](https://docs.astral.sh/uv/) |
| Node.js | ≥ 18 | 方式二本地运行前端所需 |
| Git | 任意 | 拉取/管理项目代码 |

> Windows 提示：执行下述命令前，请确认 **Docker Desktop 已启动**（任务栏图标处于运行状态），否则 `docker compose` 会报连接错误。

#### 3.1.2 环境变量文件配置

环境变量统一放在 `docker/env/` 目录，仓库已提供模板文件，复制一份即可：

```bash
cp docker/env/.env.dev.example docker/env/.env.dev    # 开发环境（快速启动用它）
cp docker/env/.env.prod.example docker/env/.env.prod  # 生产环境（可选）
```

复制后只需填写以下 **6 个必填项**即可启动，其余变量均有默认值，无需改动：

| 必填项 | 说明 |
|--------|------|
| `OPENAI_CHAT_MODEL` | 业务聊天模型名，随所选供应商填写（如 `deepseek-flash`、`qwen-plus`） |
| `OPENAI_API_KEY` | 业务聊天模型的 API Key |
| `OPENAI_BASE_URL` | 业务聊天模型端点（如 `https://api.deepseek.com/v1`） |
| `DASHSCOPE_API_KEY` | DashScope API Key：嵌入 / 精排 / 评测模型共用 |
| `ADMIN1_USERNAME` | 内置管理员登录账号（首次启动时自动创建，建议改掉默认值） |
| `ADMIN1_PASSWORD` | 内置管理员**初始密码**（≥12 位，仅首次建号时写入数据库；账号已存在则不会覆盖，后续以设置页修改为准） |

> 嵌入、精排、评测等其他远程模型默认走 DashScope，配好 `DASHSCOPE_API_KEY` 即可，无需额外配置。生产环境还需将 `.env.prod` 中 `<strong_production_password>` 等 MySQL 密码占位符替换为强密码（开发模板已内置默认密码）。各变量完整说明见 3.4 节。

> **账号说明**：系统不提供自助注册。内置管理员由服务启动时按 `ADMIN1_*`~`ADMIN3_*` 自动初始化；普通账号由管理员登录后在「账号管理」页创建（账号名 `czzsk` + 6 位补零 ID，初始密码仅显示一次）。详见 [`docs/账号管理说明文档.md`](docs/账号管理说明文档.md)。

### 3.2 启动方式一：Docker 一键容器化部署（便捷，但较慢）

**前置准备**：仅需 Docker Desktop；无需本地安装 Python / Node.js。

```bash
# 1. 首次使用：从模板复制环境变量文件并编辑
cp docker/env/.env.dev.example docker/env/.env.dev
#    只需填写 3.1.2 所列 6 个必填项（聊天模型三件套 + DASHSCOPE_API_KEY + 管理员账号密码）

# 2. 构建并一键启动全部服务（mysql / qdrant / backend / frontend / nginx / ollama）
docker compose --env-file docker/env/.env.dev up -d --build

# 3. 查看运行状态与日志
docker compose ps                 # 5 个服务均应为 Up (healthy)[本地模式为6个服务]
docker compose logs -f backend    # 查看后端日志（Ctrl+C 退出）

# 4. 访问应用
#    Nginx 入口：http://localhost:18080
#    后端 API：  http://localhost:18000/docs
#    前端页面：  http://localhost:13000

# 日常停止（仅删除容器，数据卷保留，数据不丢失）
docker compose --env-file docker/env/.env.dev down

# 再次启动（已构建且代码无修改：不加 --build，直接复用镜像，秒级启动）
docker compose --env-file docker/env/.env.dev up -d

# 重新构建启动（代码有修改：必须加 --build，否则改动不会生效）
docker compose --env-file docker/env/.env.dev up -d --build
```

> ⚠️ **注意**：每一条 `docker compose` 命令（包括 `down`）都必须带 `--env-file` 参数。本项目环境变量位于 `docker/env/` 而非项目根目录，Compose 不会自动加载；漏掉该参数会导致数据库密码、库名等被置空，后端连不上 MySQL 而启动失败（容器显示 unhealthy）。若启动时终端出现 `WARN: The "XXX" variable is not set` 提示，即说明漏带了该参数。

**说明**：一条命令拉起全部服务，环境一致、无需本地装依赖，适合演示与部署；但**首次启动较慢**——需拉取 MySQL/Qdrant/Nginx 基础镜像并构建前后端镜像（安装 Python / Node 依赖），且代码修改后需重新构建镜像才能生效。

### 3.3 启动方式二：仅基础设施 + 本地启动前后端（推荐开发调试）

**前置准备**：Docker Desktop + Python（可选 uv）+ Node.js。

```bash
# 1. 仅启动基础设施（MySQL + Qdrant + Ollama）
# 1.1 remote 模式
docker compose --env-file docker/env/.env.dev up -d mysql qdrant
# 1.2 local 模式
docker compose --env-file docker/env/.env.dev up -d mysql qdrant ollama
# 1.3 查看运行状态与日志
docker compose ps    # 预期：mysql 和 qdrant 状态为 Up (healthy)

# 2. 本地启动后端服务（新终端窗口，在项目根目录执行）
# 直接运行一键启动脚本，脚本会自动读取 docker/env/.env.dev 并做本地连接覆盖
# （MySQL/Qdrant 主机名改为 127.0.0.1，端口改用宿主机映射端口 MYSQL_HOST_PORT / QDRANT_HOST_PORT）
# 注意：脚本路径是相对于项目根目录的；若当前在 backend 目录，改用 ..\scripts\start-backend.ps1

# Windows PowerShell:
.\scripts\start-backend.ps1

# Linux / macOS / Git Bash:
chmod +x scripts/start-backend.sh   # 首次需加执行权限
./scripts/start-backend.sh

# 如需指定其他 env 文件（如生产环境）：
#   .\scripts\start-backend.ps1 docker/env/.env.prod
#   ./scripts/start-backend.sh docker/env/.env.prod

# 启动时自动建表（幂等）；访问 http://localhost:18000/docs 查看全部接口

# 3. 本地启动前端服务（新终端窗口）
cd frontend
npm install  # 首次运行
npm run dev
# 访问 http://localhost:13000 查看前端页面（已对接后端真实接口）
# 测试账号：使用 docker/env/.env.dev 中的 ADMIN1_USERNAME / ADMIN1_PASSWORD 登录；
# 普通账号由管理员在「账号管理」页创建（无自助注册）

# 4. 停止基础设施
docker compose down
```

**说明**：仅运行 MySQL/Qdrant 两个容器（local模式为加上ollama的共计三个容器），资源占用少、启动快；前后端在本机运行，支持热重载与 IDE 断点调试，代码修改即时生效，适合开发阶段；代价是需要本机安装 Python / Node.js 依赖。

### 3.4 模型配置与环境变量说明

  快速上手只需配置 3.1.2 中的 6 个必填项，本节为完整参考。变量按用途分为两类：**可自主配置的模型项**（模型名 / API Key / base_url，可按需替换供应商）与**保留在原位置的编排项**（Docker 容器编排注入信息、模型加载模式等，一般无需改动）。

#### 3.4.1 模型加载模式说明

通过环境变量 **`MODEL_MODE`** 一键切换，无需改代码：

| 模式 | 聊天模型（LLM） | 嵌入模型（Embed） | 适用场景 |
|------|----------------|-------------------|----------|
| `remote`（默认） | `langchain_openai.ChatOpenAI`，兼容任意 OpenAI 协议模型（通义/DeepSeek/月之暗面等） | DashScope `text-embedding-v4` | 有 API Key、低延迟需求 |
| `local` | `langchain_ollama.ChatOllama`，本地 Ollama | `langchain_ollama.OllamaEmbeddings`，本地 Ollama | 私有化部署、数据不出域 |

##### 切换方法

修改 `.env` 文件中的 `MODEL_MODE` 值即可：

```ini
# 远程模式（默认）：聊天模型指向任意 OpenAI 协议供应商
MODEL_MODE=remote
OPENAI_CHAT_MODEL=deepseek-flash
OPENAI_API_KEY=your_deepseek_api_key
OPENAI_BASE_URL=https://api.deepseek.com
DASHSCOPE_API_KEY=your_dashscope_api_key   # 嵌入/精排/评测模型仍走 DashScope

# 本地模式
MODEL_MODE=local
OLLAMA_BASE_URL=http://ollama:11434
```

##### 本地模式首次使用：Ollama 模型自动拉取

Docker Compose 已内置 `ollama` 服务。切换为 `MODEL_MODE=local` 后，后端启动时会**自动检测** `qwen2.5:7b`（聊天）和 `bge-m3`（嵌入）两个模型是否存在，缺失则自动 `pull`，无需手动执行：

```bash
# 首次使用本地模式时，后端启动日志会显示：
# [模型工厂]Ollama 模型缺失: qwen2.5:7b，开始自动拉取（可能耗时较长）...
```

> **注意**：模型体积较大（qwen2.5:7b 约 4.7GB，bge-m3 约 1.2GB），首次拉取耗时取决于网络，需耐心等待。

如需自定义本地模型，可在 `rag_config.yml` 中修改 `local` 分组，或通过环境变量覆盖：

```bash
OLLAMA_CHAT_MODEL=qwen2.5:14b
OLLAMA_EMBEDDING_MODEL=nomic-embed-text
```

##### 远程模式兼容的模型端点（业务聊天模型）

| 服务商               | `OPENAI_BASE_URL`                                   | 模型名示例       |
| -------------------- | --------------------------------------------------- | ---------------- |
| 通义千问（兼容端点） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus`      |
| DeepSeek             | `https://api.deepseek.com/v1`                       | `deepseek-flash` |
| 月之暗面             | `https://api.moonshot.cn/v1`                        | `moonshot-v1-8k` |

#### 3.4.2 配置项说明

##### .env 需自主配置的模型项

| 变量 | 必填 | 说明 |
|------|------|------|
| `OPENAI_CHAT_MODEL` | 是 | 业务聊天模型名，随所选供应商填写 |
| `OPENAI_API_KEY` | 是 | 业务聊天模型的 API Key |
| `OPENAI_BASE_URL` | 是 | 业务聊天模型端点，见下方兼容端点表 |
| `DASHSCOPE_API_KEY` | 是 | DashScope API Key：嵌入 / 精排 / 评测模型共用 |

> **供应商策略**：只有业务聊天模型（`OPENAI_*` 三件套）可指向任意 OpenAI 协议供应商；**聊天模型除外的其他远程模型（嵌入、精排、评测）默认走 DashScope 供应商**，仅需配好 `DASHSCOPE_API_KEY` 即可，无需其他配置。

##### 可选覆盖项（默认值即可用，无需配置）

| 变量 | 默认值（均为 DashScope） | 说明 |
|------|--------------------------|------|
| `TEXT_EMBEDDING_MODEL` | `rag_config.yml` 的 `remote.embedding_model_name`（text-embedding-v4） | 覆盖嵌入模型名 |
| `RERANK_MODEL` | `retrieval_config.yml` 的 `rerank.remote_model`（gte-rerank-v2） | 覆盖精排模型名 |
| `EVAL_CHAT_MODEL` | `qwen-plus` | 覆盖评测模型名（裁判/评测集生成）。固定走 DashScope，与业务聊天模型解耦，保证与历史评测报告口径可比 |
| `DASHSCOPE_BASE_URL` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 覆盖 DashScope OpenAI 协议端点（仅评测模型使用） |

> **注意**：切换嵌入模型后向量维度会变化，需删除旧 Qdrant collection 并重新入库文档。系统会在 collection 不存在时按新维度自动创建。

##### 多模态 OCR 配置项（`backend/app/config/multimodal_config.yml`，可用同名环境变量覆盖）

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `ENABLE_IMAGE_OCR` | `true` | 图片 OCR 总开关；关闭后图片不生成可检索分块 |
| `OCR_MAX_IMAGE_BYTES` | `10485760` | 单张图片处理上限（10 MB） |
| `OCR_SCORE_THRESHOLD` | `0.5` | 识别置信度阈值，低于该值的文本行丢弃 |
| `PDF_PREVIEW_OCR_PAGE_LIMIT` | `3` | 扫描件 PDF 在预览时最多 OCR 的页数 |

> OCR 引擎为离线 RapidOCR，不消耗 DashScope 额度，也不需要额外 API Key。

##### 账号与登录安全变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `SECRET_KEY` | 开发模板内置 | JWT 签名密钥；**生产环境必须替换为随机长字符串**，更换后已签发 token 全部失效 |
| `ADMIN1_USERNAME` / `ADMIN1_PASSWORD` | `admin` / 开发模板内置 | 内置管理员账号；服务启动时若不存在则创建，已存在不覆盖密码（env 只是初始种子，后续以设置页改密为准） |
| `ADMIN2_*` / `ADMIN3_*` | 空 | 可选的第 2、3 个内置管理员，未配置则跳过 |
| `LOGIN_MAX_FAILURES` | `5` | 连续登录失败多少次后锁定账号 |
| `LOGIN_LOCK_MINUTES` | `15` | 账号锁定时长（分钟） |

> 管理员密码仅在首次创建时写入数据库（bcrypt 哈希），因此**启动日志不会打印密码**；登录后可在「设置 → 修改密码」自助改密，此后数据库是唯一凭据，**修改 env 中的 `ADMIN*_PASSWORD` 不会改变已有账号的密码**。忘记密码可在宿主机执行 `python -m app.cli.reset_password --username <账号>` 重置，或直接修改 env 后手工删除该账号记录再重启（不推荐）。

##### 保留在原位置的编排项（不要在 .env 之外自定义）

以下变量由 Docker Compose / 启动脚本按部署形态注入，属于编排信息，**不属于模型自定义项**：

- `MODEL_MODE`：模型加载模式（remote/local），见上表
- `MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_*`：容器编排内为服务名 `mysql`；本地直跑由 `scripts/start-backend.ps1` 自动覆盖为 `127.0.0.1` + `MYSQL_HOST_PORT`
- `QDRANT_HOST` / `QDRANT_PORT` / `QDRANT_COLLECTION`：编排内为 `qdrant:6333`；本地直跑由脚本覆盖为 `127.0.0.1` + `QDRANT_HOST_PORT`
- `MYSQL_HOST_PORT` / `QDRANT_HOST_PORT` / `QDRANT_GRPC_HOST_PORT` / `OLLAMA_PORT`：仅宿主机映射端口，见 3.4.4
- `OLLAMA_BASE_URL` / `OLLAMA_PORT`：编排内为 `http://ollama:11434`；本地直连为 `http://localhost:21434`
- `ENV` / `DEBUG` / `LOG_LEVEL`：后端服务运行参数

##### RAG+ReAct 混合架构配置（可选）

路由与 ReAct 参数集中在 `backend/app/config/hybrid_config.yml`，**均可用同名环境变量覆盖**（环境变量 > YAML > 代码默认值），完整键说明见 2.4.1。最常用的是 `ENABLE_HYBRID_ROUTER`：设为 `false` 即完全回到纯 RAG 直调，无需改代码或改规则文件。

#### 3.4.3 本地直跑时 .env 如何生效

- **Docker 部署**：Compose 自动把 env 文件注入容器环境。
- **本地启动后端**：`scripts/start-backend.ps1` / `start-backend.sh` 解析 `.env.dev` 注入（并自动做本地连接覆盖）。
- **`uv run` 直跑脚本/评测**：后端启动时会自动按白名单从 `docker/env/.env.dev` 加载**模型相关变量**（仅注入缺失键，已注入的真实环境变量优先；可用 `PRIVRAG_ENV_FILE` 指定其他 env 文件）。白名单只含模型项，`MYSQL_HOST=mysql` 等编排值不会被误注入本地进程。

#### 3.4.4 端口清单（高位端口）

| 服务 | 宿主机 / 本地端口 | 容器内端口 | 配置位置 |
|---|---|---|---|
| Nginx 入口 | `18080`（HTTP）/ `18443`（HTTPS） | `80` / `443` | `docker-compose.yml` |
| Frontend（Vite / 容器） | `13000` | `80` | `frontend/vite.config.js`、`docker-compose.yml` |
| Backend API | `18000` | `18000` | `backend/Dockerfile`、`scripts/start-backend.*` |
| MySQL | `16686` | `3306` | `docker/env/.env.dev` → `MYSQL_HOST_PORT` |
| Qdrant HTTP / gRPC | `16333` / `16334` | `6333` / `6334` | `.env.dev` → `QDRANT_HOST_PORT` / `QDRANT_GRPC_HOST_PORT` |
| Ollama | `21434` | `11434` | `.env.dev` → `OLLAMA_PORT` |

> 用高位端口是为了预防端口占用问题，详见 [`docs/常见报错问题解决方案速查.md`](docs/常见报错问题解决方案速查.md)。本地直跑脚本会自动把 `MYSQL_PORT` / `QDRANT_PORT` 覆盖为上述宿主机端口，无需手工设置。

## 第四章 团队信息

- 学校：东莞理工学院
- 指导老师：无
- 团队名：207
- 队员信息：
  1. 队长：程迪宏
  2. 队员：李仕远
