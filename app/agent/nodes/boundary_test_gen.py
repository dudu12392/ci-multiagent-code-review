"""
boundary_test_gen — 边界测试生成
=================================
基于生成的代码生成 pytest 测试。
LLM 失败时生成基础测试框架作为回退。
"""
from langgraph.runtime import Runtime
from langchain_core.messages import HumanMessage, SystemMessage
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
import asyncio
import os

PROMPT = """你是测试专家。基于代码生成完整的 pytest 测试，覆盖：
1. 基本功能测试
2. 边界条件测试
3. 并发/异常场景测试
4. 性能基准测试 (如有需要)

只输出 Python 代码，不要 markdown 标记。"""


async def boundary_test_gen(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer
    code = state.get("generated_code", "")
    ctx = runtime.context or {}
    llm = ctx.get("llm")
    sandbox = ctx.get("sandbox_dir", "./data/sandbox")
    spec = state.get("spec", "")

    writer({"type": "progress", "node": "boundary_test_gen",
            "message": "正在LLM生成边界测试..."})

    tests = ""
    error = None
    score = 8.0

    if llm and code:
        try:
            # 截断过长代码 (对标 OpenCode)
            truncated_code = code if len(code) <= 6000 else (
                code[:3000] + f"\n# ... [{len(code) - 6000} 字符已截断] ...\n" + code[-3000:]
            )
            resp = await llm.ainvoke([
                SystemMessage(content=PROMPT),
                HumanMessage(content=(
                    f"需求规格:\n{spec[:2000]}\n\n"
                    f"代码:\n{truncated_code}\n\n"
                    f"生成完整的 pytest 测试:"
                )),
            ])
            tests = resp.content
            if tests.startswith("```"):
                lines = tests.split("\n")
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].startswith("```"):
                    lines = lines[:-1]
                tests = "\n".join(lines)
        except Exception as e:
            error = f"边界测试生成失败: {str(e)[:80]}"
            score = 5.0  # 生成失败降低评分
            writer({"type": "progress", "node": "boundary_test_gen",
                    "message": f"LLM生成失败: {str(e)[:60]}"})

    # 回退：生成基础测试框架
    if not tests or len(tests) < 50:
        tests = _generate_fallback_tests(state.get("task_description", ""))
        error = error or "使用备用测试框架"
        score = min(score, 5.0)

    os.makedirs(sandbox, exist_ok=True)
    tp = os.path.join(sandbox, "test_solution.py")
    try:
        with open(tp, "w", encoding="utf-8") as f:
            f.write(tests)
    except OSError as e:
        error = f"写入测试文件失败: {str(e)[:60]}"

    await asyncio.sleep(0.15)
    writer({"type": "progress", "node": "boundary_test_gen",
            "message": f"测试已生成 ({len(tests)} 字符)"})

    return {
        "generated_tests": tests,
        "reviews": [{
            "agent_name": "boundary_test_gen",
            "dimension": "边界测试",
            "score": score,
            "issues": [error] if error else [],
            "suggestions": [],
            "passed_min": score >= 5.0,
            "error": error,
        }],
        "review_scores": {"boundary": score},
        "current_step": "boundary_test_gen",
    }


def _generate_fallback_tests(task: str) -> str:
    """LLM 不可用时生成最小测试框架"""
    return f"""# 边界测试 (自动生成的基本框架)
# 任务: {task[:100]}

import pytest
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))
from solution import *  # noqa: E402, F403


def test_basic_functionality():
    \"\"\"基本功能测试\"\"\"
    # TODO: 请根据需求补充具体测试用例
    assert True, "请补充具体测试用例"


def test_edge_cases():
    \"\"\"边界条件测试\"\"\"
    # TODO: 边界条件
    assert True, "请补充边界测试用例"


def test_error_handling():
    \"\"\"异常处理测试\"\"\"
    # TODO: 异常场景
    assert True, "请补充异常处理测试"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
"""
