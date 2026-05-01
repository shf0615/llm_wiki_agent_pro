#!/usr/bin/env bash
# LLM Wiki 一键启动脚本（直接运行模式）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== LLM Wiki 启动 ==="

# 1. 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "错误: python3 未安装"
    exit 1
fi

# 2. 检查并安装 Python 依赖
echo "[1/3] 检查 Python 依赖..."
if ! python3 -c "import llm_wiki" 2>/dev/null; then
    echo "    安装后端依赖..."
    (cd backend && pip install -e .)
fi

# 3. 检查前端构建产物
echo "[2/3] 检查前端构建产物..."
if [ ! -f "frontend/dist/index.html" ]; then
    echo "    前端 dist 不存在，尝试自动构建..."
    if command -v npm &> /dev/null; then
        (cd frontend && npm install && npm run build)
    else
        echo "    警告: npm 未安装，跳过前端构建。API 可用但无 UI。"
    fi
else
    echo "    前端 dist 已就绪"
fi

# 4. 加载环境变量
echo "[3/3] 加载环境变量..."
if [ -f ".env" ]; then
    set -a
    source .env
    set +a
    echo "    已从 .env 加载配置"
else
    echo "    警告: .env 不存在，使用默认配置"
fi

# 5. 启动服务
# 数据目录：优先使用环境变量，否则使用项目目录下的 data/
LLM_WIKI_DATA_DIR="${LLM_WIKI_DATA_DIR:-$SCRIPT_DIR/data}"

echo ""
echo "=== 启动 LLM Wiki 服务 ==="
echo "    地址: http://${LLM_WIKI_HOST:-127.0.0.1}:${LLM_WIKI_PORT:-8000}"
echo "    数据目录: $LLM_WIKI_DATA_DIR"
echo ""

cd backend
exec python3 -m llm_wiki
