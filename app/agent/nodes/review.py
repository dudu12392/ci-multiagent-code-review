"""
review — 统一审查节点工厂 (Gate 模式版)
=========================================
Generate 模式原版保留，新增 security + coverage 两个 Gate 专用维度。
"""
from langgraph.runtime import Runtime
from langchain_core.messages import HumanMessage, SystemMessage
from app.agent.state import CodeGenState, GateState
from app.agent.context import CodeGenContext
import asyncio, json, re
from pydantic import BaseModel, Field

class ReviewOutput(BaseModel):
    score: float = Field(ge=0, le=10)
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)

MAX_CODE_CHARS = 8000

# ═══════════════════════════════════════════════════════
# Generate 模式原版维度（保留）
# ═══════════════════════════════════════════════════════
PROMPTS = {
    "correctness": (
        "你是资深QA工程师。审查代码的逻辑正确性。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "safety": (
        "你是应用安全审计专家。审查代码中的安全风险：\n"
        "1) SQL 注入（字符串拼接 SQL）\n"
        "2) XSS（未转义的用户输入输出到 HTML）\n"
        "3) 硬编码的密码/Token/API Key\n"
        "4) 不安全的反序列化（pickle/yaml.load 未限制类型）\n"
        "5) 路径遍历漏洞\n"
        "6) 敏感信息泄漏到日志\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "performance": (
        "你是性能工程师。审查时间/空间复杂度、数据结构选择、算法效率。\n"
        "特别关注：N+1 查询、循环内 I/O、不必要的重复计算、大对象拷贝。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "style": (
        "你是代码风格审查员。检查命名规范、类型注解、docstring、PEP8 符合度。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "complexity": (
        "你是代码复杂度审查员。分析圈复杂度、函数长度(>50行扣分)、嵌套深度(>4层扣分)。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "visual": (
        "你是代码专业品质审查员。从用户视角评估代码产出的专业程度：\n"
        "1) CLI工具：是否有argparse/help信息、输出是否对齐、有无颜色/进度提示\n"
        "2) HTML输出：是否含<style>块、是否有渐变/圆角/阴影/毛玻璃等现代CSS\n"
        "3) 纯Python库：docstring是否完整、类型注解是否齐全、异常处理是否友好\n"
        "4) API：是否返回结构化错误、状态码是否合理\n"
        "根据产出类型选择对应的检查标准。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),

    # ═══ Gate 模式专用维度 ═══
    "security": (
        "你是企业级安全审计专家。深度审查代码中的安全漏洞，按严重程度排序：\n"
        "【关键】1) 硬编码的密钥/Token/密码/API Key\n"
        "【关键】2) SQL/命令注入（字符串拼接、os.system 用户输入）\n"
        "【高危】3) 路径遍历（文件路径由用户输入拼接且未校验）\n"
        "【高危】4) 不安全的反序列化（pickle.load/yaml.load 接受不可信输入）\n"
        "【中危】5) XSS（未转义用户输入输出到 HTML/JSON）\n"
        "【中危】6) 敏感信息日志泄漏（密码/token 被 print/logging 输出）\n"
        "【低危】7) 不安全的默认权限、缺少 CSRF token、缺少速率限制\n"
        "每发现一个关键问题扣 2 分，高危扣 1.5 分，中危扣 1 分。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
    "coverage": (
        "你是测试覆盖度审查员。检查代码的测试覆盖情况：\n"
        "1) 是否有对应的测试文件/目录（tests/ 或 test_* 文件）\n"
        "2) 核心模块是否有对应的测试\n"
        "3) 测试是否覆盖边界条件和异常路径\n"
        "4) 是否有集成测试（如果项目涉及 API/数据库）\n"
        "没有测试 → score=0。只有单元测试无集成测试 → score=5。覆盖完整 → score=8+。\n"
        "输出JSON: {\"score\":0-10,\"issues\":[\"问题\"],\"suggestions\":[\"建议\"]}"
    ),
}

DIM_NAMES = {
    "correctness": "正确性", "safety": "安全性", "performance": "性能",
    "style": "代码风格", "complexity": "复杂度", "visual": "专业品质",
    "security": "安全深度审计", "coverage": "测试覆盖度",
}

# ═══════════════════════════════════════════════════════
# Gate 模式专用维度（6 个，不含 boundary 和 visual）
# ═══════════════════════════════════════════════════════
GATE_DIMENSIONS = ["correctness", "safety", "performance", "style", "complexity", "security"]


def _truncate_code(code: str) -> str:
    if len(code) <= MAX_CODE_CHARS:
        return code
    half = MAX_CODE_CHARS // 2
    return code[:half] + f"\n\n# ... [已截断 {len(code)-MAX_CODE_CHARS} 字符] ...\n\n" + code[-half:]


def create_review_node(dimension: str):
    prompt = PROMPTS.get(dimension, PROMPTS["correctness"])
    dim_name = DIM_NAMES.get(dimension, dimension)

    async def review_node(state, runtime) -> dict:
        writer = runtime.stream_writer
        code = state.get("generated_code", "")
        ctx = runtime.context or {}
        llm = ctx.get("llm")

        writer({"type": "progress", "node": f"{dimension}_review",
                "message": f"正在审查{dim_name}..."})

        review = {
            "agent_name": f"{dimension}_review",
            "dimension": dim_name,
            "score": None,
            "issues": [],
            "suggestions": [],
            "passed_min": False,
            "error": None,
        }

        if llm and code:
            truncated_code = _truncate_code(code)
            await asyncio.sleep(0.5)
            try:
                resp = await llm.ainvoke([
                    SystemMessage(content=prompt),
                    HumanMessage(content=f"审查以下代码:\n{truncated_code}")
                ])
                content = resp.content
                json_str = None
                m = re.search(r'```(?:json)?\s*\n?(\{.*?\})\s*\n?```', content, re.DOTALL)
                if m:
                    json_str = m.group(1)
                else:
                    m = re.search(r'\{[^{}]*\}', content, re.DOTALL)
                    if m:
                        json_str = m.group(0)
                if not json_str:
                    raise ValueError("LLM 未输出有效 JSON")

                raw = json.loads(json_str)
                validated = ReviewOutput(
                    score=float(raw.get("score", 7)),
                    issues=raw.get("issues", []) if isinstance(raw.get("issues"), list) else [],
                    suggestions=raw.get("suggestions", []) if isinstance(raw.get("suggestions"), list) else [],
                )
                review["score"] = validated.score
                review["issues"] = validated.issues
                review["suggestions"] = validated.suggestions
            except Exception as e:
                review["score"] = None
                review["error"] = f"{dim_name}审查失败: {type(e).__name__}: {str(e)[:120]}"
                review["issues"] = [review["error"]]
                writer({"type": "progress", "node": f"{dimension}_review",
                        "message": f"{dim_name}审查异常: {type(e).__name__}: {str(e)[:60]}"})
        else:
            review["error"] = "无LLM或无代码输入"
            review["issues"] = [review["error"]]

        review["passed_min"] = review["score"] is not None and review["score"] >= 5.0
        await asyncio.sleep(0.1)

        score_str = f"{review['score']}/10" if review["score"] is not None else "N/A"
        writer({"type": "progress", "node": f"{dimension}_review",
                "message": f"{dim_name}: {score_str}"})

        return {
            "reviews": [review],
            "review_scores": {dimension: review["score"] if review["score"] is not None else 0},
            "current_step": f"{dimension}_review",
        }

    review_node.__name__ = f"{dimension}_review"
    return review_node


# Generate 模式实例（保留）
correctness_review = create_review_node("correctness")
safety_review = create_review_node("safety")
performance_review = create_review_node("performance")
style_review = create_review_node("style")
complexity_review = create_review_node("complexity")
visual_review = create_review_node("visual")

# Gate 模式新增实例
security_review = create_review_node("security")
coverage_review = create_review_node("coverage")
