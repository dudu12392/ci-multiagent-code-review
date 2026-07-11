# 多 Agent 代码审查 Coding Agent

基于 LangGraph 构建的多 Agent 代码审查系统。输入编程任务，自动完成需求分析 → 代码生成（ReAct 自闭环）→ 6 路并行审查 → 沙箱测试。

## 快速开始

```bash
# 安装依赖
uv sync

# 配置 API Key
# 编辑 .env: LLM_API_KEY=your-deepseek-key

# 运行
uv run python main.py
```

## 工作流

```
需求分析 → Coder(ReAct) → 6路审查 → 汇总裁决 → 沙箱执行 → 结果
```

- **spec_analyst**: 分析需求，产出结构化规格书
- **coder**: 内置 ReAct 循环——生成代码 → lint/mypy/测试 → 修复 → 循环直到通过
- **review × 6**: 正确性、安全、性能、风格、复杂度、边界测试并行审查
- **arbiter**: 汇总评分，争议时触发辩论
- **executor**: Docker 沙箱隔离执行测试

## 项目结构

```
.
├── main.py                    # 入口
├── app/
│   ├── agent/
│   │   ├── graph.py           # LangGraph 工作流定义
│   │   ├── state.py           # 全局状态
│   │   ├── context.py         # 运行时依赖注入
│   │   ├── llm.py             # LLM 客户端工厂
│   │   └── nodes/             # 各 Agent 节点
│   │       ├── spec_analyst.py
│   │       ├── coder.py       # ReAct 循环核心
│   │       ├── review.py      # 6 路审查工厂
│   │       ├── arbiter.py
│   │       ├── debate.py
│   │       ├── boundary_test_gen.py
│   │       └── executor.py    # Docker 沙箱执行
│   ├── tools/
│   │   └── coder_tools.py     # Coder 工具白名单
│   └── memory/
│       └── failure_memory.py  # 失败案例记忆库
├── data/
│   └── sandbox/               # 代码执行沙箱
├── conf/
│   └── config.yaml            # 配置文件
└── AGENTS.md                  # Agent 设计约定
```

## 配置

编辑 `conf/config.yaml`:
- `review.pass_threshold`: 审查通过分数（默认 7.0）
- `review.debate.divergence_threshold`: 辩论触发阈值（默认 3.0）
- `executor.docker`: Docker 沙箱参数

## 依赖

- Python ≥ 3.13
- LangGraph + LangChain
- DeepSeek API（OpenAI 兼容）
- Docker（可选，用于沙箱隔离）
