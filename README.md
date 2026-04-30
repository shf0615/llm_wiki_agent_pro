# 多智能体架构设计工作流（精简归档版）

基于 Claude Code 自定义 Commands 的架构设计流程。**精简输出 + 自动归档 + 主协调Agent创建子Agent并行执行**。

---

## 核心改进

| 问题 | 解决方案 |
|------|----------|
| 阶段间手动粘贴上下文 | **自动归档到文件**，下一阶段直接引用 |
| 输出信息太多 | **只输出冲突和变更**，通过的/无争议的不输出 |
| 3轮讨论冗长 | 每轮只输出**阻断项/冲突/变更清单** |
| 设计完成后无法落地 | **主协调Agent创建子Agent并行执行** |

---

## 文件结构

```
llm_wiki_agent_pro/
├── .claude/
│   └── commands/
│       ├── 01-requirement-analyst.md   # 阶段1：需求分析师
│       ├── 02-requirement-review.md    # 阶段2：需求评审团（3轮）
│       ├── 03-architect.md             # 阶段3：架构师
│       ├── 04-arch-review.md           # 阶段4：架构评审团（3轮）
│       ├── 05-work-plan.md             # 阶段5：输出多Agent执行工作计划（含自检）
│       └── 06-start-work.md            # 阶段6：主协调Agent创建子Agent并行工作
├── docs/                                # 自动生成的文档目录
│   ├── requirements-v1.md               # 阶段1输出
│   ├── requirements-final.md            # 阶段2输出
│   ├── architecture-v1.md               # 阶段3输出
│   ├── architecture-final.md            # 阶段4输出
│   └── work-plan.md                     # 阶段5输出 + 阶段6状态追踪
├── CLAUDE.md
└── README.md
```

---

## 使用方式

### 阶段1：需求分析

```
我要设计一个电商秒杀系统...

/step1-requirement-analyst
```

AI 自动创建 `docs/requirements-v1.md`。

**你只需回复：**
- `确认` → 继续阶段2
- `修改建议` → AI 重写 `docs/requirements-v1.md`

### 阶段2：需求评审

```
/step2-requirement-review
```

AI 自动读取 `docs/requirements-v1.md`，完成3轮讨论后写入 `docs/requirements-final.md`。

**你只需回复：**
- `确认` → 继续阶段3
- `修改建议` → AI 重新3轮讨论并重写文件

### 阶段3：架构设计

```
/step3-architect
```

AI 自动读取 `docs/requirements-final.md`，设计架构后写入 `docs/architecture-v1.md`。

**你只需回复：**
- `确认` → 继续阶段4
- `修改建议` → AI 重写 `docs/architecture-v1.md`

### 阶段4：架构评审

```
/step4-arch-review
```

AI 自动读取 `docs/requirements-final.md` 和 `docs/architecture-v1.md`，完成3轮讨论后写入 `docs/architecture-final.md`。

**你只需回复：**
- `确认` → 继续阶段5
- `修改建议` → AI 重新3轮讨论并重写文件

### 阶段5：输出工作计划

```
/step5-work-plan
```

AI 自动读取 `docs/requirements-final.md` 和 `docs/architecture-final.md`，生成工作计划并写入 `docs/work-plan.md`。

**工作计划包含：**
- 任务分解（WBS）：基础设施、数据层、服务层、接入层、测试层
- 并行组划分：哪些Agent可以并行
- 同步/汇合点：并行任务何时合并
- 资源冲突矩阵：多Agent共享资源的协调策略
- Agent启动清单：每个Agent该读什么、做什么
- **自检环节**：DAG合法性、并行组合法性、任务完整性、架构覆盖度、资源冲突覆盖、汇合点完整性

**你只需回复：**
- `确认` → 继续阶段6
- `修改建议` → AI 重写 `docs/work-plan.md`

### 阶段6：启动工作（主协调Agent创建子Agent并行执行）

```
/step6-start-work
```

**主协调Agent执行流程：**

1. **扫描任务**：读取 `docs/work-plan.md`，识别所有"⏳ 待启动"且依赖已满足的任务
2. **构建依赖图**：分析任务间的依赖关系，确定可并行执行的任务组
3. **汇报计划**：向用户展示即将启动的Agent列表和各自任务
4. **创建子Agent**：为每个可执行任务创建一个独立的子Agent（使用 Agent 工具）
5. **分配上下文**：每个子Agent收到**自包含的Prompt**，包含：
   - 任务编号和名称
   - 必须读取的文件清单（如 `docs/architecture-final.md` 的存储设计章节）
   - 具体的输入、输出、验收标准
   - 禁止事项（不读计划外文件、不改其他Agent目录）
6. **并行启动**：所有子Agent同时开始执行
7. **汇总结果**：等待所有子Agent返回，输出执行状态报告

**子Agent执行规则：**
- 读取分配给自己的上下文文件
- 使用 Write/Edit 工具将产出写入指定目录
- 完成后更新 `docs/work-plan.md` 中自己的任务状态为"✅ 已完成"
- 不与其他Agent直接通信，通过 work-plan 状态列同步

**示例执行过程：**

```
用户：/step6-start-work

主协调Agent：
【扫描完成】当前可启动的并行组：

并行组A：
- 数据Agent → DATA-001 数据库设计
- 接口Agent → API-001 接口定义

并行组B：
- 后端Agent → SVC-001 订单模块
- 后端Agent → SVC-002 库存模块

即将并行创建4个子Agent...
[创建子Agent 1] 数据Agent → 读取 docs/db-schema/ 需求
[创建子Agent 2] 接口Agent → 读取 docs/api/ 需求
[创建子Agent 3] 后端Agent → 读取 docs/api/ + 订单模块设计
[创建子Agent 4] 后端Agent → 读取 docs/api/ + 库存模块设计

【汇总结果】
- 数据Agent：✅ DATA-001 完成 → 产出 docs/db-schema/001-init.sql
- 接口Agent：✅ API-001 完成 → 产出 proto/order.proto
- 后端Agent：✅ SVC-001 完成 → 产出 feature/order-service/
- 后端Agent：❌ SVC-002 失败 → 阻塞：等待数据库评审通过

下一轮可启动：
- 测试Agent（等待并行组B汇合）
```

---

## 输出精简原则

### 评审团3轮讨论只输出：

| 轮次 | 输出内容 | 不输出 |
|------|----------|--------|
| 第1轮 | **阻断项清单**（有问题的） | 通过的项、风险项 |
| 第2轮 | **冲突摘要**（有争议的） | 无争议的内容 |
| 第3轮 | **变更清单** + 修订文档 | 铺垫性论述 |

### 文档通用约束：
- 表格不超过8行
- ADR 不超过5条
- 架构图不超过6个节点
- 时序图只画2个核心场景
- 禁止"我认为...""从XX角度看..."等冗余

---

## 快速参考

| 阶段 | Command | 读取 | 写入 | 输出 |
|------|---------|------|------|------|
| 1 | `/step1` | 用户输入 | `docs/requirements-v1.md` | 初版需求 |
| 2 | `/step2` | `docs/requirements-v1.md` | `docs/requirements-final.md` | 修订版需求（3轮） |
| 3 | `/step3` | `docs/requirements-final.md` | `docs/architecture-v1.md` | 架构初稿 |
| 4 | `/step4` | 全部前置文档 | `docs/architecture-final.md` | 修订版架构（3轮） |
| 5 | `/step5` | 全部前置文档 | `docs/work-plan.md` | 工作计划（含自检） |
| 6 | `/step6` | `docs/work-plan.md` + 按需读取 | 按需写入 | 子Agent执行结果汇总 |

---

## 子Agent上下文隔离机制

| 隔离维度 | 策略 |
|----------|------|
| 文件目录 | 数据Agent写 `docs/db-schema/`，接口Agent写 `docs/api/`，互不干扰 |
| 代码分支 | 各后端Agent独立分支 `feature/xxx-service`，PR合并 |
| 上下文范围 | 每个子Agent只读分配的文件清单，不读取计划外文件 |
| 状态同步 | 通过 `docs/work-plan.md` 的状态列间接同步，不直接通信 |
| 冲突预防 | 资源冲突矩阵提前标注共享资源，Agent按规则排队访问 |

---

## 为什么更稳妥

| 维度 | 旧方案 | 本方案 |
|------|--------|--------|
| 上下文传递 | 手动粘贴，易丢失 | **文件归档**，自动读取 |
| 输出体积 | 全文输出，信息爆炸 | **只输出冲突和变更** |
| 阶段锁定 | AI 可能自动跳转 | **手动调用 Command**，天然锁定 |
| 3轮执行 | AI 可能偷懒 | Prompt 硬编码3轮结构 |
| 可追溯性 | 散落在对话中 | **文件化，随时查阅** |
| 落地执行 | 设计完就结束 | **主Agent创建子Agent并行执行** |
| 上下文隔离 | 单会话，易污染 | **子Agent独立会话，自包含Prompt** |
