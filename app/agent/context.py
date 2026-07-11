"""
Context — 运行时依赖注入
========================
与 State 的关键区别：
- State = 业务数据（节点间流转，会变化）
- Context = 运行时工具（注入后只读使用，不变化）

注意: 实际各节点使用的 LLM 如下：
- coder: 自己 create_llm(temperature=0.1)，不用 context 里的 llm
- review nodes: 用 context.llm
- spec_analyst / boundary_test_gen: 用 context.llm
"""
from typing import TypedDict, Optional, Any


class CodeGenContext(TypedDict, total=False):
    """Coding Agent 运行时上下文"""
    
    # 统一 LLM（审查/分析节点共享）
    llm: Optional[Any]
    
    # 配置（arbiter 读取审查阈值等）
    config: Optional[dict]
    
    # 工作目录
    sandbox_dir: str
