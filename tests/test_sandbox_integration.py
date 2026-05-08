"""SkillResolver / ToolResolver sandbox 集成测试 (老板 5-9 拍).

cast-agents lifespan 装 SandboxClient · 注入 resolver · resolver 拿到 dynamic
skill / tool 后调 sandbox 真跑 code_python.

测试用 Mock SandboxClient · 不引 akong-sandbox 依赖.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx
import pytest

from akong_hermes import (
    ResolvedSkill,
    ResolvedTool,
    SandboxClient,
    SkillRef,
    SkillResolver,
    ToolRef,
    ToolResolver,
)


@dataclass
class _FakeRunResult:
    stdout: str
    stderr: str
    exit_code: int
    elapsed_seconds: float
    oom_killed: bool = False
    timed_out: bool = False
    backend: str = "fake"


class _MockSandbox:
    """SandboxClient Protocol 实现 · 测试用 · 记录调用."""

    def __init__(self, default_stdout: str = "ok", default_exit: int = 0):
        self.default_stdout = default_stdout
        self.default_exit = default_exit
        self.calls: list[dict] = []

    async def run_python(self, code, timeout=30, env=None):
        self.calls.append({"method": "python", "code": code, "timeout": timeout, "env": env or {}})
        return _FakeRunResult(
            stdout=self.default_stdout,
            stderr="",
            exit_code=self.default_exit,
            elapsed_seconds=0.123,
        )

    async def run_shell(self, cmd, timeout=30, env=None):
        self.calls.append({"method": "shell", "cmd": cmd, "timeout": timeout, "env": env or {}})
        return _FakeRunResult(
            stdout=self.default_stdout,
            stderr="",
            exit_code=self.default_exit,
            elapsed_seconds=0.05,
        )

    async def aclose(self):
        return None


def test_mock_sandbox_satisfies_protocol():
    sb = _MockSandbox()
    assert isinstance(sb, SandboxClient)


# ----- SkillResolver -----


async def test_skill_resolver_accepts_sandbox_client_kwarg():
    sb = _MockSandbox()
    resolver = SkillResolver(static_registry={}, sandbox_client=sb)
    assert resolver.sandbox_client is sb
    await resolver.aclose()


async def test_skill_resolver_execute_dynamic_code_calls_sandbox():
    sb = _MockSandbox(default_stdout="42\n")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/skills/sk_dyn":
            return httpx.Response(
                200,
                json={
                    "id": "sk_dyn",
                    "name": "do_math",
                    "sop_markdown": "# do math",
                    "code_python": "print(6 * 7)",
                    "source": "dynamic",
                },
            )
        return httpx.Response(404)

    resolver = SkillResolver(
        api_base_url="https://api.test",
        transport=httpx.MockTransport(handler),
        sandbox_client=sb,
    )
    out = await resolver.resolve([SkillRef(kind="dynamic", skill_id="sk_dyn")])
    skill = out[0]
    result = await resolver.execute_dynamic_code(skill, timeout=15, env={"K": "v"})
    assert result.stdout == "42\n"
    assert result.exit_code == 0
    assert sb.calls[0]["code"] == "print(6 * 7)"
    assert sb.calls[0]["timeout"] == 15
    assert sb.calls[0]["env"] == {"K": "v"}
    await resolver.aclose()


async def test_skill_execute_without_sandbox_raises():
    skill = ResolvedSkill(
        name="x",
        sop_markdown="",
        source="dynamic",
        skill_id="sk_x",
        code_python="print(1)",
    )
    resolver = SkillResolver(static_registry={})  # no sandbox_client
    with pytest.raises(RuntimeError, match="sandbox_client"):
        await resolver.execute_dynamic_code(skill)
    await resolver.aclose()


async def test_skill_execute_static_skill_raises():
    sb = _MockSandbox()
    skill = ResolvedSkill(
        name="x",
        sop_markdown="",
        source="static",
        static_ref="cast-skills::x",
    )
    resolver = SkillResolver(static_registry={}, sandbox_client=sb)
    with pytest.raises(RuntimeError, match="dynamic"):
        await resolver.execute_dynamic_code(skill)
    await resolver.aclose()


async def test_skill_execute_no_code_raises():
    sb = _MockSandbox()
    skill = ResolvedSkill(
        name="x",
        sop_markdown="",
        source="dynamic",
        skill_id="sk_no_code",
        code_python=None,
    )
    resolver = SkillResolver(static_registry={}, sandbox_client=sb)
    with pytest.raises(RuntimeError, match="code_python"):
        await resolver.execute_dynamic_code(skill)
    await resolver.aclose()


# ----- ToolResolver -----


async def test_tool_resolver_accepts_sandbox_client_kwarg():
    sb = _MockSandbox()
    resolver = ToolResolver(static_registry={}, sandbox_client=sb)
    assert resolver.sandbox_client is sb
    await resolver.aclose()


async def test_tool_execute_dynamic_python_calls_sandbox():
    sb = _MockSandbox(default_stdout="result=84")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tools/tl_calc":
            return httpx.Response(
                200,
                json={
                    "id": "tl_calc",
                    "name": "calc",
                    "kind": "dynamic_python",
                    "code_python": "x = 42; print(f'result={x*2}')",
                    "spec_json": {"type": "object"},
                },
            )
        return httpx.Response(404)

    resolver = ToolResolver(
        api_base_url="https://api.test",
        transport=httpx.MockTransport(handler),
        sandbox_client=sb,
    )
    out = await resolver.resolve([ToolRef(kind="dynamic", tool_id="tl_calc")])
    tool = out[0]
    assert tool.kind == "dynamic_python"
    result = await resolver.execute_dynamic_code(tool, env={"X": "1"})
    assert "result=84" in result.stdout
    assert result.exit_code == 0
    assert sb.calls[0]["env"] == {"X": "1"}
    await resolver.aclose()


async def test_tool_execute_without_sandbox_raises():
    tool = ResolvedTool(
        name="x",
        kind="dynamic_python",
        source="dynamic",
        tool_id="tl_x",
        code_python="print(1)",
    )
    resolver = ToolResolver(static_registry={})
    with pytest.raises(RuntimeError, match="sandbox_client"):
        await resolver.execute_dynamic_code(tool)
    await resolver.aclose()


async def test_tool_execute_webhook_kind_raises():
    sb = _MockSandbox()
    tool = ResolvedTool(
        name="x",
        kind="webhook",
        source="dynamic",
        tool_id="tl_x",
        webhook_url="https://hooks.test",
    )
    resolver = ToolResolver(static_registry={}, sandbox_client=sb)
    with pytest.raises(RuntimeError, match="dynamic_python"):
        await resolver.execute_dynamic_code(tool)
    await resolver.aclose()


async def test_tool_execute_no_code_raises():
    sb = _MockSandbox()
    tool = ResolvedTool(
        name="x",
        kind="dynamic_python",
        source="dynamic",
        tool_id="tl_no_code",
        code_python=None,
    )
    resolver = ToolResolver(static_registry={}, sandbox_client=sb)
    with pytest.raises(RuntimeError, match="code_python"):
        await resolver.execute_dynamic_code(tool)
    await resolver.aclose()


async def test_resolver_without_sandbox_still_resolves_static():
    """无 sandbox_client 时 · resolve static skill / tool 仍正常 (sandbox 是可选).

    保护已存在的不依赖 sandbox 的调用方 (e.g. 静态 hermes 解析).
    """
    skill_resolver = SkillResolver(
        static_registry={"cast-skills::p": "sop"},
    )
    out_s = await skill_resolver.resolve([SkillRef(kind="static", static_ref="cast-skills::p")])
    assert out_s[0].sop_markdown == "sop"
    await skill_resolver.aclose()

    tool_resolver = ToolResolver(
        static_registry={"cast.post": {"name": "cast.post", "kind": "builtin"}},
    )
    out_t = await tool_resolver.resolve([ToolRef(kind="static", static_ref="cast.post")])
    assert out_t[0].name == "cast.post"
    await tool_resolver.aclose()
