"""
CI 代码质量门禁 — Gate 模式入口
================================
用法:
    uv run python gate.py <代码目录> [--threshold 7.0] [--json]
"""
import argparse, asyncio, json, sys, io
from pathlib import Path

# Windows 编码修复
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
from dotenv import load_dotenv
load_dotenv()

from app.agent.graph import build_gate_graph
from app.agent.state import GateState
from app.agent.context import CodeGenContext
from app.agent.llm import llm_code


def format_report(report: dict) -> str:
    lines = ["=" * 60, f"  CI 代码质量门禁报告", "=" * 60]
    lines.append(f"  裁决: {report.get('verdict','?')}  评分: {report.get('score',0)}/{report.get('threshold',7)}  风险: {report.get('risk_level','?')}")
    lines.append("")
    for dim, d in report.get("dimensions", {}).items():
        s = d.get("score"); ss = f"{s}/10" if s is not None else "N/A"
        st = d.get("status","?"); icon = "+" if st=="PASS" else "X"
        lines.append(f"  [{icon}] {dim:<16} {ss:>6}  {st}")
    for b in report.get("blocking_issues", []):
        for i in b.get("issues",[])[:2]:
            lines.append(f"    - {i}")
    lines.append(f"\n  {report.get('recommendation','')}")
    lines.append("=" * 60)
    return "\n".join(lines)


async def main():
    parser = argparse.ArgumentParser(description="CI 代码质量门禁")
    parser.add_argument("target_dir")
    parser.add_argument("--threshold", type=float, default=7.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    target = Path(args.target_dir)
    if not target.exists():
        print(f"目录不存在: {args.target_dir}", file=sys.stderr); sys.exit(2)

    print(f"[gate] {target.resolve()}  (阈值 {args.threshold})")

    state = GateState(target_dir=str(target.resolve()), threshold=args.threshold)
    context = CodeGenContext(sandbox_dir=str(target.resolve()), llm=llm_code)
    graph = build_gate_graph()

    result = None
    config = {"configurable": {"thread_id": "gate-session"}}
    async for event in graph.astream(state, config=config, context=context, stream_mode="custom"):
        if isinstance(event, dict):
            t = event.get("type",""); n = event.get("node",""); m = event.get("message","")
            if t == "progress": print(f"  [{n}] {m}")

    # 从 checkpointer 获取最终状态
    try:
        snapshot = graph.get_state(config)
        result = snapshot.values if snapshot else None
    except Exception:
        pass

    if not result:
        print("[gate] 未能获取结果", file=sys.stderr); sys.exit(2)

    report = result.get("report", {})
    if not report:
        print("[gate] 未能生成报告", file=sys.stderr); sys.exit(2)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("\n" + format_report(report))

    sys.exit(0 if report.get("verdict") == "APPROVED" else 1)


if __name__ == "__main__":
    asyncio.run(main())
