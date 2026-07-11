"""
多 Agent 代码审查 Coding Agent — 入口
======================================
用法: uv run python main.py
"""
import asyncio
from dotenv import load_dotenv
from langgraph.types import Command
load_dotenv()

from app.agent.graph import graph
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
from app.agent.llm import llm_code


async def main():
    print("=" * 60)
    print("  多 Agent 代码审查 Coding Agent")
    print("=" * 60)

    task = input("\n请输入编程任务（回车使用默认）: ").strip()
    if not task:
        task = "实现一个线程安全的 LRU 缓存，支持 get/put/delete，容量上限 1000"
        print(f"使用默认: {task}")

    state = CodeGenState(task_description=task, retry_count=0, max_retries=3)
    context = CodeGenContext(sandbox_dir="./data/sandbox", llm=llm_code)
    config = {"configurable": {"thread_id": "code-review"}}

    print("\n[开始执行]\n")

    # 第一阶段: 跑到 executor 前的中断点
    async for event in graph.astream(input=state, context=context, config=config, stream_mode="custom"):
        _print_event(event)

    # 检查中断
    snap = graph.get_state(config)
    if snap and snap.next:
        choice = input("\n[中断] 即将执行测试。y=继续 / n=跳过: ").strip().lower()
        if choice == "y":
            print("正在执行测试...")
            async for event in graph.astream(Command(resume=True), config=config, stream_mode="custom"):
                _print_event(event)
        else:
            print("[跳过] 已跳过测试")

    print("\n[执行完毕]")


def _print_event(event):
    if isinstance(event, dict):
        t = event.get("type", "")
        node = event.get("node", "")
        msg = event.get("message", "")
        if t == "progress":
            print(f"  [{node}] {msg}")
        elif t == "result":
            print(f"\n{'='*60}\n{msg}")


if __name__ == "__main__":
    asyncio.run(main())
