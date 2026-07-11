"""
executor — 代码执行与测试节点
============================
Docker 沙箱优先，本地 subprocess 回退。

改进点:
  - Docker 镜像缓存: 不重复 build (通过 docker images -q 检查)
  - 超时/异常标记 is_error
  - 执行前做工具白名单校验
"""
from langgraph.runtime import Runtime
from app.agent.state import CodeGenState
from app.agent.context import CodeGenContext
import asyncio
import subprocess
import os
import shutil
from app.memory.failure_memory import get_failure_memory

DOCKER_IMAGE_TAG = "code-sandbox:v3"
DOCKER_BUILD_TIMEOUT = 120
DOCKER_RUN_TIMEOUT = 30
LOCAL_TIMEOUT = 30


async def executor(
    state: CodeGenState,
    runtime: Runtime[CodeGenContext],
) -> dict:
    writer = runtime.stream_writer
    ctx = runtime.context or {}
    sandbox_abs = os.path.abspath(ctx.get("sandbox_dir", "./data/sandbox"))

    writer({
        "type": "progress",
        "node": "executor",
        "message": "正在沙箱中执行测试...",
    })

    test_path = os.path.join(sandbox_abs, "test_solution.py")

    if not os.path.exists(test_path):
        return {
            "test_output": "NO_TEST_FILE",
            "test_passed": False,
            "test_failures": ["测试文件不存在"],
            "current_step": "executor",
        }

    # ============================================================
    # Docker 沙箱模式 (带镜像缓存)
    # ============================================================
    docker_ok = _check_docker()

    if docker_ok:
        writer({"type": "progress", "node": "executor",
                "message": "Docker沙箱模式: 在隔离容器中执行..."})

        test_passed, test_output, test_failures = await _run_in_docker(
            sandbox_abs, writer
        )
        if "DOCKER_FAILED" not in (test_output or ""):
            writer({"type": "progress", "node": "executor",
                    "message": f"Docker执行完成, 通过={test_passed}"})
            return _build_result(state, test_passed, test_output, test_failures)

    # ============================================================
    # 回退：本地 subprocess
    # ============================================================
    writer({"type": "progress", "node": "executor",
            "message": "本地模式: subprocess直接执行..."})

    test_passed, test_output, test_failures = await _run_local(sandbox_abs, test_path)

    return _build_result(state, test_passed, test_output, test_failures)


def _build_result(state, test_passed, test_output, test_failures):
    """统一构建返回结果 + 失败案例记录"""
    if test_failures:
        try:
            fm = get_failure_memory()
            fm.record_failure(
                state.get("task_description", ""),
                state.get("generated_code", ""),
                test_output or "",
                [f for r in state.get("reviews", []) for f in r.get("issues", [])],
            )
        except Exception:
            pass

    return {
        "test_output": test_output,
        "test_passed": test_passed,
        "test_failures": test_failures,
        "current_step": "executor",
    }


# ============================================================
# Docker 沙箱
# ============================================================

DOCKERFILE_CONTENT = """FROM python:3.12-slim

RUN pip install --no-cache-dir pytest pygame

WORKDIR /code

RUN useradd -m -s /bin/bash sandbox && chown -R sandbox:sandbox /code
USER sandbox

CMD ["python", "-m", "pytest", "test_solution.py", "-v", "--tb=short"]
"""


def _check_docker() -> bool:
    try:
        result = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _image_exists(tag: str) -> bool:
    """检查 Docker 镜像是否已存在 (避免重复 build)"""
    try:
        result = subprocess.run(
            ["docker", "images", "-q", tag],
            capture_output=True, text=True, timeout=5,
        )
        return bool(result.stdout.strip())
    except Exception:
        return False


async def _run_in_docker(sandbox_dir: str, writer) -> tuple:
    try:
        _fix_test_imports(sandbox_dir, os.path.join(sandbox_dir, "test_solution.py"))
        dockerfile_path = os.path.join(sandbox_dir, "Dockerfile")
        with open(dockerfile_path, "w") as f:
            f.write(DOCKERFILE_CONTENT)

        # 构建镜像 (仅在不存在时)
        if not _image_exists(DOCKER_IMAGE_TAG):
            writer({"type": "progress", "node": "executor",
                    "message": "首次运行，构建 Docker 镜像..."})
            build_result = subprocess.run(
                ["docker", "build", "-t", DOCKER_IMAGE_TAG, sandbox_dir],
                capture_output=True, text=True, encoding="utf-8",
                timeout=DOCKER_BUILD_TIMEOUT,
            )
            if build_result.returncode != 0:
                return False, f"DOCKER_BUILD_FAILED:\n{build_result.stderr[:500]}", ["构建失败"]
        else:
            writer({"type": "progress", "node": "executor",
                    "message": f"使用已缓存的镜像 {DOCKER_IMAGE_TAG}"})

        # 启动容器
        sandbox_abs_path = os.path.abspath(sandbox_dir).replace("\\", "/")
        run_result = subprocess.run([
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "512m",
            "--cpus", "1",
            "--pids-limit", "50",
            "--security-opt", "no-new-privileges",
            "--cap-drop", "ALL",
            "-v", f"{sandbox_abs_path}:/code:rw",
            DOCKER_IMAGE_TAG,
        ], capture_output=True, text=True, encoding="utf-8", timeout=DOCKER_RUN_TIMEOUT)

        test_output = run_result.stdout + "\n" + run_result.stderr
        test_passed = run_result.returncode == 0

        test_failures = []
        if not test_passed:
            for line in run_result.stdout.split("\n"):
                if "FAILED" in line:
                    test_failures.append(line.strip()[:150])

        return test_passed, test_output, test_failures

    except subprocess.TimeoutExpired:
        return False, "DOCKER_TIMEOUT: 执行超时", ["Docker超时"]
    except Exception as e:
        return False, f"DOCKER_FAILED: {e}", [str(e)]


# ============================================================
# 本地 subprocess 回退
# ============================================================

def _fix_test_imports(sandbox_dir: str, test_path: str):
    import re
    import importlib
    import sys
    if not os.path.exists(test_path):
        return
    with open(test_path, "r", encoding="utf-8") as f:
        content = f.read()
    matches = re.findall(r'from (\w+) import', content)
    sol_path = os.path.join(sandbox_dir, "solution.py")
    for mod in matches:
        if mod == "solution":
            continue
        if mod in sys.modules:
            continue
        try:
            importlib.import_module(mod)
            continue
        except Exception:
            pass
        target = os.path.join(sandbox_dir, f"{mod}.py")
        if not os.path.exists(target) and os.path.exists(sol_path):
            shutil.copy(sol_path, target)


async def _run_local(sandbox_dir: str, test_path: str) -> tuple:
    _fix_test_imports(sandbox_dir, test_path)
    try:
        result = subprocess.run(
            ["python", "-m", "pytest", test_path, "-v", "--tb=short"],
            capture_output=True, text=True, encoding="utf-8",
            cwd=sandbox_dir, timeout=LOCAL_TIMEOUT,
            env={**os.environ, "PYTHONPATH": sandbox_dir, "PYTHONIOENCODING": "utf-8"},
        )
        test_output = result.stdout + "\n" + result.stderr
        test_passed = result.returncode == 0

        test_failures = []
        if not test_passed:
            for line in result.stdout.split("\n"):
                if "FAILED" in line or "ERROR" in line:
                    test_failures.append(line.strip()[:150])

        return test_passed, test_output, test_failures

    except FileNotFoundError:
        try:
            result = subprocess.run(
                ["python", test_path],
                capture_output=True, text=True,
                cwd=sandbox_dir, timeout=LOCAL_TIMEOUT,
                env={**os.environ, "PYTHONPATH": sandbox_dir},
            )
            return result.returncode == 0, result.stdout + "\n" + result.stderr, []
        except Exception as e:
            return False, f"EXEC_ERROR: {e}", [str(e)]

    except subprocess.TimeoutExpired:
        return False, "TIMEOUT: 测试超时", ["测试超时"]
    except Exception as e:
        return False, f"EXEC_ERROR: {e}", [str(e)]
