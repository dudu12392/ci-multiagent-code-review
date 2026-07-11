"""
coder_tools — Coder Agent 的专用工具集
=======================================
对标 Codex validate_dynamic_tools 的工具白名单机制。
仅允许安全的本地操作（读文件、lint、静态分析），
禁止写文件到沙箱外、网络请求、删除文件等危险操作。
"""
import os
import subprocess
from langchain_core.tools import tool

# ============================================================
# 工具白名单 — 对标 Codex RESERVED_RESPONSES_NAMESPACES
# ============================================================
ALLOWED_CODER_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "write_code",
            "description": "将代码写入 solution.py 文件。每次调用覆盖之前的内容。",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "完整的 Python 代码（不含 markdown 标记）",
                    }
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_code",
            "description": "读取已生成的 solution.py 文件内容",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_pylint",
            "description": "运行 pylint 检查代码风格和潜在错误。返回 lint 报告。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_mypy",
            "description": "运行 mypy 类型检查。返回类型检查报告。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "运行 pytest 测试 test_solution.py。返回测试结果（通过/失败详情）。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_output_quality",
            "description": "检查生成的代码输出质量。对HTML检查是否含<style>和现代CSS；对CLI检查是否有argparse和格式化输出。返回具体缺失项。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auto_fix",
            "description": "根据 lint/mypy 报错自动修复代码。传入当前代码和报错信息。",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "当前代码"},
                    "errors": {"type": "string", "description": "lint/mypy 报错摘要"},
                },
                "required": ["code", "errors"],
            },
        },
    },
]

# ============================================================
# 工具执行器
# ============================================================

def execute_coder_tool(name: str, args: dict) -> tuple[bool, str, bool]:
    """
    执行工具并返回 (success: bool, output: str, is_error: bool)
    对标: Codex command_exec.rs + OpenClaw isError 字段
    """
    sandbox_dir = args.get("sandbox_dir", "./data/sandbox")
    sol_path = os.path.join(sandbox_dir, "solution.py")

    try:
        if name == "write_code":
            code = args.get("code", "")
            if not code or len(code) < 10:
                return False, "错误: 代码太短，请提供完整代码", True
            os.makedirs(sandbox_dir, exist_ok=True)
            with open(sol_path, "w", encoding="utf-8") as f:
                f.write(code)
            return True, f"代码已写入 solution.py ({len(code)} 字符)", False

        elif name == "read_code":
            if not os.path.exists(sol_path):
                return False, "solution.py 不存在，请先用 write_code 写入代码", True
            with open(sol_path, "r", encoding="utf-8") as f:
                code = f.read()
            return True, code[:8000], False  # ← 对标 OpenCode truncation

        elif name == "run_pylint":
            if not os.path.exists(sol_path):
                return False, "solution.py 不存在", True
            try:
                result = subprocess.run(
                    ["python", "-m", "pylint", sol_path, "--disable=all",
                     "--enable=E,W", "--output-format=text"],
                    capture_output=True, text=True, timeout=20,
                    cwd=sandbox_dir,
                )
                output = (result.stdout + "\n" + result.stderr).strip()
                if not output or "Your code has been rated at 10.00" in output:
                    return True, "Pylint: 没有发现严重问题 ✓", False
                # 截断输出
                if len(output) > 3000:
                    output = output[:3000] + "\n...[截断]"
                return True, f"Pylint 报告:\n{output}", len(output) > 100
            except FileNotFoundError:
                return False, "Pylint 未安装，跳过检查", False

        elif name == "run_mypy":
            if not os.path.exists(sol_path):
                return False, "solution.py 不存在", True
            try:
                result = subprocess.run(
                    ["python", "-m", "mypy", sol_path, "--ignore-missing-imports"],
                    capture_output=True, text=True, timeout=20,
                    cwd=sandbox_dir,
                )
                output = (result.stdout + "\n" + result.stderr).strip()
                if not output or "Success: no issues found" in output:
                    return True, "Mypy: 类型检查通过 ✓", False
                if len(output) > 3000:
                    output = output[:3000] + "\n...[截断]"
                return True, f"Mypy 报告:\n{output}", "error:" in output.lower() or "Success" not in output
            except FileNotFoundError:
                return False, "Mypy 未安装，跳过检查", False

        elif name == "run_tests":
            test_path = os.path.join(sandbox_dir, "test_solution.py")
            if not os.path.exists(test_path):
                return False, "test_solution.py 不存在", False
            try:
                result = subprocess.run(
                    ["python", "-m", "pytest", test_path, "-v", "--tb=short"],
                    capture_output=True, text=True, timeout=30,
                    cwd=sandbox_dir,
                    env={**os.environ, "PYTHONPATH": sandbox_dir},
                )
                output = (result.stdout + "\n" + result.stderr)[:4000]
                if result.returncode == 0:
                    return True, f"测试全部通过 ✓\n{output[-500:]}", False
                return True, f"测试失败 ✗\n{output}", True
            except FileNotFoundError:
                return False, "pytest 未安装", False
            except subprocess.TimeoutExpired:
                return False, "测试超时 (30s)", True

        elif name == "check_output_quality":
            return _check_output_quality(sandbox_dir)

        elif name == "auto_fix":
            code = args.get("code", "")
            errors = args.get("errors", "")
            if not code or not errors:
                return False, "请提供 code 和 errors 参数", True
            # 简单自动修复：去除行尾空格、确保有空行在 class/def 前
            lines = code.split("\n")
            fixed_lines = []
            prev_empty = False
            for line in lines:
                stripped = line.rstrip()
                if stripped == "":
                    if not prev_empty:
                        fixed_lines.append("")
                    prev_empty = True
                else:
                    if stripped.startswith("class ") or stripped.startswith("def "):
                        if fixed_lines and fixed_lines[-1] != "":
                            fixed_lines.append("")
                    fixed_lines.append(stripped)
                    prev_empty = False
            fixed_code = "\n".join(fixed_lines) + "\n"
            with open(sol_path, "w", encoding="utf-8") as f:
                f.write(fixed_code)
            return True, f"已自动修复格式问题，代码已更新 ({len(fixed_code)} 字符)", False

        else:
            return False, f"未知工具: {name}", True

    except subprocess.TimeoutExpired:
        return False, f"{name}: 执行超时 (20s)", True
    except Exception as e:
        return False, f"{name}: 执行失败 - {str(e)[:200]}", True


def _check_output_quality(sandbox_dir: str) -> tuple[bool, str, bool]:
    """检查生成的代码是否达到专业品质标准（通用，不限HTML）"""
    import json
    sol_path = os.path.join(sandbox_dir, "solution.py")
    if not os.path.exists(sol_path):
        return False, "solution.py 不存在", True

    with open(sol_path, "r", encoding="utf-8") as f:
        code = f.read()

    checks = []

    # --- Python 通用品质检查 ---
    checks.append("✓ 有类型注解" if "-> " in code or ": " in code else "✗ 缺少类型注解")
    checks.append("✓ 有 docstring" if '"""' in code else "✗ 缺少 docstring")
    checks.append("✓ 有异常处理" if "try:" in code or "raise " in code else "✗ 缺少异常处理")
    checks.append("✓ 有 argparse / CLI" if "argparse" in code else "○ 非CLI工具，跳过")

    # --- HTML 品质检查 ---
    if "<html" in code.lower() or "<style" in code.lower() or "<div" in code.lower():
        if "<style>" in code or "<style " in code:
            checks.append("✓ HTML包含 <style> 块")
        else:
            checks.append("✗ HTML输出缺少 <style> 块")
        for kw, label in [("linear-gradient", "渐变"), ("backdrop-filter", "毛玻璃"),
                          ("border-radius", "圆角"), ("box-shadow", "阴影"), ("rgba", "半透明色")]:
            checks.append(f"{'✓' if kw in code else '✗'} {label}")

    # --- 通用检查 ---
    checks.append("✓ 函数短小" if code.count("def ") >= 1 and len(code) / max(code.count("def "), 1) < 1500 else "○")

    missing = [c for c in checks if c.startswith("✗")]
    warn = [c for c in checks if c.startswith("✓")]

    if not missing:
        return True, "输出品质检查全部通过 ✓\n" + "\n".join(checks), False
    if len(missing) <= 2:
        return True, f"输出品质基本通过 ({len(warn)}/{(len(checks)-1)}项)\n" + "\n".join(checks), len(missing) > 0
    return True, f"输出品质不达标 ({len(missing)}项缺失)\n" + "\n".join(checks), True
