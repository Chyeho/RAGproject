# 宸甄 PrivRAG 接口 JSON 契约文档

> 版本：v2.1 ｜ 更新日期：2026-10-30
> 作用：**前端与后端真实接口之间的对接依据**。前端 `src/api/` 与后端 `app/routers/` 严格按本契约的字段、类型、嵌套结构实现；两侧任何一方改动字段，必须同步更新本文档。
> v2.1 变更（账号管理重构）：删除注册/验证码/昵称头像接口；登录改为账号+密码并返回角色、等级与权限；新增账号管理模块（`/api/admin/users`）；文档写操作与 RAG 参数写操作按权限收紧。
> v2.0 变更：RAG 检索链路升级（P0→P4）完成后的接口同步——`citations` 增加章节路径/页码、`/api/settings/rag-config` 扩展为全参数读写与热更新、移除未实现的流式问答章节。
> 配套文档：[前后端开发执行文档.md](./development_docs/前后端开发执行文档.md)

---

## 0. 通用约定

### 0.1 基础信息

- 基础路径：`/api`（前端 Vite 已配置 `/api` 代理到后端）
- 数据格式：请求与响应均为 `application/json`（上传接口除外，使用 `multipart/form-data`）
- 登录态：除 `POST /api/auth/login` 外，请求头需携带 `Authorization: Bearer <token>`；未携带、token 失效、账号被禁用或已删除 → **HTTP 401**，响应体 `code=3001`，前端统一清除本地登录态并跳转登录页
- 权限：账号分 `admin`（管理员）与 `user`（普通账号，等级 L1/L2/L3）；无权限访问 → **HTTP 403**，响应体 `code=3002`，前端展示提示、不清除登录态
- 账号来源：**不提供自助注册**，普通账号由管理员在「账号管理」中创建；内置管理员由服务启动时按环境变量初始化
- 时间格式：`YYYY-MM-DD HH:mm:ss`（如 `2026-08-13 09:30:00`）
- 文件大小：数值类型，单位 **字节**（前端展示时自行格式化）

### 0.2 统一响应包裹

所有接口（文件流接口除外）返回统一结构：

```json
{
  "code": 0,
  "message": "success",
  "data": {}
}
```

| code | 含义 | 前端处理 |
|---|---|---|
| 0 | 成功 | 取 `data` |
| 1001 | 参数校验失败 | 展示 `message` |
| 2001 | 账号或密码错误（含账号不存在/被禁用/已删除，不区分） | 展示 `message` |
| 2005 | 登录失败次数过多，账号临时锁定 | 展示 `message` |
| 3001 | 未登录 / token 失效 / 账号被禁用（HTTP 401） | 清除登录态并跳转登录页 |
| 3002 | 无权限执行该操作（HTTP 403） | 展示 `message`，保留登录态 |
| 4001 | 文档不存在 | 展示 `message` |
| 4002 | 文件类型不支持 | 展示 `message` |
| 4003 | 文件超过大小限制 | 展示 `message` |
| 4004 | 账号不存在 | 展示 `message` |
| 4005 | 不允许操作该账号（操作自己 / 内置管理员） | 展示 `message` |
| 4006 | 账号创建失败 | 展示 `message` |
| 5001 | 会话不存在 | 展示 `message` |
| 5000 | 服务器内部错误 | 通用错误提示 |

失败示例：

```json
{
  "code": 2001,
  "message": "手机号或密码错误",
  "data": null
}
```

### 0.3 接口一览

| 模块 | 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|---|
| 健康检查 | GET | `/api/health` | 否 | 返回 `{status: "ok"}` |
| 认证 | POST | `/api/auth/login` | 否 | 账号+密码登录，签发 JWT |
| 认证 | POST | `/api/auth/logout` | 否 | JWT 无状态，前端清除本地 token |
| 认证 | GET | `/api/auth/me` | 是 | 当前用户信息 + 权限字典 |
| 认证 | POST | `/api/auth/change-password` | 是 | 修改自己的密码 |
| 会话 | GET | `/api/chat/conversations` | 是 | 当前用户会话列表 |
| 会话 | POST | `/api/chat/conversations` | 是 | 新建会话 |
| 会话 | DELETE | `/api/chat/conversations/{id}` | 是 | 删除会话（级联消息） |
| 会话 | GET | `/api/chat/conversations/{id}/messages` | 是 | 消息列表 |
| 会话 | DELETE | `/api/chat/conversations/{id}/messages` | 是 | 清空消息 |
| 会话 | POST | `/api/chat/messages/stream` | 是 | 发送消息，SSE 流式返回回答 + 引用 |
| 文档 | POST | `/api/documents/upload` | 是（`knowledge:write`） | 多文件上传（含图片 OCR；异步向量化） |
| 文档 | GET | `/api/documents` | 是 | 分页 + 搜索 + 排序 |
| 文档 | GET | `/api/documents/{id}/preview` | 是 | 文本/图片 OCR 预览（截断 10000 字符；可传 `highlight` 定位引用片段） |
| 文档 | GET | `/api/documents/{id}/download` | 是 | 文件流下载 |
| 文档 | DELETE | `/api/documents/{id}` | 是（`knowledge:write`） | 删除（向量/DB/物理文件三方同步） |
| 统计 | GET | `/api/statistics/overview` | 是 | 总览统计 |
| 统计 | GET | `/api/statistics/file-type-distribution` | 是 | 文件类型占比 |
| 统计 | GET | `/api/statistics/daily-trend` | 是 | 近 N 天入库趋势 |
| 统计 | GET | `/api/statistics/vectorization-status` | 是 | 向量化成功/失败数 |
| 统计 | GET | `/api/statistics/cache` | 是 | 缓存命中率与条目数（不走缓存） |
| 评测 | GET | `/api/eval/reports` | 是（`account:manage`） | 评测报告列表（仅指标） |
| 评测 | GET | `/api/eval/report/{id}` | 是（`account:manage`） | 单份报告详情（可只看未命中、分页） |
| 设置 | GET | `/api/settings/rag-config` | 是 | 获取全部 RAG 参数 |
| 设置 | PUT | `/api/settings/rag-config` | 是（`settings:rag`） | 保存并热更新（不重启生效） |
| 账号 | GET | `/api/admin/users` | 是（`account:manage`） | 账号分页列表 |
| 账号 | POST | `/api/admin/users` | 是（`account:manage`） | 新建普通账号，返回初始密码一次 |
| 账号 | PATCH | `/api/admin/users/{id}` | 是（`account:manage`） | 修改等级 / 启用禁用 |
| 账号 | POST | `/api/admin/users/{id}/reset-password` | 是（`account:manage`） | 重置密码，返回临时密码一次 |
| 账号 | DELETE | `/api/admin/users/{id}` | 是（`account:manage`） | 软删除账号 |
| 调试 | GET | `/api/debug/traces` | 是（admin） | trace 列表（受 `ENABLE_TRACE_API` 控制） |
| 调试 | GET | `/api/debug/trace/{trace_id}` | 是（admin） | trace 详情（步骤回放） |
| 调试 | GET | `/api/debug/tools` | 是（admin） | MCP 风格 Agent 工具清单 |

> 问答接口**只提供流式（SSE）**：`POST /api/chat/messages/stream`。响应为 `text/event-stream`，
> 事件类型见 2.7；原非流式接口 `POST /api/chat/messages` 已删除（避免两套并存的维护成本）。
> 已删除接口：`POST /api/auth/register`、`POST /api/auth/sms-code`、`PUT /api/auth/profile`、`PUT /api/auth/password`（改密改走 `POST /api/auth/change-password`）。

---

## 1. 认证模块（/api/auth）

### 1.1 用户对象模型

```json
{
  "id": 2,
  "username": "czzsk000002",
  "role": "user",
  "level": 1,
  "status": "active",
  "mustChangePassword": true,
  "createdAt": "2026-10-30 10:00:00",
  "lastLoginAt": "2026-10-30 11:20:00"
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| id | int | 用户 ID（账号名中的数字即取自该值） |
| username | string | 登录账号；管理员为环境变量配置值，普通账号为 `czzsk` + 6 位补零 ID |
| role | string | `admin`（管理员） \| `user`（普通账号） |
| level | int \| null | 普通账号权限等级 `1`/`2`/`3`；管理员为 `null` |
| status | string | `active`（正常） \| `disabled`（已禁用） |
| mustChangePassword | bool | 是否处于「必须修改密码」状态（新建账号/重置密码后为 `true`） |
| createdAt | string | 创建时间 |
| lastLoginAt | string | 最后登录时间，从未登录为空字符串 |

权限字典 `permissions`（登录与 `/api/auth/me` 返回时附带，键为布尔值）：

| 权限键 | 含义 | 管理员 | L1 | L2 | L3 |
|---|---|---|---|---|---|
| `chat` | Bot 问答 | ✓ | ✓ | ✓ | ✓ |
| `statistics` | 查看统计数据 | ✓ | ✓ | ✓ | ✓ |
| `knowledgeRead` | 查看/下载知识库文档 | ✓ | ✓ | ✓ | ✓ |
| `knowledgeWrite` | 上传/删除文档 | ✓ | ✗ | ✓ | ✓ |
| `ragConfig` | 修改 RAG 参数 | ✓ | ✗ | ✗ | ✓ |
| `accountManage` | 账号管理 | ✓ | ✗ | ✗ | ✗ |

> 后端以 `app/core/permissions.py` 为唯一判定源，所有接口鉴权由 `Depends(require_permission(...))` 集中完成，不依赖前端隐藏按钮。

### 1.2 登录

`POST /api/auth/login`

请求：

```json
{
  "username": "czzsk000002",
  "password": "Ab3dE5gH7jK9",
  "remember": true
}
```

- `remember=true`：token 有效期 7 天；`false`：1 天
- 兼容字段：`phone` 可作为 `username` 的别名传入（历史调用方），新代码请使用 `username`

响应 `data`：

```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "user": {
    "id": 1,
    "username": "admin",
    "role": "admin",
    "level": null,
    "status": "active",
    "mustChangePassword": false,
    "createdAt": "2026-10-30 09:00:00",
    "lastLoginAt": "2026-10-30 11:20:00",
    "permissions": {
      "chat": true,
      "statistics": true,
      "knowledgeRead": true,
      "knowledgeWrite": true,
      "ragConfig": true,
      "accountManage": true
    }
  }
}
```

错误：

| 场景 | code | 说明 |
|---|---|---|
| 账号或密码为空 | 1001 | 提示补全 |
| 账号不存在 / 密码错误 / 账号被禁用 / 已删除 | 2001 | 统一提示「账号或密码错误」，不泄露账号是否存在 |
| 连续失败达到上限（默认 5 次） | 2005 | 锁定默认 15 分钟，可通过 `LOGIN_MAX_FAILURES` / `LOGIN_LOCK_MINUTES` 调整 |

### 1.3 退出登录

`POST /api/auth/logout`

请求体：空。响应 `data`：`null`（JWT 无状态，前端清除本地 token 即完成退出）

### 1.4 获取当前用户信息

`GET /api/auth/me`

响应 `data`：用户对象 + `permissions`（结构同 1.2 的 `user`）

### 1.5 修改密码

`POST /api/auth/change-password`

请求：

```json
{
  "oldPassword": "Ab3dE5gH7jK9",
  "newPassword": "NewPass2026",
  "confirmPassword": "NewPass2026"
}
```

响应 `data`：`null`（`message="密码修改成功"`）

校验：两次新密码一致（否则 `1001`）；新密码 8–64 位且同时包含字母和数字（否则 `1001`）；原密码错误返回 `2001`。修改成功后 `mustChangePassword` 置为 `false`。

---

## 2. 会话模块（/api/chat）

### 2.1 会话对象模型

```json
{
  "id": 1,
  "title": "考勤制度咨询",
  "createdAt": "2026-08-12 10:00:00",
  "updatedAt": "2026-08-12 11:30:00"
}
```

### 2.2 消息对象模型

```json
{
  "id": 101,
  "role": "assistant",
  "content": "根据知识库资料，公司考勤制度规定……",
  "citations": [
    {
      "documentId": 1,
      "documentName": "员工手册.pdf",
      "sectionPath": "第三章 考勤制度 > 3.2 打卡规定",
      "pageStart": 12,
      "pageEnd": 12,
      "snippet": "第三章 考勤制度：员工每日上下班需打卡……"
    }
  ],
  "createdAt": "2026-08-12 11:30:00"
}
```

- `role` 取值：`user` | `assistant`
- `citations`：引用知识库来源，**AI 消息必须携带**（可空数组表示未命中）；`user` 消息 `citations` 恒为空数组
- `citations` 与回答来自**同一次检索**（不再二次检索），按文档去重（每篇文档取排序最靠前的命中块），`snippet` 截取命中块正文前 200 字
- `sectionPath` / `pageStart` / `pageEnd`：命中块的章节路径与页码区间，缺失时可为 `null`（txt/md 等无页码格式 `pageStart` 为空）

### 2.3 获取会话列表

`GET /api/chat/conversations`

响应 `data`：

```json
{
  "list": [
    {
      "id": 3,
      "title": "报销流程",
      "createdAt": "2026-08-13 09:00:00",
      "updatedAt": "2026-08-13 09:30:00"
    },
    {
      "id": 2,
      "title": "考勤制度咨询",
      "createdAt": "2026-08-12 10:00:00",
      "updatedAt": "2026-08-12 11:30:00"
    }
  ]
}
```

按 `updatedAt` 降序返回。

### 2.4 新建会话

`POST /api/chat/conversations`

请求：

```json
{
  "title": "考勤制度咨询"
}
```

`title` 可省略，后端默认使用第一条用户消息作为标题。响应 `data`：会话对象（同 2.1）。

### 2.5 删除会话

`DELETE /api/chat/conversations/{id}`

响应 `data`：`null`

行为：删除会话记录 + 级联删除该会话的全部消息 + 删除对应的 RAG 历史文件（`chat_history/user_{uid}_conv_{cid}`），不留残留。会话不存在或不属于当前用户返回 `5001`。

### 2.6 获取会话消息列表

`GET /api/chat/conversations/{id}/messages`

响应 `data`：

```json
{
  "list": [
    {
      "id": 101,
      "role": "user",
      "content": "公司考勤制度是什么？",
      "citations": [],
      "createdAt": "2026-08-12 11:29:00"
    },
    {
      "id": 102,
      "role": "assistant",
      "content": "根据知识库资料，公司考勤制度规定……",
      "citations": [
        {
          "documentId": 1,
          "documentName": "员工手册.pdf",
          "sectionPath": "第三章 考勤制度 > 3.2 打卡规定",
          "pageStart": 12,
          "pageEnd": 12,
          "snippet": "第三章 考勤制度：员工每日上下班需打卡……"
        }
      ],
      "createdAt": "2026-08-12 11:30:00"
    }
  ]
}
```

### 2.7 发送消息（流式 SSE）

`POST /api/chat/messages/stream`

请求体同前：

```json
{
  "conversationId": 1,
  "content": "公司考勤制度是什么？"
}
```

响应：`Content-Type: text/event-stream`，每条事件形如 `data: {json}\n\n`。

| 事件 | 载荷 | 说明 |
|---|---|---|
| `status` | `{"type":"status","stage":"retrieving"\|"react"\|"cache"}` | 阶段提示：直调在检索、复杂题在跑 ReAct、命中答案缓存 |
| `citations` | `{"type":"citations","citations":[...]}` | 引用来源，**先于正文下发**，结构同消息对象的 `citations` |
| `token` | `{"type":"token","t":"文本增量"}` | 正文增量，前端按序拼接 |
| `done` | `{"type":"done","message":{...}}` | 结束；`message` 为落库后的完整 AI 消息对象（同 2.2） |
| `error` | `{"type":"error","message":"原因"}` | 生成失败；此前已收到的 token 仍可展示 |

执行顺序：校验会话归属 → 入库 user 消息 → 会话标题为空/「新会话」时取首条消息前 20 字 → 检索（`citations` 事件）→ 流式生成（`token` 事件）→ 入库 assistant 消息（`done` 事件）。

错误（HTTP 层，非 SSE）：内容为空 `1001`；会话不存在或不属于当前用户 `5001`。

> **断连处理**：浏览器中途断开时，后端会把已生成的部分写入数据库并追加「（生成被中断）」标记，避免会话出现「用户问了但没回答」的空洞。
>
> **证据不足拒答**：检索后若 top1 精排分数低于 `rerank.abstain_min_score`（默认 0.18），事件序列为 `status:retrieving` → `citations:[]` → 单个 `token`（固定话术）→ `done`，**不调用大模型**；`done` 返回的 trace 中 `answer_source="abstain"`、`abstain=true`。有对话历史的追问会跳过该判定，保证「那成都呢」这类问题仍可作答。
>
> **答案缓存**：首轮与多轮都参与缓存，但 **key 带上对话历史指纹**（历史内容一变即不命中），所以不会答非所问；历史为空时 key 与首轮完全一致。命中时事件序列为 `status:cache` → `citations` → 单个 `token`（整段答案）→ `done`，延迟从秒级降到毫秒级；上传或删除文档会使缓存整体失效。开关与 TTL 见 `backend/app/config/cache_config.yml`。
>
> **引用与正文同源**：`citations` 来自本次检索结果，不会为了拼引用二次检索。
>
> **流式失效排查**：若部署在 Nginx 后仍表现为「一次性返回」，检查 `docker/nginx/conf.d/default.conf` 的 `proxy_buffering off;` 是否生效（响应头亦带 `X-Accel-Buffering: no`）。

### 2.8 清空会话消息

`DELETE /api/chat/conversations/{id}/messages`

响应 `data`：`null`

行为：删除该会话全部消息记录，并清空对应的 RAG 历史文件，避免后续回答仍记忆已清空的上下文。

### 2.9 链路追踪（可选，仅 admin）

两个接口都要求登录且为 **管理员**（trace 含提问原文与命中文档片段，属运营数据）；
`ENABLE_TRACE_API=false` 时统一返回 `4044`「调试 trace 接口未开启」。

#### 2.9.1 trace 列表

`GET /api/debug/traces?page=1&size=20&q=&route=`

- `q`：按提问关键词模糊匹配；`route`：按路由精确过滤（`rag_direct` / `non_business` / `react` / `cache_hit`）。
- 顺序为**新的在前**；列表默认读取**当日与昨日**的 JSONL，只返回轻量字段，不含 `spans` / `steps`。
- 跨零点后昨日记录仍会出现在列表第一页，因此**详情接口的查找范围覆盖最近 7 天**（而不是只查当日文件），否则会出现「列表看得到、点开报 4045」。

响应 `data`：

```json
{
  "list": [
    {"trace_id": "c9da7ad8...", "query": "公司的考勤制度是什么", "route": "rag_direct",
     "route_reason": "", "answer_source": "rag_direct", "fallback": false,
     "tool_calls": 0, "total_ms": 1406, "started_at": "2026-12-01T21:13:48.412"}
  ],
  "total": 7, "page": 1, "size": 20
}
```

#### 2.9.2 trace 详情

`GET /api/debug/trace/{trace_id}`

- `traceId` 不存在或已过期返回 `4045`。

响应 `data`：

```json
{
  "trace_id": "a21bfe20260a486d862f131cc8cd2014",
  "query": "对比上海和北京的住宿标准差异",
  "route": "react_complex",
  "route_reason": "命中强规则 compare",
  "matched_rules": ["compare"],
  "route_score": 2,
  "tool_calls": 3,
  "rewritten_query": "成都的住宿标准是多少",
  "abstain": false,
  "abstain_reason": null,
  "abstain_score": null,
  "fallback": false,
  "fallback_reason": null,
  "answer_source": "react",
  "total_ms": 18698,
  "started_at": "2026-10-28T16:21:51.123",
  "spans": [
    {"name": "路由判定", "start_ms": 0, "duration_ms": 6, "meta": {"route": "rag_direct", "score": 0}},
    {"name": "检索", "start_ms": 7, "duration_ms": 688, "meta": {"cache_hit": false, "docs": 5}},
    {"name": "生成", "start_ms": 704, "duration_ms": 702, "meta": {"mode": "stream", "chars": 19}}
  ],
  "steps": [
    {
      "step": 1,
      "thought": "先查上海住宿标准",
      "action": "rag_search",
      "action_input": {"query": "上海 住宿标准", "top_k": 5},
      "observation": {"passages": [], "summary": "..."},
      "elapsed_ms": 4693
    }
  ]
}
```

> `LOG_TRACE_LEVEL=summary` 时落盘不含 `steps`，接口仍返回内存缓存中的完整 trace（进程内最近 200 条）；`off` 时不缓存也不落盘。
>
> **`spans` 与日志级别无关，始终落盘**——它是一次问答的阶段耗时（路由判定 / 检索 / 生成 / 缓存命中），用于前端瀑布图。`start_ms` 是相对本次请求开始的偏移，`duration_ms` 是该阶段耗时；某段时间没有任何 span 覆盖（例如提示词组装），瀑布图上会呈现为空隙，这是真实数据，不做补齐。
>
> 命中答案缓存时 `route="cache_hit"`、`answer_source="answer_cache"`，只有一个 `缓存命中` span，总耗时通常小于 20ms。

#### 2.9.3 Agent 工具清单（MCP 风格）

`GET /api/debug/tools`

- 需要管理员登录；`ENABLE_TRACE_API=false` 时返回 `4044`（与 trace 接口共用开关）。
- 返回 `data.list`：每个工具含 `name` / `description` / `inputSchema`（JSON Schema object），对应 MCP `tools/list` 的描述形态；`data.total` 为工具数量。

响应 `data`：

```json
{
  "list": [
    {
      "name": "kb_stats",
      "description": "查询知识库元统计（文档总数、大小、向量化状态、文件类型分布）",
      "inputSchema": {
        "type": "object",
        "properties": {
          "metric": {"type": "string", "enum": ["overview", "file_type_distribution"], "default": "overview"}
        },
        "required": []
      }
    }
  ],
  "total": 3
}
```

> 工具调用记录不在本接口返回，而在 trace 详情的 `steps[]` 中：`action` 为函数名、`action_input` 为参数、`observation` 为工具返回，对应 MCP `tools/call` 的语义。当前为 MCP 风格封装（沿用现有 JSON 决策协议），未引入 MCP SDK。

---

## 3. 文档模块（/api/documents）

### 3.1 文档对象模型

```json
{
  "id": 1,
  "name": "员工手册.pdf",
  "type": "pdf",
  "size": 2097152,
  "uploadedAt": "2026-08-01 10:00:00",
  "vectorizeStatus": "success",
  "vectorizeMessage": ""
}
```

- `type` 取值：`pdf` | `docx` | `doc` | `txt` | `md` | `xlsx` | `png` | `jpg` | `jpeg` | `webp` | `bmp`（图片经 OCR 识别后入库）
- `vectorizeStatus` 取值：`success`（绿色标签） | `failed`（红色标签）
- `vectorizeMessage`：向量化失败时填写原因，成功为空字符串

### 3.2 上传文档

`POST /api/documents/upload`

> 权限：需 `knowledge:write`（管理员、L2、L3），L1 调用返回 `403 / 3002`。

请求：`multipart/form-data`，字段 `files`（可多文件）。支持格式 `pdf、docx、doc、txt、md、xlsx、png、jpg、jpeg、webp、bmp`；单个文件最大 100MB，批量总大小不超过 125MB。图片（单张 OCR 上限 10 MB）由离线 RapidOCR 识别为文字后分块入库，识别失败时 `vectorizeStatus=failed` 并在 `vectorizeMessage` 写明原因。

响应 `data`：本次新增的文档对象列表

```json
{
  "list": [
    {
      "id": 6,
      "name": "员工手册.pdf",
      "type": "pdf",
      "size": 2097152,
      "uploadedAt": "2026-08-13 10:00:00",
      "vectorizeStatus": "processing",
      "vectorizeMessage": ""
    }
  ]
}
```

> `vectorizeStatus` 新增 `processing`（向量化中，异步执行）；前端列表可显示为「向量化中」灰色标签或轮询刷新。

补充：后端按文件内容 MD5 去重，**内容已存在的文件会被跳过且不出现在本次 `list` 中**；向量化在后台任务中执行（格式感知分块 → 嵌入 → 写入 Qdrant / `document_chunk`，hybrid 开启时同步增量更新 BM25 索引），完成后状态置 `success`，失败写 `failed` 并在 `vectorizeMessage` 记录原因（截断 500 字）。

### 3.3 获取文档列表（分页 + 搜索 + 排序）

`GET /api/documents?page=1&size=10&keyword=员工&sortBy=uploadedAt&sortOrder=desc`

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page | int | 否 | 页码，默认 1 |
| size | int | 否 | 每页条数，默认 10（后端限制 1~100） |
| keyword | string | 否 | 文档名称模糊搜索 |
| sortBy | string | 否 | `uploadedAt`（入库时间，默认）\| `name`（文档名称）\| `size`（文档大小）\| `type`（文档类型） |
| sortOrder | string | 否 | `asc` \| `desc`，默认 `desc` |

响应 `data`：

```json
{
  "list": [
    {
      "id": 1,
      "name": "员工手册.pdf",
      "type": "pdf",
      "size": 2097152,
      "uploadedAt": "2026-08-01 10:00:00",
      "vectorizeStatus": "success",
      "vectorizeMessage": ""
    }
  ],
  "total": 5,
  "page": 1,
  "size": 10
}
```

### 3.4 文档预览

`GET /api/documents/{id}/preview?highlight=<引用片段>`

- `highlight` 可选，最长 500 字符；传入时服务端会在正文中定位该片段（供前端高亮 + 滚动），
  不传则 `highlight` 为 `null`，行为与改造前完全一致。

响应 `data`：

```json
{
  "id": 1,
  "name": "员工手册.pdf",
  "type": "pdf",
  "size": 2097152,
  "uploadedAt": "2026-08-01 10:00:00",
  "vectorizeStatus": "success",
  "vectorizeMessage": "",
  "content": "员工手册\n第一章 总则……（预览用纯文本内容，超长截断）",
  "previewNotice": "",
  "highlight": {
    "matched": true,
    "start": 128,
    "end": 316,
    "mode": "normalized",
    "windowOffset": 0,
    "totalChars": 4321
  }
}
```

`highlight` 字段含义：

| 字段 | 说明 |
|---|---|
| `matched` | 是否在提取到的文本中定位到片段 |
| `start` / `end` | 命中区间在 **返回的 `content` 内** 的下标（未命中为 `-1`），前端直接 `content.slice(start, end)` 即可高亮 |
| `mode` | `exact` 原文精确匹配 / `normalized` 忽略空白差异 / `prefix` 片段被截断，按前缀定位 / `none` 未命中 |
| `windowOffset` | `content` 相对全文的起始偏移；命中点在 10000 字符之后时，返回**以命中点为中心的窗口**，此时 `windowOffset > 0` |
| `totalChars` | 全文（截至 20 万字符扫描上限）长度 |

> 预览由服务端按文件格式解析正文：`txt/md` 按 UTF-8（乱码率高时回退 GB18030）直接读，`pdf/docx/xlsx` 分别用 PyMuPDF / python-docx / openpyxl 提取文本，统一截断到前 10000 字符。图片（png/jpg/jpeg/webp/bmp）由离线 OCR 识别为文本，表格按行还原为 `单元格 | 单元格`；扫描件 PDF 在无文本层时也按页 OCR 兜底（最多 3 页），正文会带 `[图片识别 · 第N页]` 标记。
>
> `previewNotice` 为空表示内容完整；非空时是给用户看的提示，例如：图片「图片内容已通过本地 OCR 识别（表格按行排列）」、扫描页「扫描页已通过本地 OCR 识别」、内容被截断「内容较长，仅展示前 10000 字符」。识别失败时 `content` 可能为空，例如「图片未识别到文字，请下载后查看」、旧版 `.doc`「旧版 .doc 格式不支持在线预览，请下载后查看」。完整原文一律走下载接口。
>
> **定位失败不报错**：`highlight.matched=false` 时 `content` 仍是正常的开头预览，前端提示「未能在预览文本中定位到该片段」。检索片段可能带分块注入的合成前缀（`[文档 > 章节]`）、也可能被截断到 200 字符，服务端会剥离前缀并逐级降级匹配（精确 → 忽略空白 → 前缀），仍失败才判未命中。

### 3.5 文档下载

`GET /api/documents/{id}/download`

响应：`application/octet-stream` 文件流，`Content-Disposition: attachment; filename="员工手册.pdf"`

### 3.6 删除文档

`DELETE /api/documents/{id}`

> 权限：需 `knowledge:write`（管理员、L2、L3），L1 调用返回 `403 / 3002`。

响应 `data`：`null`

---

## 4. 统计模块（/api/statistics）

> **短 TTL 缓存**：本模块四个接口都是聚合查询，结果默认缓存 **60 秒**（`cache_config.yml` 的 `ENABLE_STATS_CACHE` / `STATS_CACHE_TTL_SECONDS`）。文档上传、删除、向量化状态变化时会主动清空缓存，因此不会出现「刚上传却看不到」的情况。响应结构与未缓存时完全一致。

### 4.1 总览统计

`GET /api/statistics/overview`

响应 `data`：

```json
{
  "totalDocuments": 5,
  "totalSize": 10485760,
  "vectorizeSuccess": 4,
  "vectorizeFailed": 1
}
```

| 字段 | 含义 | 前端卡片 |
|---|---|---|
| totalDocuments | 文档总数量 | 文档总数量 |
| totalSize | 全部文档总占用大小（字节） | 全部文档总占用大小 |
| vectorizeSuccess | 向量化成功文档数 | 向量化成功文档数 |
| vectorizeFailed | 向量化失败文档数 | 向量化失败文档数 |

### 4.2 文件类型占比

`GET /api/statistics/file-type-distribution`

响应 `data`：

```json
{
  "list": [
    { "type": "pdf", "count": 2 },
    { "type": "docx", "count": 1 },
    { "type": "txt", "count": 1 },
    { "type": "md", "count": 1 },
    { "type": "xlsx", "count": 0 }
  ]
}
```

饼图按此渲染，`count` 为 0 的类型可省略或显示为 0。

### 4.3 近 30 天每日入库趋势

`GET /api/statistics/daily-trend?days=30`

响应 `data`：

```json
{
  "list": [
    { "date": "2026-07-15", "count": 1 },
    { "date": "2026-08-01", "count": 2 },
    { "date": "2026-08-13", "count": 1 }
  ]
}
```

柱状图 X 轴为 `date`（`YYYY-MM-DD`），未入库日期可不返回或补 0（前端按 `days` 补全）。

### 4.4 向量化成功/失败占比

`GET /api/statistics/vectorization-status`

响应 `data`：

```json
{
  "success": 4,
  "failed": 1
}
```

环形图按此渲染。

### 4.5 缓存运行指标

`GET /api/statistics/cache`

> 本接口**不走**统计缓存：它是缓存状态的观测入口，若自身被缓存就成了「查缓存状态还得等缓存过期」。

响应 `data`：

```json
{
  "list": [
    {"key": "answer", "name": "答案缓存", "enabled": true, "entries": 0, "hits": 0,
     "misses": 0, "hitRate": 0.0, "ttlSeconds": 1800, "maxEntries": 500, "kbVersion": 1},
    {"key": "retrieval", "name": "检索结果缓存", "enabled": true, "entries": 0, "hits": 0,
     "misses": 0, "hitRate": 0.0, "ttlSeconds": 600, "maxEntries": 200},
    {"key": "embedding", "name": "嵌入向量缓存", "enabled": true, "entries": 0, "hits": 0,
     "misses": 0, "hitRate": 0.0, "ttlSeconds": 86400, "maxEntries": 500},
    {"key": "stats", "name": "统计接口缓存", "enabled": true, "entries": 4, "hits": 3,
     "misses": 4, "hitRate": 0.4286, "ttlSeconds": 60, "maxEntries": 32}
  ],
  "overall": {"hits": 3, "misses": 4, "hitRate": 0.4286, "entries": 4}
}
```

- `hitRate` 为 0~1 的小数，前端按百分比展示；
- `enabled` 对应 `cache_config.yml` 中各自的开关；
- 只有 `answer` 带 `kbVersion`（其余缓存失效靠清空，不靠版本号）；
- **命中率是进程内累计值，服务重启后归零**，不落库、不跨实例汇总。

### 4.6 空状态约定

当 `totalDocuments === 0` 时，前端**图表区域**整体展示「暂无文档统计数据，请前往知识库上传文档」，不渲染图表；后端仍返回上述结构（各值均为 0）。底部的「缓存命中情况」卡片与文档数量无关，始终展示。

---

## 5. 系统设置模块（/api/settings）

### 5.1 获取 RAG 参数配置

`GET /api/settings/rag-config`

响应 `data`（v1 平铺字段 + P4 分组字段全量返回）：

```json
{
  "chunkSize": 500,
  "topK": 5,
  "chunkOverlap": 50,
  "separators": ["\n\n", "\n", ".", "!", "?", "。", "！", "？", " ", ""],
  "legacyK": 3,
  "hybrid": {
    "enabled": true,
    "denseTopn": 20,
    "bm25Topn": 20,
    "rrfK": 60,
    "topn": 20
  },
  "rerank": {
    "enabled": true,
    "remoteModel": "gte-rerank-v2",
    "localModel": "BAAI/bge-reranker-v2-m3",
    "topK": 5
  },
  "queryOptimize": {
    "mode": "off",
    "multiQueryCount": 3,
    "fuseThenRerank": false
  },
  "chunking": {
    "chunkSize": 500,
    "chunkOverlap": 50,
    "minChunkSize": 100,
    "maxChunkSize": 800,
    "excelRowsPerChunk": 20,
    "separators": ["\n\n", "\n", ".", "!", "?", "。", "！", "？", " ", ""]
  }
}
```

| 字段 | 含义 | 取值域 |
|---|---|---|
| `chunkSize` / `chunkOverlap` | v1 平铺分块大小 / 重叠（与 `chunking.*` 同源） | 10~2000 / 0~1000 |
| `topK` | 最终送入生成的文档数（与 `top_k` 同源；rerank 开启时同步写 `rerank.topK`） | 1~20 |
| `legacyK` | 混合与精排**全关闭**时的稠密检索 k | 1~20 |
| `hybrid.enabled` | 混合检索（dense + BM25）开关 | bool |
| `hybrid.denseTopn` / `bm25Topn` | 稠密 / 稀疏每路召回候选数 | 1~100 |
| `hybrid.rrfK` / `topn` | RRF 平滑常数 / 融合后保留条数 | 1~500 / 1~100 |
| `rerank.enabled` | 精排开关（模型不可用时链路自动降级关闭） | bool |
| `rerank.remoteModel` / `localModel` | 远端 / 本地精排模型名 | string |
| `rerank.topK` | 精排后保留条数 | 1~20 |
| `queryOptimize.mode` | 查询优化模式 | `off` \| `multi_query` \| `hyde` |
| `queryOptimize.multiQueryCount` | multi_query 变体查询数 | 2~5 |
| `queryOptimize.fuseThenRerank` | 「融合后统一精排」变体开关 | bool |
| `chunking.*` | 格式感知分块参数（上传向量化时按次读取） | 见上表 |

### 5.2 保存 RAG 参数配置

`PUT /api/settings/rag-config`

> 权限：需 `settings:rag`（管理员、L3），其余角色调用返回 `403 / 3002`。

请求：平铺字段与分组字段可**任意组合**，仅提交需要修改的字段（未提交的字段保持原值）：

```json
{
  "topK": 5,
  "hybrid": { "enabled": true, "denseTopn": 20, "bm25Topn": 20, "rrfK": 60, "topn": 20 },
  "rerank": { "enabled": true, "topK": 5 },
  "queryOptimize": { "mode": "off" },
  "chunking": { "chunkSize": 500, "chunkOverlap": 50 }
}
```

响应 `data`：保存后的完整配置（同 5.1 结构）。

- 同键冲突时**平铺字段优先**（如同时传 `chunkSize` 与 `chunking.chunkSize`，以平铺为准）
- 传 `topK` 且 `rerank.enabled=true` 时，后端同步写 `rerank.top_k`，保证最终上下文条数一致
- 请求体为空（所有字段均未提交）返回 `1001`
- 响应 `message` 三种取值：
  - `保存成功，已即时生效` —— 仅分块参数变更（下次上传向量化时生效）
  - `保存成功，检索链路已重建即时生效` —— 检索参数变更，链路已按新配置重建
  - `配置已保存，但链路重建失败，将在下次重启后生效` —— 配置已落盘，旧链路继续服务
- 保存流程：写 `config/retrieval_config.yml` → 同步内存 `retrieval_conf` → 检索参数变更时重建 RAG 单例（构建成功才原子替换）→ 记录 `before→after` 审计日志

---

## 6. 账号管理模块（/api/admin）

> 全部接口需 `account:manage` 权限（仅管理员），非管理员返回 `403 / 3002`。
> 内置管理员账号（由环境变量 `ADMIN1_*` ~ `ADMIN3_*` 初始化）不允许被修改等级、禁用、重置密码或删除；管理员也不能操作自己的账号。

### 6.1 账号列表

`GET /api/admin/users?page=1&size=10&keyword=czzsk&level=2&status=active`

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page | int | 否 | 页码，默认 1 |
| size | int | 否 | 每页条数，默认 10（1~100） |
| keyword | string | 否 | 账号名模糊搜索 |
| level | int | 否 | 等级筛选 `1`/`2`/`3` |
| status | string | 否 | `active` \| `disabled` |

响应 `data`：

```json
{
  "list": [
    {
      "id": 1,
      "username": "admin",
      "role": "admin",
      "level": null,
      "status": "active",
      "mustChangePassword": false,
      "createdAt": "2026-10-30 09:00:00",
      "lastLoginAt": "2026-10-30 11:20:00",
      "createdBy": null,
      "createdByName": ""
    },
    {
      "id": 2,
      "username": "czzsk000002",
      "role": "user",
      "level": 1,
      "status": "active",
      "mustChangePassword": true,
      "createdAt": "2026-10-30 10:00:00",
      "lastLoginAt": "",
      "createdBy": 1,
      "createdByName": "admin"
    }
  ],
  "total": 2,
  "page": 1,
  "size": 10
}
```

- 已软删除账号不出现在列表中（历史数据保留）
- 按 `id` 升序返回

### 6.2 新建账号

`POST /api/admin/users`

请求体：空。后端自动生成随机初始密码，并在同一事务内用自增 ID 生成账号名（`czzsk` + 6 位补零）。

响应 `data`：

```json
{
  "id": 3,
  "username": "czzsk000003",
  "initialPassword": "Xk7mQ2pR9tV4"
}
```

- `initialPassword` **仅本次返回**，不落库、不写日志，关闭弹窗后无法再次查看
- 新账号固定 `role=user`、`level=1`、`mustChangePassword=true`
- ID 超过 6 位（>`999999`）时返回 `4006`

### 6.3 修改等级 / 状态

`PATCH /api/admin/users/{id}`

请求（`level` 与 `status` 至少一项）：

```json
{
  "level": 2,
  "status": "active"
}
```

响应 `data`：修改后的账号对象（同 6.1 列表项）

- 等级：`1` \| `2` \| `3`，立即生效（无需重新登录）
- 状态：`active` \| `disabled`，禁用后该账号已签发的 token 立即失效（下次请求返回 `401 / 3001`）

### 6.4 重置密码

`POST /api/admin/users/{id}/reset-password`

响应 `data`：

```json
{
  "username": "czzsk000002",
  "tempPassword": "Ab3dE5gH7jK9",
  "mustChangePassword": true
}
```

- 临时密码仅返回一次，仅存哈希
- 重置后清空失败次数与锁定状态，并置 `mustChangePassword=true`

### 6.5 删除账号（软删除）

`DELETE /api/admin/users/{id}`

响应 `data`：`null`（`message="账号已删除（禁用），历史数据保留"`）

- 不物理删除：置 `status=disabled` 并记录 `deleted_at`
- 该账号创建的文档、会话、消息全部保留

### 6.6 错误码

| 场景 | code |
|---|---|
| 目标账号不存在或已删除 | 4004 |
| 操作自己的账号 / 目标是内置管理员 | 4005 |
| 账号名生成失败（ID 超上限） | 4006 |
| 非管理员调用 | 3002（HTTP 403） |

---

## 6.5 评测中心（/api/eval，只读，仅 admin）

评测报告由离线脚本产出并归档在 `docs/rag_eval_reports/`，接口只负责陈列，**不支持在线触发评测**。

### 6.5.1 报告列表

`GET /api/eval/reports`

响应 `data`：

```json
{
  "list": [
    {"id": "2026-10-26/20261026_183124_P4/20261026_183124_P4",
     "tag": "P4", "preset": "hybrid", "mode": "retrieval",
     "finished_at": "2026-10-26T18:31:24", "num_questions": 260,
     "hitRateDoc": 0.8115, "hitRatePassage": 0.7846, "recallContent": 0.7881,
     "mrrDoc": 0.9, "faithfulness": null, "relevancy": null, "datasetMd5": "..."}
  ],
  "root": "<报告目录绝对路径>"
}
```

- 只返回指标摘要，不含 `details`（单份可达数 MB）；
- `mode=retrieval` 的报告**没有** `faithfulness` / `relevancy`（未跑生成判分），页面显示「本次未评测」；
- 非标准结构的报告（如 A/B 分组实验 `{meta, groups}`）会被跳过，不影响列表。

### 6.5.2 报告详情

`GET /api/eval/report/{report_id}?missed_only=false&limit=100&offset=0`

- `report_id` 为列表返回的 `id`（相对路径去掉 `.json`）；
- `missed_only=true` 只返回文档级未命中的题；`limit` 上限 500；
- 路径解析后必须仍在报告根目录内，越界返回 `4003`；报告不存在返回 `4045`。

响应 `data`：`meta` / `retrieval` / `retrieval_by_type` / `retrieval_by_source_file` / `generation` / `details`（分页后）/ `detailsTotal`。

`details` 单题字段：`qid`、`question`、`ground_truth_answer`、`question_type`、`source_file`、`doc_hit`、`passage_hit`、`best_overlap`、`retrieved[]`、`answer`、`faithfulness`、`answer_relevancy`。

> 报告目录可用环境变量 `EVAL_REPORT_DIR` 覆盖（容器部署时挂载用）；目录不存在时列表返回空数组并带 `message`，前端据此提示，不报错。

## 7. 数据库表 ↔ 接口字段映射（后端实现参考）

| 契约字段 | 后端数据来源 |
|---|---|
| user.id / username / role / level / status / mustChangePassword | `user` 表同名字段（`must_change_password`） |
| user.createdAt / lastLoginAt | `user.created_at` / `user.last_login` |
| user.permissions | `app/core/permissions.py` 按 `role` / `level` 计算，不落库 |
| user 软删除 | `user.deleted_at` 非空即视为已删除，查询与登录均排除 |
| document.name / type / size / uploadedAt | `document` 表 file_name / file_type / file_size / created_at |
| document.vectorizeStatus / vectorizeMessage | `document` 表 vectorize_status / vectorize_message（`processing` → `success` / `failed`） |
| document 去重 | `document.md5` 与本次上传内容摘要比对，命中则跳过 |
| message.role / content / createdAt | `message` 表（role / content / created_at） |
| message.citations.documentId / documentName | 检索命中文档的 `document_id` → 关联 `document` 表 file_name |
| message.citations.sectionPath / pageStart / pageEnd | `document_chunk.metadata`（章节路径、页码区间；缺失为 `null`） |
| message.citations.snippet | `document_chunk.content` 截取前 200 字 |
| conversation 系列 | `chat_conversation` 表；消息落 `message` 表，RAG 对话历史按 `user_{uid}_conv_{cid}` 单独存储 |
| RAG 参数配置 | `backend/app/config/retrieval_config.yml`（保存后同步内存 `retrieval_conf`） |

> citations 与回答来自**同一次检索结果**，不二次检索；同一文档多命中共只保留排序最靠前的一条。

---

## 8. 变更管理

任何字段的新增、删除、改名、类型调整，都必须：

1. 更新本文档对应章节（含示例 JSON、字段取值域与错误码）
2. 同步更新前端 `src/api/`（`src/mock/` 已于 mock 下线后移除）
3. 后端实现严格按本文档响应结构返回，字段命名保持小驼峰

> 契约版本号在文档头部维护；版本不一致时以最新版为准。
