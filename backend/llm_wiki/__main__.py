"""LLM Wiki CLI 入口 —— uvicorn 启动服务."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.environ.get("LLM_WIKI_HOST", "127.0.0.1")
    port = int(os.environ.get("LLM_WIKI_PORT", "8000"))

    uvicorn.run(
        "llm_wiki.main:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
