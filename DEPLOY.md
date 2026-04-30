# LLM Wiki 部署指南（直接运行）

## 环境要求

- Python 3.12+
- Node.js 20+（前端构建）
- Git（wiki 版本控制）
- Tesseract OCR（可选，仅图片 source 提取需要）

## 快速启动

```bash
# 1. 安装后端依赖
cd backend
pip install -e .
cd ..

# 2. 构建前端（dist/ 已存在时可跳过）
cd frontend
npm install
npm run build
cd ..

# 3. 配置环境变量
cp .env.example .env   # 或编辑现有 .env
# 必须设置: ANTHROPIC_API_KEY

# 4. 启动
./start.sh
# 或: cd backend && python3 -m llm_wiki
```

服务启动后访问 `http://127.0.0.1:8000`。

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `ANTHROPIC_API_KEY` | **必填** API Key | - |
| `ANTHROPIC_MODEL` | 模型名称 | `kimi-coding/k2p6` |
| `ANTHROPIC_BASE_URL` | API 地址 | `https://api.kimi.com/coding/` |
| `LLM_WIKI_DATA_DIR` | 数据存储目录 | `~/.llm-wiki/data` |
| `LLM_WIKI_HOST` | 绑定地址 | `127.0.0.1` |
| `LLM_WIKI_PORT` | 端口 | `8000` |

## 系统依赖安装

### Ubuntu / Debian
```bash
sudo apt-get install -y tesseract-ocr git
```

### macOS
```bash
brew install tesseract git
```

## 目录结构

```
~/.llm-wiki/data/
├── config.yaml          # 应用配置（自动创建）
├── wikis/               # wiki 数据目录
│   └── {wiki-slug}/
│       ├── schema.md
│       ├── index.md
│       ├── log.md
│       ├── pages/
│       ├── sources/
│       ├── attachments/
│       └── .wiki-meta/
├── trash/               # 回收站（保留 30 天）
└── cost-log.jsonl       # 成本日志
```

## 后台运行

```bash
# 使用 nohup
nohup python3 -m llm_wiki > llm-wiki.log 2>&1 &

# 使用 systemd（推荐生产环境）
# 参见 docs/systemd-service.md
```
