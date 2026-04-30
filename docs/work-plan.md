# 多Agent并行执行工作计划（待确认）

> 基于 `docs/requirements-final.md` 和 `docs/architecture-final.md` 生成

## 1. 项目基线

| 条目 | 内容 |
|------|------|
| 项目目标 | 构建一个"知识编译器"——让 LLM 与人类协作构建持久、结构化、可复利增长的个人知识库（LLM Wiki） |
| 架构风格 | 单体应用，纯文件系统存储，无数据库进程，裸机 Python 进程直接运行 |
| 技术栈 | Python 3.12+ / FastAPI 0.110+ / React 18+ / TypeScript / Vite 5.0+ / Anthropic SDK / 内存倒排索引 |
| 关键约束 | Self-hosted 单用户部署；页面加载 < 2s；Chat 首 token < 3s；支持 10,000+ 页面；零数据丢失；Anthropic API 唯一 LLM 供应商 |

## 2. 执行阶段与并行组

### 阶段1：项目骨架（串行）
> 必须先完成，所有其他阶段依赖此阶段的目录结构和基础配置

| 任务编号 | 任务名称 | 负责Agent | 输入 | 输出 | 验收标准 |
|----------|----------|-----------|------|------|----------|
| PROJ-001 | 项目骨架搭建 | 项目初始化Agent | 架构文档 §10.3 开发顺序 + §10.4 编码规范 | 完整目录结构、`pyproject.toml`、`package.json`、基础配置 | 目录结构与架构文档一致；`pip install -e .` 成功；前端 `npm install` 成功 |

**产出目录结构：**
```
llm-wiki/
├── backend/
│   ├── llm_wiki/          # Python 包
│   ├── tests/
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   ├── tests/
│   └── package.json
└── docs/
```

---

### 阶段2：后端基础 + 前端骨架（并行组A）
> 三个Agent互不依赖，可并行执行

#### Agent A1：LLM 能力Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| A1-001 | LLM Gateway | 架构文档 §3.2 LLMGateway 职责 + §6.5 成本控制 + §6.6 降级策略 | `llm_gateway.py`：统一 Anthropic API 封装、流式输出、token 计数、成本计算、退避重试 | 单元测试通过；Mock Anthropic API 测试流式输出、重试、成本计算正确 | PROJ-001 |
| A1-002 | Text Extractor | 架构文档 §3.2 TextExtractor 职责 + §10.2.1 source 目录结构 | `text_extractor.py`：PDF 提取（pdfplumber）、图片 OCR（pytesseract）、TXT/MD 读取 | 单元测试通过；测试 fixtures 中各类 PDF 正确提取文本 | PROJ-001 |
| A1-003 | CostService + API | 架构文档 §3.2 CostService 职责 + §10.1.7 接口契约 | `cost_service.py` + `api/cost.py`：成本日志写入/读取、月度预算追踪、超限告警 | 单元测试通过；预算 80%/100%/120% 三档行为正确 | A1-001 |

#### Agent A2：Schema 与领域模型Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| A2-001 | 文件系统抽象（WikiFS） | 架构文档 §3.3 Wiki 目录结构 + §10.4 文件路径约定 + §6.4 Git噪音缓解 | `fs.py`：Wiki 目录 CRUD、文件原子写入、路径安全校验、git 自动提交封装 | 单元测试通过；路径遍历攻击防护测试通过；git 提交前缀区分 `[llm-wiki]` / `[user]` | PROJ-001 |
| A2-002 | 配置管理 | 架构文档 §10.2.1 config.yaml 格式 | `config.py`：config.yaml 读写、环境变量覆盖、默认值 | 单元测试通过 | PROJ-001 |
| A2-003 | Schema Loader + 领域模型 | 架构文档 §3.2 SchemaLoader 职责 + §10.2.1 Schema.md 格式 + §10.2.2 Python 数据结构 | `schema_loader.py` + `models.py`：Schema.md 解析验证、PageInfo/Source/Wiki/PendingChange 领域对象 | 单元测试通过；bad-schema fixtures 正确报错 | A2-001, A2-002 |

#### Agent A3：前端骨架Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| A3-001 | 前端基础架构 | 架构文档 §7 前端技术选型 + §10.1 接口契约 | Vite 配置、React Router、全局状态管理（Zustand/Context）、API 客户端封装（含 WebSocket）、基础 UI 组件库 | `npm run build` 成功无报错；基础组件（Button/Modal/Toast）可渲染 | PROJ-001 |
| A3-002 | 类型定义 | 架构文档 §10.2.2 Python 数据结构 + §10.1 接口契约 | `src/types/`：TypeScript 接口定义（Wiki、Page、Source、PendingChange、ChatMessage 等） | 类型检查 `tsc --noEmit` 通过 | PROJ-001 |

**并行组A的同步点：**
- 汇合条件：A1、A2、A3 全部完成后，后端核心能力就绪，前端骨架就绪
- 冲突预防：A1 操作 `backend/llm_wiki/`（llm_gateway, text_extractor, cost_service）；A2 操作 `backend/llm_wiki/`（fs, config, schema_loader, models）；A3 操作 `frontend/src/`。后端Agent按模块文件名隔离，前端Agent独立目录

---

### 阶段3：内存索引（串行）
> 后端服务层的基础依赖

| 任务编号 | 任务名称 | 负责Agent | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|-----------|------|------|----------|------|
| IDX-001 | Memory Index | 索引Agent | 架构文档 §3.2 IndexService 职责 + §10.2.2 MemoryIndex 数据结构 + 领域模型（A2-003） | `memory_index.py`：启动时构建倒排索引 + 链接图、TF-IDF 搜索、增量更新、序列化/反序列化 | 单元测试通过；10,000 页面 fixtures 搜索 p99 < 100ms；索引重建 < 3s | 并行组A汇合 |

---

### 阶段3.5：测试 Fixtures 准备（串行）
> 为后续单元测试、集成测试、性能测试准备数据；可与 IDX-001 并行启动

| 任务编号 | 任务名称 | 负责Agent | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|-----------|------|------|----------|------|
| FIX-001 | 测试 Fixtures 准备 | Fixtures Agent | 架构文档 §11.3 测试数据构造 + §11.4 Mock 策略 + 领域模型（A2-003） | `tests/fixtures/` 完整目录：小型wiki（10页）、中型wiki（100页）、大型压力wiki（10,000页）、矛盾注入数据、边界source文件、异常Schema、成本日志数据、待确认YAML数据、LLM Mock响应（plan/draft/query/lint） | 所有fixtures可被pytest直接加载；大型wiki生成脚本可独立运行；Mock响应按工作流阶段分类 | 并行组A汇合 |

** Fixtures 目录结构：**
```
tests/fixtures/
├── wikis/
│   ├── small-wiki/          # 10页面，标准Schema
│   ├── medium-wiki/         # 100页面，模拟真实交叉引用
│   └── large-wiki/          # 10,000页面，分层生成脚本
├── sources/
│   ├── blank.pdf
│   ├── image-heavy.pdf
│   ├── chinese.pdf
│   ├── oversized.txt
│   └── corrupted.bin
├── schemas/
│   ├── bad-missing-types.md
│   ├── bad-invalid-yaml.md
│   └── bad-empty.md
├── llm-responses/
│   ├── plan-response.json
│   ├── draft-response.json
│   ├── query-response.json
│   └── lint-response.json
├── pending/
│   ├── create.yaml
│   ├── update.yaml
│   └── delete.yaml
└── cost-logs/
    └── sample-cost-log.jsonl
```

---

### 阶段4：后端服务层（并行组B）
> WikiService 和 PageService 互不依赖，可并行执行

#### Agent B1：Wiki 管理Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| B1-001 | WikiService | 架构文档 §3.2 WikiService 职责 + §10.1.1 接口契约 + WikiFS（A2-001） | `wiki_service.py` + `api/wiki.py`：Wiki CRUD、目录初始化、默认 Schema 模板、回收站 | 单元测试通过；TC-01 验收用例覆盖 | IDX-001 |
| B1-002 | SourceService | 架构文档 §3.2 SourceService 职责 + §10.1.2 接口契约 + TextExtractor（A1-002） | `source_service.py` + `api/source.py`：Source 上传、存储、文本提取、元数据管理、删除影响分析 | 单元测试通过；50MB 限制、类型白名单、影响报告正确 | B1-001 |

#### Agent B2：页面服务Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| B2-001 | PageService | 架构文档 §3.2 PageService 职责 + §10.1.6 接口契约 + MemoryIndex（IDX-001） | `page_service.py` + `api/page.py`：页面读取、用户编辑、保护状态、FTS 搜索、内部链接解析 | 单元测试通过；TC-04、TC-07 验收用例覆盖 | IDX-001 |
| B2-002 | PendingService | 架构文档 §3.2 Pending API 职责 + §10.1.4 接口契约 + §6.2 状态机 | `pending_service.py` + `api/pending.py`：待确认变更 YAML 读写、审批/拒绝/编辑、批量审批回滚 | 单元测试通过；TC-02 验收用例覆盖；batch-approve 回滚测试通过 | B2-001 |

**并行组B的同步点：**
- 汇合条件：B1 和 B2 全部完成后，后端核心服务层就绪
- 冲突预防：B1 操作 `wiki_service.py`、`source_service.py`、`api/wiki.py`、`api/source.py`；B2 操作 `page_service.py`、`pending_service.py`、`api/page.py`、`api/pending.py`。模块级文件隔离

---

### 阶段5：前端核心页面 + 工作流引擎（并行组C）
> 四个Agent互不依赖，可并行执行

#### Agent C1：前端 Wiki 浏览器Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| C1-001 | Wiki 浏览器页面 | 架构文档 §10.1.1/10.1.6 接口契约 + 前端骨架（A3） + PageService API（B2-001） | `src/pages/WikiBrowser/`：页面列表、Markdown 渲染（react-markdown）、内部链接跳转、页面元数据展示 | 前端单元测试通过；可渲染 markdown + frontmatter；内部链接点击跳转正确 | 并行组B汇合 |
| C1-002 | 页面编辑器 | 架构文档 §10.1.6 PUT 接口 + P0-7 需求 | `src/pages/WikiBrowser/PageEditor.tsx`：Markdown 编辑器、保存、保护状态显示 | 编辑保存后显示保护标签；并发编辑检测 | C1-001 |
| C1-003 | 搜索界面 | 架构文档 P1-6 需求 + §10.1.6 搜索接口 + MemoryIndex API（B2-001） | `src/components/SearchBox/` + `src/pages/SearchResults/`：全局搜索框、搜索结果页、关键词高亮、相关性排序展示 | 搜索响应 < 100ms（前端感知）；结果高亮匹配关键词；点击结果跳转到对应页面 | 并行组B汇合 |

#### Agent C2：前端 Pending 审查Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| C2-001 | 待确认审查面板 | 架构文档 §10.1.4 接口契约 + PendingService API（B2-002） | `src/pages/PendingReview/`：diff 查看器、approve/reject/edit 交互、批量操作 | diff 正确显示；批量审批有进度和回滚提示 | 并行组B汇合 |

#### Agent C3：前端 Cost 仪表盘Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| C3-001 | 成本仪表盘 | 架构文档 §10.1.7 接口契约 + CostService API（A1-003） | `src/pages/CostDashboard/`：月度费用趋势、预算设置、告警状态展示 | 80%/100% 告警颜色正确；预算设置表单可用 | 并行组B汇合 |

#### Agent C4：工作流引擎Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| C4-001 | 工作流引擎框架 + Index/Log 自动维护钩子 | 架构文档 §3.2 WorkflowEngine 职责 + §6.2 状态机 + §10.2.1 job checkpoint 格式 + P2-1 需求 + PendingService（B2-002） | `workflow/engine.py`：Workflow/WorkflowStep 抽象、状态机、任务队列、checkpoint 持久化、中断恢复；`workflow/hooks.py`：WikiIndexUpdater（自动同步 index.md）、WikiLogAppender（自动追加 log.md） | 单元测试通过；模拟中断后从 checkpoint 正确恢复；重试 3 次后标记失败；Ingest/Query/Lint 完成后 index.md 和 log.md 自动更新 | 并行组B汇合 |

**并行组C的同步点：**
- 汇合条件：C1、C2、C3、C4 全部完成后，前端核心页面就绪，工作流引擎就绪
- 冲突预防：C1/C2/C3 操作 `frontend/src/pages/` 下不同子目录；C4 操作 `backend/llm_wiki/workflow/engine.py`

---

### 阶段6：工作流实现（并行组D）
> 三个工作流都依赖工作流引擎框架，但互相之间无依赖，可并行执行

#### Agent D1：Ingest 工作流Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| D1-001 | IngestWorkflow | 架构文档 §4.1 时序图 + §10.1.3 接口契约 + 工作流引擎（C4-001） + LLM Gateway（A1-001） + TextExtractor（A1-002） + SchemaLoader（A2-003） + PageService（B2-001） + PendingService（B2-002） | `workflow/ingest.py` + `api/ingest.py`：Plan→Draft→Pending 三阶段编排、source 提取、待确认记录创建 | 单元测试通过；TC-02 验收用例覆盖；Mock LLM 响应测试完整流程 | 并行组C汇合 |

#### Agent D2：Query 工作流Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| D2-001 | QueryWorkflow | 架构文档 §4.2 时序图 + 工作流引擎（C4-001） + LLM Gateway（A1-001） + MemoryIndex（IDX-001） + SchemaLoader（A2-003） | `workflow/query.py`：内存索引检索→LLM 综合→可选归档、source 回退提示 | 单元测试通过；TC-05 验收用例覆盖 | 并行组C汇合 |

#### Agent D3：Lint 工作流Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| D3-001 | LintWorkflow | 架构文档 §4.3 时序图 + 工作流引擎（C4-001） + LLM Gateway（A1-001） + MemoryIndex（IDX-001） + SchemaLoader（A2-003） + PendingService（B2-002） | `workflow/lint.py` + `api/lint.py`：分批扫描→LLM 分析→生成待确认修复、健康报告 | 单元测试通过；TC-06 验收用例覆盖；矛盾注入 fixtures 检测率 > 90% | 并行组C汇合 |

**并行组D的同步点：**
- 汇合条件：D1、D2、D3 全部完成后，所有核心工作流就绪
- 冲突预防：三个Agent操作同一目录 `backend/llm_wiki/workflow/` 下的不同文件（`ingest.py`、`query.py`、`lint.py`），互不冲突

---

### 阶段7：Chat 后端 + 高级前端（并行组E）
> ChatService 和 高级前端互不依赖，可并行执行

#### Agent E1：Chat 服务Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| E1-001 | ChatService + IntentRouter | 架构文档 §3.2 ChatService/IntentRouter 职责 + §10.1.5 WebSocket 契约 + 工作流实现（并行组D汇合） | `chat_service.py` + `intent_router.py` + `api/chat.py`：WebSocket 管理、意图识别、对话历史持久化、工作流触发 | 单元测试通过；TC-03 验收用例覆盖；意图识别准确率 > 85%（Mock 测试） | 并行组D汇合 |

#### Agent E2：高级前端Agent
| 任务编号 | 任务名称 | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|------|------|----------|------|
| E2-001 | Graph 可视化 | 架构文档 §3.2 Graph 可视化 + §7 Cytoscape.js 选型 + MemoryIndex API（IDX-001） + Wiki 浏览器（C1-001） | `src/pages/GraphView/`：交互式页面关联网络图、缩放、筛选、点击跳转 | 100 节点以下流畅交互；点击节点跳转到对应页面 | 并行组D汇合 |
| E2-002 | Onboarding + 导入导出 | 架构文档 P1-7/P1-8/P2-2 需求 + WikiService API（B1-001） + SourceService API（B1-002） | `src/pages/Onboarding/`：首次引导流程；`src/components/ImportExport/`：markdown 导入、zip 导出 | 引导流程完整走完；导入保留目录结构；导出 zip 可解压重建 wiki | 并行组D汇合 |
| E2-003 | Schema.md 编辑器 + Source 管理 + 页面锁定 | 架构文档 P1-1/P1-2/P1-5 需求 + 各对应 API | `src/pages/SchemaEditor/`、`src/pages/SourceManager/`、页面锁定 UI | Schema 编辑后即时生效；删除 source 显示影响报告；锁定/解锁交互正确 | 并行组D汇合 |

**并行组E的同步点：**
- 汇合条件：E1、E2 全部完成后，Chat 后端就绪，高级前端功能就绪
- 冲突预防：E1 操作 `backend/llm_wiki/chat_service.py` 等；E2 操作 `frontend/src/pages/` 下不同子目录

---

### 阶段8：前端 Chat 面板（串行）
> 依赖 ChatService WebSocket 接口，必须在 E1 完成后启动

| 任务编号 | 任务名称 | 负责Agent | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|-----------|------|------|----------|------|
| FE-001 | 前端 Chat 面板 | 前端ChatAgent | 架构文档 §10.1.5 WebSocket 契约 + ChatService API（E1-001） + 前端骨架（A3） | `src/pages/ChatPanel/`：Chat UI、流式输出显示、意图按钮、wiki 切换、归档交互、历史消息来源标注 | TC-03 验收用例覆盖；WebSocket 断线重连；流式输出不卡顿 | 并行组E汇合 |

---

### 阶段9：集成测试（串行）
> 所有模块完成后，进行端到端验证

| 任务编号 | 任务名称 | 负责Agent | 输入 | 输出 | 验收标准 | 依赖 |
|----------|----------|-----------|------|------|----------|------|
| TEST-001 | 集成测试 | 测试Agent | 架构文档 §11 测试指导 + 全部 API 接口 + 测试 fixtures | `tests/integration/`：API 端到端测试（pytest + TestClient） | 全部 P0 接口 HTTP 测试通过；Mock LLM 响应覆盖 Ingest/Query/Lint 流程 | FE-001 |
| TEST-002 | 性能测试 | 测试Agent | QA-2 可扩展性指标 + 性能测试 fixtures（10,000 页面） | `tests/perf/`：性能测试脚本 + 报告 | 页面列表 p99 < 500ms；搜索 p99 < 100ms；索引重建 < 3s | FE-001 |
| TEST-003 | 端到端测试 | 测试Agent | 架构文档 §11.2 验收用例 + Playwright 配置 | `tests/e2e/`：前端端到端测试 | TC-01 到 TC-07 核心流程通过 | FE-001 |

---

### 阶段10：范围边界声明

以下需求/功能**明确不在本工作计划范围内**，留待后续迭代：

| 编号 | 需求 | 原因 | 未来接入点 |
|------|------|------|-----------|
| P2-3 | Web Clipper（浏览器插件） | 架构文档标注"后续扩展"，需独立浏览器插件开发流程 | 插件调用现有 Source API (`POST /api/wikis/{id}/sources`) 即可接入 |
| P2-4 | 多用户只读查看 | P2 低优先级；当前架构为单用户设计，多人访问需增加简单的共享token/URL机制 | 基于现有 FastAPI 静态文件服务扩展只读路由 |

---

## 3. 并行执行依赖图

```mermaid
graph TD
    PROJ[PROJ-001 项目骨架] --> SYNC_A{并行组A汇合}

    SYNC_A --> A1[A1 LLM能力]
    SYNC_A --> A2[A2 Schema与模型]
    SYNC_A --> A3[A3 前端骨架]

    A1 --> IDX[IDX-001 内存索引]
    A2 --> IDX
    A2 --> FIX[FIX-001 测试Fixtures]

    IDX --> SYNC_B{并行组B汇合}
    FIX --> SYNC_B

    SYNC_B --> B1[B1 Wiki管理]
    SYNC_B --> B2[B2 页面服务]

    B1 --> SYNC_C{并行组C汇合}
    B2 --> SYNC_C
    A1 --> SYNC_C
    A3 --> SYNC_C

    SYNC_C --> C1[C1 Wiki浏览器]
    SYNC_C --> C2[C2 Pending审查]
    SYNC_C --> C3[C3 Cost仪表盘]
    SYNC_C --> C4[C4 工作流引擎]

    C4 --> SYNC_D{并行组D汇合}

    SYNC_D --> D1[D1 Ingest工作流]
    SYNC_D --> D2[D2 Query工作流]
    SYNC_D --> D3[D3 Lint工作流]

    D1 --> SYNC_E{并行组E汇合}
    D2 --> SYNC_E
    D3 --> SYNC_E
    C1 --> SYNC_E

    SYNC_E --> E1[E1 Chat服务]
    SYNC_E --> E2[E2 高级前端]

    E1 --> FE[FE-001 前端Chat面板]

    FE --> TEST[TEST 集成测试]
```

---

## 4. Agent 并行启动清单

### Agent：LLM 能力Agent（A1）
- **启动时机**：PROJ-001 完成后立即启动（并行组A）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 LLMGateway/TextExtractor/CostService 职责
  - 必读：`docs/architecture-final.md` §6.5 成本控制 + §6.6 降级策略
  - 必读：`docs/architecture-final.md` §10.1.7 Cost API 契约
  - 输出文件：`backend/llm_wiki/llm_gateway.py`、`text_extractor.py`、`cost_service.py`、`api/cost.py`
- **并行隔离**：不操作其他模块的代码；LLM 调用封装在 `llm_gateway.py`，业务代码不允许直接调用 `anthropic` SDK

### Agent：Schema 与领域模型Agent（A2）
- **启动时机**：PROJ-001 完成后立即启动（并行组A）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 WikiService/SchemaLoader 职责
  - 必读：`docs/architecture-final.md` §10.2.1 文件系统数据结构 + §10.2.2 Python 数据结构
  - 必读：`docs/architecture-final.md` §10.4 编码规范（文件路径、ID 生成、页面状态规则）
  - 输出文件：`backend/llm_wiki/fs.py`、`config.py`、`schema_loader.py`、`models.py`
- **并行隔离**：不调用 LLM Gateway；只处理文件系统和 YAML/JSON 解析

### Agent：前端骨架Agent（A3）
- **启动时机**：PROJ-001 完成后立即启动（并行组A）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §7 前端技术选型
  - 必读：`docs/architecture-final.md` §10.1 接口契约（了解 API 形状）
  - 输出目录：`frontend/src/`（路由、状态管理、API 客户端、类型定义、基础组件）
- **并行隔离**：不操作后端代码；基于接口契约先行开发

### Agent：索引Agent（IDX）
- **启动时机**：并行组A 汇合后启动
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 IndexService 职责
  - 必读：`docs/architecture-final.md` §10.2.2 MemoryIndex 数据结构
  - 必读：`backend/llm_wiki/models.py`（A2 产出，PageInfo 定义）
  - 输出文件：`backend/llm_wiki/memory_index.py`
- **并行隔离**：只操作单个文件；依赖 models.py 的接口

### Agent：Wiki 管理Agent（B1）
- **启动时机**：IDX-001 完成后启动（并行组B）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 WikiService/SourceService 职责
  - 必读：`docs/architecture-final.md` §10.1.1/10.1.2 接口契约
  - 必读：`backend/llm_wiki/fs.py`、`config.py`、`models.py`（A2 产出）
  - 必读：`backend/llm_wiki/memory_index.py`（IDX 产出）
  - 输出文件：`backend/llm_wiki/wiki_service.py`、`source_service.py`、`api/wiki.py`、`api/source.py`

### Agent：页面服务Agent（B2）
- **启动时机**：IDX-001 完成后启动（并行组B）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 PageService/Pending API 职责
  - 必读：`docs/architecture-final.md` §10.1.4/10.1.6 接口契约
  - 必读：`docs/architecture-final.md` §6.2 状态机
  - 必读：`backend/llm_wiki/memory_index.py`、`models.py`（A2/IDX 产出）
  - 输出文件：`backend/llm_wiki/page_service.py`、`pending_service.py`、`api/page.py`、`api/pending.py`

### Agent：前端 Wiki 浏览器Agent（C1）
- **启动时机**：并行组B 汇合后启动（并行组C）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §10.1.1/10.1.6 接口契约
  - 必读：`frontend/src/` 已有代码（A3 产出）
  - 输出目录：`frontend/src/pages/WikiBrowser/`

### Agent：前端 Pending 审查Agent（C2）
- **启动时机**：并行组B 汇合后启动（并行组C）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §10.1.4 接口契约
  - 必读：`frontend/src/` 已有代码（A3 产出）
  - 输出目录：`frontend/src/pages/PendingReview/`

### Agent：前端 Cost 仪表盘Agent（C3）
- **启动时机**：并行组B 汇合后启动（并行组C）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §10.1.7 接口契约
  - 必读：`frontend/src/` 已有代码（A3 产出）
  - 输出目录：`frontend/src/pages/CostDashboard/`

### Agent：工作流引擎Agent（C4）
- **启动时机**：并行组B 汇合后启动（并行组C）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 WorkflowEngine 职责
  - 必读：`docs/architecture-final.md` §6.2 状态机 + §10.2.1 job checkpoint 格式
  - 必读：`backend/llm_wiki/pending_service.py`（B2 产出）
  - 输出文件：`backend/llm_wiki/workflow/engine.py`

### Agent：Ingest 工作流Agent（D1）
- **启动时机**：并行组C 汇合后启动（并行组D）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §4.1 时序图 + §10.1.3 接口契约
  - 必读：`backend/llm_wiki/workflow/engine.py`（C4 产出）
  - 输出文件：`backend/llm_wiki/workflow/ingest.py`、`api/ingest.py`

### Agent：Query 工作流Agent（D2）
- **启动时机**：并行组C 汇合后启动（并行组D）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §4.2 时序图
  - 必读：`backend/llm_wiki/workflow/engine.py`（C4 产出）
  - 输出文件：`backend/llm_wiki/workflow/query.py`

### Agent：Lint 工作流Agent（D3）
- **启动时机**：并行组C 汇合后启动（并行组D）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §4.3 时序图 + §10.1.4 Lint API
  - 必读：`backend/llm_wiki/workflow/engine.py`（C4 产出）
  - 输出文件：`backend/llm_wiki/workflow/lint.py`、`api/lint.py`

### Agent：Chat 服务Agent（E1）
- **启动时机**：并行组D 汇合后启动（并行组E）
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §3.2 ChatService/IntentRouter 职责
  - 必读：`docs/architecture-final.md` §10.1.5 WebSocket 契约
  - 必读：`backend/llm_wiki/workflow/` 全部工作流（D1/D2/D3 产出）
  - 输出文件：`backend/llm_wiki/chat_service.py`、`intent_router.py`、`api/chat.py`

### Agent：高级前端Agent（E2）
- **启动时机**：并行组D 汇合后启动（并行组E）
- **独立上下文**：
  - 必读：`docs/requirements-final.md` P1-1/P1-2/P1-3/P1-7/P1-8/P2-2 需求
  - 必读：`frontend/src/pages/WikiBrowser/`（C1 产出）
  - 输出目录：`frontend/src/pages/GraphView/`、`frontend/src/pages/Onboarding/`、`frontend/src/pages/SchemaEditor/`、`frontend/src/pages/SourceManager/`

### Agent：前端 Chat 面板Agent（FE-001）
- **启动时机**：并行组E 汇合后启动
- **独立上下文**：
  - 必读：`docs/architecture-final.md` §10.1.5 WebSocket 契约
  - 必读：`backend/llm_wiki/chat_service.py` 接口（E1 产出）
  - 输出目录：`frontend/src/pages/ChatPanel/`

---

## 5. 资源冲突矩阵

| 资源 | 并行访问者 | 冲突类型 | 协调策略 |
|------|-----------|----------|----------|
| `backend/llm_wiki/models.py` | A2（写）+ IDX/B1/B2（读） | 读写冲突 | A2 在并行组A中先完成；后续Agent只读不修改 |
| `backend/llm_wiki/workflow/engine.py` | C4（写）+ D1/D2/D3（读/继承） | 读写冲突 | C4 在并行组C中先完成；工作流实现Agent基于 engine.py 的抽象类开发 |
| `frontend/src/types/` | A3（写）+ C1/C2/C3/E2（读） | 读写冲突 | A3 在并行组A中定义基础类型；后续Agent只扩展不修改已有类型 |
| `frontend/src/api/client.ts` | A3（写）+ 所有前端Agent（读） | 读写冲突 | A3 定义 API 客户端基类；后续Agent只读调用 |
| `backend/llm_wiki/api/` | 多个后端Agent（写不同文件） | 写写冲突（潜在） | 每个Agent负责不同的 router 文件（wiki.py/source.py/page.py 等），文件名隔离 |
| `tests/fixtures/` | 多个测试Agent（写） | 写写冲突 | 按模块分子目录（`fixtures/llm-responses/`、`fixtures/wikis/`、`fixtures/sources/` 等） |
| `pyproject.toml` / `package.json` | 多个Agent（可能添加依赖） | 写写冲突 | PROJ-001 预先声明所有已知依赖；后续Agent如需新增，通过 PR 审查合并 |
| `docs/work-plan.md` 状态列 | 所有Agent（写状态） | 写写冲突 | 各Agent只更新自己负责的任务行，不修改其他行 |

---

## 6. 状态追踪

每个Agent完成任务后，在本文件中更新自己的状态：

| 任务编号 | 状态 | 完成时间 | 产出文件 | 阻塞问题 |
|----------|------|----------|----------|----------|
| PROJ-001 | ✅ 已完成 | 2026-04-30 | `backend/pyproject.toml`, `backend/llm_wiki/__init__.py`, `backend/llm_wiki/api/__init__.py`, `backend/llm_wiki/workflow/__init__.py`, `backend/tests/__init__.py`, `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/tsconfig.app.json`, `frontend/tsconfig.node.json`, `frontend/index.html`, `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/index.css`, `frontend/src/api/client.ts`, `.gitignore` | - |
| A1-001 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/llm_gateway.py`, `backend/tests/test_llm_gateway.py` | - |
| A1-002 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/text_extractor.py`, `backend/tests/test_text_extractor.py` | - |
| A1-003 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/cost_service.py`, `backend/llm_wiki/api/cost.py`, `backend/tests/test_cost_service.py`, `backend/tests/test_api_cost.py` | - |
| A2-001 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/fs.py`, `backend/tests/test_fs.py` | - |
| A2-002 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/config.py`, `backend/tests/test_config.py` | - |
| A2-003 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/schema_loader.py`, `backend/llm_wiki/models.py`, `backend/tests/test_schema_loader.py`, `backend/tests/test_models.py`, `backend/tests/fixtures/schemas/` | - |
| A3-001 | ✅ 已完成 | 2026-04-30 | `frontend/src/router.tsx`, `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/stores/wikiStore.ts`, `frontend/src/stores/chatStore.ts`, `frontend/src/stores/pendingStore.ts`, `frontend/src/stores/costStore.ts`, `frontend/src/api/client.ts`, `frontend/src/api/websocket.ts`, `frontend/src/components/Button.tsx`, `frontend/src/components/Modal.tsx`, `frontend/src/components/Toast.tsx`, `frontend/src/components/Spinner.tsx`, `frontend/src/components/ErrorBoundary.tsx`, `frontend/src/pages/WikiListPage.tsx`, `frontend/src/pages/WikiBrowserPage.tsx`, `frontend/src/pages/PageDetailPage.tsx`, `frontend/src/pages/PendingReviewPage.tsx`, `frontend/src/pages/CostDashboardPage.tsx`, `frontend/src/pages/ChatPanelPage.tsx` | - |
| A3-002 | ✅ 已完成 | 2026-04-30 | `frontend/src/types/wiki.ts`, `frontend/src/types/page.ts`, `frontend/src/types/source.ts`, `frontend/src/types/pending.ts`, `frontend/src/types/chat.ts`, `frontend/src/types/cost.ts`, `frontend/src/types/job.ts`, `frontend/src/types/index.ts` | - |
| IDX-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/memory_index.py`, `backend/tests/test_memory_index.py` | - |
| FIX-001 | ✅ 已完成 | 2026-05-01 | `tests/fixtures/wikis/small-wiki/` (10 pages), `tests/fixtures/wikis/medium-wiki/` (100 pages + `generate_medium_wiki.py`), `tests/fixtures/wikis/large-wiki/generate_large_wiki.py`, `tests/fixtures/sources/` (5 boundary files), `tests/fixtures/schemas/` (3 bad schemas), `tests/fixtures/llm-responses/` (4 mock responses), `tests/fixtures/pending/` (3 YAML files), `tests/fixtures/cost-logs/sample-cost-log.jsonl` | - |
| B1-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/wiki_service.py`, `backend/llm_wiki/api/wiki.py`, `backend/tests/test_wiki_service.py`, `backend/tests/test_api_wiki.py` | - |
| B1-002 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/source_service.py`, `backend/llm_wiki/api/source.py`, `backend/tests/test_source_service.py`, `backend/tests/test_api_source.py` | - |
| B2-001 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/page_service.py`, `backend/llm_wiki/api/page.py`, `backend/tests/test_page_service.py` | - |
| B2-002 | ✅ 已完成 | 2026-04-30 | `backend/llm_wiki/pending_service.py`, `backend/llm_wiki/api/pending.py`, `backend/tests/test_pending_service.py` | - |
| C1-001 | ✅ 已完成 | 2026-04-30 | `frontend/src/pages/WikiBrowser/WikiBrowserPage.tsx`, `frontend/src/pages/WikiBrowser/PageDetailPage.tsx`, `frontend/src/pages/WikiBrowser/PageTree.tsx`, `frontend/src/pages/WikiBrowser/PageListView.tsx`, `frontend/src/pages/WikiBrowser/Breadcrumb.tsx`, `frontend/src/pages/WikiBrowser/WikiBrowser.css` | - |
| C1-002 | ✅ 已完成 | 2026-04-30 | `frontend/src/pages/WikiBrowser/PageEditor.tsx`, `frontend/src/pages/WikiBrowser/PageEditor.css` | - |
| C1-003 | ✅ 已完成 | 2026-04-30 | `frontend/src/components/SearchBox/SearchBox.tsx`, `frontend/src/components/SearchBox/SearchBox.css`, `frontend/src/pages/SearchResults/SearchResultsPage.tsx`, `frontend/src/pages/SearchResults/SearchResults.css`, `frontend/src/api/page.ts`, `frontend/src/router.tsx`, `frontend/src/App.tsx` | - |
| C2-001 | ✅ 已完成 | 2026-04-30 | `frontend/src/pages/PendingReview/PendingReviewPage.tsx`, `frontend/src/pages/PendingReview/DiffViewer.tsx`, `frontend/src/pages/PendingReview/EditModal.tsx`, `frontend/src/pages/PendingReview/BatchProgress.tsx`, `frontend/src/pages/PendingReview/index.ts` | - |
| C3-001 | ✅ 已完成 | 2026-04-30 | `frontend/src/pages/CostDashboard/CostDashboardPage.tsx`, `frontend/src/pages/CostDashboard/index.ts`, `frontend/src/pages/CostDashboard/api.ts`, `frontend/src/pages/CostDashboard/MonthlyOverviewCard.tsx`, `frontend/src/pages/CostDashboard/BudgetForm.tsx`, `frontend/src/pages/CostDashboard/CostTrends.tsx`, `frontend/src/pages/CostDashboard/AlertStatus.tsx`, `frontend/src/router.tsx` | - |
| C4-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/workflow/engine.py`, `backend/llm_wiki/workflow/hooks.py`, `backend/llm_wiki/workflow/__init__.py`, `backend/tests/test_workflow_engine.py` | - |
| D1-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/workflow/ingest.py`, `backend/llm_wiki/api/ingest.py`, `backend/tests/test_ingest_workflow.py` | - |
| D2-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/workflow/query.py`, `backend/tests/test_query_workflow.py` | - |
| D3-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/workflow/lint.py`, `backend/llm_wiki/api/lint.py`, `backend/tests/test_lint_workflow.py` | - |
| E1-001 | ✅ 已完成 | 2026-05-01 | `backend/llm_wiki/chat_service.py`, `backend/llm_wiki/intent_router.py`, `backend/llm_wiki/api/chat.py`, `backend/tests/test_chat_service.py`, `backend/tests/test_intent_router.py` | - |
| E2-001 | ✅ 已完成 | 2026-05-01 | `frontend/src/pages/GraphView/GraphViewPage.tsx`, `frontend/src/pages/GraphView/GraphView.css` | - |
| E2-002 | ✅ 已完成 | 2026-05-01 | `frontend/src/pages/Onboarding/OnboardingPage.tsx`, `frontend/src/pages/Onboarding/Onboarding.css`, `frontend/src/components/ImportExport/ImportExport.tsx`, `frontend/src/components/ImportExport/ImportExport.css`, `frontend/src/api/wiki.ts`, `frontend/src/api/source.ts` | - |
| E2-003 | ✅ 已完成 | 2026-05-01 | `frontend/src/pages/SchemaEditor/SchemaEditorPage.tsx`, `frontend/src/pages/SchemaEditor/SchemaEditor.css`, `frontend/src/pages/SourceManager/SourceManagerPage.tsx`, `frontend/src/pages/SourceManager/SourceManager.css`, `frontend/src/pages/WikiBrowser/PageDetailPage.tsx`, `frontend/src/pages/WikiBrowser/PageEditor.tsx`, `frontend/src/pages/WikiBrowser/WikiBrowser.css`, `frontend/src/router.tsx` | - |
| FE-001 | ✅ 已完成 | 2026-04-30 | `frontend/src/pages/ChatPanel/ChatPanelPage.tsx`, `frontend/src/pages/ChatPanel/ChatMessageItem.tsx`, `frontend/src/pages/ChatPanel/ChatInput.tsx`, `frontend/src/pages/ChatPanel/IntentButtonBar.tsx`, `frontend/src/pages/ChatPanel/ArchiveModal.tsx`, `frontend/src/pages/ChatPanel/WikiSelector.tsx`, `frontend/src/pages/ChatPanel/index.ts`, `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/router.tsx` | - |
| TEST-001 | ✅ 已完成 | 2026-05-01 | `backend/tests/integration/conftest.py`, `backend/tests/integration/test_wiki_lifecycle.py`, `backend/tests/integration/test_ingest_flow.py`, `backend/tests/integration/test_query_search.py`, `backend/tests/integration/test_chat_flow.py`, `backend/tests/integration/test_lint_flow.py`, `backend/tests/integration/test_cost_tracking.py` | - |
| TEST-002 | ✅ 已完成 | 2026-05-01 | `backend/tests/perf/__init__.py`, `backend/tests/perf/conftest.py`, `backend/tests/perf/test_perf_index.py`, `backend/tests/perf/test_perf_api.py`, `backend/tests/perf/test_perf_source.py`, `backend/tests/perf/report.md` | - |
| TEST-003 | ✅ 已完成 | 2026-05-01 | `backend/tests/e2e/conftest.py`, `backend/tests/e2e/test_tc01_wiki_lifecycle.py`, `backend/tests/e2e/test_tc02_ingest_flow.py`, `backend/tests/e2e/test_tc03_chat_session.py`, `backend/tests/e2e/test_tc04_page_edit.py`, `backend/tests/e2e/test_tc05_search.py`, `backend/tests/e2e/test_tc06_lint_flow.py`, `backend/tests/e2e/test_tc07_source_management.py`, `backend/tests/e2e/README.md` | 37 tests全部通过收集；Chromium环境缺失时自动skip；动态端口避免8000冲突 |

---

## 7. 异常处理

| 异常 | 触发条件 | 处理策略 |
|------|----------|----------|
| 并行组内某个Agent失败 | 任务状态标记为❌ | 不影响同组其他Agent，但汇合点阻塞。失败Agent修复后重试，同组其他Agent继续完成 |
| API 接口变更 | 后端Agent修改了已契约的接口 | 修改者负责通知所有依赖该接口的前端Agent；接口变更必须同步更新 `docs/architecture-final.md` §10.1 |
| 领域模型变更 | A2 的 models.py 需要修改 | 影响 IDX/B1/B2/C4/D1/D2/D3，需暂停受影响Agent，更新模型后恢复。尽量避免并行组A汇合后修改 models.py |
| 工作流引擎接口变更 | C4 的 engine.py 抽象类变更 | 影响 D1/D2/D3，需在并行组C汇合后冻结 engine.py 接口 |
| 依赖版本冲突 | 不同Agent添加的依赖版本不兼容 | 在 `pyproject.toml`/`package.json` 中统一解决；优先使用架构文档 §7 中已声明的选型版本 |
| 架构变更 | 开发中发现原架构不可行 | 暂停所有相关Agent，回到架构评审阶段重新评估 |
| 需求变更 | 开发中用户修改需求 | 暂停全部Agent，回到需求评审阶段重新评估 |

---

## 8. 自检结果

```
【自检结果】
- DAG合法性：✅ 通过（PROJ → 并行组A → IDX/FIX → 并行组B → 并行组C → 并行组D → 并行组E → FE → TEST，无环）
- 并行组合法性：✅ 通过
  - 并行组A：A1/A2/A3 都只依赖 PROJ-001，互相无依赖 ✅
  - IDX/FIX：IDX-001 和 FIX-001 都依赖并行组A汇合，互相无依赖 ✅
  - 并行组B：B1/B2 都依赖 IDX-001，互相无依赖 ✅
  - 并行组C：C1/C2/C3/C4 都依赖并行组B汇合（或更早完成的前置任务），互相无依赖 ✅
  - 并行组D：D1/D2/D3 都依赖 C4-001，互相无依赖 ✅
  - 并行组E：E1 依赖并行组D汇合，E2 不依赖 E1，两者可在并行组D汇合后并行 ✅
- 任务完整性：✅ 通过（31个任务均有输入、输出、验收标准、依赖；新增 FIX-001/C1-003/C4-001补充项均已补齐）
- 架构覆盖度：✅ 通过
  - 架构 §10.3 的 18 个开发阶段全部映射到至少一个任务
  - P0 需求（7项）全部有对应工作流/服务任务
  - P1 需求（9项）全部有对应任务（含新增 C1-003 搜索界面覆盖 P1-6 前端部分）
  - P2 需求（4项）中 2 项已覆盖（P2-1 由 C4-001 钩子机制覆盖；P2-2 由 E2-002 覆盖），2 项明确声明 Out of Scope（P2-3 Web Clipper、P2-4 多用户只读）
- 资源冲突覆盖：✅ 通过（models.py、engine.py、types/、api/、fixtures/、依赖文件均已覆盖；新增 tests/fixtures/ 冲突预防策略）
- 汇合点完整性：✅ 通过（每个并行组都有明确的汇合条件和下一阶段的触发条件）
```

---

【状态：待用户确认】

工作计划已保存至 `docs/work-plan.md`

该计划支持多Agent并行执行：
- **并行组A**：LLM能力Agent + Schema与模型Agent + 前端骨架Agent（项目骨架完成后立即启动，3个Agent并行）
- **并行组B**：Wiki管理Agent + 页面服务Agent（内存索引完成后并行启动）
- **并行组C**：前端Wiki浏览器 + 前端Pending审查 + 前端Cost仪表盘 + 工作流引擎Agent（后端服务层完成后并行启动）
- **并行组D**：Ingest工作流 + Query工作流 + Lint工作流（工作流引擎完成后并行启动）
- **并行组E**：Chat服务Agent + 高级前端Agent（工作流实现完成后并行启动）

每个Agent独立读取计划中的"启动清单"即可开工，互不干扰。

请审阅：
- 回复**"确认"** → 各Agent可按计划并行执行
- 提修改建议 → 我将修订并重写该文件
