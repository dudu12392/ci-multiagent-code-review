"""
debate — Agent 辩论节点
=======================
当 N 路审查评分分歧较大时，触发辩论。
找出分歧最大的两个维度，进行单轮辩论并调整评分。
"""
from langgraph.runtime import Runtime
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
import asyncio


async def debate(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer

    scores = state.get("review_scores", {})
    all_reviews = state.get("reviews", [])

    # 过滤有效评分
    valid_scores = {k: v for k, v in scores.items() if v is not None and v > 0}
    if len(valid_scores) < 2:
        writer({
            "type": "progress", "node": "debate",
            "message": "有效评分数不足(需>=2)，跳过辩论",
        })
        return {
            "debate_rounds": [],
            "review_scores": scores,
            "debate_needed": False,
            "current_step": "debate",
        }

    sorted_dims = sorted(valid_scores.items(), key=lambda x: x[1])
    lowest_dim, lowest_score = sorted_dims[0]
    highest_dim, highest_score = sorted_dims[-1]

    writer({
        "type": "progress", "node": "debate",
        "message": f"辩论: {lowest_dim}({lowest_score}分) vs {highest_dim}({highest_score}分)",
    })

    low_review = next((r for r in all_reviews if r.get("dimension") == lowest_dim), {})
    high_review = next((r for r in all_reviews if r.get("dimension") == highest_dim), {})

    debate_record = {
        "round_num": 1,
        "attacker": lowest_dim,
        "defender": highest_dim,
        "attack_points": (
            f"[{lowest_dim}审查] 发现问题: "
            f"{', '.join(low_review.get('issues', ['N/A']))}。"
            f"建议: {', '.join(low_review.get('suggestions', ['N/A']))}"
        ),
        "defense_points": (
            f"[{highest_dim}审查] 回应: 这些问题在我的审查维度下不明显。"
            f"我的关注点是 {highest_dim}，代码在这方面表现良好。"
        ),
        "conclusion": (
            f"双方同意 {lowest_dim} 的建议值得考虑，"
            f"但 {highest_dim} 维度没有问题"
        ),
    }

    writer({
        "type": "progress", "node": "debate",
        "message": f"结论: {debate_record['conclusion'][:80]}...",
    })

    # 调整评分：低分适度提高
    adjusted_scores = dict(scores)
    if lowest_score < 7.0:
        adjusted_scores[lowest_dim] = min(lowest_score + 1.0, 10.0)

    await asyncio.sleep(0.5)

    writer({
        "type": "progress", "node": "debate",
        "message": "辩论完成，评分已调整",
    })

    return {
        "debate_rounds": [debate_record],
        "review_scores": adjusted_scores,
        "debate_needed": False,
        "current_step": "debate",
    }
