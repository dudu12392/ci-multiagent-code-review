"""
report_generator — CI 门禁报告生成节点
========================================
汇总审查结果 + 项目摘要，生成结构化 JSON 报告。
"""
from langgraph.runtime import Runtime
from app.agent.state import GateState
from app.agent.context import CodeGenContext
from datetime import datetime
import asyncio


async def report_generator(
    state: GateState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer
    writer({"type": "progress", "node": "report_generator",
            "message": "正在生成审查报告..."})

    reviews = state.get("reviews", [])
    scores = state.get("review_scores", {})
    final_score = state.get("final_score", 0)
    threshold = state.get("threshold", 7.0)
    final_verdict = state.get("final_verdict", "FAIL")

    # 判断通过/拦截
    gate_verdict = "APPROVED" if final_verdict in ("PASS", "PASS_WITH_WARNINGS") else "BLOCKED"

    # 风险等级
    if final_score >= 8.0:
        risk = "LOW"
    elif final_score >= 6.0:
        risk = "MEDIUM"
    elif final_score >= 4.0:
        risk = "HIGH"
    else:
        risk = "CRITICAL"

    # 构建维度详情
    dimensions = {}
    for r in reviews:
        dim = r.get("dimension", r.get("agent_name", "unknown"))
        s = r.get("score")
        dimensions[dim] = {
            "score": s,
            "status": "PASS" if s is not None and s >= 5.0 else "FAIL",
            "issues": r.get("issues", []),
            "suggestions": r.get("suggestions", []),
            "error": r.get("error"),
        }

    report = {
        "project_dir": state.get("target_dir", "."),
        "verdict": gate_verdict,
        "score": round(final_score, 1),
        "threshold": threshold,
        "risk_level": risk,
        "timestamp": datetime.now().isoformat(),
        "project_summary": state.get("project_summary", {}),
        "tech_stack": state.get("tech_stack", {}),
        "dimensions": dimensions,
        "blocking_issues": _extract_blocking(reviews),
        "recommendation": _recommendation(gate_verdict, reviews),
    }

    await asyncio.sleep(0.2)

    writer({"type": "progress", "node": "report_generator",
            "message": f"报告完成: {gate_verdict} (评分 {final_score:.1f}/{threshold})"})

    return {
        "report": report,
        "current_step": "report_generator",
    }


def _extract_blocking(reviews: list[dict]) -> list[dict]:
    """提取评分 < 5.0 的阻塞项"""
    blocking = []
    for r in reviews:
        s = r.get("score")
        if s is not None and s < 5.0:
            blocking.append({
                "dimension": r.get("dimension", "unknown"),
                "score": s,
                "issues": r.get("issues", [])[:3],
            })
    return blocking


def _recommendation(verdict: str, reviews: list[dict]) -> str:
    if verdict == "APPROVED":
        return "代码质量达标，可以合并。"
    # 找最严重的问题
    worst = sorted(
        [r for r in reviews if r.get("score") is not None],
        key=lambda r: r["score"]
    )
    if worst:
        top_issues = [i for r in worst[:2] for i in r.get("issues", [])[:2]]
        return f"代码被拦截。优先修复以下问题后重新提交: {'; '.join(top_issues[:4])}"
    return "代码被拦截。请查看维度详情中的具体问题。"
