"""
LangGraph 工作流图 — 双模式（Generate + Gate）
================================================

Generate: START → spec → coder(ReAct) → [7路审查] → arbiter → executor → END
Gate:     START → code_loader → [7路审查+coverage] → arbiter → report_generator → END
"""
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from langgraph.checkpoint.memory import MemorySaver

from app.agent.state import CodeGenState, GateState
from app.agent.context import CodeGenContext

# Generate 节点
from app.agent.nodes.spec_analyst import spec_analyst
from app.agent.nodes.coder import coder
from app.agent.nodes.boundary_test_gen import boundary_test_gen
from app.agent.nodes.debate import debate
from app.agent.nodes.executor import executor

# 共用节点
from app.agent.nodes.review import (
    correctness_review, safety_review, performance_review,
    style_review, complexity_review, visual_review,
    security_review, coverage_review,
)
from app.agent.nodes.arbiter import arbiter

# ═══════════════════════════════════════════════════════
# Generate 模式图
# ═══════════════════════════════════════════════════════

gen_builder = StateGraph(state_schema=CodeGenState, context_schema=CodeGenContext)

gen_builder.add_node("spec_analyst", spec_analyst)
gen_builder.add_node("coder", coder)
gen_builder.add_node("correctness_review", correctness_review)
gen_builder.add_node("safety_review", safety_review)
gen_builder.add_node("performance_review", performance_review)
gen_builder.add_node("style_review", style_review)
gen_builder.add_node("complexity_review", complexity_review)
gen_builder.add_node("visual_review", visual_review)
gen_builder.add_node("boundary_test_gen", boundary_test_gen)
gen_builder.add_node("arbiter", arbiter)
gen_builder.add_node("debate", debate)
gen_builder.add_node("executor", executor)

gen_builder.add_edge(START, "spec_analyst")
gen_builder.add_edge("spec_analyst", "coder")

gen_review_nodes = ["correctness_review", "safety_review", "performance_review",
                    "style_review", "complexity_review", "visual_review", "boundary_test_gen"]
for node in gen_review_nodes:
    gen_builder.add_edge("coder", node)
    gen_builder.add_edge(node, "arbiter")

def after_arbiter(state: CodeGenState) -> str:
    if state.get("debate_needed"):
        return "debate"
    verdict = state.get("final_verdict", "FAIL")
    if verdict in ("PASS", "PASS_WITH_WARNINGS"):
        return "executor"
    return END

gen_builder.add_conditional_edges("arbiter", after_arbiter, {
    "debate": "debate", "executor": "executor", END: END,
})
gen_builder.add_edge("debate", "arbiter")
gen_builder.add_edge("executor", END)

graph = gen_builder.compile(
    checkpointer=MemorySaver(),
    interrupt_before=["executor"],
)

# ═══════════════════════════════════════════════════════
# Gate 模式图
# ═══════════════════════════════════════════════════════

def build_gate_graph():
    from app.agent.nodes.code_loader import code_loader
    from app.agent.nodes.report_generator import report_generator

    gb = StateGraph(state_schema=GateState, context_schema=CodeGenContext)

    gb.add_node("code_loader", code_loader)
    gb.add_node("correctness_review", correctness_review)
    gb.add_node("safety_review", safety_review)
    gb.add_node("performance_review", performance_review)
    gb.add_node("style_review", style_review)
    gb.add_node("complexity_review", complexity_review)
    gb.add_node("security_review", security_review)
    gb.add_node("coverage_review", coverage_review)
    gb.add_node("arbiter", arbiter)
    gb.add_node("report_generator", report_generator)

    gb.add_edge(START, "code_loader")

    gate_review_nodes = ["correctness_review", "safety_review", "performance_review",
                         "style_review", "complexity_review", "security_review", "coverage_review"]
    for node in gate_review_nodes:
        gb.add_edge("code_loader", node)
        gb.add_edge(node, "arbiter")

    gb.add_edge("arbiter", "report_generator")
    gb.add_edge("report_generator", END)

    return gb.compile(checkpointer=MemorySaver())
