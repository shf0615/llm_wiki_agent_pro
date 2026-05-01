# 最终架构文档（待确认）

> 基于 LLM Wiki 需求文档的完整架构设计。
> 
> 经 5 角色 3 轮评审后修订。

## 1. 架构的灵魂

### 1.1 核心理念

LLM Wiki 的架构不是传统 Web 应用的"请求-响应-持久化"模式。它是一个**知识编译器**——将原始的人类策展材料（Sources）通过 LLM 这一"编译器"转化为结构化、可导航、自我一致的知识产物（Wiki）。

这个编译过程不是一次性批处理，而是**增量、交互、人机协作**的。每一次 Ingest，都类似于增量编译：系统读取新的"源码"，分析其与已有"编译产物"的依赖关系，更新受影响的知识节点，维护交叉引用网络，并记录构建日志。人类不是被动等待结果的观众，而是编译规则的制定者（Schema.md）和关键变更的审核者（待确认状态）。

**为什么现有架构模式不够好？**

传统 CMS/Knowledge Base 假设知识是"被存储"的——数据进来，存入数据库，查询时取出。这个模式无法支撑 LLM Wiki 的核心价值：知识的主动编织和复利增长。在 CMS 中，上传 PDF 只是多了一条记录；在 LLM Wiki 中，上传 PDF 触发的是一场横跨 10-15 个知识节点的连锁更新。传统模式没有"编译"这个概念，因此也没有编译规则（Schema）、编译产物（Wiki 页面）、构建日志（log.md）和静态分析（Lint）的完整 toolchain。

**我们进一步极端化这个理念：连数据库都不要。** 整个系统就是文件系统上的一套精致工具。Wiki 目录就是数据，markdown 文件就是记录，目录结构就是 schema。这是 Unix 哲学的极致表达——"一切都是文件"。

### 1.2 范式转变

| 维度 | 旧范式（传统 Web 应用/CMS） | 新范式（LLM Wiki 知识编译器） | 为什么这个转变重要 |
|------|---------------------------|-----------------------------|-------------------|
| 数据隐喻 | 数据是被存储的记录 | 数据是被编译的产物 | 决定了存储、查询、更新的全部设计 |
| 写操作语义 | CRUD：直接增删改 | 编译：生成变更建议 → 审核 → 提交 | 防止 LLM 幻觉直接污染知识库 |
| 查询语义 | 检索存储的内容 | 基于编译产物综合推理 | 回答质量取决于 Wiki 结构而非原始文档 |
| 用户界面 | 表单 + 列表 | Chat（指令 shell）+ Wiki 浏览器（产物查看器） | 操作自然语言化，降低使用门槛 |
| 架构核心 | 数据库 + ORM | 纯文件系统 + 内存索引 + LLM Gateway | 产物必须可移植、可版本控制、零依赖 |
| 部署方式 | Docker / K8s / SaaS | `pip install` 后直接运行 | 个人工具不应有容器负担 |
| 扩展策略 | 分库分表 | 目录分层 + 增量编译 + 内存索引 | 支撑 10,000+ 页面而不退化 |

### 1.3 关键架构洞察

- **洞察1：待确认状态不是 UI 特性，而是架构的安全阀**
  - 解释：它把 LLM 从"直接写作者"降级为"建议者"，这是防止幻觉污染的第一道也是最后一道防线。没有待确认状态，整个知识编译器的输出可信度归零。

- **洞察2：全局 Chat 是 Wiki 的 Shell——不是独立功能，而是操作系统的用户界面**
  - 解释：用户通过自然语言指令操作 wiki，Chat 负责意图识别、参数提取、工作流路由。就像 bash 是 Linux 的 shell，Chat 是 LLM Wiki 的 shell。这解释了为什么 Chat 必须贯穿所有 wiki，而不是每个 wiki 绑定一个聊天窗口。

- **洞察3：文件系统是最合适的知识库存储，内存索引是最合适的查询引擎**
  - 解释：Wiki 页面必须是纯 markdown（可移植性需求），元数据在 frontmatter 中自描述。启动时扫描构建内存索引，运行时纯内存查询——没有数据库进程，没有 SQL，没有连接池。Unix 工具链的哲学：简单、可组合、可检查。

- **洞察4：Schema.md 不是配置文件，而是 LLM 的"类型系统"**
  - 解释：就像编译器需要类型系统来检查代码合法性，LLM 需要 Schema.md 来确保生成的 wiki 页面结构一致。Schema.md 定义了"合法的编译产物长什么样"，是知识编译器的核心契约。

---

## 2. 架构决策记录（ADR）

| 编号 | 决策 | 支撑需求 | 选择理由 | 备选方案 | 风险 |
|------|------|----------|----------|----------|------|
| ADR-1 | **纯文件系统存储 Wiki 页面和内容** | QA-6 可移植性、架构约束"Markdown 作为核心格式" | 纯 markdown 文件可直接用任何编辑器打开、可用 git 版本控制、无 vendor lock-in、无数据库进程。需求明确要求"wiki is just a git repo" | SQLite 存内容：不可移植；对象存储：增加部署复杂度 | 10,000+ 文件的目录遍历性能问题（通过分层目录和内存索引规避） |
| ADR-2 | **内存索引（启动时构建，可序列化恢复）** | QA-2 可扩展性、P1-6 Wiki 级搜索 | 无外部依赖、无数据库进程、查询延迟极低（内存操作）。启动时扫描文件构建倒排索引和链接图，索引可序列化到 JSON 加速下次启动 | SQLite FTS：需要数据库文件和 SQL 层；Whoosh：额外依赖且维护停滞；ElasticSearch：部署负担过重 | 重启时需重建索引（10,000 页面约 1-3 秒，序列化索引可加速）；内存占用约 50-100MB |
| ADR-3 | **Python + FastAPI 后端** | P0-3 全局 Chat、P0-5 Query、QA-1 可用性 | Anthropic Python SDK 最成熟；FastAPI 原生支持 async/await 和 WebSocket；Python 生态在文本处理（PDF/图片提取）最丰富 | Node.js + Express：文本处理库弱；Go：LLM SDK 生态不如 Python | Python GIL 限制 CPU 密集型任务并发（通过线程池 + 异步 IO 规避） |
| ADR-4 | **React SPA + Vite 前端** | P0-4 Wiki 页面浏览、P1-3 Graph 可视化 | 组件化适合双模态界面（Wiki 浏览器 + Chat）；Vite 构建速度快；React 生态在 markdown 渲染（react-markdown）、图表（D3/Cytoscape）最丰富 | Vue：差距不大，团队偏好；Svelte：生态较小 | 首屏加载需要优化（代码分割 + 懒加载） |
| ADR-5 | **WebSocket 承载 Chat 实时通信** | P0-3 全局 Chat（首 token < 3s） | 支持服务器推送（LLM 流式输出）；双向实时；比 SSE 更灵活（支持复杂的客户端→服务端指令） | SSE：单向通信，无法支持复杂的客户端→服务端指令；长轮询：延迟高、开销大 | 需要处理连接断开重连、心跳保活 |
| ADR-6 | **多阶段工作流引擎编排 LLM 调用** | P0-2 Source Ingest、P0-6 Lint、R-2 Token 成本控制 | Ingest 不能是"一次调用解决所有问题"，需要分阶段（Plan→Draft→Review）以便中断恢复、成本追踪和错误处理。工作流引擎统一编排 Ingest/Query/Lint/Chat | 每个工作流硬编码：重复代码多，难以维护；LangChain：引入不必要的抽象和依赖 | 工作流状态机设计复杂度 |
| ADR-7 | **裸机 Python 进程直接运行（无容器）** | 架构约束"Self-hosted 部署" | `pip install` 后直接 `python -m llm_wiki` 启动，零容器复杂度。用户是技术用户，不需要 Docker 抽象。文件系统就是数据存储，无需 volume 挂载配置 | Docker Compose：增加容器管理负担；PyInstaller 打包：增加构建复杂度 | 环境依赖（Python 版本、系统库）需文档说明；进程崩溃时数据已在文件系统（无丢失风险） |
| ADR-8 | **Schema.md 作为 LLM System Prompt 的一部分** | P1-1 Schema.md 编辑、架构约束"Wiki 级 LLM 上下文隔离" | 每次 LLM 调用前读取当前 wiki 的 Schema.md，注入 system prompt，确保 LLM "换脑"。切换 wiki = 切换 Schema.md = 切换 LLM 上下文 | 数据库存储 schema：失去"markdown 配置"的可编辑性；硬编码 schema：失去灵活性 | Schema.md 解析失败时的降级策略 |
| ADR-9 | **待确认状态持久化到文件系统（非内存）** | P0-2 待确认状态、边界条件"浏览器刷新/崩溃" | 用户可能 review 数小时，期间浏览器可能刷新/崩溃。每个待确认变更存储为 `.wiki-meta/pending/{id}.yaml` 文件，保证工作流可恢复 | 内存缓存：崩溃丢失；数据库：增加依赖 | YAML 文件读写并发控制（文件锁或单进程串行化） |

---

## 3. 总体架构

### 3.1 架构图（Mermaid）

```mermaid
graph TB
    subgraph "用户浏览器"
        SPA["React SPA<br/>Wiki 浏览器 + Chat 面板"]
    end

    subgraph "本地 Python 进程"
        direction TB
        
        subgraph "前端层 (FastAPI StaticFiles)"
            Static["React 构建产物<br/>index.html + JS/CSS"]
        end
        
        subgraph "API 层 (FastAPI)"
            WikiAPI["WikiMgmt API<br/>POST/GET/DELETE /api/wikis"]
            SourceAPI["Source API<br/>POST /api/wikis/{id}/sources"]
            IngestAPI["Ingest API<br/>POST /api/wikis/{id}/ingest"]
            ChatAPI["Chat API<br/>WS /ws/chat"]
            QueryAPI["Query API<br/>POST /api/wikis/{id}/query"]
            LintAPI["Lint API<br/>POST /api/wikis/{id}/lint"]
            PendingAPI["Pending API<br/>GET/POST /api/wikis/{id}/pending"]
            PageAPI["Page API<br/>GET/PUT /api/wikis/{id}/pages"]
            CostAPI["Cost API<br/>GET /api/costs"]
        end
        
        subgraph "服务层"
            WikiSvc["WikiService"]
            SourceSvc["SourceService"]
            PageSvc["PageService"]
            ChatSvc["ChatService"]
            CostSvc["CostService"]
            IndexSvc["IndexService<br/>内存索引管理"]
        end
        
        subgraph "工作流引擎"
            WFEngine["WorkflowEngine<br/>状态机 + 任务队列"]
            IngestWF["IngestWorkflow<br/>Plan → Draft → Commit"]
            QueryWF["QueryWorkflow<br/>Retrieve → Synthesize → Archive"]
            LintWF["LintWorkflow<br/>Scan → Analyze → Report"]
        end
        
        subgraph "核心能力"
            LLMGateway["LLMGateway<br/>Anthropic SDK + 成本追踪"]
            TextExtract["TextExtractor<br/>PDF / Image / TXT / MD"]
            SchemaLoader["SchemaLoader<br/>读取 + 验证 Schema.md"]
            IntentRouter["IntentRouter<br/>Chat 意图识别 + 参数提取"]
        end
        
        subgraph "内存数据结构"
            MemIndex["MemoryIndex<br/>倒排索引 + 链接图 + 元数据缓存"]
        end
    end
    
    subgraph "数据层（纯文件系统）"
        WikiFS["wikis/{slug}/<br/>schema.md index.md log.md<br/>pages/ sources/ attachments/"]
        MetaDir[".wiki-meta/<br/>pending/ chat-history.yaml<br/>search-index.json"]
        CostLog["cost-log.jsonl"]
        Config["config.yaml"]
    end
    
    Anthropic["Anthropic API<br/>Claude 系列"]
    
    SPA --> Static
    SPA --> WikiAPI
    SPA --> ChatAPI
    SPA --> PageAPI
    SPA --> PendingAPI
    
    WikiAPI --> WikiSvc
    SourceAPI --> SourceSvc
    IngestAPI --> WFEngine
    ChatAPI --> ChatSvc
    QueryAPI --> WFEngine
    LintAPI --> WFEngine
    PendingAPI --> PageSvc
    PageAPI --> PageSvc
    CostAPI --> CostSvc
    
    WikiSvc --> WikiFS
    WikiSvc --> MetaDir
    SourceSvc --> WikiFS
    SourceSvc --> MetaDir
    PageSvc --> WikiFS
    PageSvc --> MetaDir
    PageSvc --> MemIndex
    ChatSvc --> IntentRouter
    ChatSvc --> WFEngine
    ChatSvc --> MetaDir
    CostSvc --> CostLog
    IndexSvc --> MemIndex
    IndexSvc --> WikiFS
    
    WFEngine --> IngestWF
    WFEngine --> QueryWF
    WFEngine --> LintWF
    
    IngestWF --> LLMGateway
    IngestWF --> TextExtract
    IngestWF --> SchemaLoader
    IngestWF --> WikiFS
    IngestWF --> MetaDir
    
    QueryWF --> LLMGateway
    QueryWF --> SchemaLoader
    QueryWF --> MemIndex
    
    LintWF --> LLMGateway
    LintWF --> SchemaLoader
    LintWF --> MemIndex
    LintWF --> WikiFS
    
    LLMGateway --> Anthropic
    LLMGateway --> CostSvc
    
    TextExtract --> WikiFS
    SchemaLoader --> WikiFS
```

### 3.2 模块职责

| 模块 | 职责 | 接口数量 | 依赖模块 |
|------|------|----------|----------|
| **WikiMgmt API + WikiService** | Wiki 的 CRUD 生命周期管理：创建（初始化目录结构和默认 Schema）、删除（级联清理）、列表、切换 | 4 | 文件系统（WikiFS + MetaDir） |
| **Source API + SourceService** | 原始文件的上传、存储、文本提取（PDF→text, Image→OCR）、元数据管理 | 5 | 文件系统（WikiFS + MetaDir）、TextExtractor |
| **Page API + PageService** | Wiki 页面的读取、用户编辑、保护状态管理、内部链接解析、内存索引维护 | 6 | 文件系统（WikiFS）、MemoryIndex |
| **Pending API + PageService** | 待确认变更的查询、审批、拒绝、编辑。核心安全阀 | 4 | 文件系统（MetaDir/pending/） |
| **Chat API + ChatService** | WebSocket 连接管理、对话历史持久化、意图路由、工作流触发 | 3 | 文件系统（MetaDir/chat-history.yaml）、IntentRouter、WorkflowEngine |
| **Cost API + CostService** | LLM 调用成本统计、月度预算追踪、超限告警 | 3 | 文件系统（cost-log.jsonl + config.yaml） |
| **IndexService + MemoryIndex** | 启动时扫描 wiki 目录构建内存索引；增量维护倒排索引和链接图；序列化/反序列化索引缓存 | 4 | 文件系统（WikiFS pages/、MetaDir/search-index.json） |
| **IngestWorkflow** | 多阶段编排：文本提取 → Schema 加载 → LLM Plan（确定影响页面）→ LLM Draft（生成内容）→ 创建待确认记录 | 2 | LLMGateway、TextExtractor、SchemaLoader、文件系统 |
| **QueryWorkflow** | 内存索引检索相关页面 → Schema 加载 → LLM 综合回答 → 可选归档 | 2 | LLMGateway、SchemaLoader、MemoryIndex |
| **LintWorkflow** | 按批次扫描页面 → LLM 分析矛盾/过时/孤立 → 生成健康报告 → 创建待确认修复 | 2 | LLMGateway、SchemaLoader、MemoryIndex、文件系统 |
| **LLMGateway** | 统一封装 Anthropic API 调用、流式输出适配、Token 计数、成本计算、退避重试 | 2 | Anthropic API、CostService |
| **TextExtractor** | PDF 文本提取、图片 OCR（Tesseract）、TXT/MD 直接读取 | 2 | 外部工具（pdfplumber, pytesseract） |
| **SchemaLoader** | 读取 wiki 目录的 Schema.md，验证格式，解析为结构化规则 | 2 | 文件系统（WikiFS） |
| **IntentRouter** | 解析 Chat 消息中的用户意图（ingest/query/lint/edit/switch_wiki/archive），提取参数 | 1 | LLMGateway（轻量调用） |

### 3.3 部署视图

**部署拓扑：**

```mermaid
graph TB
    subgraph "用户机器"
        Browser["浏览器<br/>Chrome/Firefox/Safari"]
        
        subgraph "Python 进程（直接运行）"
            AppPort[":8000 HTTP + WS"]
            FastAPI["FastAPI 应用<br/>Python 3.12"]
            StaticFiles["静态文件服务<br/>React 构建产物"]
        end
        
        subgraph "数据目录"
            DataDir["~/.llm-wiki/data/<br/>或 --data-dir 指定"]
            WikiDirs["wikis/<br/>各 wiki 目录"]
            Config["config.yaml<br/>API key / 预算配置"]
        end
    end
    
    AnthropicAPI["Anthropic API<br/>api.anthropic.com"]
    
    Browser -->|:8000| AppPort
    AppPort --> FastAPI
    AppPort --> StaticFiles
    FastAPI --> DataDir
    DataDir --> WikiDirs
    DataDir --> Config
    FastAPI --> AnthropicAPI
```

**节点清单：**

| 节点 | 类型 | 职责 | 资源需求 |
|------|------|------|----------|
| Python 进程 | 本地进程 | 运行 FastAPI + React 静态文件 | 2 CPU, 4GB RAM（LLM 调用为外部 API，本地仅需处理文本提取、文件 IO 和内存索引） |
| 数据目录 | 本地文件系统 | 存储所有 wiki 的 markdown 文件、source 文件、附件、元数据、索引缓存 | 按需增长，建议初始 10GB |

**通信协议：**

| 通信方 | 协议 | 说明 |
|--------|------|------|
| 浏览器 ↔ 应用 | HTTP/1.1 + WebSocket | REST API 用 HTTP，Chat 实时通信用 WebSocket |
| 应用 ↔ 文件系统 | POSIX 文件 IO | 直接读写 markdown 文件、YAML 元数据、JSON 索引 |
| 应用 ↔ Anthropic API | HTTPS (REST) | 流式输出使用 SSE 协议 |

**启动方式：**

```bash
# 安装
pip install llm-wiki

# 启动（使用默认数据目录 ~/.llm-wiki/data/）
llm-wiki

# 或指定数据目录
llm-wiki --data-dir /path/to/data

# 开发模式
llm-wiki --dev --reload

# 指定端口
llm-wiki --port 8080
```

**环境变量：**

| 变量 | 说明 | 必需 |
|------|------|------|
| `ANTHROPIC_API_KEY` | Anthropic API 密钥 | 是 |
| `LLM_WIKI_DATA_DIR` | 数据目录路径（覆盖默认） | 否 |
| `LLM_WIKI_PORT` | 服务端口（默认 8000） | 否 |
| `LLM_WIKI_HOST` | 绑定地址（默认 127.0.0.1） | 否 |

**Wiki 目录结构（运行时）：**

```
{data-dir}/
├── config.yaml              # 全局配置（API key 通过 env var，此处存预算、模型选择等）
├── cost-log.jsonl           # 成本日志（追加写入）
└── wikis/
    ├── ai-research/
    │   ├── schema.md        # 该 wiki 的 Schema.md（LLM 类型系统）
    │   ├── index.md         # 内容目录（LLM 维护）
    │   ├── log.md           # 操作日志（LLM 维护）
    │   ├── sources/         # 原始来源文件（LLM 只读）
    │   │   └── {source-id}-paper-transformers.pdf
    │   ├── pages/           # LLM 生成的 wiki 页面
    │   │   ├── entities/    # 实体页
    │   │   ├── concepts/    # 概念页
    │   │   └── syntheses/   # 综合页
    │   ├── attachments/     # 图片等非文本附件
    │   │   └── {source-id}-figure-1.png
    │   └── .wiki-meta/      # 系统内部数据（用户通常不直接操作）
    │       ├── pending/     # 待确认变更（YAML 文件）
    │       │   └── {pending-id}.yaml
    │       ├── chat-history.yaml
    │       └── search-index.json  # 搜索索引缓存（可重建）
    └── personal-health/
        └── ...
```

### 3.4 数据流

| 数据类型 | 起点 | 流转路径 | 终点 | 转换/处理点 | 持久化位置 |
|----------|------|----------|------|-------------|-----------|
| **Source 文件** | 用户上传 | 浏览器 → Source API → 文件系统 | `wikis/{slug}/sources/` | 文本提取（PDF→text, Image→OCR），提取文本写入 `.wiki-meta/extracted/{source-id}.txt` | 文件系统（原始文件 + 提取文本缓存） |
| **Ingest 变更** | Source 提取文本 | TextExtractor → IngestWorkflow → LLMGateway → 待确认记录 | `.wiki-meta/pending/{id}.yaml` | LLM Plan 阶段分析影响面；Draft 阶段生成 diff | 文件系统（YAML 文件） |
| **已发布页面** | 用户审批 | Pending API → PageService → 文件系统 | `wikis/{slug}/pages/` | diff 应用到 markdown 文件；更新 MemoryIndex；更新 index.md + log.md | 文件系统（markdown）+ 内存索引 |
| **Query 回答** | 用户提问 | Chat API → QueryWorkflow → MemoryIndex → LLMGateway | Chat 消息流 | 内存索引检索相关页面 → LLM 综合 → 可选归档为新页面 | 文件系统（chat-history.yaml）+ 可选文件系统（归档页面） |
| **Lint 报告** | 触发指令 | LintWorkflow → MemoryIndex 扫描 → LLMGateway | `.wiki-meta/pending/{id}.yaml` | 分批扫描页面 → LLM 分析 → 生成修复 diff | 文件系统（YAML 文件） |
| **成本日志** | LLM 调用 | LLMGateway → CostService | `cost-log.jsonl` | 计算 token 数 × 单价 | 文件系统（JSONL） |
| **Index/Log** | 工作流完成 | Ingest/Query/Lint Workflow → PageService | `index.md` / `log.md` | 工作流自动追加/更新 | 文件系统 |
| **内存索引** | 系统启动 | IndexService 扫描 `pages/` 目录 | MemoryIndex（运行时内存） | 分词 → 倒排索引；解析链接 → 链接图 | 文件系统（search-index.json 缓存，可重建） |

### 3.5 质量属性架构机制

| 质量属性 | 指标 | 架构机制 | 验证方式 |
|----------|------|----------|----------|
| **可用性** | 页面加载 < 2s，Chat 首 token < 3s | ① 页面内容从文件系统直接读取（非数据库查询）；② 内存索引避免文件遍历；③ LLM 流式输出（SSE），首 token 不等待完整回答；④ 前端页面级缓存（React Query/SWR） | 压测：100 并发页面请求，p99 < 2s；监控 Chat 首 token 延迟 |
| **可扩展性** | 10,000+ 页面不 degrading | ① 目录按页面类型分层（`entities/`, `concepts/`, `syntheses/`），避免单目录文件数过多；② 内存倒排索引查询复杂度 O(1)（字典查找）；③ Lint 按批次执行（每批 ≤50 页），避免单次 LLM 上下文超限；④ Query 时内存索引只返回 top-K 相关页面；⑤ 索引可序列化到 JSON 加速重启 | 构造 10,000 页面的测试 wiki：页面列表加载 p99 < 500ms，关键词搜索 p99 < 100ms，索引重建 < 3s |
| **数据持久性** | 零数据丢失 | ① 每个 wiki 目录自动初始化为 git 仓库，关键操作后自动 commit；② 文件系统直接持久化，无数据库事务风险；③ 待确认状态持久化为 YAML 文件，浏览器崩溃可恢复；④ 内存索引可重建，不依赖索引文件 | 模拟断电/崩溃后数据完整性检查；验证 git 历史可回滚 |
| **一致性** | Lint 矛盾检测触发率 > 90% | ① 来源锚定：每个 wiki 页面 frontmatter 必须声明 `source_refs`；② Ingest 时 LLM 被明确要求检查与已有页面的矛盾；③ Lint 专项扫描矛盾对；④ 页面保护/锁定状态阻止 LLM 直接覆盖已验证内容 | 人工注入矛盾内容，运行 Lint，统计检测率 |
| **可观测性** | 所有 LLM 调用有日志 | ① `cost-log.jsonl` 记录每次调用的 model/tokens_input/tokens_output/cost_usd/latency_ms；② 工作流引擎记录每个阶段的耗时和状态；③ `log.md` 记录用户可见的操作历史 | 审计日志文件验证覆盖率；检查 log.md 完整性 |
| **可移植性** | 纯 markdown，无专有格式 | ① wiki 目录就是纯文件系统，可直接复制、压缩、git clone；② 页面使用标准 frontmatter（YAML）；③ 内存索引可从文件系统完全重建；④ 无数据库依赖，无需导出/导入 | 导出 wiki 目录，验证在 Obsidian/VS Code 中可正常浏览 |

---

## 4. 核心场景实现

### 4.1 场景：Source Ingest（P0-2）

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant SourceAPI
    participant TextExtractor
    participant IngestWorkflow
    participant SchemaLoader
    participant LLMGateway
    participant Anthropic
    participant WikiFS
    participant MetaDir

    User->>Browser: 上传 PDF 文件
    Browser->>SourceAPI: POST /api/wikis/{id}/sources (multipart)
    SourceAPI->>WikiFS: 保存文件到 sources/
    SourceAPI->>MetaDir: 创建 source 元数据记录（YAML）
    SourceAPI-->>Browser: {source_id, status: 'uploaded'}
    
    User->>Browser: 点击"开始 Ingest"
    Browser->>IngestWorkflow: POST /api/wikis/{id}/ingest {source_id}
    
    IngestWorkflow->>TextExtractor: 提取 PDF 文本
    TextExtractor->>MetaDir: 保存提取文本到 .wiki-meta/extracted/
    TextExtractor-->>IngestWorkflow: extracted_text
    
    IngestWorkflow->>SchemaLoader: 读取 schema.md
    SchemaLoader-->>IngestWorkflow: schema_rules
    
    IngestWorkflow->>WikiFS: 读取当前 wiki 的 index.md + 相关页面
    WikiFS-->>IngestWorkflow: existing_pages[]
    
    IngestWorkflow->>LLMGateway: **Phase 1: Plan**<br/>system: schema.md<br/>user: source_text + existing_pages_summary
    LLMGateway->>Anthropic: API call
    Anthropic-->>LLMGateway: 影响分析：需创建/更新的页面清单
    LLMGateway-->>IngestWorkflow: plan_result
    
    loop 对每个受影响页面
        IngestWorkflow->>LLMGateway: **Phase 2: Draft**<br/>生成页面内容 diff
        LLMGateway->>Anthropic: API call
        Anthropic-->>LLMGateway: 页面内容（markdown + frontmatter）
        LLMGateway-->>IngestWorkflow: draft_content
    end
    
    IngestWorkflow->>MetaDir: 创建 .wiki-meta/pending/{id}.yaml
    IngestWorkflow-->>Browser: {job_id, status: 'pending_review'}
    
    Browser-->>User: 显示待确认 diff 列表
    
    User->>Browser: Review 并确认变更
    Browser->>PendingAPI: POST /pending/{id}/approve
    PendingAPI->>WikiFS: 应用 diff 到 pages/
    PendingAPI->>WikiFS: 更新 index.md + log.md
    PendingAPI->>MetaDir: 删除 pending/{id}.yaml，记录审批日志
    PendingAPI-->>Browser: {status: 'committed'}
    Browser-->>User: Ingest 完成
```

### 4.2 场景：基于 Wiki 的 Query（P0-5）

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant ChatAPI
    participant QueryWorkflow
    participant MemoryIndex
    participant LLMGateway
    participant Anthropic

    User->>Browser: 提问"Transformer 和 RNN 的核心区别是什么？"
    Browser->>ChatAPI: WS send {type: 'message', content: '...'}
    
    ChatAPI->>QueryWorkflow: 启动 Query 工作流
    
    QueryWorkflow->>MemoryIndex: 搜索 "Transformer RNN 区别"
    MemoryIndex-->>QueryWorkflow: [entities/Transformer.md, concepts/RNN.md, ...]
    
    QueryWorkflow->>WikiFS: 读取相关页面的完整内容
    WikiFS-->>QueryWorkflow: page_contents
    
    QueryWorkflow->>LLMGateway: **Synthesize**<br/>system: schema.md + "基于以下 wiki 页面回答"<br/>user: question + page_contents
    LLMGateway->>Anthropic: API call (streaming)
    
    loop 流式输出
        Anthropic-->>LLMGateway: token chunk
        LLMGateway-->>ChatAPI: chunk
        ChatAPI-->>Browser: WS message {type: 'chunk', content: '...'}
        Browser-->>User: 逐字显示回答
    end
    
    LLMGateway-->>QueryWorkflow: full_answer
    QueryWorkflow->>MetaDir: 保存到 chat-history.yaml
    
    User->>Browser: 点击"归档到 Wiki"
    Browser->>ChatAPI: WS send {type: 'archive', answer_id: '...'}
    ChatAPI->>QueryWorkflow: 创建待确认归档
    QueryWorkflow->>MetaDir: 创建 .wiki-meta/pending/{id}.yaml（type: 'create'）
    QueryWorkflow-->>Browser: {pending_id, diff_preview}
    
    User->>Browser: 编辑并确认归档
    Browser->>ChatAPI: POST /pending/{id}/approve
    ChatAPI->>WikiFS: 创建新 wiki 页面
    ChatAPI->>MemoryIndex: 增量更新索引
```

### 4.3 场景：自动维护 Lint（P0-6）

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant LintAPI
    participant LintWorkflow
    participant MemoryIndex
    participant LLMGateway
    participant Anthropic
    participant WikiFS
    participant MetaDir

    User->>Browser: 点击"运行 Lint"
    Browser->>LintAPI: POST /api/wikis/{id}/lint
    LintAPI->>LintWorkflow: 启动 Lint 工作流
    
    LintWorkflow->>MemoryIndex: 获取所有页面列表
    MemoryIndex-->>LintWorkflow: pages[]
    
    loop 按批次（每批 ≤50 页）
        LintWorkflow->>WikiFS: 读取批次页面内容
        WikiFS-->>LintWorkflow: batch_pages[]
        
        LintWorkflow->>LLMGateway: **Analyze**<br/>system: schema.md + lint_rules<br/>user: batch_pages
        LLMGateway->>Anthropic: API call
        Anthropic-->>LLMGateway: 矛盾/过时/孤立/缺失报告
        LLMGateway-->>LintWorkflow: issues[]
    end
    
    loop 对每个可修复问题
        LintWorkflow->>LLMGateway: **Propose Fix**<br/>生成修复 diff
        LLMGateway->>Anthropic: API call
        Anthropic-->>LLMGateway: fix_diff
        LLMGateway-->>LintWorkflow: fix_diff
        LintWorkflow->>MetaDir: 创建 .wiki-meta/pending/{id}.yaml
    end
    
    LintWorkflow->>MetaDir: 创建 lint-report.yaml
    LintWorkflow-->>Browser: {report_id, issue_count, pending_count}
    Browser-->>User: 显示健康报告
    
    User->>Browser: Review 并确认修复
    Browser->>LintAPI: POST /pending/{id}/approve
    LintAPI->>WikiFS: 应用修复 diff
    LintAPI->>MemoryIndex: 增量更新索引
    LintAPI->>WikiFS: 更新 log.md
```

---

## 5. 需求-架构映射

| 需求编号 | 需求描述 | 架构实现 | 验证方式 |
|----------|----------|----------|----------|
| P0-1 | 多 Wiki 管理（Web CRUD） | WikiMgmt API + WikiService：创建时初始化目录结构和默认 Schema.md；删除时移入回收站保留 30 天 | 验收用例 TC-01 |
| P0-2 | Source Ingest + 待确认状态 | IngestWorkflow 三阶段编排（Plan→Draft→Commit to pending）；Pending API 支持 review/approve/reject/edit；待确认持久化为 `.wiki-meta/pending/*.yaml` | 验收用例 TC-02 |
| P0-3 | 全局 AI Chat | Chat API（WebSocket）+ ChatService + IntentRouter：识别 6 种预设意图；对话历史持久化到 `.wiki-meta/chat-history.yaml`；切换 wiki 时更新当前 wiki 上下文 | 验收用例 TC-03 |
| P0-4 | Wiki 页面浏览 | Page API + PageService：从文件系统读取 markdown，解析 frontmatter 和内部链接，返回结构化数据供前端渲染 | 验收用例 TC-04 |
| P0-5 | 基于 Wiki 的 Query | QueryWorkflow：MemoryIndex 检索相关页面 → LLM 综合回答 → 可选归档。内存索引无结果时提示回退到 source 检索 | 验收用例 TC-05 |
| P0-6 | 自动维护 Lint | LintWorkflow：分批扫描页面 → LLM 分析 → 生成待确认修复。支持手动触发和定时任务（APScheduler） | 验收用例 TC-06 |
| P0-7 | 用户直接编辑 + 保护状态 | Page API PUT 接口：保存后自动设置 `page.status='protected'`（写入 frontmatter）；Ingest/Lint 时 protected 页面只读，LLM 生成变更建议而非直接修改 | 验收用例 TC-07 |
| P1-1 | Schema.md 编辑 | SchemaLoader 实时读取 wiki/schema.md；Schema 变更后立即生效（下次 LLM 调用即加载新 Schema）；提供 Schema 格式校验 | 验收用例 TC-08 |
| P1-2 | Source 管理 | Source API：列出 sources（含处理状态）；删除时分析受影响页面（通过 source_refs 关联），生成影响报告 | 验收用例 TC-09 |
| P1-3 | Graph 可视化 | PageService 提供页面关联图 API（从内存索引的 link_graph 获取）；前端 Cytoscape.js 渲染交互式网络图 | 验收用例 TC-10 |
| P1-4 | 对话归档 | QueryWorkflow 支持归档模式：创建 `.wiki-meta/pending/{id}.yaml`（type='create'），用户编辑确认后发布 | 验收用例 TC-11 |
| P1-5 | 页面锁定 | Page API：用户可设置 `page.status='locked'`（写入 frontmatter）；locked 与 protected 行为一致（LLM 只读） | 验收用例 TC-12 |
| P1-6 | Wiki 级搜索 | MemoryIndex：内存倒排索引支持关键词搜索 + 高亮 + 相关性排序（TF-IDF） | 验收用例 TC-13 |
| P1-7 | 首次使用引导 | 前端 Onboarding 组件：检测 wiki 数量为 0 时显示引导流程；后端提供默认 Schema 模板 | 验收用例 TC-14 |
| P1-8 | 导入现有 Markdown | Source API：扫描本地文件夹，将 markdown 作为 source 触发 Ingest 或直接作为 wiki 页面导入 | 验收用例 TC-15 |
| P1-9 | 成本预算与告警 | CostService：读取 `cost-log.jsonl` 月度累加；达到 80% 黄灯告警、100% 红灯暂停非必要 LLM 调用 | 验收用例 TC-16 |
| P2-1 | Index 与 Log 自动维护 | Ingest/Lint/Query Workflow 完成后自动调用 PageService 更新 `index.md` 和追加 `log.md` | 验收用例 TC-17 |
| P2-2 | Wiki 导出/导入 | WikiService：导出时打包为 zip（含 sources/pages/schema）；导入时解压到 wikis/ 目录并重建内存索引 | 验收用例 TC-18 |
| P2-3 | Web Clipper | 浏览器插件（后续扩展）：调用 Source API 将网页 markdown 发送到指定 wiki | 验收用例 TC-19 |
| P2-4 | 多用户只读查看 | FastAPI 静态文件服务可直接暴露 wiki 目录为只读；编辑操作暂不支持多人并发 | 验收用例 TC-20 |

---

## 6. 隐藏设计（未在需求中显式声明但对系统成功至关重要）

### 6.1 人机交互模型

系统的核心交互范式是 **"策展人-维护者"三元关系**：

```
        用户（策展人）
           /    \
          /      \
         /   裁决 \
        /     审查  \
       v             v
   Sources  ←──→  LLM（维护者）
   （原料）   编译   （变更建议）
       \             /
        \    写入   /
         \   审批  /
          v       v
         Wiki（产物）
```

- **用户 → Sources**：人类负责策展（上传、筛选、标记）
- **Sources → LLM**：LLM 读取原料，生成变更建议
- **LLM → 待确认状态**：所有写操作必须先经过人类裁决
- **用户 → Wiki**：人类可直接编辑产物（编辑后自动进入保护状态）
- **Wiki → LLM**：LLM 读取产物进行综合和 Lint

这个模型的关键约束：**LLM 永不直接写 Wiki**。所有写操作必须经过待确认状态的"阀门"。

### 6.2 状态机/生命周期

**待确认变更（PendingChange）状态机：**

```mermaid
stateDiagram-v2
    [*] --> pending: LLM 生成变更，写入 .wiki-meta/pending/{id}.yaml
    pending --> approved: 用户确认
    pending --> rejected: 用户拒绝（YAML 文件移入 rejected/ 子目录）
    pending --> edited: 用户编辑后确认
    approved --> committed: 应用到文件系统，删除 pending YAML
    edited --> committed: 应用到文件系统，删除 pending YAML
    committed --> [*]
    rejected --> [*]
```

**Wiki 页面（Page）状态机：**

页面状态存储在 markdown frontmatter 的 `status` 字段中：

```mermaid
stateDiagram-v2
    [*] --> normal: LLM 创建
    normal --> protected: 用户编辑
    normal --> locked: 用户手动锁定
    protected --> normal: 用户解除保护
    locked --> normal: 用户解锁
    protected --> locked: 用户锁定
    normal --> pending_delete: Lint 建议删除
    pending_delete --> normal: 用户拒绝删除
    pending_delete --> [*]: 用户确认删除
```

**Source 生命周期：**

```
uploaded → extracting → extracted → ingesting → pending_review → committed → archived
                ↓              ↓            ↓              ↓
             failed        failed        failed         rejected
```

### 6.3 上下文重建机制

系统无 LLM 长期记忆。每次 LLM 调用前，系统从当前 wiki 的持久化状态**实时重建上下文**：

1. **Schema 上下文**：读取 `schema.md`，作为 system prompt 注入
2. **路由上下文**：读取 `index.md`，让 LLM 了解 wiki 的整体结构
3. **操作上下文**：读取 `log.md` 最近 N 条记录，让 LLM 了解"最近发生了什么"
4. **任务上下文**：根据当前工作流，加载相关页面的完整内容

**上下文重建的触发时机：**

| 工作流 | 重建内容 | 来源 |
|--------|----------|------|
| Ingest | Schema + index.md + 相关页面摘要 | 文件系统 |
| Query | Schema + index.md + MemoryIndex 检索结果 | 文件系统 + 内存索引 |
| Lint | Schema + index.md + 批次页面内容 | 文件系统 |
| Chat | Schema + 当前对话历史 | 文件系统 + chat-history.yaml |

这个设计的好处：**Wiki 目录就是 LLM 的"持久化内存"**。系统重启后，LLM 不会丢失任何上下文——它从 wiki 文件中重新加载一切。

### 6.4 隐私与安全

**信任边界：**

```mermaid
graph TB
    subgraph "可信区（用户本地）"
        App["llm-wiki Python 进程"]
        Data["{data-dir}/ 目录"]
    end
    
    subgraph "半可信区（网络传输）"
        TLS["TLS 1.3 加密通道"]
    end
    
    subgraph "外部不可控区"
        Anthropic["Anthropic API"]
    end
    
    App -->|文件 IO| Data
    App -->|HTTPS| TLS
    TLS --> Anthropic
```

**威胁模型（STRIDE）：**

| 威胁 | 风险等级 | 缓解措施 |
|------|----------|----------|
| **欺骗（Spoofing）** | 低 | Self-hosted，无多用户认证；Anthropic API key 通过环境变量注入，不暴露在代码或配置文件中 |
| **篡改（Tampering）** | 中 | 待确认状态防止 LLM 幻觉篡改；git 版本控制可审计和回滚；文件系统直接写入，无中间缓存 |
| **否认（Repudiation）** | 低 | `log.md` 和 `cost-log.jsonl` 记录所有操作；git commit 记录变更作者（区分 `[llm-wiki]` 和用户） |
| **信息泄露（Information Disclosure）** | 中 | 数据本地存储不上云；Anthropic API 调用通过 TLS；默认绑定 127.0.0.1（仅本机访问）；如需局域网访问可配置 `--host 0.0.0.0` |
| **拒绝服务（DoS）** | 低 | 成本预算上限防止 API 费用失控；超大文件上传限制（50MB）；API rate limit 自动退避 |
| **权限提升（Elevation of Privilege）** | 低 | 无多用户体系，单用户即管理员；文件系统权限通过操作系统用户控制 |

**认证鉴权设计：**

- **身份认证**：无（self-hosted 单用户，部署即拥有）
- **权限模型**：无 RBAC/ABAC，单用户拥有全部权限
- **会话管理**：无（浏览器本地存储 session_id，无登录态）
- **API Key 管理**：Anthropic API key 通过环境变量 `ANTHROPIC_API_KEY` 注入，不存储在文件系统中

**数据安全：**

- **传输中加密**：Anthropic API 调用强制 HTTPS；前端与后端通信默认 HTTP（localhost 场景），如需公网暴露建议加反向代理 + TLS
- **静态加密**：无额外加密（self-hosted 个人设备场景）；如需可扩展 LUKS/BitLocker 全盘加密
- **敏感内容**：用户上传的 source 文件可能包含敏感信息——系统不自动脱敏，由用户自行策展

**接口暴露面：**

| 接口 | 访问控制 | 输入校验 |
|------|----------|----------|
| REST API (`/api/*`) | 默认 localhost 访问 | Pydantic 模型校验；文件类型白名单（pdf/md/txt/png/jpg）；文件大小限制 50MB |
| WebSocket (`/ws/chat`) | 默认 localhost 访问 | 消息格式 JSON Schema 校验；消息长度限制 |
| 静态文件 (`/`) | 默认 localhost 访问 | 路径遍历防护（不暴露 `../` 路径） |

**审计日志：**

| 操作类型 | 记录位置 | 保留策略 |
|----------|----------|----------|
| LLM 调用 | `cost-log.jsonl` | 永久保留 |
| Wiki 变更 | `log.md` + git history | log.md 自动轮转（保留最近 1000 条）；git 永久保留 |
| 用户操作 | `log.md` | 同上 |
| 待确认审批 | `.wiki-meta/pending/*.yaml` | 已解决的移入 `.wiki-meta/pending/archived/` |

### 6.5 成本与配额

**成本控制架构：**

```mermaid
graph LR
    LLMGateway["LLMGateway"] --> CostCheck{"月度预算<br/>检查"}
    CostCheck -->|未超限| Anthropic["Anthropic API"]
    CostCheck -->|超限| Block["拒绝非必要调用<br/>返回 429"]
    Anthropic --> CostLog["cost-log.jsonl"]
    CostLog --> Dashboard["成本仪表盘"]
```

**预算超限时的降级策略：**

| 预算使用率 | 行为 |
|------------|------|
| < 80% | 正常运行 |
| 80%-100% | Web 界面黄色告警；用户仍可手动触发所有操作 |
| ≥ 100% | 红色告警；**自动暂停**：Lint（自动/手动）、批量 Ingest；**仍允许**：单次 Ingest、Query、Chat |
| ≥ 120% | 严格限制：仅允许 Query 和 Chat；所有写操作（Ingest、Lint、归档）暂停 |

**成本优化机制：**

- 增量更新：Ingest 时只重新处理受影响的页面，而非全 wiki
- 批量模式：攒多个 source 后一次性 Ingest，减少重复 Schema 上下文
- 模型分级：Ingest Plan 阶段使用轻量模型（Claude Haiku），Draft 阶段使用主力模型（Claude Sonnet）
- 缓存：source 提取的文本缓存到 `.wiki-meta/extracted/`，避免重复 OCR

### 6.6 降级与容错

| 故障场景 | 检测方式 | 系统行为 | 用户感知 |
|----------|----------|----------|----------|
| Anthropic API 失败 | HTTP 非 2xx | 指数退避重试（最多 3 次）；记录到 log.md；返回失败状态 | "API 暂时不可用，正在重试..." |
| Anthropic API 429 | HTTP 429 | 指数退避（1s → 2s → 4s）；显示"API 限流" | "API 限流，正在重试..." |
| Anthropic API 完全不可用（网络中断/无 API Key） | 连接超时或认证失败 | Ingest/Lint 任务标记为 `failed` 并持久化，用户可稍后重试；Query/Chat 返回本地搜索结果（内存索引关键词匹配）+ 提示"LLM 服务暂不可用，以下为本地搜索结果" | "无法连接到 AI 服务，正在展示本地搜索结果..." |
| 文本提取失败 | OCR 异常 | 标记 source 状态为 failed；用户可重试 | "文件解析失败，请检查文件格式" |
| 内存索引损坏/过时 | 启动时检查 | 检测索引文件时间戳 vs 最新页面文件：如过时则重建 | 启动时显示"正在重建索引..."（1-3 秒） |
| 磁盘空间不足 | os.statvfs | 上传前检查；空间不足时拒绝上传并告警 | "磁盘空间不足，请清理后重试" |
| LLM 输出格式异常 | JSON/YAML 解析失败 | 重试一次（temperature=0.1）；仍失败则标记 job 失败 | "LLM 返回异常，已记录，请重试" |
| 进程崩溃 | 无 | 数据已在文件系统，重启后自动恢复。内存索引重建 | 重启后等待索引重建完成 |

### 6.7 数据生命周期

**自动维护策略：**

| 数据类型 | 保留策略 | 清理时机 |
|----------|----------|----------|
| `log.md` | 保留最近 1000 条记录 | 超过时自动归档到 `log-archive/{year}-{month}.md` |
| `cost-log.jsonl` | 永久保留 | 无自动清理；用户可手动归档 |
| `pending/`（已解决） | 移入 `pending/archived/` 保留 90 天 | 90 天后删除 |
| Source 提取文本缓存 | 与 source 生命周期绑定 | source 删除时清理 `.wiki-meta/extracted/` |
| 已删除 wiki | 移入 `{data-dir}/trash/` 保留 30 天 | 30 天后彻底删除 |
| git 历史 | 永久保留 | 无自动清理；用户可手动压缩 |
| `search-index.json` | 可重建，不关键 | 索引损坏/过时时自动重建 |

### 6.8 可观测性

**指标收集：**

| 指标类型 | 指标名 | 收集方式 | 告警阈值 |
|----------|--------|----------|----------|
| 性能 | API 响应时间 | FastAPI 中间件记录 | p99 > 2s |
| 性能 | LLM 首 token 延迟 | LLMGateway 记录 | > 5s |
| 成本 | 月度 API 费用 | CostService 读取 cost-log.jsonl 累加 | > 预算 80% |
| 质量 | Ingest 成功率 | 统计 sources 元数据状态 | < 95% |
| 质量 | 待确认积压数 | 统计 `.wiki-meta/pending/` 文件数 | > 50 条 |
| 健康 | 磁盘使用率 | os.statvfs | > 85% |
| 健康 | 活跃 wiki 数 | 统计 `wikis/` 目录 | 仅用于仪表盘 |

**Web 界面仪表盘：**

- 成本概览：本月累计费用、token 消耗趋势、各 wiki 费用占比
- 系统健康：最近 24h API 错误率、平均响应时间、待确认变更数
- Wiki 统计：页面数、source 数、最近活动

---

## 7. 技术选型

| 层次 | 选型 | 版本 | 选型理由 |
|------|------|------|----------|
| **后端语言/框架** | Python + FastAPI | 3.12+ / 0.110+ | Anthropic SDK 最成熟；FastAPI 原生 async + WebSocket 支持；Python 文本处理生态最强 |
| **前端框架** | React + TypeScript + Vite | 18+ / 5.0+ | 组件化适合双模态 UI；TypeScript 保证类型安全；Vite 构建快 |
| **数据存储** | 纯文件系统 + 内存索引 | 无额外依赖 | 零配置、无数据库进程、最符合"wiki is just a directory"理念；可移植性最强 |
| **元数据格式** | YAML + JSON | 标准库 | 人类可读、可编辑；Python 标准库支持 |
| **日志格式** | JSONL | 标准库 | 追加友好、每行独立可解析、支持流式处理 |
| **LLM SDK** | anthropic-python | 0.30+ | 官方 SDK，流式输出支持完善 |
| **PDF 提取** | pdfplumber + PyMuPDF | 最新 | pdfplumber 表格提取好；PyMuPDF 速度快，互补使用 |
| **图片 OCR** | pytesseract + Pillow | 最新 | Tesseract 开源免费，支持多语言 |
| **Markdown 渲染** | react-markdown + remark-gfm | 最新 | React 生态标准方案，支持 GFM |
| **Graph 可视化** | Cytoscape.js | 最新 | 性能优秀，支持 10,000+ 节点，交互丰富 |
| **工作流调度** | APScheduler | 最新 | 轻量定时任务（Lint 自动触发）；self-hosted 无需 Celery/RabbitMQ |
| **部署** | Python 直接运行 | 无容器 | `pip install` 后直接运行，零容器负担 |
| **版本控制** | Git (Python gitpython) | 最新 | 每个 wiki 自动初始化为 git 仓库 |
| **全文搜索** | 内存倒排索引（自研） | 内建 | 启动时从文件构建，TF-IDF 排序；无外部依赖 |

---

## 8. 风险清单

| 风险 | 影响需求 | 应对方案 | 风险等级 |
|------|----------|----------|----------|
| **重启时索引重建时间** | QA-2 可扩展性 | ① 索引序列化到 `.wiki-meta/search-index.json` 加速启动；② 10,000 页面实测重建 < 3 秒；③ 增量更新避免频繁全量重建 | 低 |
| **LLM 上下文超限（10万+ 页面）** | P0-5 Query, P0-6 Lint | ① Query 时内存索引只返回 top-10 相关页面；② Lint 按批次（≤50 页）执行；③ Schema.md 定义"核心页面"常驻上下文 | 中 |
| **前端 bundle 过大** | QA-1 可用性 | ① Vite 代码分割（React.lazy）；② Cytoscape.js 按需加载；③ 首屏仅加载 Wiki 浏览器，Chat 组件懒加载 | 低 |
| **Anthropic API 价格变动** | P1-9 成本预算 | CostService 支持配置单价；价格变动时用户更新环境变量即可 | 低 |
| **Tesseract OCR 中文识别率低** | P0-2 Source Ingest | ① 安装中文语言包；② 图片 source 的 OCR 结果标记置信度；③ 低置信度时提示用户校对 | 中 |
| **git 仓库膨胀** | QA-3 数据持久性 | ① 自动 commit 使用 `--amend` 策略（LLM 变更合并为一个 commit）；② 提供 `git gc` 一键压缩；③ 附件（大图片）使用 Git LFS（可选） | 低 |
| **Schema.md 格式漂移** | P1-1, R-5 | SchemaLoader 严格解析，格式错误时拒绝加载并提供默认模板；Lint 包含 Schema 合规检查 | 低 |
| **多进程并发写入** | 数据一致性 | 单进程 FastAPI（无多 worker），文件写操作通过 asyncio 锁串行化。self-hosted 单用户场景无并发冲突 | 低 |
| **工作流中断丢失** | P0-2, P0-6 | 每个 WorkflowStep 完成后 checkpoint 到 `.wiki-meta/jobs/{job_id}.yaml`；重启后读取 checkpoint 从中断点继续，而非从头再来 | 低 |
| **内存索引膨胀** | QA-2 | 10,000 页面索引约 50-100MB 内存；单进程无内存泄漏风险；索引可序列化到 JSON 释放内存 | 低 |

---

## 9. 需求覆盖度检查

| 需求类型 | 总数 | 已覆盖 | 覆盖率 |
|----------|------|--------|--------|
| P0 | 7 | 7 | 100% |
| P1 | 9 | 9 | 100% |
| P2 | 4 | 4 | 100% |

> 全部 P0/P1/P2 需求均已映射到具体架构实现。详见 §5 需求-架构映射表。

---

## 10. 开发指导（供开发人员直接使用）

### 10.1 接口契约

#### 10.1.1 Wiki 管理

```
POST /api/wikis
  输入：
    - name: string — Wiki 名称（必填，2-50 字符）
    - template?: 'default' | 'research' | 'empty' — 初始模板（默认 'default'）
  输出：
    - { id: string, name: string, slug: string, base_path: string, created_at: string }
  异常：
    - WikiNameExists: 名称已存在（HTTP 409）
    - InvalidName: 名称格式非法（HTTP 400）

GET /api/wikis
  输出：
    - [{ id, name, slug, page_count, source_count, last_activity, created_at }]

    实现说明：page_count 和 source_count 从内存索引实时统计，
    last_activity 从 log.md 最后一条记录获取

GET /api/wikis/{wiki_id}
  输出：
    - { id, name, slug, base_path, page_count, source_count, last_activity, created_at }
  异常：WikiNotFound（HTTP 404）

DELETE /api/wikis/{wiki_id}
  行为：移入 {data-dir}/trash/{wiki-slug}-{timestamp}/，保留 30 天
  异常：WikiNotFound（HTTP 404）

POST /api/wikis/{wiki_id}/recover
  行为：从 trash/ 恢复 wiki 到 wikis/

GET /api/wikis/health
  输出：
    - { status: 'ok', wiki_count: number, index_ready: boolean, version: string, disk_free_gb: number }
  说明：用于进程健康检查和启动就绪探测

GET /api/wikis/{wiki_id}/export
  输出：ZIP 文件流（Content-Type: application/zip）
  说明：将整个 wiki 目录打包导出，文件名 {wiki_id}.zip
```

#### 10.1.2 Source 管理

```
POST /api/wikis/{wiki_id}/sources
  输入：multipart/form-data
    - file: File — 支持 pdf, md, txt, png, jpg（最大 50MB）
  输出：
    - { id, filename, status: 'uploaded', size, content_type, created_at }
  异常：
    - FileTooLarge: > 50MB（HTTP 413）
    - UnsupportedType: 非白名单类型（HTTP 415）

GET /api/wikis/{wiki_id}/sources
  输出：
    - [{ id, filename, size, extract_status, ingest_status, created_at }]
    
    实现说明：从 `.wiki-meta/source-registry.yaml` 读取，
    该文件在 source 上传时自动维护

GET /api/wikis/{wiki_id}/sources/{source_id}/impact
  行为：预检删除影响，分析 source_refs 关联的页面
  输出：
    - { source_id, pages_to_delete: string[], pages_to_update: string[],
        orphaned_pages: string[], total_affected: number }
  说明：前端应先展示影响报告，用户确认后再调用 DELETE

DELETE /api/wikis/{wiki_id}/sources/{source_id}
  查询参数：
    - confirm: boolean — 确认执行删除（默认 false）
  行为：
    1. 删除 sources/ 中的文件
    2. 删除 .wiki-meta/extracted/ 中的提取文本缓存
    3. 从 source-registry.yaml 中移除记录
  输出：
    - { status: 'deleted', source_id, filename }
```

#### 10.1.3 Ingest 工作流

```
POST /api/wikis/{wiki_id}/ingest
  输入：
    - source_ids: string[] — 要 Ingest 的 source ID 列表（支持批量）
  输出：
    - { job_id: string, status: 'planning', source_count, estimated_pages }
  异常：
    - SourceNotFound（HTTP 404）
    - AlreadyIngesting: 该 wiki 有正在进行的 Ingest（HTTP 409）

GET /api/wikis/{wiki_id}/ingest/jobs/{job_id}
  输出：
    - { job_id, status: 'planning' | 'drafting' | 'pending_review' | 'committing' | 'done' | 'failed',
        progress: { current: number, total: number },
        pending_changes: [{ id, target_path, operation_type, preview }],
        error?: string }
```

#### 10.1.4 待确认审查

```
GET /api/wikis/{wiki_id}/pending
  查询参数：
    - status?: 'pending' | 'approved' | 'rejected' | 'all' — 默认 'pending'
    - limit?: number — 默认 50
  输出：
    - [{ id, operation_type: 'create' | 'update' | 'delete',
         target_path, diff_content, reason, source_ref,
         status, created_at }]
    
    实现说明：从 `.wiki-meta/pending/*.yaml` 文件读取，
    按文件名排序（内含时间戳前缀）

POST /api/wikis/{wiki_id}/pending/{pending_id}/approve
  行为：
    1. 读取 `.wiki-meta/pending/{id}.yaml`
    2. 应用 diff 到文件系统
    3. 更新内存索引
    4. 更新 index.md + log.md
    5. 移动 YAML 到 `.wiki-meta/pending/archived/`
  输出：
    - { id, status: 'committed', applied_at }

POST /api/wikis/{wiki_id}/pending/batch-approve
  输入：
    - pending_ids: string[] — 要批量确认的 pending ID 列表
  行为：
    1. 按 pending_ids 顺序逐个执行 approve 流程
    2. 每个 approve 前，先将目标文件的当前内容备份到 `.wiki-meta/pending/.batch-backup/{timestamp}/{target_path}`
    3. 任一 step 失败时，立即停止后续执行
    4. 回滚：将已执行变更的文件从备份恢复，从内存索引中撤销对应更新
    5. 清理备份目录
    6. 失败的 pending 保持 `pending` 状态，不移动
  输出：
    - { approved: string[], failed: [{ id, error }], rolled_back: string[] }
  异常：
    - BatchRollbackError: 回滚过程中再次发生错误（记录到错误日志，需人工介入检查 `.batch-backup/`）
    - EmptyBatchError: pending_ids 为空数组

POST /api/wikis/{wiki_id}/pending/{pending_id}/reject
  行为：移动 YAML 到 `.wiki-meta/pending/archived/`
  输出：
    - { id, status: 'rejected' }

POST /api/wikis/{wiki_id}/pending/{pending_id}/edit
  输入：
    - diff_content: string — 用户编辑后的 diff（统一 diff 格式）
  行为：使用用户编辑后的 diff 执行 approve 流程
  输出：
    - { id, status: 'committed', applied_at }
```

#### 10.1.5 Chat（WebSocket + REST）

```
GET /api/wikis/{wiki_id}/chat/history
  输出：
    - [{ role: 'user' | 'assistant', content: string, wiki_id: string,
         citations: string[], timestamp: string }]
  说明：扫描 chat-history/*.yaml，返回 current_wiki_id 匹配的消息列表

WebSocket /ws/chat?session_id={session_id}

客户端消息格式：
  { type: 'message', content: string, wiki_id?: string }
  { type: 'intent', intent: 'ingest' | 'query' | 'lint' | 'edit' | 'switch_wiki' | 'archive',
    params: object, wiki_id?: string }
  { type: 'archive', answer_id: string, wiki_id: string, page_type?: string }

服务端消息格式：
  { type: 'chunk', content: string } — LLM 流式输出片段
  { type: 'done', content: string, answer_id: string, citations: string[] }
  { type: 'intent_detected', intent: string, params: object, confidence: number }
  { type: 'error', code: string, message: string }
  { type: 'job_started', job_id: string, job_type: 'ingest' | 'lint' }
```

#### 10.1.6 Wiki 页面

```
GET /api/wikis/{wiki_id}/pages
  查询参数：
    - type?: 'entity' | 'concept' | 'synthesis' | 'all'
    - search?: string — 内存索引关键词搜索
    - page?: number — 分页页码（默认 1）
    - page_size?: number — 每页数量（默认 50，最大 200）
  输出：
    - { total: number, page: number, page_size: number,
        items: [{ id, relative_path, title, page_type, status, word_count, updated_at }] }
    
    实现说明：从内存索引的 page_info 字典直接返回，O(1) 查询。
    total 为内存索引中该 wiki 的总页面数。

GET /api/wikis/{wiki_id}/pages/search
  查询参数：
    - q: string — 搜索关键词（必填）
    - top_k?: number — 返回结果数（默认 10，最大 100）
  输出：
    - [{ page_path, title, score, highlights: string[] }]

    实现说明：基于内存倒排索引的 TF-IDF 搜索，返回按相关性排序的结果。
    score 为 TF-IDF 得分，highlights 为匹配片段高亮。

GET /api/wikis/{wiki_id}/pages/{page_path}
  输出：
    - { id, relative_path, title, content: string, page_type, status,
        source_refs: string[], outgoing_links: string[], incoming_links: string[],
        frontmatter: object, created_at, updated_at }
    
    实现说明：
    - id: 全局唯一 UUID，生成后永不变，用于 API 引用和索引关联
    - relative_path: 文件系统定位路径（如 "entities/Transformer.md"），
      理论上可变（重命名），但 LLM 生成后通常不变
    - 从文件系统读取 markdown 文件，frontmatter 用 Python yaml 解析
    - incoming_links 从内存索引的 link_graph 获取

PUT /api/wikis/{wiki_id}/pages/{page_path}
  输入：
    - content: string — 完整 markdown 内容
    - frontmatter?: object — 可选更新 frontmatter
  行为：
    1. 写入文件系统
    2. 更新 frontmatter.status = 'protected'
    3. 更新内存索引
    4. 自动 git commit
  输出：
    - { id, relative_path, updated_at, status: 'protected' }
  异常：
    - PageLocked: 页面被锁定且用户未解锁（HTTP 403）
    - ConcurrentEdit: 文件修改时间晚于用户读取时间（HTTP 409，返回最新版本）
```

#### 10.1.7 成本管理

```
GET /api/costs/summary
  输出：
    - { month: string, total_cost_usd: number, total_tokens_input, total_tokens_output,
        budget_limit?: number, budget_usage_percent: number,
        by_wiki: [{ wiki_id, wiki_name, cost_usd }],
        by_operation: [{ operation_type, cost_usd }] }
    
    实现说明：读取 `cost-log.jsonl`，过滤当月记录，流式累加统计

GET /api/costs/budget
  输出：
    - { limit: number, alert_threshold: number, current_usage: number, status: 'normal' | 'warning' | 'exceeded' }

PUT /api/costs/budget
  输入：
    - limit: number — 月度预算上限（USD）
    - alert_threshold?: number — 告警阈值百分比（默认 80）
  行为：写入 `config.yaml`
```

### 10.2 数据模型

#### 10.2.1 文件系统数据结构

**Wiki 目录结构（运行时）：**

```
{data-dir}/
├── config.yaml              # 全局配置
├── cost-log.jsonl           # 成本日志（每行一个 JSON 对象）
└── wikis/
    ├── ai-research/
    │   ├── schema.md        # 该 wiki 的 Schema.md
    │   ├── index.md         # 内容目录（LLM 维护）
    │   ├── log.md           # 操作日志（LLM 维护）
    │   ├── sources/         # 原始来源文件（LLM 只读）
    │   │   └── {source-id}-paper-transformers.pdf
    │   ├── pages/           # LLM 生成的 wiki 页面
    │   │   ├── entities/    # 实体页
    │   │   ├── concepts/    # 概念页
    │   │   └── syntheses/   # 综合页
    │   ├── attachments/     # 图片等非文本附件
    │   │   └── {source-id}-figure-1.png
    │   └── .wiki-meta/      # 系统内部数据
    │       ├── source-registry.yaml   # source 元数据注册表
    │       ├── extracted/             # 提取文本缓存
    │       │   └── {source-id}.txt
    │       ├── pending/               # 待确认变更
    │       │   ├── {timestamp}-{id}.yaml
    │       │   └── archived/          # 已解决的变更
    │       ├── chat-history.yaml      # Chat 会话历史
    │       └── search-index.json      # 搜索索引缓存（可重建）
    └── personal-health/
        └── ...
```

**config.yaml 格式：**

```yaml
version: 1
budget:
  monthly_limit_usd: 50.0
  alert_threshold_percent: 80
  hard_stop_percent: 100
llm:
  default_model: claude-sonnet-4-7
  budget_model: claude-haiku-4-5  # 用于 Plan/Intent 等轻量任务
ingest:
  max_file_size_mb: 50
  supported_types: [pdf, md, txt, png, jpg]
lint:
  batch_size: 50
  auto_trigger: false  # 默认关闭自动 Lint
```

**source-registry.yaml 格式：**

```yaml
sources:
  - id: "src-uuid-1"
    filename: "paper-transformers.pdf"
    file_path: "sources/src-uuid-1-paper-transformers.pdf"
    file_size: 2048576
    content_type: "application/pdf"
    extract_status: "done"
    extracted_text_path: ".wiki-meta/extracted/src-uuid-1.txt"
    page_count: 12
    created_at: "2026-04-15T10:30:00Z"
```

**pending/{id}.yaml 格式：**

```yaml
id: "pending-uuid-1"
operation_type: "create"  # create | update | delete
target_path: "pages/entities/Transformer.md"
diff_content: |
  --- /dev/null
  +++ pages/entities/Transformer.md
  @@ -0,0 +1,15 @@
  +---
  +type: entity
  +sources: [src-uuid-1]
  +created: 2026-04-15
  +---
  +
  +# Transformer
  +
  +## Overview
  +...
reason: "Source 中首次提到 Transformer 架构，需要创建实体页"
source_ref: "src-uuid-1"
status: "pending"
created_at: "2026-04-15T10:35:00Z"
```

**chat-history.yaml 格式：**

```yaml
session_id: "session-uuid-1"
current_wiki_id: "wiki-uuid-1"
messages:
  - role: "user"
    content: "帮我总结一下 Transformer 的核心思想"
    wiki_id: "wiki-uuid-1"
    timestamp: "2026-04-15T10:40:00Z"
  - role: "assistant"
    content: "Transformer 是一种基于自注意力机制的神经网络架构..."
    wiki_id: "wiki-uuid-1"
    citations: ["entities/Transformer.md"]
    timestamp: "2026-04-15T10:40:15Z"
created_at: "2026-04-15T10:40:00Z"
updated_at: "2026-04-15T10:40:15Z"
```

**job checkpoint 格式（工作流中断恢复）：**

```yaml
id: "job-uuid-1"
type: "ingest"  # ingest | query | lint
wiki_id: "wiki-uuid-1"
source_ids: ["src-uuid-1"]
status: "drafting"  # planning | drafting | pending_review | committing | done | failed
current_step: 2     # 当前执行到的步骤索引
total_steps: 5
step_results:
  - step: 0
    name: "extract"
    status: "done"
    retry_count: 0
    result: { extracted_text_path: ".wiki-meta/extracted/src-uuid-1.txt" }
  - step: 1
    name: "plan"
    status: "done"
    retry_count: 0
    result: { affected_pages: ["entities/Transformer.md", "concepts/Attention-Mechanism.md"] }
  - step: 2
    name: "draft"
    status: "in_progress"
    retry_count: 1
    result: null
created_at: "2026-04-15T10:30:00Z"
updated_at: "2026-04-15T10:35:00Z"
```

**checkpoint 恢复策略：**

1. 每个 WorkflowStep 完成后立即写入 checkpoint 文件
2. 进程启动时扫描 `.wiki-meta/jobs/*.yaml`，恢复状态为 `in_progress` 的 job
3. 恢复时检查当前 step 的 `retry_count`：
   - retry_count < 3：重试当前 step（LLM API 调用等）
   - retry_count >= 3：标记整个 job 为 `failed`，记录错误原因
4. 对于非幂等的 step（如文件写入），恢复时先检查该 step 的输出是否已存在，避免重复执行

**cost-log.jsonl 格式（每行一个 JSON）：**

```json
{"timestamp":"2026-04-15T10:35:00Z","operation_type":"ingest","wiki_id":"wiki-uuid-1","source_id":"src-uuid-1","job_id":"job-uuid-1","model":"claude-sonnet-4-7","tokens_input":15000,"tokens_output":3200,"cost_usd":0.045,"latency_ms":4200}
{"timestamp":"2026-04-15T10:40:15Z","operation_type":"query","wiki_id":"wiki-uuid-1","model":"claude-sonnet-4-7","tokens_input":8000,"tokens_output":1500,"cost_usd":0.022,"latency_ms":3100}
```

**Markdown 页面格式规范：**

```markdown
---
type: entity | concept | synthesis | index | log
sources: [source-id-1]          # 追溯到具体 source
created: 2026-04-15
updated: 2026-04-20
tags: [AI, Transformer]
status: normal | protected | locked
---

# 页面标题

## 概述
一句话摘要。

## 正文
...

## 关联页面
- [[entities/Related-Entity|相关实体]]
- [[concepts/Related-Concept|相关概念]]

## 矛盾与待确认
- ⚠️ 与 [[concepts/Other-Concept]] 存在矛盾：...
```

#### 10.2.2 内存数据结构（Python）

```python
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime

@dataclass
class PageInfo:
    """内存中的页面元数据缓存
    
    id vs relative_path:
    - id: 全局唯一 UUID，生成后永不变。用于 API 引用、索引关联、链接图。
    - relative_path: 文件系统定位路径（如 "entities/Transformer.md"）。
      理论上可变（页面重命名），但 LLM 生成后通常不变。
    - 两者通常一一对应。relative_path 变更时，id 保持不变，
      需要同步更新所有引用该页面的链接和索引。
    """
    id: str                  # UUID v4，全局唯一，永不变
    wiki_id: str
    relative_path: str       # 文件系统路径，如 "entities/Transformer.md"
    title: str
    page_type: str           # 'entity' | 'concept' | 'synthesis' | 'index' | 'log'
    status: str              # 'normal' | 'protected' | 'locked'
    source_refs: list[str]   # source IDs
    outgoing_links: list[str]
    incoming_links: list[str]
    word_count: int
    frontmatter: dict
    created_at: datetime
    updated_at: datetime

@dataclass
class LinkGraph:
    """页面链接关系图"""
    outgoing: set[str] = field(default_factory=set)   # 此页面链接到的其他页面
    incoming: set[str] = field(default_factory=set)   # 链接到此页面的其他页面

@dataclass
class MemoryIndex:
    """内存搜索索引——启动时从文件系统构建"""
    # 倒排索引：词（小写）→ 页面路径集合
    term_pages: dict[str, set[str]] = field(default_factory=dict)
    
    # 页面词频：页面路径 → {词: 出现次数}
    page_terms: dict[str, dict[str, int]] = field(default_factory=dict)
    
    # 页面元数据缓存：页面路径 → PageInfo
    page_info: dict[str, PageInfo] = field(default_factory=dict)
    
    # 链接图：页面路径 → LinkGraph
    link_graph: dict[str, LinkGraph] = field(default_factory=dict)
    
    # 文档频率：词 → 包含该词的文档数（用于 TF-IDF）
    doc_freq: dict[str, int] = field(default_factory=dict)
    
    # 总文档数
    total_docs: int = 0
    
    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        """基于 TF-IDF 的关键词搜索"""
        # 1. 分词
        # 2. 查倒排索引获取候选页面
        # 3. 计算每个候选页面的 TF-IDF 得分
        # 4. 按得分排序，返回 top_k
        pass
    
    def add_page(self, page_path: str, content: str, frontmatter: dict):
        """增量添加页面到索引"""
        pass
    
    def remove_page(self, page_path: str):
        """从索引中移除页面"""
        pass
    
    def update_links(self, page_path: str, outgoing: list[str]):
        """更新页面链接关系"""
        pass
```

**索引序列化格式（search-index.json）：**

```json
{
  "version": 1,
  "built_at": "2026-04-15T10:00:00Z",
  "term_pages": {
    "transformer": ["entities/Transformer.md", "concepts/Attention-Mechanism.md"],
    "attention": ["concepts/Attention-Mechanism.md"]
  },
  "page_info": {
    "entities/Transformer.md": {
      "id": "page-uuid-1",
      "title": "Transformer",
      "page_type": "entity",
      "status": "normal",
      "word_count": 1500,
      "updated_at": "2026-04-15T10:00:00Z"
    }
  },
  "link_graph": {
    "entities/Transformer.md": {
      "outgoing": ["concepts/Attention-Mechanism.md"],
      "incoming": ["syntheses/LLM-Architecture.md"]
    }
  }
}
```

### 10.3 开发顺序

| 阶段 | 模块 | 依赖 | 说明 |
|------|------|------|------|
| 1 | **基础设施层** | 无 | 文件系统抽象（WikiFS）、配置管理（config.yaml）、YAML/JSON 工具、日志框架。这是所有上层模块的基础 |
| 2 | **LLM Gateway + Text Extractor** | 阶段1 | 统一封装 Anthropic API（含流式输出、token 计数、成本计算、退避重试）；PDF/OCR 文本提取。这两个模块是工作流的"引擎" |
| 3 | **Schema Loader + 核心领域模型** | 阶段1 | 解析 Schema.md；定义 Wiki/Source/Page/PendingChange 领域对象。Schema 是 LLM 的"类型系统"，必须先稳定 |
| 4 | **Memory Index（内存索引）** | 阶段1, 3 | 构建倒排索引、链接图、TF-IDF 排序；支持序列化/反序列化。这是 Query 和 Lint 的性能基础 |
| 5 | **WikiService + SourceService** | 阶段1, 3, 4 | Wiki CRUD 和 Source 上传管理。索引在 wiki 创建/删除时需同步更新 |
| 6 | **PageService + 页面编辑** | 阶段1, 3, 4 | 页面读取、用户编辑、保护状态、FTS 搜索。支撑前端 Wiki 浏览器 |
| 7 | **PendingService（待确认系统）** | 阶段1, 3, 6 | 待确认变更的 YAML 文件读写和审批流程。这是架构安全阀，必须在 LLM 写操作之前完成 |
| 8 | **工作流引擎框架** | 阶段2, 3, 7 | 定义 Workflow、WorkflowStep、状态机、任务队列的抽象框架 |
| 9 | **IngestWorkflow** | 阶段2, 3, 4, 6, 7, 8 | 三阶段 Ingest 工作流（Plan→Draft→Pending）。核心工作流，依赖所有下层模块 |
| 10 | **QueryWorkflow** | 阶段2, 3, 4, 8 | Query 工作流（内存索引检索→LLM 综合→可选归档）。相对独立，可并行开发 |
| 11 | **LintWorkflow** | 阶段2, 3, 4, 7, 8 | Lint 工作流（扫描→分析→Pending）。依赖 Ingest 的 Pending 基础设施 |
| 12 | **ChatService + IntentRouter** | 阶段8, 9, 10, 11 | WebSocket 管理、意图识别、工作流触发。Chat 是用户界面层 |
| 13 | **前端 Wiki 浏览器** | 阶段6 | React 页面列表、Markdown 渲染、内部链接跳转、页面编辑。纯前端，可尽早并行 |
| 14 | **前端 Chat 面板** | 阶段12 | Chat UI、流式输出显示、意图按钮、归档交互 |
| 15 | **前端待确认审查** | 阶段7 | Diff 查看器、approve/reject/edit 交互 |
| 16 | **CostService + 仪表盘** | 阶段2 | 成本追踪、预算告警、Web 界面统计。相对独立，可与任何阶段并行 |
| 17 | **Graph 可视化** | 阶段4, 13 | 页面关联网络图（Cytoscape.js）。依赖 MemoryIndex 的 link_graph |
| 18 | **Onboarding + 导入导出** | 阶段1, 5, 13 | 首次引导、wiki 模板、markdown 导入、zip 导出 |

### 10.4 编码规范

- **Wiki slug 生成规则**：`name.lower().replace(/[^a-z0-9]+/g, '-').strip('-')`，最大 50 字符，唯一性校验
- **ID 生成规则**：所有实体使用 UUID v4（`uuid.uuid4()`）
- **文件路径约定**：所有页面相对路径使用 POSIX 格式（`/` 分隔），存储时统一，Windows 运行时自动转换
- **Source 文件名**：存储格式为 `{source-id}-{原始文件名}`，避免重名冲突
- **Pending 文件名**：格式为 `{timestamp}-{pending-id}.yaml`，便于按时间排序
- **页面状态变更规则**：
  - `normal` → `protected`：用户编辑后自动转换，不可手动设置
  - `normal` → `locked`：用户手动锁定
  - `protected` / `locked` → `normal`：用户手动解除
  - Ingest/Lint 流程中：遇到 `protected` 或 `locked` 页面，LLM 只读，生成 `.wiki-meta/pending/` 建议
- **LLM 调用规则**：业务代码不允许直接调用 `anthropic` SDK，必须通过 `LLMGateway`
- **成本记录规则**：每次 LLM 调用完成后，必须追加写入 `cost-log.jsonl`（失败时也要记录失败状态）
- **Git 提交规则**：LLM 生成的变更使用统一前缀 `[llm-wiki] {操作类型}: {说明}`；用户手动编辑使用前缀 `[user] {说明}`
- **待确认清理规则**：`.wiki-meta/pending/archived/` 中的文件保留 90 天后由定时任务清理
- **索引同步规则**：每次页面创建/更新/删除后，必须同步更新 `MemoryIndex`（内存操作），并在空闲时序列化到 `search-index.json`
- **Schema 加载规则**：每次 LLM 调用前必须重新读取 Schema.md（不缓存），确保 Schema 编辑即时生效
- **错误日志规则**：所有异常必须记录到结构化日志（含 stack trace、请求上下文、wiki_id、user_action）
- **文件写入规则**：写文件前先写临时文件，成功后原子重命名（`os.replace`），防止写中断导致文件损坏
- **并发控制**：单进程运行，文件写操作通过 asyncio.Lock 串行化

---

## 11. 测试指导（供测试人员直接使用）

### 11.1 测试策略

| 测试层次 | 范围 | 工具/框架 | 目标覆盖率 |
|----------|------|-----------|-----------|
| 单元测试 | 单个函数/类（SchemaLoader、TextExtractor、IntentRouter、CostService、MemoryIndex） | pytest | 80% |
| 集成测试 | API 端点到文件系统的完整链路 | pytest + TestClient + 临时文件系统目录 | 覆盖全部 P0 接口 |
| 端到端测试 | 前端操作到后端响应的完整用户场景 | Playwright | 覆盖 P0-1 到 P0-7 的核心流程 |
| 性能测试 | 大 wiki（10,000 页面）下的搜索、页面列表加载 | 自定义脚本 | p99 < 2s，索引重建 < 3s |
| LLM 质量测试 | Ingest/Query/Lint 的输出质量 | 人工评估 + 自动化断言 | 按验收标准验证 |

### 11.2 验收用例（覆盖全部 P0 需求）

#### TC-01: 多 Wiki 管理（P0-1）

```
用例编号：TC-01
对应需求：P0-1（多 Wiki 管理）
用例名称：用户创建、切换、删除 wiki

前置条件：
  - 系统已安装并运行（llm-wiki --data-dir /tmp/test-data）
  - 当前无 wiki

步骤：
  1. 打开 Web 界面，点击"新建 Wiki"
  2. 输入名称"AI 研究"，选择模板"research"，点击确认
  3. 验证文件系统出现 /tmp/test-data/wikis/ai-research/ 目录
  4. 验证目录包含 schema.md、index.md、log.md、pages/、sources/
  5. 验证 wiki 列表 API 返回"AI 研究"
  6. 点击"AI 研究"进入 wiki
  7. 验证 URL 包含 wiki slug，左侧显示 wiki 目录结构
  8. 返回首页，点击"新建 Wiki"
  9. 输入名称"个人健康"，选择模板"default"，点击确认
  10. 点击"个人健康"切换 wiki
  11. 验证页面显示"个人健康"的 wiki 内容
  12. 返回首页，点击"AI 研究"右侧的删除按钮
  13. 确认删除对话框
  14. 验证"AI 研究"从列表消失，文件系统目录移入 /tmp/test-data/trash/
  15. 进入回收站，点击"恢复"
  16. 验证"AI 研究"恢复成功，目录回到 wikis/

预期结果：
  - 步骤 3-4：目录结构符合 research 模板
  - 步骤 5：API 返回正确，page_count = 0
  - 步骤 11：wiki 名称显示为"个人健康"
  - 步骤 14：数据完整保留在 trash/ 中
  - 步骤 16：wiki 恢复，数据完整

边界条件：
  - 创建同名 wiki：系统提示"名称已存在"，拒绝创建
  - 创建空名称 wiki：系统提示"名称不能为空"
  - 删除正在 Ingest 的 wiki：系统提示"该 wiki 有进行中的任务，请等待完成"
```

#### TC-02: Source Ingest + 待确认状态（P0-2）

```
用例编号：TC-02
对应需求：P0-2（Source Ingest）
用例名称：上传 PDF 并执行完整 Ingest 流程

前置条件：
  - 已创建 wiki"AI 研究"
  - 准备一个 5 页的 PDF 文件（关于 Transformer 的论文）

步骤：
  1. 进入"AI 研究"wiki
  2. 点击"上传 Source"，选择 PDF 文件
  3. 验证文件上传成功，sources/ 目录出现文件
  4. 验证 .wiki-meta/source-registry.yaml 新增记录
  5. 点击该 source 的"开始 Ingest"按钮
  6. 验证显示进度条，状态为"Plan 中..."
  7. 等待 Plan 完成，验证系统显示"发现 3 个待变更页面"
  8. 点击进入待确认审查面板
  9. 验证 .wiki-meta/pending/ 目录出现 YAML 文件
  10. 验证显示 3 条 pending_change：
      - create: pages/entities/Transformer.md
      - create: pages/concepts/Attention-Mechanism.md
      - update: index.md
  11. 点击第一条，查看 diff 预览，确认内容合理
  12. 点击"确认"批准第一条
  13. 验证文件系统出现 pages/entities/Transformer.md
  14. 验证内存索引包含 Transformer 页面
  15. 点击第二条，编辑 frontmatter 中的 tags 字段，点击"编辑后确认"
  16. 点击第三条，点击"拒绝"
  17. 验证 .wiki-meta/pending/archived/ 出现已解决的 YAML 文件
  18. 验证 log.md 出现 Ingest 记录

预期结果：
  - 步骤 7：Plan 阶段正确识别了实体页和概念页
  - 步骤 10：每条 pending_change 包含 diff_content、reason、source_ref
  - 步骤 13：文件系统正确写入，frontmatter 完整
  - 步骤 14：内存索引增量更新成功
  - 步骤 16：编辑后的内容被正确写入文件

边界条件：
  - 上传 100MB 文件：系统提示"文件过大，最大 50MB"
  - 上传 .exe 文件：系统提示"不支持的文件类型"
  - Ingest 过程中关闭浏览器：重新打开后，待确认 YAML 文件仍然存在
  - 同时触发两个 Ingest：第二个进入队列，等待第一个完成后开始
```

#### TC-03: 全局 AI Chat（P0-3）

```
用例编号：TC-03
对应需求：P0-3（全局 AI Chat）
用例名称：通过 Chat 与 LLM 交互并切换 wiki

前置条件：
  - 已创建"AI 研究"和"个人健康"两个 wiki
  - "AI 研究"中已有 Ingest 过的 source

步骤：
  1. 打开 Chat 面板
  2. 发送消息"帮我总结一下 Transformer 的核心思想"
  3. 验证 Chat 识别为 query 意图，返回基于 wiki 页面的回答
  4. 验证回答中引用了"entities/Transformer"页面
  5. 发送消息"ingest 这篇论文"并上传一个 PDF
  6. 验证 Chat 识别为 ingest 意图，启动 Ingest 工作流
  7. 验证 Chat 显示"Ingest 任务已启动，ID: xxx"
  8. 在 Chat 中发送"/switch 个人健康"
  9. 验证 Chat 顶部显示当前 wiki 为"个人健康"
  10. 验证历史消息仍然可见，且旧消息标注来源 wiki
  11. 验证 .wiki-meta/chat-history.yaml 中 current_wiki_id 已更新
  12. 发送消息"我的健康 wiki 里有什么？"
  13. 验证回答基于"个人健康"wiki 的内容

预期结果：
  - 步骤 3：回答引用 wiki 页面而非原始 source
  - 步骤 4：回答中包含页码引用链接
  - 步骤 6：Ingest 任务正确关联到当前 wiki（"AI 研究"）
  - 步骤 9：wiki 切换成功，UI 正确更新
  - 步骤 10：历史消息保留来源 wiki 标签
  - 步骤 13：回答基于"个人健康"wiki，而非"AI 研究"

边界条件：
  - 向空 wiki 提问：回答"当前 wiki 为空，请先 Ingest 一些来源"
  - 发送不支持的指令：回答"我不理解这个指令，你可以尝试：ingest, query, lint..."
```

#### TC-04: Wiki 页面浏览（P0-4）

```
用例编号：TC-04
对应需求：P0-4（Wiki 页面浏览）
用例名称：浏览 wiki 页面并跳转内部链接

前置条件：
  - wiki 中已有多个页面，含内部链接

步骤：
  1. 进入 wiki，点击左侧"entities/Transformer"
  2. 验证页面正确渲染 Markdown，显示 frontmatter 元数据
  3. 验证页面底部显示"关联页面"列表
  4. 点击正文中的内部链接"[[concepts/Attention-Mechanism]]"
  5. 验证页面跳转到 Attention-Mechanism 页面
  6. 验证 URL 正确更新
  7. 点击浏览器的返回按钮
  8. 验证回到 Transformer 页面

预期结果：
  - 步骤 2：Markdown 渲染正确，frontmatter 以表格/卡片形式展示
  - 步骤 3：关联页面显示标题、类型、一句话摘要
  - 步骤 4-5：内部链接跳转正确，无页面刷新（SPA 路由）

边界条件：
  - 点击不存在的页面链接：显示"页面不存在，是否创建？"
  - 页面被用户编辑后：显示"保护"状态标签
```

#### TC-05: 基于 Wiki 的 Query（P0-5）

```
用例编号：TC-05
对应需求：P0-5（基于 Wiki 的 Query）
用例名称：提问并验证基于 wiki 页面回答

前置条件：
  - wiki 中有关于 Transformer 和 RNN 的页面

步骤：
  1. 在 Chat 中发送"Transformer 和 RNN 有什么区别？"
  2. 验证系统显示"正在检索相关页面..."
  3. 验证回答首先出现，且引用了"entities/Transformer"和"concepts/RNN"页面
  4. 点击回答中的引用链接
  5. 验证右侧/下方展开显示被引用的页面内容片段
  6. 验证回答质量合理（不是简单复制 wiki 内容，而是有综合对比）
  7. 点击回答下方的"归档到 Wiki"按钮
  8. 验证弹出编辑器，预填充回答内容
  9. 修改标题为"Transformer vs RNN 对比"，选择页面类型"synthesis"
  10. 点击"确认归档"
  11. 验证 .wiki-meta/pending/ 出现新 YAML 文件
  12. 批准待确认变更
  13. 验证 pages/syntheses/ 目录出现新页面
  14. 验证内存索引包含新页面

预期结果：
  - 步骤 3：回答明确引用 wiki 页面路径
  - 步骤 5：引用片段可点击展开
  - 步骤 6：回答包含综合对比表格或结构化分析
  - 步骤 13：新页面出现在 wiki 中，index.md 同步更新
  - 步骤 14：内存索引增量更新

边界条件：
  - 提问 wiki 中没有的内容：回答"wiki 中没有相关内容，是否检索原始 source？"
  - 用户选择检索 source：系统切换到 source 检索模式
```

#### TC-06: 自动维护 Lint（P0-6）

```
用例编号：TC-06
对应需求：P0-6（自动维护 Lint）
用例名称：运行 Lint 并修复发现的矛盾

前置条件：
  - wiki 中有多个页面
  - 手动在两个页面中注入矛盾内容（如：A 页面说"Transformer 发表于 2017"，B 页面说"Transformer 发表于 2018"）

步骤：
  1. 点击"运行 Lint"按钮
  2. 验证显示"Lint 进行中..."进度条
  3. 等待 Lint 完成
  4. 验证健康报告显示：发现 1 个矛盾、0 个过时声明、X 个孤立页面
  5. 点击矛盾详情
  6. 验证显示矛盾双方的具体原文引用
  7. 验证 LLM 给出修复建议（如"建议统一为 2017"）
  8. 点击"确认修复"
  9. 验证 .wiki-meta/pending/ 出现修复 YAML 文件
  10. 批准修复
  11. 验证两个页面的矛盾内容被统一
  12. 验证 log.md 记录 Lint 操作
  13. 验证内存索引反映更新后的内容

预期结果：
  - 步骤 4：矛盾检测正确识别注入的矛盾
  - 步骤 6：引用包含页面路径和具体文本片段
  - 步骤 8：修复建议合理且有依据
  - 步骤 11：两个页面的矛盾内容一致化
  - 步骤 13：内存索引与文件系统一致

边界条件：
  - wiki 为空时运行 Lint：报告"wiki 为空，无需检查"
  - LLM API 在 Lint 中失败：记录失败状态，已分析的部分结果保留，用户可重试
```

#### TC-07: 用户直接编辑 + 保护状态（P0-7）

```
用例编号：TC-07
对应需求：P0-7（用户直接编辑）
用例名称：编辑 wiki 页面并验证保护状态

前置条件：
  - wiki 中已有 LLM 生成的页面

步骤：
  1. 打开一个 LLM 生成的页面（status='normal'）
  2. 点击"编辑"按钮
  3. 在 Markdown 编辑器中修改内容（如：修正一个错别字）
  4. 点击"保存"
  5. 验证页面显示"保护"状态标签
  6. 验证文件 frontmatter 中 status = 'protected'
  7. 验证内存索引中 page.status = 'protected'
  8. 上传一个新的 source 并执行 Ingest
  9. 在待确认审查面板中查看
  10. 验证该 protected 页面的变更以"建议"形式出现（Pending YAML）
  11. 拒绝该建议
  12. 验证页面内容保持用户编辑后的版本
  13. 验证文件系统未被修改
  14. 点击"解除保护"
  15. 验证 frontmatter 恢复为 status='normal'
  16. 验证内存索引同步更新

预期结果：
  - 步骤 5-7：保存后自动进入保护状态（文件 + 内存索引同步）
  - 步骤 10：protected 页面只生成 PendingChange，不直接写入
  - 步骤 12-13：用户编辑内容未被 LLM 覆盖
  - 步骤 15-16：保护状态可解除，全链路同步

边界条件：
  - 两个标签同时编辑同一页面：后保存者收到"页面已被修改"提示（基于文件 mtime 检测）
  - 编辑 locked 页面：系统提示"页面已锁定，请先解锁"
```

#### TC-08: Schema.md 编辑（P1-1）

```
用例编号：TC-08
对应需求：P1-1（Schema.md 编辑）
用例名称：编辑 Schema.md 并验证 LLM 上下文即时更新

前置条件：
  - 已创建 wiki"AI 研究"
  - 已完成至少一次 Ingest

步骤：
  1. 进入 wiki 设置，点击"编辑 Schema.md"
  2. 在编辑器中新增一个页面类型"paper_review"
  3. 保存 Schema.md
  4. 上传一个新的 source 并执行 Ingest
  5. 在 Ingest 的 Plan 阶段，验证 LLM 识别到新的页面类型"paper_review"
  6. 验证 LLM 建议创建 pages/paper-reviews/ 目录下的页面
  7. 在 Chat 中发送"创建一个新的 paper review 页面"
  8. 验证 LLM 理解新的 Schema 规则

预期结果：
  - 步骤 3：Schema.md 保存成功，文件内容更新
  - 步骤 5：LLM 的 Plan 输出包含新页面类型
  - 步骤 6：建议的页面路径符合 Schema.md 中定义的规则
  - 步骤 8：LLM 能正确引用新 Schema 中定义的 frontmatter 字段

边界条件：
  - Schema.md 格式错误：系统提示具体错误位置，提供恢复默认模板的选项
  - Schema.md 为空：系统使用内置默认 Schema
```

#### TC-16: 成本预算与告警（P1-9）

```
用例编号：TC-16
对应需求：P1-9（成本预算与告警）
用例名称：设置预算上限并验证超限告警和降级

前置条件：
  - 系统已配置 Anthropic API key
  - 当前月度费用为 0

步骤：
  1. 打开成本仪表盘
  2. 设置月度预算上限为 10 USD，告警阈值 80%
  3. 验证系统显示"预算已设置，上限 10 USD"
  4. 执行一次 Ingest（费用约 0.05 USD）
  5. 验证仪表盘显示累计费用和预算使用率（约 0.5%）
  6. 通过预置数据将 cost-log.jsonl 填充至 8 USD（模拟 80% 使用率）
  7. 刷新仪表盘，验证显示黄色告警"预算使用已达 80%"
  8. 继续填充至 10 USD（模拟 100% 使用率）
  9. 验证显示红色告警"预算已超限，已暂停非必要 LLM 调用"
  10. 尝试触发 Lint（非必要调用）
  11. 验证系统拒绝，提示"预算已超限，Lint 已暂停"
  12. 尝试执行 Query（必要调用）
  13. 验证 Query 仍可正常执行

预期结果：
  - 步骤 3：配置持久化到 config.yaml
  - 步骤 7：黄色告警正确触发
  - 步骤 9：红色告警正确触发，非必要调用被暂停
  - 步骤 11：Lint 被拒绝，返回清晰的错误信息
  - 步骤 13：Query 正常执行，不受预算限制影响

边界条件：
  - 预算设为 0：视为无限预算，不启用告警
  - 跨月重置：验证每月 1 日 0 时累计费用自动清零
  - 负预算：系统拒绝，提示"预算必须为正数"
```

### 11.3 测试数据构造

| 数据类型 | 用途 | 构造方法 |
|----------|------|----------|
| 小型测试 wiki（10 页面） | 单元测试、CI 快速测试 | `tests/fixtures/small-wiki/` 预置目录，含标准 Schema.md 和 10 个 markdown 页面 |
| 中型测试 wiki（100 页面） | 集成测试、搜索测试 | Python 脚本批量生成，模拟真实页面结构和交叉引用 |
| 大型压力测试 wiki（10,000 页面） | 性能测试、可扩展性验证 | 脚本按 entities/concepts/syntheses 分层生成，控制交叉引用密度 |
| 矛盾注入数据 | Lint 矛盾检测测试 | 在已有 wiki 中手动修改两个页面，插入矛盾陈述 |
| 边界 source 文件 | 文本提取测试 | `tests/fixtures/sources/` 含：空白 PDF、图片密集型 PDF、中文 PDF、超大 TXT、损坏文件 |
| 异常 Schema.md | Schema 解析容错测试 | `tests/fixtures/bad-schemas/` 含：缺少页面类型、非法 YAML、空文件 |
| 成本日志数据 | 成本预算测试 | 预写入 cost-log.jsonl 大量记录，模拟月度预算超限场景 |
| 待确认 YAML 数据 | Pending 审批测试 | `tests/fixtures/pending/` 含各种操作类型的 YAML 文件 |

### 11.4 Mock 策略

| 依赖 | Mock 方式 | 说明 |
|------|-----------|------|
| Anthropic API | HTTP 拦截（pytest-httpx / responses） | 预置响应文件在 `tests/fixtures/llm-responses/`；按工作流阶段分类（plan-response.json, draft-response.json, query-response.json）；支持流式输出模拟 |
| 文件系统 | 临时目录（tempfile.TemporaryDirectory） | 每个测试用例独立的临时 wiki 目录，测试结束后自动清理 |
| PDF 提取 | 替换 TextExtractor 为 Mock | 直接返回预置的提取文本，跳过 pdfplumber 调用 |
| 图片 OCR | 替换 OCR 为 Mock | 返回预置文本 |
| WebSocket | FastAPI TestClient 的 WebSocket 测试模式 | `client.websocket_connect("/ws/chat")` |
| 内存索引 | 构建小型索引实例 | 用 fixtures 预构建含少量页面的 MemoryIndex |
| 前端 E2E | Playwright + MSW（Mock Service Worker） | MSW 拦截前端 API 调用，返回预置响应；或连接后端测试服务器 |

---

## 12. 确认提示

文档已保存至 `docs/architecture-final.md`

请审阅：
- 回复**"确认"** → 流程结束，文档定稿
- 提修改建议 → 我将重新完整执行 3 轮评审并重写该文件

**本次评审变更（5 角色 3 轮后修订，共 9 项）：**

| 变更点 | 变更内容 | 评审角色 |
|--------|----------|----------|
| 🟢 **Page ID 定义明确化** | `page.id`（UUID，永不变）与 `page.relative_path`（文件路径）职责分离，并存 | 后端开发 + 测试 + 架构师 |
| 🟢 **工作流中断恢复机制** | 每个 WorkflowStep 完成后 checkpoint 到 `.wiki-meta/jobs/{job_id}.yaml`，支持崩溃后从中断点恢复 | SRE + 后端开发 + 架构师 |
| 🟢 **Checkpoint 重试策略** | job checkpoint YAML 增加 `retry_count` 字段；恢复时重试 3 次后标记失败；非幂等 step 检查输出是否存在避免重复执行 | SRE + 后端开发 |
| 🟢 **批量 approve 回滚策略** | batch-approve 执行前备份文件到 `.batch-backup/`，任一失败时自动回滚已执行变更，保留备份供审计 | 后端开发 + 测试专家 |
| 🟢 **LLM API 完全不可用降级** | API 完全不可用时，Ingest/Lint 标记为 failed 可稍后重试；Query/Chat 降级为本地内存索引关键词搜索返回结果 | SRE + 架构师 |
| 🟢 **API 接口补全** | 补充分页参数（page/page_size）、批量 approve（`/pending/batch-approve`）、健康检查（`/health`） | 后端开发 + SRE |
| 🟢 **搜索性能基准** | 明确 10,000 页面的性能指标：页面列表 p99 < 500ms，搜索 p99 < 100ms | 测试专家 + 架构师 |
| 🟢 **P1 验收用例补充** | 补充 TC-08（Schema.md 编辑）和 TC-16（成本预算）的详细步骤 | 测试专家 + 架构师 |
| 🟢 **风险清单补充** | 新增"工作流中断丢失"和"内存索引膨胀"风险及应对方案 | SRE + 后端开发 |

**建议重点检查：**
1. **Page ID 双字段设计**（UUID + 路径）是否合理？
2. **工作流 checkpoint 机制**（含 retry_count 和重试策略）是否足够 robust？
3. **批量 approve 回滚**的备份-恢复机制是否完备？
4. **搜索性能基准**（搜索 p99 < 100ms）在 10,000 页面场景下是否可达？
5. **LLM API 完全不可用降级**策略是否覆盖了用户核心场景？

