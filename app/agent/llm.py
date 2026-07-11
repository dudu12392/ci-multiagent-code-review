"""
LLM 客户端工厂
===============
创建 DeepSeek LLM 客户端，内置重试和超时。
"""
import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()


def create_llm(temperature: float = 0.1, max_tokens: int = 4096) -> ChatOpenAI:
    """创建 DeepSeek LLM 客户端，带重试 + 超时"""
    return ChatOpenAI(
        model=os.getenv("LLM_MODEL", "deepseek-chat"),
        api_key=os.getenv("LLM_API_KEY", ""),
        base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com"),
        temperature=temperature,
        max_tokens=max_tokens,
        max_retries=3,         # ← API 失败自动重试 3 次
        request_timeout=60,    # ← 60 秒超时
    )


llm_code = create_llm(temperature=0.1)
llm_review = create_llm(temperature=0.3)
llm_creative = create_llm(temperature=0.7)


if __name__ == "__main__":
    response = llm_code.invoke("回复'DeepSeek连接成功'")
    print(f"测试结果: {response.content}")
