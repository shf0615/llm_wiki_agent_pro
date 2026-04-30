# AI 团队 Wiki 知识库系统 — 设计文档（定稿版）

**生成日期**：2026-04-30  
**设计流程**：4阶段多智能体协作架构设计（需求分析师 → 需求评审团 → 系统架构师 → 架构评审团）  
**文档状态**：已定稿  
**版本**：v4（最终版）

---

## 目录

- [第一部分：需求文档](#第一部分需求文档)
- [第二部分：架构设计文档](#第二部分架构设计文档)
- [第三部分：评审记录摘要](#第三部分评审记录摘要)

---

## 第一部分：需求文档

### 1. 业务背景与目标

- **背景**：企业内部知识分散在文档、PDF、图片等多种载体中，各项目团队维护独立的Wiki成本高、更新滞后，AI能力未充分融入知识生产与维护流程。
- **目标（一句话）**：构建面向企业内多项目团队的AI驱动知识库系统，实现AI主导内容生产与维护、人工负责审核与关键决策，形成"知识复利"闭环。
- **成功标准（可量化）**：
  - 新文本/Markdown源文件从上传到审核通过进入Active的平均周期 < 24小时
  - 核心知识页（Core）的审核覆盖率达到100%
  - Chat回答可溯源至Wiki源页面的比例达到100%
  - 单Wiki实例200页场景下，Chat首Token返回延迟 < 5秒

### 2. 用户角色

| 角色 | 描述 | 核心诉求 |
|------|------|----------|
| 知识贡献者 | 上传原始文件（文本/Markdown）到Raw层；非文本文件需先自行转换 | 上传简单，文本内容能被AI自动编译 |
| 审核员 | 对AI编译产出的内容进行人工审核、批注、批准/驳回 | 清晰看到语义差异，审核效率高，驳回理由能驱动系统改进 |
| Wiki管理员 | 定义Schema规范、晋升页面至Core、管理Wiki实例配置 | Schema可被Compiler和Health_Check自动引用，规范能落地 |
| 知识消费者 | 浏览、搜索、通过Chat问答获取知识 | 获取准确、可追溯来源的回答；搜索能覆盖标题/标签/摘要 |
| 系统运维 | 维护系统稳定性、监控健康状态、处理故障 | 可观测性好（log.md、健康报告），Git保证数据不丢 |

### 3. 业务场景（用例）

| 编号 | 场景 | 触发条件 | 预期结果 | 优先级 |
|------|------|----------|----------|--------|
| UC-01 | 原始文件入站编译 | 用户上传文本/Markdown文件到Raw/目录 | Compiler按Schema编译为Markdown，进入审核队列 | P0 |
| UC-02 | 内容人工审核 | Compiler产出进入Manual_Audit队列 | 审核员看到语义差异视图，批准进Active/Draft或驳回并带理由 | P0 |
| UC-03 | 知识浏览与搜索 | 用户访问Wiki页面或输入关键词 | 页面正确渲染Markdown；搜索返回匹配页面列表 | P0 |
| UC-04 | 单Wiki Chat问答 | 用户在Chat界面提问 | LLM基于当前Wiki的Active/Core页面上下文召回，生成带源引用的回答 | P0 |
| UC-05 | Chat对话归档回流 | 用户点击"归档到Wiki" | 对话重构为Wiki格式，进入Draft，走标准审核流程 | P2 |
| UC-06 | 上游更新驱动下游更新 | Raw文件新增版本 | 血缘图谱定位下游页面，Diff_Check后按策略（Auto_Approve或审核）更新 | P1 |
| UC-07 | 系统健康检查 | 定时触发或手动触发 | Core/Active页结构性、引用链路、矛盾性、时效性检查，问题自动修复或生成任务 | P2 |
| UC-08 | 反馈闭环驱动改进 | 用户点赞/点踩/标记过时/审核驳回 | 反馈聚类分析，驱动Schema.md或Prompt模板更新 | P2 |

### 4. 功能需求

| 编号 | 需求描述 | 验收标准 | 优先级 |
|------|----------|----------|--------|
| FR-01 | Raw层文件管理 | 支持文本/Markdown上传；每个文件有resource_id+content_hash+version元数据 | P0 |
| FR-02 | Bridge非文本接入 | AI_Caption生成结构化描述（摘要+实体+标题建议+标签+置信度）；低置信度标记需人工确认；修正内容写入feedback_queue | P2 |
| FR-03 | 编译-审核防火墙 | Compiler读取Schema.md后编译生成Markdown+血缘元数据；Diff_Check按维度判定风险等级；低风险Auto_Approve，高风险进Manual_Audit。自动化测试验证输出字段格式正确，基础数据集验证一致率≥80%，上线后持续监控 | P0 |
| FR-04 | 语义差异视图 | 审核界面并排展示旧版vs新版，高亮语义变更（非纯文本diff） | P0 |
| FR-05 | Wiki页面四级生命周期 | Draft（AI可写，人工确认晋升）→ Active（AI维护错字链接）→ Core（P0阶段一律进审核队列）→ Cold（P0阶段仅支持手动降级，P1实现自动降级） | P0 |
| FR-06 | 页面元数据管理 | 每页Markdown顶部嵌入YAML Frontmatter（id/title/status/tags/upstream/downstream/quality_score等）。upstream.source数据结构预留`raw/pdf/`、`raw/image/`、`chat/{session_id}`兼容性 | P0 |
| FR-07 | Schema自引用 | 每个Wiki根目录有Schema.md定义编写规范；Compiler和Health_Check执行前必须读取 | P1 |
| FR-08 | 操作日志自动化 | 按时间追加的log.md，AI自动记录Compile/审核/Health_Check等操作 | P1 |
| FR-09 | 自动索引生成 | index.md按标签和层级组织，Compile/Health_Check/手动触发后更新 | P1 |
| FR-10 | 单Wiki Chat上下文召回 | LLM直接处理title+summary+tags列表筛选相关页面（200页场景总量约10-20K tokens），再精读全文生成回答+源引用。对话历史保存为JSONL，格式包含session_id、messages、recalled_pages，为P2归档预留字段 | P0 |
| FR-11 | Chat归档提案 | 用户在Chat界面可一键将当前对话归档为Draft页面。归档后的Draft标题由AI基于对话主题生成（≤50字），内容按"问题-回答"顺序重组为陈述式Markdown，upstream.source标记为`chat/{session_id}`，references列出引用的Wiki页面。进入标准审核流程 | P2 |
| FR-12 | 血缘图谱 | lineage_graph.json记录source→page的变换关系；支持上游更新时精准定位下游 | P1 |
| FR-13 | Smart_Update策略执行 | 按变更类型和页面层级执行不同处理策略。Core页任何变更一律进Manual_Audit | P1 |
| FR-14 | Health_Check分层扫描 | Core每日/Active每周扫描；检查项：孤立页、断链、矛盾、外链404、完整性、质量评分。发现Core页问题仅标记并生成审核任务，不自动修复 | P2 |
| FR-15 | 反馈收集与聚类 | Chat/浏览/审核/Caption四个收集点；周期性聚合驱动Schema或Prompt优化 | P2 |
| FR-16 | Git版本控制 | 每次Compile/审核通过/晋升后自动commit；支持按页面/时间/操作类型回退 | P1 |
| FR-17 | 关键词搜索 | 标题/标签/摘要全量扫描匹配，返回页面列表 | P0 |
| FR-18 | Compiler异常处理 | Compiler失败时，产出进入Manual_Audit队列并标记"编译异常"；审核员可查看原始源文件和错误信息，决定重新触发或手动编辑 | P0 |
| FR-19 | 审核队列告警 | Manual_Audit队列长度超过20条时，向Wiki管理员发送告警（写入log.md并标记高优先级） | P1 |
| FR-20 | Raw文件缺失处理 | Raw文件被删除或损坏时，下游Wiki页面状态保持不变，upstream标记为"源文件缺失"并通知Wiki管理员，不自动删除Wiki页面 | P0 |
| FR-21 | LLM成本监控 | 记录各模块Token消耗（Compiler/Caption/Chat/Diff_Check/Health_Check），提供月度用量报表和预算阈值告警 | P2 |
| FR-22 | 文件上传界面提示 | 文件上传界面明确标识当前支持文本/Markdown格式，对非文本文件提供友好提示（如"PDF/图片支持即将上线，请先将内容转换为文本上传"） | P0 |
| FR-23 | 审核队列优先级 | Manual_Audit队列支持简单优先级：Core页变更默认高优先级，其他默认普通优先级。审核界面按优先级排序展示 | P0 |
| FR-24 | Wiki页面心智模型提示 | Wiki页面浏览界面和审核界面均显示提示"此页面由AI编译生成，如需修改请更新原始文件并重新上传" | P0 |
| FR-25 | 多版本审核任务管理 | 同一页面的多个审核任务可以并存。审核员优先处理最新版本，旧版本可手动关闭。审核任务数据结构预留`superseded_by`字段供P1优化 | P0 |

### 5. 质量属性（非功能需求）

| 编号 | 属性 | 场景 | 指标 |
|------|------|------|------|
| QA-01 | 性能 | Chat上下文筛选 | 200页场景下，title+summary总量<20K tokens，从用户提交问题到首Token返回延迟<5秒 |
| QA-02 | 性能 | Health_Check扫描 | Core页每日完成，Active页每周完成，Cold页不扫描；200页全量扫描应在分钟级完成 |
| QA-03 | 可靠性 | 系统崩溃恢复 | audit_queue/feedback_queue/chat_history使用JSONL追加写，崩溃后可恢复 |
| QA-04 | 可靠性 | 编译幂等性 | 同一source_hash多次编译结果一致 |
| QA-05 | 可扩展性 | 多项目Wiki | 同一企业内支持多Wiki实例，实例间数据隔离，独立Schema/权限/Chat上下文 |
| QA-06 | 安全性 | 页面级权限控制 | 读取/编辑/审核/管理四级权限；敏感Wiki可禁止Chat归档。P0阶段"编辑"权限仅指上传Raw文件，不允许直接修改Wiki页面 |
| QA-07 | 可审计性 | 操作追溯 | Git commit记录操作者身份；审核记录写入audit_log |
| QA-08 | AI一致性 | Diff_Check判定 | 基础数据集一次性验证（≥10次，一致率≥80%）+ 上线后持续监控 |
| QA-09 | 并发安全 | JSONL文件写入 | JSONL文件的写入操作采用文件锁或串行队列机制，确保并发场景下数据完整性 |
| QA-10 | LLM客户端抽象 | 架构层面 | P0所有LLM调用通过统一客户端接口，支持模型配置、重试、成本统计 |

### 6. 范围边界

**包含（In Scope）**：
- 同一企业内的多项目Wiki实例管理
- 单Wiki实例内的Raw→Compile→Draft/Active/Core/Cold全生命周期
- 单Wiki Chat（上下文召回、源引用）
- 编译-审核防火墙（Diff_Check + Manual_Audit）
- 血缘图谱与Smart_Update
- Health_Check与反馈闭环
- 基于Git的版本控制与审计
- 关键词搜索（标题/标签/摘要）
- 云端LLM API调用（Compiler/Chat/Diff_Check/Health_Check）
- P0所有Wiki页面变更必须通过重新上传Raw文件触发Compile→Audit，禁止直接编辑

**不包含（Out of Scope）**：
- 跨企业SaaS多租户（含注册/计费/租户隔离）
- 私有化/本地LLM部署
- 向量索引/Embedding检索（200页场景LLM长上下文足够）
- 实时协同编辑
- 移动端原生App
- 企业SSO/身份源集成（如LDAP/OAuth2，P4阶段再考虑）
- P0/P1阶段：非文本文件（PDF/图片/音视频）的AI自动接入（Bridge后置到P2）
- P0/P1阶段：Chat对话的AI自动归档提议（P2仅保留一键归档）
- P0/P1阶段：Wiki页面的直接人工编辑（后置到P3或更晚）

### 7. 需求决策历史

| 阶段 | 决策 | 理由 |
|------|------|------|
| 阶段1 | 同一企业内的多项目Wiki | 无需租户隔离和计费 |
| 阶段1 | 200页规模 | Chat召回无需向量索引 |
| 阶段1 | 云端LLM API | 无需私有化模型适配层 |
| 阶段2 | P0不允许直接编辑Wiki页面 | 强化编译-审核防火墙刚性 |
| 阶段2 | Chat归档回流 → P2最小化实现 | 仅保留一键归档，去掉AI自动提议 |
| 阶段2 | PDF Bridge → 全部后置到P2 | 收敛P0范围，加速MVP交付 |

---

## 第二部分：架构设计文档

### 1. 架构决策记录（ADR）

| 编号 | 决策 | 支撑需求 | 方案选项 | 选择理由 | 风险 |
|------|------|----------|----------|----------|------|
| ADR-01 | 单体应用架构 | P0全部、QA-05 | 单体 vs 微服务 | 200页规模、企业内使用、无高并发。多Wiki实例通过独立目录隔离。避免分布式运维复杂度。 | 长期若需水平扩展，需拆分为服务。拆分触发条件：单实例>5000页或并发用户>100 |
| ADR-02 | 文件系统 + Git 作为主要存储 | FR-16、QA-03、FR-06、FR-08 | 关系型数据库 vs 文件系统 | 需求明确要求Git版本控制、Markdown纯文本、YAML Frontmatter。文件系统天然满足，且可人工阅读和直接操作。 | 并发写入需文件锁（QA-09）；查询能力弱于数据库 |
| ADR-03 | JSONL 作为队列和日志存储 | FR-08、FR-19、FR-20、QA-03、QA-09 | SQLite/Redis vs JSONL | 需求明确要求JSONL追加写、崩溃可恢复。简单、可读、与Git兼容。200页场景下性能完全够用。 | 高并发下文件锁成为瓶颈；长期可迁移到SQLite |
| ADR-04 | 后台 Compiler + 文件型 Audit 队列 | FR-03、FR-18、FR-23、FR-25 | 消息队列 vs FastAPI BackgroundTasks + JSONL | Compiler调用LLM耗时（秒级），HTTP请求不能阻塞。FastAPI BackgroundTasks足够满足P0异步需求，无需引入外部MQ。 | 大规模时需真正的任务队列（Celery/RQ） |
| ADR-05 | LiteLLM 作为统一 LLM 客户端 | QA-10、FR-21、FR-03、FR-10 | 自研封装 vs LiteLLM | 成熟开源项目，统一接口支持多模型、自动重试、成本追踪、Prompt缓存。完全满足QA-10的抽象要求和FR-21的成本监控基础。 | 引入外部依赖；需跟踪版本更新 |
| ADR-06 | Python + FastAPI 技术栈 | P0全部、云端LLM API | Python/FastAPI vs Node.js vs Go | Python AI生态最佳；FastAPI异步、类型安全、自动生成API文档。200页场景性能完全够用。 | 性能不及Go，但非瓶颈 |
| ADR-07 | React + Vite 前端 | Web应用层全部 | React vs Vue vs Svelte | 生态最成熟，组件库丰富，审核界面和Chat界面有大量现成方案。Vite构建速度快。 | 无重大风险 |
| ADR-08 | API Key + 静态角色映射（P0认证） | QA-06、FR-23 | SSO/LDAP vs API Key + 配置文件 | P4才做SSO，但P0需要基础认证来落地四级权限。API Key + 配置文件中的用户-角色映射是最小可行方案。 | 配置文件中的密钥需保护好；用户管理需手动维护 |

### 2. 总体架构

#### 2.1 架构图（Mermaid）

```mermaid
graph TB
    subgraph Web前端
        UI[React SPA<br/>浏览/搜索/审核/Chat]
    end

    subgraph API层
        API[FastAPI 路由层<br/>认证/权限/请求校验]
        HEALTH[/health<br/>健康检查端点\]
    end

    subgraph 核心服务层
        WM[Wiki管理器<br/>wiki_manager]
        RM[Raw管理器<br/>raw_manager]
        CP[Compiler管道<br/>compiler_pipeline<br/>BackgroundTasks]
        DC[Diff_Check引擎<br/>diff_checker]
        AE[审核引擎<br/>audit_engine]
        CH[Chat引擎<br/>chat_engine<br/>权限过滤]
        SE[搜索模块<br/>search_engine<br/>缓存预留]
        WS[Wiki存储<br/>wiki_storage]
        AUTH[认证模块<br/>auth_middleware]
    end

    subgraph 基础设施层
        GI[Git集成<br/>git_integration<br/>原子提交]
        LLM[LLM客户端<br/>llm_client<br/>速率限制]
        LG[血缘图谱<br/>lineage_graph<br/>P1]
        HC[Health_Check<br/>health_checker<br/>P2]
        FC[反馈收集<br/>feedback_collector<br/>P2]
    end

    subgraph 外部服务
        LLM_API[云端LLM API<br/>Claude/GPT-4]
    end

    subgraph 持久化
        FS[文件系统<br/>Wiki目录/Git仓库]
        JSONL[JSONL文件<br/>队列/日志/历史<br/>指标]
    end

    UI -->|HTTP/SSE| API
    API --> AUTH
    AUTH --> API

    API --> WM
    API --> RM
    API --> CP
    API --> AE
    API --> CH
    API --> SE

    CP --> WS
    CP --> DC
    CP --> LLM
    CP -.->|P1| LG
    DC --> LLM
    AE --> WS
    AE --> GI
    CH --> WS
    CH --> AUTH
    CH --> LLM
    SE --> WS
    RM --> GI
    RM --> WS
    WS --> GI

    LLM -->|HTTPS| LLM_API

    RM --> FS
    WS --> FS
    GI --> FS
    AE --> JSONL
    CH --> JSONL
    LG --> JSONL
    FC -.->|P2| JSONL
    HC -.->|P2| WS
    HC -.->|P2| LLM

    style LLM_API fill:#e1f5ff
    style HC fill:#fff3e0
    style FC fill:#fff3e0
    style LG fill:#e8f5e9
    style AUTH fill:#ffebee
```

#### 2.2 模块职责

| 模块 | 职责 | 接口数量 | 依赖模块 |
|------|------|----------|----------|
| web_app (API层) | HTTP路由、认证鉴权、请求校验、SSE流式输出、/health端点 | ~20 | 所有业务模块、auth_middleware |
| auth_middleware | API Key验证、角色解析、权限决策（读取/上传/审核/管理） | 3 | 无（读取配置文件） |
| wiki_manager | Wiki实例的创建、列表、切换、配置管理 | 4 | git_integration |
| raw_manager | Raw文件上传、版本管理、元数据记录(raw_index.jsonl)、缺失检测 | 5 | git_integration, wiki_storage |
| compiler_pipeline | 异步执行：读取Schema→调用LLM编译→生成Markdown+元数据→Diff_Check→决定去向 | 3 | wiki_storage, diff_checker, llm_client, lineage_graph |
| diff_checker | 对比新旧版本，按维度评估风险等级和变更类型 | 2 | llm_client |
| audit_engine | 审核队列管理（优先级排序）、审核结果处理、多版本任务管理、队列告警检查、语义差异数据生成 | 6 | wiki_storage, git_integration |
| wiki_storage | Markdown页面读写、YAML Frontmatter解析/写入、生命周期状态管理、Schema读取、索引生成 | 8 | git_integration |
| chat_engine | 权限过滤→上下文召回（LLM筛选相关页面）→回答生成（流式）→对话历史归档、chat_history.jsonl管理 | 4 | wiki_storage, auth_middleware, llm_client |
| search_engine | 预留内存索引接口；当前实现为标题/标签/摘要的关键词匹配搜索 | 2 | wiki_storage |
| git_integration | Git add/commit/diff/log操作、版本回退、原子提交管理 | 5 | 无 |
| llm_client | 统一LLM调用接口（completion/streaming）、模型配置、速率限制、重试、成本统计（基础）、缓存 | 4 | 无（调用外部API） |
| lineage_graph | 血缘关系图的读写、上下游查询、更新(P1) | 3 | 无 |
| health_checker | 分层健康扫描、问题检测、任务生成、质量评分计算(P2) | 3 | wiki_storage, llm_client, diff_checker |
| feedback_collector | 反馈收集、周期性聚合分析(P2) | 3 | 无 |

### 3. 核心场景实现

#### 场景1：新源文件入站 → Wiki页面（UC-01 + UC-02）

```mermaid
sequenceDiagram
    actor U as 用户
    participant API as Web API
    participant AUTH as 认证模块
    participant RM as Raw管理器
    participant GI as Git集成
    participant CP as Compiler管道<br/>(BackgroundTask)
    participant WS as Wiki存储
    participant DC as Diff_Check引擎
    participant LLM as LLM客户端
    participant AE as 审核引擎
    actor R as 审核员

    U->>API: POST /compile (上传 text.md + API-Key)
    API->>AUTH: 验证密钥 + 角色(上传权限)
    AUTH-->>API: 通过

    API->>RM: save_raw(file)
    RM->>RM: 计算 content_hash<br/>生成 resource_id+version
    RM->>GI: git add raw/text/file.md
    GI-->>RM: staged

    API-->>U: {task_id, status: compiling}

    CP->>WS: 读取 Schema.md
    WS-->>CP: schema_content
    CP->>LLM: completion(Compiler Prompt<br/>+ schema + source)
    LLM-->>CP: Markdown + 元数据

    CP->>DC: check_diff(new_content, null)
    DC->>LLM: completion(Diff_Check Prompt)
    LLM-->>DC: risk_level=high<br/>change_type=new_page
    DC-->>CP: 判定结果

    CP->>AE: create_audit_task(page_id, diff, risk=high)
    AE->>AE: 写入 audit_queue.jsonl<br/>优先级=normal(新页面)

    CP->>GI: git add(wiki/draft/... + meta/...) + commit<br/>原子提交：页面 + 队列 + log
    GI-->>CP: commit hash
    CP->>WS: 追加 log.md

    U->>API: GET /task/{task_id}
    API->>AE: 查询状态
    AE-->>API: status: pending_audit
    API-->>U: 编译完成，等待审核

    R->>API: GET /audit/queue
    API->>AUTH: 验证(审核权限)
    AUTH-->>API: 通过
    API->>AE: get_queue(sort_by=priority)
    AE->>AE: Core高优先排前<br/>按 created_at 排序
    AE-->>API: 任务列表(含 diff 数据)
    API-->>R: 语义差异视图

    R->>API: POST /audit/{id} (approve→active)
    API->>AE: process_audit(task_id, action, target)
    AE->>WS: write_page(wiki/active/page.md<br/>+ Frontmatter)
    WS->>GI: git add + commit(原子)
    AE->>AE: 写入 audit_log
    AE->>WS: 追加 log.md

    AE-->>API: success
    API-->>R: 审核完成，页面已发布
```

#### 场景2：单Wiki Chat问答（UC-04）

```mermaid
sequenceDiagram
    actor U as 用户
    participant API as Web API
    participant AUTH as 认证模块
    participant CH as Chat引擎
    participant WS as Wiki存储
    participant LLM as LLM客户端

    U->>API: POST /chat (question + API-Key)
    API->>AUTH: 验证密钥 + 角色
    AUTH-->>API: 通过

    API->>CH: chat(wiki_id, question, user_role)

    CH->>WS: get_active_core_pages()
    WS-->>CH: List[{id, title, summary, tags}]<br/>~200页, <20K tokens

    CH->>CH: 权限过滤：根据user_role和<br/>Wiki敏感配置移除无权限页面

    CH->>LLM: completion(筛选Prompt<br/>+ 过滤后页面列表 + 问题)
    LLM-->>CH: 相关 page_ids + 推荐理由

    CH->>WS: get_pages(page_ids)
    WS-->>CH: 页面全文内容

    CH->>LLM: streaming(回答Prompt<br/>+ 上下文 + 问题)
    LLM-->>CH: 流式返回(answer chunks<br/>+ citations)

    CH->>CH: 追加 chat_history.jsonl<br/>(session_id, messages, recalled_pages)

    CH-->>API: SSE 流式返回
    API-->>U: 逐字显示回答 + 源引用链接
```

#### 场景3：上游源文件更新 → 下游Wiki更新（UC-06，P1）

```mermaid
sequenceDiagram
    actor U as 用户
    participant API as Web API
    participant AUTH as 认证模块
    participant RM as Raw管理器
    participant GI as Git集成
    participant LG as 血缘图谱
    participant CP as Compiler管道
    participant DC as Diff_Check引擎
    participant WS as Wiki存储
    participant LLM as LLM客户端
    participant AE as 审核引擎

    U->>API: 上传 file_v2.md
    API->>AUTH: 验证(上传权限)
    AUTH-->>API: 通过

    API->>RM: save_raw(file_v2)
    RM->>RM: content_hash 不同<br/>确认是新版本
    RM->>GI: git add + commit
    RM->>LG: query_downstream(raw/file.md)
    LG-->>RM: [wiki/page.md]

    RM->>CP: smart_compile(source_v2, page_id)

    CP->>WS: 读取 Schema.md + 当前页面
    WS-->>CP: schema + current_content

    CP->>LLM: completion(Compiler Prompt<br/>+ schema + source_v2)
    LLM-->>CP: new_content

    CP->>DC: check_diff(new_content, current_content)
    DC->>LLM: completion(Diff_Check Prompt)
    LLM-->>DC: risk_level=low<br/>change_type=format
    DC-->>CP: 判定结果

    CP->>CP: 查 Smart_Update 策略表<br/>(Active + format = Auto_Approve)

    CP->>WS: write_page(wiki/active/page.md<br/>更新内容 + upstream)
    WS->>GI: git add + commit
    CP->>LG: update_lineage(new_version)
    CP->>WS: 追加 log.md

    CP-->>API: {status: auto_approved}
    API-->>U: 更新完成（低风险自动批准）
```

### 4. 需求-架构映射

| 需求编号 | 需求描述 | 架构实现 | 验证方式 |
|----------|----------|----------|----------|
| FR-01 | Raw层文件管理 | Raw管理器保存到 `raw/text/` 或 `raw/markdown/`，生成 resource_id + content_hash + version，写入 `meta/raw_index.jsonl` | 上传文件后检查目录结构和元数据文件 |
| FR-02 | Bridge非文本接入(P2) | 预留：Raw管理器目录结构预留 `raw/pdf/`、`raw/image/`；upstream元数据预留兼容性 | P2验证PDF上传后触发AI Caption流程 |
| FR-03 | 编译-审核防火墙 | Compiler管道：读取Schema→LLM编译→Diff_Check→Auto_Approve或写入audit_queue。Diff_Check调用LLM按5个维度评估 | Diff_Check输出包含 risk_level 和 change_type；人工抽样验证一致率 |
| FR-04 | 语义差异视图 | 审核引擎生成结构化diff数据（段落级变更标记），前端React组件渲染并排对比 | 审核界面展示语义变更高亮 |
| FR-05 | Wiki页面四级生命周期 | Wiki存储管理 Frontmatter status 字段；状态转换由审核引擎或Smart_Update(P1)触发 | 页面YAML中status正确；转换记录到log.md |
| FR-06 | 页面元数据管理 | Wiki存储使用 `python-frontmatter` 读写YAML Frontmatter；upstream数组预留多类型source | 页面顶部含完整Frontmatter；upstream可序列化 |
| FR-07 | Schema自引用(P1) | Compiler管道和Health_Check(P2)执行前读取 `Schema.md` | Compiler输出符合Schema规范 |
| FR-10 | 单Wiki Chat上下文召回 | Chat引擎：获取Active/Core页面→权限过滤→LLM筛选→读取全文→LLM生成流式回答 | Chat首Token<5秒；回答含源引用 |
| FR-11 | Chat归档回流(P2) | Chat引擎 `archive_session()`：重构为Wiki格式，upstream.source=`chat/{session_id}`，写入wiki/draft/ | 一键归档生成Draft并进入审核队列 |
| FR-17 | 关键词搜索 | 搜索模块：扫描所有页面Frontmatter和正文进行子字符串匹配。预留内存索引接口供P1优化 | 搜索返回匹配页面列表 |
| FR-18 | Compiler异常处理 | Compiler管道捕获异常→进入审核队列标记"编译异常"→审核员查看原始文件 | 编译失败时audit_queue中出现异常任务 |
| FR-19 | 审核队列告警 | 审核引擎定时检查队列长度，>20条时向log.md写入高优先级告警 | 队列堆积时log.md中出现告警 |
| FR-20 | Raw文件缺失处理 | Raw管理器检测缺失→更新raw_index为"missing"→Wiki存储标记upstream→保留页面 | upstream出现"源文件缺失"标记 |
| FR-21 | LLM成本监控(P2) | llm_client内置成本统计→记录到 `meta/metrics.jsonl`→P2实现报表和告警 | 月度报表可见各模块Token消耗 |
| FR-22 | 文件上传界面提示 | 前端实现：上传界面标识支持格式，非文本文件显示友好提示 | 界面可见提示文字 |
| FR-23 | 审核队列优先级 | 审核引擎排序：Core变更=高优先级，其他=普通。审核界面按优先级展示 | Core任务排在队列前面 |
| FR-24 | Wiki页面心智模型提示 | 前端实现：页面顶部显示"AI编译产物，修改请更新原始文件"横幅 | 页面浏览界面可见提示 |
| FR-25 | 多版本审核任务管理 | 审核引擎支持同一page_id多个任务并存；数据结构含`superseded_by`预留字段；手动关闭旧任务 | 同一页面多次提交产生多个任务 |
| QA-01 | Chat首Token延迟<5秒 | Chat引擎：LLM客户端timeout=10s；页面数据内存缓存；流式SSE返回 | 端到端测试测量首Token时间 |
| QA-03 | 系统崩溃恢复 | JSONL追加写；Git原子提交；Compiler幂等（source_hash缓存） | 模拟崩溃后数据完整性测试 |
| QA-05 | 多项目Wiki | Wiki管理器通过独立目录隔离实例，各实例独立Git仓库和配置 | 创建多个Wiki实例互不干扰 |
| QA-06 | 页面级权限控制 | auth_middleware：API Key验证→角色解析→四级权限决策。敏感Wiki禁止Chat归档 | 无权限用户无法访问受限页面/接口 |
| QA-08 | Diff_Check一致率≥80% | LLM temperature=0 + 确定性Prompt；保守策略（模糊=高风险）；基础数据集回归测试 | 重复测试一致率达标 |
| QA-09 | JSONL并发安全 | portalocker文件锁；或写操作串行到单线程队列；Git原子提交保障多文件一致性 | 并发写入测试数据不损坏 |
| QA-10 | LLM客户端抽象 | llm_client基于LiteLLM封装，统一 `completion()` 和 `stream()` 接口，内置重试、速率限制、成本统计 | 所有LLM调用通过同一模块 |

### 5. 技术选型

| 层次 | 选型 | 版本 | 选型理由 |
|------|------|------|----------|
| 后端框架 | FastAPI | ^0.110 | 原生异步支持（SSE流式Chat）、自动OpenAPI文档、Python类型提示、依赖注入系统适合权限控制 |
| 前端框架 | React | ^18.2 | 组件生态成熟，审核界面（diff视图）和Chat界面有大量现成方案 |
| 构建工具 | Vite | ^5.0 | 前端开发体验好，构建速度快 |
| LLM客户端 | LiteLLM | ^1.40 | 统一多模型接口、内置重试/退避/速率限制、成本追踪、Prompt缓存，直接满足QA-10 |
| Git操作 | pygit2 | ^0.43 | Python原生Git绑定，支持底层操作（index、tree、commit），比shell调用更可靠 |
| YAML/Frontmatter | python-frontmatter | ^1.0 | 专门处理Markdown的YAML Frontmatter，与Wiki存储需求完美匹配 |
| Markdown渲染 | react-markdown | ^9.0 | React生态标准Markdown渲染，支持自定义组件（语义差异高亮） |
| JSONL/文件锁 | 标准库 + portalocker | ^2.8 | portalocker提供跨平台文件锁，满足QA-09并发安全 |
| 结构化日志 | structlog | ^24.1 | 输出JSON格式结构化日志，便于SRE监控和日志聚合 |
| 部署 | Docker + Docker Compose | 24.x | 容器化、单机部署简单、适合企业内部使用 |

### 6. 风险清单

| 风险 | 影响需求 | 应对方案 |
|------|----------|----------|
| LLM API响应延迟导致Chat首Token>5秒 | QA-01 | LLM客户端timeout=10s；使用SSE流式返回让用户感知进度；预留模型降级（claude→haiku）；Prompt压缩减少token数 |
| LLM API成本超出预期 | FR-21 | LiteLLM内置成本追踪；P0记录Token消耗到metrics.jsonl；P2实现预算告警；通过Prompt缓存和结果缓存减少重复调用 |
| Diff_Check一致率低于80% | QA-08 | temperature=0 + 确定性Prompt；保守策略（模糊=高风险）；建立基础测试数据集持续回归 |
| JSONL文件锁在高并发下瓶颈 | QA-09 | P0使用portalocker足够；若出现瓶颈，P1可平滑迁移到SQLite（保持JSONL格式兼容） |
| Git仓库体积随历史增长 | FR-16 | 200页场景增长缓慢；P1增加定时git push到远程备份仓库；长期可配置Git LFS |
| Git仓库单点损坏无备份 | QA-03 | P1增加远程备份能力（定时git push到备份服务器）；P0阶段依赖服务器磁盘RAID |
| 应用单点故障 | 全部P0 | 单体架构固有特性，200页企业内场景可接受；通过Docker健康检查和自动重启提升可用性 |
| API密钥泄露 | 全部LLM调用 | 密钥通过环境变量注入，不进入代码/配置；生产环境禁用Swagger UI |

---

## 第三部分：评审记录摘要

### 阶段2：需求评审团（4角色 × 3轮）

**关键决策与变更：**
- **策略统一**：Core页任何变更一律进审核队列，Health_Check不对Core自动修复
- **异常处理补充**：新增Compiler失败处理、队列堆积告警、Raw文件缺失处理
- **可测试性增强**：Diff_Check一致性指标（≥80%）、延迟定义明确为首Token时间
- **P0范围微调**：PDF Bridge保留在P0 → **用户决策后置到P2**；Core管控简化
- **用户决策**：Chat归档回流P2最小化实现（仅一键归档）、PDF Bridge全部后置到P2
- **用户决策**：P0不允许直接编辑Wiki页面

### 阶段4：架构评审团（5角色 × 3轮）

**关键决策与变更：**
- **认证机制**：新增API Key + 静态角色映射（ADR-08），P0即可落地四级权限
- **可观测性**：新增/health端点、structlog结构化日志、metrics.jsonl指标记录
- **安全加固**：生产环境禁用Swagger UI、环境变量管理LLM密钥、Chat召回权限过滤
- **Compiler异步化**：明确使用FastAPI BackgroundTasks，不阻塞HTTP请求
- **原子提交策略**：多文件操作通过Git暂存区统一原子提交
- **LLM速率限制**：llm_client内置token bucket，防止并发触发云端API限流
- **风险补充**：Git仓库单点损坏、应用单点故障纳入风险清单

**无未解决争议。**
