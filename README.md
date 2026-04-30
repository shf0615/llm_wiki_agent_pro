# 多智能体架构设计工作流（精简归档版）

基于 Claude Code 自定义 Commands 的架构设计流程。**精简输出 + 自动归档**。

---

## 核心改进

| 问题 | 解决方案 |
|------|----------|
| 阶段间手动粘贴上下文 | **自动归档到文件**，下一阶段直接引用 |
| 输出信息太多 | **只输出冲突和变更**，通过的/无争议的不输出 |
| 3轮讨论冗长 | 每轮只输出**阻断项/冲突/变更清单** |

---

## 文件结构

```
llm_wiki_agent_pro/
├── .claude/
│   └── commands/
│       ├── 01-requirement-analyst.md
│       ├── 02-requirement-review.md
│       ├── 03-architect.md
│       └── 04-arch-review.md
├── docs/                              # 自动生成的文档目录
│   ├── requirements-v1.md             # 阶段1输出
│   ├── requirements-final.md          # 阶段2输出
│   ├── architecture-v1.md             # 阶段3输出
│   └── architecture-final.md          # 阶段4输出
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

AI 会自动创建 `docs/requirements-v1.md`。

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
- `确认` → 流程结束
- `修改建议` → AI 重新3轮讨论并重写文件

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

| 阶段 | Command | 读取 | 写入 |
|------|---------|------|------|
| 1 | `/step1` | 用户输入 | `docs/requirements-v1.md` |
| 2 | `/step2` | `docs/requirements-v1.md` | `docs/requirements-final.md` |
| 3 | `/step3` | `docs/requirements-final.md` | `docs/architecture-v1.md` |
| 4 | `/step4` | `docs/requirements-final.md` + `docs/architecture-v1.md` | `docs/architecture-final.md` |

---

## 为什么更稳妥

| 维度 | 旧方案 | 新方案 |
|------|--------|--------|
| 上下文传递 | 手动粘贴，易丢失 | **文件归档**，自动读取 |
| 输出体积 | 全文输出，信息爆炸 | **只输出冲突和变更** |
| 阶段锁定 | AI 可能自动跳转 | **手动调用 Command**，天然锁定 |
| 3轮执行 | AI 可能偷懒 | Prompt 硬编码3轮结构 |
| 可追溯性 | 散落在对话中 | **文件化，随时查阅** |
