# 修订版需求文档（待确认）

> 基于 `docs/requirements-v1.md` 经 4 角色 **第三次完整执行 3 轮** 评审后修订。
> 🟢 新增　🟡 修改　🔴 删除

## 1. 愿景与核心哲学

### 1.1 核心理念

> "Most people's experience with LLMs and documents looks like RAG: you upload a collection of files, the LLM retrieves relevant chunks at query time, and generates an answer. This works, but the LLM is rediscovering knowledge from scratch on every question. There's no accumulation."
> — Andrej Karpathy

当前人与 LLM 的交互模式是**消耗型**的：每次提问都从原始文档中重新检索、重新理解、重新综合。知识没有被沉淀，没有被结构化，没有被复利化。同一个概念在 10 次对话中被解释了 10 次，交叉引用从未建立，矛盾从未被标记，洞察从未被累积。

本系统要解决的根本问题是：**如何让 LLM 与人类协作，构建一个持久、结构化、可复利增长的个人知识库？**

新的方案带来的范式转变是：LLM 不再是"问答工具"，而是"知识库的维护者"——它增量地构建和维护一个结构化的 wiki，交叉引用已经建立，矛盾已经被标记，综合已经反映了你读过的所有内容。用户负责 sourcing、探索和问对问题；LLM 负责 bookkeeping。

### 1.2 范式转变

| 维度 | 旧范式（RAG / 传统问答） | 新范式（LLM Wiki） | 为什么重要 |
|------|------------------------|-------------------|-----------|
| 知识生命周期 | 每次查询重新发现，用完即弃 | 持久积累，复利增长 | 避免重复劳动，让知识产生网络效应 |
| 知识结构 | 扁平的文档块，无关联 | 互联的实体页、概念页、综合页 | 知识不再是孤岛，关联本身就是洞察 |
| 矛盾处理 | 每次独立回答，可能自相矛盾 | 矛盾被显式标记并持续追踪 | 保证知识库的一致性和可信度 |
| 用户角色 | 被动提问者 | 策展人 + 探索者 | 人类做判断，AI 做执行 |
| 交互界面 | 聊天窗口的线性对话 | Web wiki + 全局 AI Chat 的双模态 | 既能自由探索知识网络，又能随时对话 |
| 协作范围 | 单人本地（Obsidian） | 多 wiki Web 平台 | 知识库可按领域分工 |

### 1.3 关键洞察

- **洞察1**：维护知识库最痛苦的不是阅读和思考，而是 bookkeeping（更新交叉引用、保持摘要同步、标记矛盾）
  - 解释：这恰好是 LLM 的强项——它不厌烦、不遗忘、能一次性修改 15 个文件。人类放弃 wiki 是因为维护负担增长快于价值；LLM 改变了这个等式。

- **洞察2**：好的答案本身就应该被归档回 wiki，成为新的知识节点
  - 解释：查询不仅是消费，也是生产。每一次高质量的问答都是 wiki 的潜在增量，系统必须支持"查询 → 提炼 → 归档"的闭环。

- **洞察3**：多 wiki 不是简单的"多开文件夹"，而是知识领域的边界划分
  - 解释：不同领域有不同的实体类型、概念体系和 schema。多 wiki 支持让"个人健康"和"团队项目"拥有不同的结构约定，避免概念污染。

- **洞察4**：全局 AI Chat 是 wiki 的"入口"和"出口"——既是查询界面，也是构建界面
  - 解释：用户通过 Chat 与 LLM 对话来摄取、查询、修正 wiki；Chat 本身成为 wiki 的操作界面，而不是独立功能。

## 2. 业务目标

| 目标 | 说明 | 为什么这个目标重要 |
|------|------|-------------------|
| 构建持久复利知识库 | 让每次与 LLM 的交互都沉淀为结构化知识 | 解决"问了就忘、反复解释"的核心痛点 |
| 降低知识维护成本 | LLM 自动处理交叉引用、摘要更新、矛盾标记 | 这是 wiki 模式可行性的前提——人维护不了 |
| 支持多领域并行 | 多 wiki 隔离不同知识领域 | 个人健康、工作项目、学术研究需要不同的结构 |
| Web 化访问 | 通过浏览器访问 wiki | 从单用户 Obsidian 扩展到 Web 平台 |
| 统一 AI 交互入口 | 全局 Chat 作为所有 wiki 操作的统一界面 | 降低使用门槛，让操作自然融入对话 |

## 3. 用户画像与场景

| 角色 | 场景 | 核心诉求 |
|------|------|----------|
| 个人研究者 | 阅读论文/书籍，跟踪研究进展 | 不想再在 20 篇论文中反复找同一个概念 |
| 学习者 | 深度学习某个领域，做课程笔记 | 需要一个能随学习进度自动生长的笔记系统 |
| 项目经理 | 跟踪项目文档、会议记录、决策依据 | 跨文档的知识需要关联，不能各自为战 |

**共性诉求**：所有角色都不想"重新发现"已读过的内容，都希望知识能自己生长、自己关联、自己保持一致。

## 4. 核心概念与术语

| 术语 | 定义 | 在原文中的体现 |
|------|------|----------------|
| **Wiki** | 一个独立的知识库实例，包含原始来源、LLM 生成的页面和 Schema.md | "a directory of LLM-generated markdown files" |
| **Raw Sources** | 原始文档集合，LLM 只读不改，作为事实来源 | "your curated collection of source documents... immutable" |
| **Schema.md** | 每个 wiki 独立的元文档，定义该 wiki 的结构、页面类型、命名约定、工作流 prompt | "tells the LLM how the wiki is structured" |
| **Ingest** | 将新来源导入 wiki 的过程：读取、摘要、更新实体/概念页、更新索引 | "You drop a new source... tell the LLM to process it" |
| **Query** | 🟡 基于 wiki（而非原始文档）回答问题；系统先检索相关 wiki 页面，再交给 LLM 综合回答 | "You ask questions against the wiki" |
| **Lint** | 定期健康检查：矛盾、过时声明、孤立页面、缺失引用 | "Periodically, ask the LLM to health-check the wiki" |
| **Entity Page** | 描述某个具体实体（人、组织、技术）的 wiki 页面 | "entity pages" |
| **Concept Page** | 描述抽象概念、理论的 wiki 页面 | "concept pages" |
| **全局 AI Chat** | 贯穿所有 wiki 的 AI 对话界面，切换 wiki 时对话历史保留并继续 | 用户新增需求 |
| **Index** | wiki 的内容目录，每页含链接、一句话摘要、元数据 | "index.md — content-oriented catalog" |
| **Log** | 按时间顺序的只追加记录：摄取、查询、Lint 等操作历史 | "log.md — chronological, append-only record" |
| **待确认状态** | LLM 生成的变更在写入 wiki 前的中间状态，需用户 review/裁决后才生效 | 防止幻觉污染的关键机制 |
| **保护状态** | 用户手动编辑的页面自动进入的状态，LLM 后续对该页面只读，只能生成变更建议 | 防止用户修改被 LLM 覆盖 |

## 5. 功能需求

### 5.1 P0：核心工作流

| 编号 | 需求 | 为什么重要 | 验收标准 |
|------|------|-----------|----------|
| P0-1 | **多 Wiki 管理（Web CRUD）**：Web 界面直接创建、切换、删除 wiki 实例 | 不同领域需要隔离的知识结构；Wiki 生命周期管理必须在 Web 中完成 | Web 界面提供 wiki 列表；支持"新建 wiki"（填写名称、选择模板/空 wiki）；支持"删除 wiki"（确认后级联删除所有数据）；点击切换 wiki；每个 wiki 有独立的 sources、pages、Schema.md |
| P0-2 | **Source Ingest**：上传/粘贴原始文档，LLM 生成变更后进入**待确认状态**，用户 review 后发布 | 这是知识输入的唯一入口；人工裁决是防止幻觉污染的第一道防线 | 支持 PDF、Markdown、TXT、图片；LLM 生成所有变更后进入"待确认"状态，用户可在 diff 视图中 review 每处增删改，确认后发布到 wiki；用户可拒绝或编辑后再发布 |
| P0-3 | **全局 AI Chat**：Web 端常驻 AI 对话界面，可操作当前 wiki；切换 wiki 时对话历史保留并继续 | 这是用户与系统交互的主要方式 | Chat 能识别预设意图（ingest、query、lint、edit、switch_wiki、archive）；切换 wiki 时界面显示当前 wiki 名称，历史消息标注来源 wiki；对话历史可查看 |
| P0-4 | **Wiki 页面浏览**：查看 LLM 生成的所有 wiki 页面 | 用户需要验证和探索 LLM 构建的知识 | 页面渲染 Markdown，支持内部链接跳转，显示页面元数据（来源、最后更新、关联页面） |
| P0-5 | 🟡 **基于 Wiki 的 Query**：向 AI Chat 提问，系统先检索相关 wiki 页面，LLM 基于页面内容综合回答；wiki 中无相关内容时可选择回退到 source 检索 | 这是区别于 RAG 的核心体验；明确检索流程是架构设计的前提 | 回答引用具体的 wiki 页面作为来源；系统检索阶段使用 wiki 页面索引（非向量检索 source 块）；当 wiki 中无相关内容时，提示用户"是否检索原始来源？"；好答案支持一键归档为新 wiki 页面 |
| P0-6 | **自动维护（Lint）**：LLM 扫描 wiki 生成健康报告，用户裁决后执行修复；支持手动触发和可配置定时任务（默认关闭自动） | 保证知识库质量不随时间退化；人工裁决是解决自我审查失效的唯一方式；MVP 阶段不应默认自动打扰用户 | 检测矛盾、过时声明、孤立页面、缺失交叉引用、Schema 漂移；每项发现必须引用具体原文并给出修复建议；报告进入"待裁决"状态，用户逐条确认/拒绝/编辑后，LLM 才执行修复；支持用户主动标记"疑似矛盾"，LLM 验证并提方案 |
| P0-7 | **用户直接编辑**：用户可直接在 Web 界面编辑任何 wiki 页面 | 用户发现 LLM 生成内容有小错误时，需要快速修正而不走完整 Ingest/Lint 流程 | 提供 Markdown 编辑器；保存后页面自动进入"保护"状态；LLM 后续对该页面只读，Ingest/Lint 时生成"变更建议"而非直接修改；用户可解除保护 |

### 5.2 P1：支撑与扩展

| 编号 | 需求 | 为什么重要 | 验收标准 |
|------|------|-----------|----------|
| P1-1 | **Schema.md 编辑**：每个 wiki 拥有独立的 `Schema.md` 文件，可自定义结构约定 | 不同领域需要不同的页面类型和规则；Schema.md 是 LLM 上下文的边界 | 提供 Schema.md 编辑器；定义页面类型、frontmatter 字段、命名约定、Ingest/Query/Lint 的工作流 prompt；Schema.md 变更后 LLM 上下文即时更新 |
| P1-2 | **Source 管理**：查看、删除、重新处理原始来源；删除时触发级联确认 | 来源是事实基础，需要可控；删除 source 可能影响大量 wiki 页面 | 列出所有 sources 及其处理状态；删除 source 时系统分析受影响页面，生成"影响报告"，用户确认后才执行 |
| P1-3 | **Graph 可视化**：展示 wiki 页面间的关联网络 | Karpathy 特别提到 Obsidian 的 graph view 是"best way to see the shape" | 交互式网络图，节点为页面，边为链接关系；支持缩放、筛选、点击跳转 |
| P1-4 | **对话归档**：将 Chat 中有价值的回答保存为 wiki 页面，用户编辑确认后发布 | "good answers can be filed back into the wiki"；对话答案可能为流畅性牺牲精确性 | Chat 中每条 AI 回复提供"归档到 wiki"按钮；归档前弹出编辑器，用户可修改内容、选择页面类型和目标位置；确认后发布；支持"存为草稿"（待确认状态） |
| P1-5 | **页面锁定**：用户可将关键 wiki 页面标记为"锁定"，禁止 LLM 自动覆盖 | 防止 LLM 在后续 Ingest 中"善意地"覆盖已验证的正确内容 | 锁定页面在 Ingest/Lint 流程中只读，LLM 发现需要更新时生成"变更建议"而非直接修改；用户解锁后或确认建议后才生效 |
| P1-6 | **Wiki 级搜索**：全文搜索 wiki 页面内容 | 快速定位已沉淀的知识 | 支持关键词搜索，结果按相关性排序，高亮匹配内容 |
| P1-7 | **首次使用引导（Onboarding）**：首次部署后引导用户创建第一个 wiki、完成第一次 Ingest | 降低首次使用门槛；没有引导用户可能不知道如何开始 | 首次访问时显示引导流程：1) 创建第一个 wiki（提供模板选择）；2) 上传第一个 source；3) 演示 Ingest 和 review 流程；4) 引导完成第一次 Query |
| 🟢 P1-8 | **导入现有 Markdown**：支持导入本地 markdown 文件夹为 wiki 的 source 或页面 | 降低用户从现有笔记系统迁移的成本 | 选择本地文件夹，系统扫描所有 markdown 文件，作为 source 触发 Ingest 或直接作为 wiki 页面导入；支持保留目录结构 |
| 🟢 P1-9 | **成本预算与告警**：显示本月 Anthropic API 费用，支持设置预算上限 | self-hosted 用户需要控制 API 费用，这是长期使用的核心关切 | Web 界面显示本月累计 token 消耗和预估费用；支持设置月度预算上限；达到 80% 时黄色告警，达到 100% 时红色告警并暂停非必要的 LLM 调用（Lint 等），Ingest/Query 仍可手动触发 |

### 5.3 P2：工具与基础设施

| 编号 | 需求 | 为什么重要 | 验收标准 |
|------|------|-----------|----------|
| P2-1 | **Index 与 Log 自动维护**：每个 wiki 自动维护 index.md 和 log.md | 这是 Karpathy 模式的核心基础设施 | Ingest/Query/Lint 操作自动追加到 log.md；页面变更自动同步到 index.md |
| P2-2 | **Wiki 导出/导入**：支持将 wiki 导出为 zip/git repo，或从外部导入 | 数据可移植性，符合"wiki is just a git repo"的理念 | 导出包含 sources、pages、schema；导入可重建完整 wiki |
| P2-3 | **Web Clipper（浏览器插件）**：一键将网页保存为 source | Karpathy 提到 Obsidian Web Clipper 是重要工具 | 浏览器插件，点击后将网页转为 markdown 并发送到指定 wiki 的 Ingest 队列 |
| P2-4 | **多用户只读查看**：同一 wiki 支持多人只读访问 | 团队场景的基础需求；协作编辑为未来扩展 | 支持通过 URL/局域网分享只读访问；编辑冲突有简单处理策略 |

## 6. 质量属性

| 编号 | 属性 | 场景 | 指标 | 为什么这个指标重要 |
|------|------|------|------|-------------------|
| QA-1 | 可用性 | 用户日常查阅和 Chat 交互 | 页面加载 < 2s，Chat 首 token < 3s | 知识工具必须比"自己翻文档"更快，否则用户不会用 |
| QA-2 | 可扩展性 | 单个 wiki 积累大量页面 | 支持 10,000+ 页面不 degrading | 知识库是长期使用的，必须能承载数年的积累 |
| QA-3 | 数据持久性 | 用户知识是核心资产 | 零数据丢失，定期自动备份 | 用户投入大量时间构建的知识库，丢失是不可接受的 |
| QA-4 | 一致性 | LLM 生成内容的事实准确性 | Lint 扫描覆盖 100% 的 wiki 页面，矛盾检测触发率 > 90% | 知识库的价值建立在可信度上，矛盾会摧毁信任 |
| QA-5 | 可观测性 | 系统运营和调试 | 所有 LLM 调用有日志（token 数、成本、延迟） | 成本可控是长期运营的前提 |
| QA-6 | 可移植性 | 用户可能需要迁移或备份 | Wiki 是纯 markdown + frontmatter，无专有格式锁定 | 符合 Karpathy "wiki is just a git repo"的哲学 |

## 7. 架构设计约束

| 约束 | 来源 | 说明 |
|------|------|------|
| LLM 使用 Anthropic | 用户明确要求 | 所有 LLM 交互通过 Anthropic API（Claude 系列），包括 Ingest、Query、Lint、Chat |
| Web 优先 | 用户明确要求 | 核心交互通过浏览器完成，不依赖 Obsidian 等本地应用 |
| Markdown 作为核心格式 | Karpathy gist | Wiki 页面必须是 markdown，支持标准 frontmatter，保证可移植性 |
| 三层架构 | Karpathy gist | Raw Sources → The Wiki → Schema.md 的分层不可打破；每个 wiki 有独立的 Schema.md |
| 全局 Chat 贯穿所有 wiki | 用户明确要求 | Chat 界面不绑定单个 wiki，用户可在对话中切换操作目标 |
| Wiki 级 LLM 上下文隔离 | 用户明确确认 | 每个 wiki 有独立的 Schema 和 LLM 上下文；切换 wiki 时 LLM system prompt 重置为当前 wiki 的 Schema.md；历史消息仅保留对话连贯性，不作为新 wiki 的知识来源 |
| Self-hosted 部署 | 用户明确确认 | 面向个人的自托管工具，非 SaaS |
| Wiki 目录按页面类型分层 | 评审共识 | 支持 10,000+ 页面时避免单目录性能问题；目录结构由 Schema.md 定义（如 entities/、concepts/、syntheses/、sources/） |
| Schema.md 格式规范 | 评审共识 | Schema.md 为 markdown 格式，包含结构化的页面类型定义、frontmatter 规范、工作流 prompt |
| 🟡 搜索索引机制 | 评审共识 | wiki 页面使用 SQLite FTS 或等效全文索引实现搜索；source 原文可选择性索引 |
| 🟢 附件存储规范 | 评审共识 | 图片等非文本 source 存储在 wiki 目录的 attachments/ 子目录；markdown 中使用相对路径引用 |

## 8. 范围边界

**In Scope：**
- 多 wiki 的 Web 化管理（创建、切换、配置）
- Source Ingest 的完整工作流（上传 → LLM 处理 → 人工 review → wiki 更新）
- 全局 AI Chat 作为统一交互入口
- Wiki 页面的浏览、搜索、Graph 可视化
- 每个 wiki 独立的 Schema.md 文件
- 用户直接编辑 wiki 页面
- Index 和 Log 的自动维护
- Anthropic API 集成
- 🟢 导入现有 markdown 笔记
- 🟢 成本预算与告警

**Out of Scope：**
- 本地桌面客户端（Obsidian 插件等）
- 非 Anthropic 的 LLM 支持
- 实时协作编辑（如 Google Docs 式多人同时编辑）
- AI Agent 的自主运行（定时 Lint 除外，且默认关闭）
- 复杂的权限管理系统（RBAC、组织层级）
- 用户注册/登录系统
- 🟢 导出为 PDF/HTML 等非 markdown 格式（首期仅支持 zip/git 导出）

## 9. 关键成功指标

| 指标 | 目标 | 测量方式 |
|------|------|----------|
| Ingest 完成率 | > 95% 的 source 能在 5 分钟内完成完整 Ingest | 统计上传 source 到 wiki 页面更新完成的时间 |
| Query 引用准确率 | > 90% 的 AI 回答引用正确的 wiki 页面 | 人工抽样评估回答中的引用是否准确 |
| Wiki 页面增长率 | 每周新增页面数 > 用户手动创建的页面数 | 对比 LLM 生成页面 vs 用户手动创建页面 |
| 用户回访率 | 周活跃用户中 > 70% 每周至少访问 wiki 2 次 | 统计用户查看 wiki 页面的频率 |
| Lint 问题发现率 | 每 100 个页面至少发现 1 个需要修复的问题 | 统计 Lint 报告中的有效问题数 |
| 🟢 成本控制达标率 | > 95% 的用户月费用不超过预算上限 | 统计用户设置预算后的实际费用 |

## 10. 已知风险与应对

| 编号 | 风险 | 说明 | 影响 | 应对策略 | 对应需求 |
|------|------|------|------|----------|----------|
| R-1 | **幻觉污染知识库** | LLM 生成的摘要、实体提取可能包含幻觉，写入 wiki 后被后续查询引用，形成错误放大 | 🔴 高 | **来源锚定**：每个 wiki 页面必须声明追溯到具体 Source；Ingest 的写操作默认进入"待确认"状态，用户 review 后生效；关键实体页支持"锁定"；用户直接编辑的页面自动进入"保护"状态 | P0-2, P0-7, P1-5 |
| R-2 | **Token 成本高** | Ingest 一个 source 可能触发 10-15 个页面更新，每次调 Anthropic API，长期使用成本不可忽视 | 🟡 中 | **成本观测**：所有 LLM 调用记录 token 数、成本、延迟，用户可见；支持"批量 Ingest"模式；支持增量更新；超预算时告警并暂停非必要调用 | QA-5, P1-9 |
| R-3 | **规模墙（上下文爆炸）** | Wiki 页面数增长后，Lint/Query 时需要给 LLM 的上下文可能超限 | 🟡 中 | **分层检索**：Query 时先对 wiki 做关键词/向量检索，只把相关子图交给 LLM；Lint 按模块分批执行；Schema.md 中定义"核心页面"，优先常驻上下文；目录按页面类型分层 | QA-2, 架构约束 |
| R-4 | **自我审查失效** | 让 LLM 检测自己生成的内容的矛盾，存在利益冲突 | 🟡 中 | **Lint 裁决机制**：Lint 报告必须显式引用矛盾双方的原文，用户做最终裁决；支持"人工标记矛盾"，LLM 只负责验证和修复 | P0-6 |
| R-5 | **Schema 漂移** | 长期使用中页面结构自然演化，与 Schema.md 的约定脱节 | 🟢 低 | **Schema 强制**：新页面创建时必须符合 Schema.md；Lint 包含"Schema 合规检查"；Schema.md 变更时自动提示用户是否批量更新存量页面 | P1-1 |
| R-6 | **Git 噪音** | 大量自动生成文件的频繁变更，git diff 对人类几乎不可读 | 🟢 低 | **自动提交规范**：LLM 生成的变更使用统一提交前缀（如 `[llm-wiki]`），与用户手动编辑区分；log.md 记录每次自动变更的原因 | P2-1 |

> 参考：gist 评论区有人分享了论文 *[LLMs Corrupt Your Documents When You Delegate](https://arxiv.org/html/2604.15597v1)*，以及专门解决多 agent 协作冲突的 [llm-wiki-coordination](https://github.com/AEVYRA/llm-wiki-coordination) 项目。

## 11. 已澄清

| 编号 | 问题 | 澄清结果 |
|------|------|----------|
| Q1 | **多 wiki 的隔离粒度** | **每个 wiki 是完全独立的 LLM 上下文。** 切换 wiki 时 LLM 上下文完全切换，Schema、知识、工作流彼此隔离 |
| Q2 | **部署方式** | **Self-hosted 个人工具。** 用户自行部署，单用户为主，无需 SaaS 账号体系 |

## 12. 边界条件与异常处理

| 场景 | 触发条件 | 系统行为 | 对应需求 |
|------|----------|----------|----------|
| 空 wiki Query | 用户向 0 个 source、0 个页面的 wiki 提问 | Chat 回复"当前 wiki 为空，请先 Ingest 一些来源"，并提供上传入口 | P0-3, P0-5 |
| 超大 source | 上传 > 500 页或 > 50MB 的 PDF | 系统提示"文件过大，建议拆分后分批上传"；或进入"分段 Ingest"模式 | P0-2 |
| LLM API 失败 | Ingest/Query/Lint 过程中 Anthropic API 返回错误 | 操作进入"失败"状态，记录错误原因到 log.md；用户可一键重试；已部分完成的变更回滚到待确认状态 | P0-2, P0-6 |
| 🟢 API rate limit | Anthropic API 返回 429 限流错误 | 自动退避重试（指数退避，最大重试 3 次）；向用户显示"API 限流，正在重试..."；若仍失败则进入失败状态 | P0-2, P0-5, P0-6 |
| 用户长期不确认 | 待确认状态超过 7 天未处理 | 系统发送提醒；超过 30 天自动归档为"草稿"，不发布到 wiki，但可后续恢复 | P0-2 |
| 待确认冲突 | 用户正在 review 某批变更时，同一 wiki 又触发新的 Ingest | 新 Ingest 进入队列，等待当前待确认批次处理完毕后才开始 | P0-2 |
| wiki 删除恢复 | 用户误删 wiki | 删除操作先移入"回收站"（保留 30 天），期间可一键恢复；30 天后彻底删除 | P0-1 |
| Schema.md 解析失败 | LLM 生成的 Schema.md 不符合格式规范 | 系统提示"Schema.md 格式错误"，显示具体错误位置；提供默认 Schema 模板供用户恢复 | P1-1 |
| 浏览器刷新/崩溃 | 用户正在 review 待确认变更时刷新页面 | 待确认状态持久化到服务端（非内存），刷新后自动恢复当前 review 进度 | P0-2 |
| 多标签页并发 | 用户在两个浏览器标签同时编辑同一 wiki 页面 | 后保存的标签提示"页面已被修改，是否覆盖/合并？"；或采用乐观锁策略 | P0-7 |
