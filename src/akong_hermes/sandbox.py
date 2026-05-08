"""SandboxClient Protocol · 解耦 hermes 跟 akong-sandbox.

老板 5-9 拍 · cast-agents lifespan 装具体 backend (AgentRunBackend / LocalDockerBackend
from akong_sandbox) · 通过本 Protocol 注入 SkillResolver / ToolResolver.

为啥 hermes 不直接 import akong-sandbox:
- 解耦 · hermes 库不绑死 sandbox 实现 (跟 HermesLoader / SkillRegistry pattern 一致)
- 方便测试 · 测 hermes 时用 Mock 客户端 · 不引 sandbox 依赖
- 多 backend · cast-agents 自由切 (AgentRun / LocalDocker / 未来其他)

任何对象只要满足这个 shape · 就能注入 hermes resolver:
  - akong_sandbox.AgentRunBackend
  - akong_sandbox.LocalDockerBackend
  - 测试用 mock
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class SandboxRunResult:
    """sandbox 跑代码结果 · 跟 akong_sandbox.RunResult 字段对齐 (鸭子类型)."""

    stdout: str
    stderr: str
    exit_code: int
    elapsed_seconds: float
    oom_killed: bool = False
    timed_out: bool = False
    backend: str = ""


@runtime_checkable
class SandboxClient(Protocol):
    """sandbox 客户端协议 · cast-agents 注入具体实现.

    实际生产用 `akong_sandbox.AgentRunBackend` (该类满足本 Protocol shape).
    测试 / 替代 backend 时实现这个 Protocol.
    """

    async def run_python(
        self,
        code: str,
        timeout: int = 30,
        env: dict[str, str] | None = None,
    ): ...
    """跑 Python 代码 · 返 SandboxRunResult-shape 对象."""

    async def run_shell(
        self,
        cmd: str,
        timeout: int = 30,
        env: dict[str, str] | None = None,
    ): ...

    async def aclose(self) -> None: ...
