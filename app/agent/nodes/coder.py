"""
coder — 代码生成 Agent (ReAct Loop 版)
========================================
在 ReAct 循环中完成: 生成 → lint → mypy → 跑测试 → 修 → 再测
不依赖外部 executor 的重试，一次循环搞定。
"""
from langgraph.runtime import Runtime
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessage
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
from app.memory.failure_memory import get_failure_memory
from app.tools.coder_tools import ALLOWED_CODER_TOOLS, execute_coder_tool
import asyncio
import os
import json
import subprocess

MAX_CODER_STEPS = 20

CODER_SYSTEM_PROMPT = """你是一个资深 Python 工程师。根据需求规格书生成完整的 Python 代码。

## 可用工具
- **write_code**: 将代码写入 solution.py
- **read_code**: 读取已生成的代码
- **run_pylint**: 运行 pylint 检查
- **run_mypy**: 运行 mypy 类型检查
- **run_tests**: 运行 pytest 测试
- **check_output_quality**: 检查代码专业品质（类型注解/docstring/异常处理/HTML美观度）
- **auto_fix**: 根据报错修复代码

## 工作流程
1. 用 write_code 写入初版代码
2. 用 run_pylint + run_mypy 检查
3. 有报错就用 auto_fix 修复
4. 用 run_tests 跑测试
5. 用 check_output_quality 检查专业性
6. 有问题就修，直到全部通过

## 代码质量标准
- 所有函数有类型注解和 docstring
- 边界条件有异常处理
- HTML 输出必须含 <style> 块（渐变/圆角/阴影/毛玻璃）
- CLI 输出格式化对齐
- 不输出解释文字，直接调工具写代码
"""


async def coder(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer

    task = state.get("task_description", "")
    spec = state.get("spec", "")
    retry_count = state.get("retry_count", 0)
    reviews = state.get("reviews", [])
    review_delta_only = state.get("review_delta_only", False)

    retry_count += 1
    retry_tag = f"第 {retry_count} 次重写" if retry_count > 1 else "正在生成代码（ReAct循环模式）"

    writer({"type": "progress", "node": "coder", "message": f"{retry_tag}..."})

    ctx = runtime.context or {}
    sandbox = ctx.get("sandbox_dir", "./data/sandbox")
    # ← 每次都创建新的 LLM 实例，避免 bind_tools 后的状态污染
    from app.agent.llm import create_llm
    llm = create_llm(temperature=0.1)
    os.makedirs(sandbox, exist_ok=True)
    file_path = os.path.join(sandbox, "solution.py")
    test_path = os.path.join(sandbox, "test_solution.py")

    # ---- 构建 prompt ----
    fm = get_failure_memory()
    failure_context = fm.format_for_prompt(task)

    user_prompt = f"需求规格书:\n{spec}\n\n{failure_context}"

    # 重试时注入审查意见
    if reviews and retry_count > 1:
        if review_delta_only:
            user_prompt += "\n需要修复的正确性问题:\n"
            for r in reviews:
                if r.get("dimension", "") in ("正确性", "correctness"):
                    if r.get("issues"):
                        user_prompt += f"问题: {', '.join(r['issues'])}\n"
                    if r.get("suggestions"):
                        user_prompt += f"建议: {', '.join(r['suggestions'])}\n"
        else:
            user_prompt += "\n上一轮审查意见:\n"
            for r in reviews[-5:]:
                dim = r.get("dimension", r.get("agent_name", "?"))
                issues = r.get("issues", [])
                suggestions = r.get("suggestions", [])
                if issues or suggestions:
                    user_prompt += f"- [{dim}] {', '.join(issues + suggestions)}\n"

    # 重试时注入测试失败信息
    test_failures = state.get("test_failures", [])
    test_output = state.get("test_output", "")
    if test_failures and retry_count > 1:
        user_prompt += f"\n测试失败（{len(test_failures)}个），务必修复:\n"
        for tf in test_failures[:5]:
            user_prompt += f"  - {tf}\n"
        if test_output:
            key_lines = [l for l in test_output.split('\n')
                        if any(k in l for k in ('FAILED', 'Error', 'assert', 'AssertionError'))][:5]
            for kl in key_lines:
                user_prompt += f"  {kl.strip()[:200]}\n"

    # ===================== ReAct Loop =====================
    messages = [
        SystemMessage(content=CODER_SYSTEM_PROMPT),
        HumanMessage(content=user_prompt + "\n\n开始生成代码。先用 write_code 写入，再逐步检查修复。"),
    ]
    final_code = None

    try:
        llm_with_tools = llm.bind_tools(ALLOWED_CODER_TOOLS)

        for step in range(MAX_CODER_STEPS):
            writer({"type": "progress", "node": "coder",
                    "message": f"ReAct step {step+1}/{MAX_CODER_STEPS}"})

            try:
                response = await llm_with_tools.ainvoke(messages)
            except Exception as api_err:
                writer({"type": "progress", "node": "coder",
                        "message": f"API调用失败 step{step+1}: {type(api_err).__name__}: {str(api_err)[:80]}"})
                break

            messages.append(response)

            # 提取代码
            if hasattr(response, "content") and response.content:
                if ("class " in response.content or "def " in response.content) and len(response.content) > 100:
                    final_code = _strip_markdown_fence(response.content)

            tool_calls = _extract_tool_calls(response)
            if not tool_calls:
                # 模型不调工具了——检查是不是真的写完了代码
                if final_code is not None and len(final_code) > 100:
                    break  # 有有效代码，正常结束
                if response.content and ("class " in response.content or "def " in response.content) and len(response.content) > 200:
                    final_code = _strip_markdown_fence(response.content)
                    break  # 模型直接输出了代码
                # 模型在废话（如"let me write code..."），强制它用工具
                messages.append(HumanMessage(content="不要解释，直接用 write_code 工具写入代码。"))
                continue

            for tc in tool_calls:
                tool_name = tc.get("name", tc.get("function", {}).get("name", "unknown"))
                tool_args_raw = tc.get("args", tc.get("function", {}).get("arguments", "{}"))
                tool_call_id = tc.get("id", f"call_{step}_{tool_name}")
                tool_args = _parse_args(tool_args_raw, sandbox, final_code)

                writer({"type": "progress", "node": "coder",
                        "message": f"  执行工具: {tool_name}"})

                success, result_text, is_error = execute_coder_tool(tool_name, tool_args)

                if tool_name == "write_code" and success:
                    code_from_write = tool_args.get("code", result_text)
                    if code_from_write and len(code_from_write) > 50:
                        final_code = _strip_markdown_fence(code_from_write)

                msg = ToolMessage(
                    content=result_text[:4000],
                    tool_call_id=tool_call_id,
                    name=tool_name,
                    additional_kwargs={"is_error": is_error},
                )
                messages.append(msg)

            # 检查是否可以提前结束
            if _all_tools_passed(messages, final_code):
                break

    except Exception as e:
        writer({"type": "progress", "node": "coder",
                "message": f"ReAct异常: {type(e).__name__}: {str(e)[:80]}"})

    # 兜底
    if not final_code or len(final_code) < 50:
        final_code = "# 未能生成有效代码\nclass Solution:\n    pass"

    generated_code = final_code
    try:
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(generated_code)
    except OSError as e:
        writer({"type": "progress", "node": "coder",
                "message": f"写入文件失败: {str(e)[:60]}"})

    # 如果 test_solution.py 不存在，用 LLM 生成一份
    if not os.path.exists(test_path):
        await _generate_tests(llm, generated_code, sandbox, writer)

    writer({"type": "progress", "node": "coder",
            "message": f"代码已生成 ({len(generated_code)} 字符)"})

    return {
        "generated_code": generated_code,
        "code_file_path": file_path,
        "retry_count": retry_count,
        "current_step": "coder",
        "review_delta_only": review_delta_only,
    }


def _fallback_return(file_path, retry_count):
    code = "class Solution:\n    pass"
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(code)
    return {"generated_code": code, "code_file_path": file_path,
            "retry_count": retry_count, "current_step": "coder"}


def _parse_args(tool_args_raw, sandbox, final_code):
    if isinstance(tool_args_raw, str):
        try:
            args = json.loads(tool_args_raw)
        except json.JSONDecodeError:
            args = {}
    else:
        args = dict(tool_args_raw)
    args.setdefault("sandbox_dir", sandbox)
    args.setdefault("current_code", final_code or "")
    return args


def _all_tools_passed(messages, final_code) -> bool:
    if not final_code:
        return False
    tool_msgs = [m for m in messages[-10:] if isinstance(m, ToolMessage)]
    if len(tool_msgs) < 2:
        return False
    recent = tool_msgs[-4:]
    return all(not m.additional_kwargs.get("is_error", False) for m in recent)


async def _generate_tests(llm, code: str, sandbox: str, writer):
    """代码生成后自动生成测试"""
    writer({"type": "progress", "node": "coder", "message": "自动生成测试..."})
    try:
        resp = await llm.ainvoke([
            SystemMessage(content="你是测试专家，为以下代码生成 pytest 测试。只输出 Python 代码，不要 markdown。"),
            HumanMessage(content=f"代码:\n{code[:6000]}\n\n生成 pytest 测试:"),
        ])
        tests = _strip_markdown_fence(resp.content)
        with open(os.path.join(sandbox, "test_solution.py"), "w", encoding="utf-8") as f:
            f.write(tests)
    except Exception:
        pass


def _strip_markdown_fence(code: str) -> str:
    code = code.strip()
    lines = code.split("\n")
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines)


def _extract_tool_calls(response) -> list:
    if hasattr(response, "tool_calls") and response.tool_calls:
        return response.tool_calls
    if hasattr(response, "additional_kwargs") and "tool_calls" in response.additional_kwargs:
        return response.additional_kwargs["tool_calls"]
    if hasattr(response, "content") and isinstance(response.content, list):
        return [{"name": b.get("name"), "args": b.get("input", {}), "id": b.get("id", "")}
                for b in response.content if b.get("type") == "tool_use"]
    return []
