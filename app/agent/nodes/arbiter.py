"""
arbiter — 汇总裁决 Agent
========================
职责：
1. 汇总 N 路审查结果
2. 判断是否需要辩论（评分方差大时）
3. 综合评分，判断通过/不通过
4. 上下文压缩检测（对标 Codex run_auto_compact）

改进点:
  - 跳过审查失败的维度（score=None → is_error）
  - 早停逻辑：核心维度出现致命差评 → 直接 FAIL
  - 上下文压缩警告
"""
from langgraph.runtime import Runtime
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
import asyncio

# 上下文压缩阈值 (对标 Codex token_limit_reached)
COMPACTION_WARNING_TOKENS = 80000

# 核心审查维度
CRITICAL_DIMS = ("correctness", "safety", "performance")

# 致命缺陷阈值
FATAL_THRESHOLD = 3.0


def _estimate_tokens(text: str) -> int:
    """简单 token 估算: 1 token ≈ 3 字符 (中文约 1.5)"""
    chars = sum(1 for c in text if ord(c) > 127)
    ascii_chars = len(text) - chars
    return ascii_chars // 4 + chars // 2


async def arbiter(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer

    all_reviews = state.get("reviews", [])
    scores = state.get("review_scores", {})

    writer({
        "type": "progress",
        "node": "arbiter",
        "message": "正在汇总审查结果...",
    })

    # ============================================================
    # 上下文压缩检测 — 对标 Codex auto_compact_token_status
    # ============================================================
    messages = state.get("messages", [])
    total_text = " ".join(
        m.content if hasattr(m, "content") else str(m)
        for m in messages[-200:]  # 只看最近 200 条
    )
    estimated_tokens = _estimate_tokens(total_text)
    if estimated_tokens > COMPACTION_WARNING_TOKENS:
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"上下文已膨胀 (~{estimated_tokens} tokens)，建议压缩但继续运行",
        })

    # ============================================================
    # 合并所有 review
    # ============================================================
    merged_reviews = {}
    for r in all_reviews:
        merged_reviews[r.get("agent_name", "unknown")] = r

    # ============================================================
    # 过滤有效的评分（跳过 error/null）
    # ============================================================
    valid_scores = {}
    failed_reviews = []
    for dim, s in scores.items():
        if s is not None and s > 0:
            valid_scores[dim] = s
        else:
            failed_reviews.append(dim)

    if failed_reviews:
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"审查失败维度: {', '.join(failed_reviews)}，将忽略这些维度",
        })

    if not valid_scores:
        # 全部审查失败 → 直接退回重写
        return {
            "reviews": all_reviews,
            "review_scores": scores,
            "final_score": 0,
            "final_verdict": "FAIL",
            "debate_needed": False,
            "current_step": "arbiter",
            "error": "所有审查维度均失败",
        }

    score_values = list(valid_scores.values())
    avg_score = sum(score_values) / len(score_values)
    min_score = min(score_values)
    max_score = max(score_values)

    # 方差
    variance = sum((s - avg_score) ** 2 for s in score_values) / len(score_values)
    std_dev = variance ** 0.5

    ctx = runtime.context or {}
    config = ctx.get("config", {})
    debate_threshold = config.get("review", {}).get("debate", {}).get("divergence_threshold", 3.0)
    debate_needed = std_dev > debate_threshold and len(valid_scores) >= 2

    writer({
        "type": "progress",
        "node": "arbiter",
        "message": (
            f"评分: 均分{avg_score:.1f} 最低{min_score:.1f} "
            f"最高{max_score:.1f} σ={std_dev:.2f} "
            f"(有效{len(valid_scores)}/{len(scores)}路)"
        ),
    })

    # ============================================================
    # 早停：核心维度致命差评 — 对标 Codex TurnAborted
    # ============================================================
    fatal_dims = []
    for dim in CRITICAL_DIMS:
        if dim in scores and scores[dim] is not None and scores[dim] < FATAL_THRESHOLD:
            fatal_dims.append(f"{dim}={scores[dim]}")
        # 审查失败的也算致命
        if dim in failed_reviews:
            fatal_dims.append(f"{dim}=审查失败")

    pass_threshold = config.get("review", {}).get("pass_threshold", 7.0)
    min_threshold = config.get("review", {}).get("min_single_score", 5.0)

    if fatal_dims:
        final_verdict = "FAIL"
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"早停: 核心维度致命差评 ({', '.join(fatal_dims)})，直接退回重写",
        })
    elif debate_needed:
        final_verdict = "DEBATE"
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"评分分歧较大 (σ={std_dev:.2f})，触发辩论机制",
        })
    elif avg_score >= pass_threshold and min_score >= min_threshold:
        final_verdict = "PASS"
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"审查通过！综合评分 {avg_score:.1f}/10",
        })
    elif avg_score >= pass_threshold:
        final_verdict = "PASS_WITH_WARNINGS"
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"通过但有警告，单维度最低 {min_score:.1f}/10",
        })
    else:
        final_verdict = "FAIL"
        writer({
            "type": "progress",
            "node": "arbiter",
            "message": f"审查不通过，综合评分 {avg_score:.1f}/10 < {pass_threshold}",
        })

    await asyncio.sleep(0.3)

    return {
        "reviews": all_reviews,
        "review_scores": scores,
        "final_score": avg_score,
        "final_verdict": final_verdict,
        "debate_needed": debate_needed,
        "current_step": "arbiter",
        "estimated_tokens": estimated_tokens,
    }
