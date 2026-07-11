"""
CI 多Agent代码审查系统 — 批量评测
===================================
对 benchmark_tasks.json 中所有任务跑全流程，输出量化评估报告。
"""
import asyncio
import json
import time
import sys
import io
import os
from datetime import datetime
from dotenv import load_dotenv

os.chdir(os.path.dirname(os.path.abspath(__file__)))
load_dotenv()
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from app.agent.graph import graph
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
from app.agent.llm import llm_code


async def main():
    with open("data/benchmark_tasks.json", encoding="utf-8") as f:
        tasks = json.load(f)

    print(f"{'='*60}")
    print(f"  CI多Agent代码审查 — 批量评测  |  {len(tasks)} tasks")
    print(f"  {datetime.now().isoformat()}")
    print(f"{'='*60}")

    results = []
    for i, t in enumerate(tasks):
        task = t["task"]
        level = t.get("level", "?")
        print(f"\n{'─'*50}")
        print(f"[{i+1}/{len(tasks)}] [{level}] {task[:70]}")
        print(f"{'─'*50}")

        state = CodeGenState(task_description=task, retry_count=0, max_retries=1)
        ctx = CodeGenContext(sandbox_dir="./data/sandbox", llm=llm_code)
        cfg = {"configurable": {"thread_id": f"bench-{i}"}}
        start = time.time()

        async for e in graph.astream(input=state, context=ctx, config=cfg, stream_mode="custom"):
            if isinstance(e, dict):
                msg = str(e.get("message", ""))[:80]
                if msg:
                    print(f"  [{e.get('node','')}] {msg}")

        snap = graph.get_state(cfg)
        f = snap.values if snap else {}
        elapsed = time.time() - start

        scores = f.get("review_scores", {})
        valid_scores = {k: v for k, v in scores.items() if v is not None}
        avg = round(sum(valid_scores.values()) / len(valid_scores), 1) if valid_scores else 0

        r = {
            "task": task[:80],
            "level": level,
            "score": avg,
            "verdict": f.get("final_verdict", "?"),
            "code_len": len(f.get("generated_code", "")),
            "time": round(elapsed, 1),
            "dim_scores": {k: round(v, 1) if v else None for k, v in scores.items()},
        }
        results.append(r)
        print(f"  => {avg}/10 | {r['verdict']} | {elapsed:.1f}s | {r['code_len']} chars")

    # ─── Report ───
    total = len(results)
    passed = sum(1 for r in results if r["verdict"] in ("PASS", "PASS_WITH_WARNINGS"))
    avg_score = round(sum(r["score"] for r in results) / total, 1)
    avg_time = round(sum(r["time"] for r in results) / total, 1)

    print(f"\n\n{'='*60}")
    print(f"  BENCHMARK RESULTS")
    print(f"{'='*60}")
    print(f"  Tasks: {total}  |  Passed: {passed} ({passed/total*100:.0f}%)")
    print(f"  Avg Score: {avg_score}/10  |  Avg Time: {avg_time}s")
    print()
    for r in results:
        print(f"  [{r['level']}] {r['task'][:55]}...")
        print(f"    Score={r['score']}  {r['verdict']}  {r['time']}s  {r['code_len']} chars")
        dims = r["dim_scores"]
        print(f"    Dims: {','.join(f'{k}={v}' for k,v in sorted(dims.items()) if v)}")

    out = {"results": results, "summary": {"avg_score": avg_score, "avg_time": avg_time, "pass_rate": round(passed/total, 2)}}
    os.makedirs("output", exist_ok=True)
    with open("output/benchmark_report.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nSaved to output/benchmark_report.json")


if __name__ == "__main__":
    asyncio.run(main())
