"""
State — 多 Agent 代码审查 Coding Agent 的全局共享状态
======================================================
改进点:
  - review_delta_only: 增量审查标记 (测试失败后只重审 correctness)
  - estimated_tokens: 上下文大小追踪 (对标 Codex auto_compact_token_status)
  - MAX_STEPS: 全局步数上限 (对标 OpenCode MAX_STEPS=25)
"""
from typing import TypedDict, Optional, Annotated
from langgraph.graph.message import add_messages


def merge_lists(left: list, right: list) -> list:
    return (left or []) + (right or [])


def merge_dicts(left: dict, right: dict) -> dict:
    result = dict(left or {})
    result.update(right or {})
    return result


MAX_STEPS = 25  # ← 对标 OpenCode llm.ts:87


class ReviewResult(TypedDict, total=False):
    agent_name: str
    dimension: str
    score: Optional[float]
    issues: list[str]
    suggestions: list[str]
    passed_min: bool
    error: Optional[str]  # ← 审查失败原因 (对标 is_error)


class DebateRound(TypedDict, total=False):
    round_num: int
    attacker: str
    defender: str
    attack_points: str
    defense_points: str
    conclusion: str


class CodeGenState(TypedDict, total=False):

    # ===== 用户输入 =====
    task_description: str

    # ===== Spec 分析 =====
    spec: str
    spec_deep_issues: list[str]

    # ===== 代码产物 =====
    generated_code: str
    code_file_path: str

    # ===== 历史失败案例 =====
    related_failures: list[dict]

    # ===== 并行审查 — 用 Annotated + reducer 合并 =====
    reviews: Annotated[list[dict], merge_lists]
    review_scores: Annotated[dict, merge_dicts]

    # ===== 自动生成的边界测试 =====
    generated_tests: str

    # ===== 辩论 =====
    debate_rounds: list[dict]
    debate_needed: bool

    # ===== 执行测试结果 =====
    test_output: str
    test_passed: bool
    test_failures: list[str]

    # ===== 最终结果 =====
    final_score: Optional[float]
    final_verdict: str
    final_report: str

    # ===== 流程控制 =====
    current_step: Annotated[str, lambda l, r: r]
    retry_count: int
    max_retries: int

    # ← 增量审查: 测试失败后只重新审查 correctness，不跑全部 5 路
    review_delta_only: bool

    # ← 上下文 token 估算 (对标 Codex auto_compact_token_status)
    estimated_tokens: int

    error: Optional[str]

    # ===== 对话历史 =====
    messages: Annotated[list, add_messages]


class GateState(TypedDict, total=False):
    """CI 门禁模式"""
    target_dir: str
    threshold: float
    project_summary: dict
    tech_stack: dict
    generated_code: str
    reviews: Annotated[list[dict], merge_lists]
    review_scores: Annotated[dict, merge_dicts]
    final_score: Optional[float]
    final_verdict: str
    report: dict
    current_step: Annotated[str, lambda l, r: r]
    debate_needed: bool
    messages: Annotated[list, add_messages]
