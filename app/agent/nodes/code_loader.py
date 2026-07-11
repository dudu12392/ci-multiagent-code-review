"""
code_loader — CI 门禁代码加载节点
==================================
从目标目录读取 Python 文件，排除测试文件/生成代码/缓存目录，
区分业务代码和测试代码分别统计。
"""
from langgraph.runtime import Runtime
from app.agent.state import GateState
from app.agent.context import CodeGenContext
import os
import re
import asyncio

# 排除规则
EXCLUDE_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules",
                ".pytest_cache", ".mypy_cache", ".tox", "dist", "build", "egg-info"}
EXCLUDE_FILE_PREFIXES = ("test_", "conftest")
EXCLUDE_FILE_SUFFIXES = ("_test.py",)


def _is_test_file(filename: str) -> bool:
    return filename.startswith(EXCLUDE_FILE_PREFIXES) or filename.endswith(EXCLUDE_FILE_SUFFIXES)


def _is_excluded_dir(dirname: str) -> bool:
    return dirname in EXCLUDE_DIRS or dirname.startswith(".")


async def code_loader(
    state: GateState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer
    target_dir = state.get("target_dir", ".")

    writer({"type": "progress", "node": "code_loader",
            "message": f"正在扫描 {target_dir} ..."})

    source_parts = []
    test_parts = []
    summary = {"files": [], "test_files": [],
               "total_source_lines": 0, "total_test_lines": 0,
               "total_functions": 0, "total_classes": 0}

    for root, dirs, files in os.walk(target_dir):
        dirs[:] = [d for d in dirs if not _is_excluded_dir(d)]
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(root, f)
            try:
                with open(path, "r", encoding="utf-8") as fp:
                    code = fp.read()
            except Exception:
                continue

            rel_path = os.path.relpath(path, target_dir)
            lines = code.splitlines()
            classes = _extract_classes(code)
            functions = _extract_functions(code)

            file_info = {"path": rel_path, "lines": len(lines),
                         "classes": classes, "functions": functions}

            if _is_test_file(f):
                summary["test_files"].append(file_info)
                summary["total_test_lines"] += len(lines)
                test_parts.append(f"# ===== [TEST] {rel_path} =====\n{code}")
            else:
                summary["files"].append(file_info)
                summary["total_source_lines"] += len(lines)
                summary["total_functions"] += len(functions)
                summary["total_classes"] += len(classes)
                source_parts.append(f"# ===== {rel_path} ({len(lines)} lines) =====\n{code}")

    # 审查用业务代码
    source_code = "\n\n".join(source_parts) if source_parts else "# (空项目，无源码文件)"
    # 测试代码存到独立字段（供 coverage 审查用）
    test_code = "\n\n".join(test_parts) if test_parts else ""

    tech_stack = _detect_tech_stack(source_code)
    total_all_lines = summary["total_source_lines"] + summary["total_test_lines"]
    test_ratio = summary["total_test_lines"] / max(total_all_lines, 1)

    writer({"type": "progress", "node": "code_loader",
            "message": f"加载完成: 源码 {len(summary['files'])} 文件 "
                       f"({summary['total_source_lines']} 行) + "
                       f"测试 {len(summary['test_files'])} 文件 "
                       f"({summary['total_test_lines']} 行), "
                       f"测试占比 {test_ratio:.0%}"})

    await asyncio.sleep(0.2)

    return {
        "generated_code": source_code,
        "project_summary": summary,
        "tech_stack": tech_stack,
        "current_step": "code_loader",
    }


def _extract_classes(code: str) -> list[str]:
    return re.findall(r'^class\s+(\w+)', code, re.MULTILINE)


def _extract_functions(code: str) -> list[str]:
    return re.findall(r'^def\s+(\w+)', code, re.MULTILINE)


def _detect_tech_stack(code: str) -> dict:
    stack = {}
    patterns = {
        "langgraph": "LangGraph", "langchain": "LangChain",
        "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
        "sqlalchemy": "SQLAlchemy", "pydantic": "Pydantic",
        "pytest": "pytest", "docker": "Docker",
        "redis": "Redis", "celery": "Celery",
        "asyncio": "asyncio", "aiohttp": "aiohttp",
        "requests": "requests", "numpy": "NumPy", "pandas": "Pandas",
        "click": "Click", "typer": "Typer", "argparse": "argparse",
    }
    for keyword, name in patterns.items():
        if keyword.lower() in code.lower():
            stack[keyword] = name
    if not stack:
        stack["python"] = "Pure Python"
    return stack
