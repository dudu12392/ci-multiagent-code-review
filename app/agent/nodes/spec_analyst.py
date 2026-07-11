"""
spec_analyst — 需求规格分析 Agent
==================================
不写代码，只分析需求。LLM 不可用时使用备用模板。
"""
from langgraph.runtime import Runtime
from langchain_core.messages import HumanMessage, SystemMessage
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
import asyncio

SYSTEM_PROMPT = """你是一个资深系统架构师。用户会给你一个编程任务描述。
请分析这个需求，输出一份结构化的需求规格书。

输出格式（Markdown）:

## 需求规格书

### 功能需求
列出所有需要实现的功能，每项一行。

### 非功能需求
列出性能、并发、安全、可维护性等方面的要求。

### 隐含约束
列出用户没有明说但代码必须满足的约束条件（边界情况、异常处理等）。

### 潜在陷阱
列出实现过程中容易出错的地方。

### 验收标准
列出判断代码是否合格的具体标准。

### 视觉与体验要求（如涉及前端/HTML输出）
如果需求涉及网页、HTML输出、可视化，必须明确列出：
- 界面风格要求（现代化/简约/卡片式/表格/深色模式等）
- CSS 质量要求（渐变、阴影、圆角、动画、响应式等）
- 用户交互要求（是否可交互、是否需要动态数据绑定等）

请直接输出Markdown，不要有其他废话。"""


async def spec_analyst(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer

    task = state.get("task_description", "")
    ctx = runtime.context or {}
    llm = ctx.get("llm")

    writer({
        "type": "progress",
        "node": "spec_analyst",
        "message": "正在分析需求规格...",
    })

    spec = ""
    deep_issues = []
    error = None

    if llm:
        try:
            messages = [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=f"编程任务: {task}"),
            ]
            response = await llm.ainvoke(messages)
            spec = response.content

            # 提取深层问题
            trap_section = ""
            if "### 潜在陷阱" in spec:
                trap_section = spec.split("### 潜在陷阱")[-1].split("###")[0]
            for line in trap_section.split("\n"):
                stripped = line.strip()
                if stripped.startswith("- ") or stripped.startswith("* "):
                    deep_issues.append(stripped.lstrip("- *").strip()[:100])

            if not deep_issues:
                deep_issues = ["并发安全问题", "边界条件处理", "内存管理"]

        except Exception as e:
            error = f"LLM调用失败: {str(e)[:100]}"
            writer({
                "type": "progress",
                "node": "spec_analyst",
                "message": f"LLM调用失败，使用备用分析: {str(e)[:60]}",
            })
            spec = f"## 需求规格书(备用)\n\n### 功能需求\n- 实现: {task}\n\n### 验收标准\n- 代码能正常运行"
            deep_issues = ["LLM不可用，使用备用分析"]
    else:
        spec = f"## 需求规格书(离线)\n\n任务: {task}"
        deep_issues = ["离线模式"]
        error = "无LLM客户端"

    await asyncio.sleep(0.2)

    writer({
        "type": "progress",
        "node": "spec_analyst",
        "message": f"需求规格分析完成，规格书 {len(spec)} 字符",
    })

    return {
        "spec": spec,
        "spec_deep_issues": deep_issues,
        "current_step": "spec_analyst",
        **({"error": error} if error else {}),
    }
