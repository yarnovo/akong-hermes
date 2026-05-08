"""ToolResolver · 把 ToolRef 列表 (static + dynamic 混) 解析成可消费的 ResolvedTool。

ResolvedTool 不直接执行 · 由 cast-agents 装 akong_tools.Tools 时按 source 分流:
  - static: 通过 akong_tools 全局 registry (cast-platform-tools / meta-hermes 注册的) 直接调
  - dynamic: 4 个 kind:
      'webhook'        → cast-agents 走 webhook caller (POST 给 webhook_url)
      'http_api'       → cast-agents 走 http caller (按 spec_json schema 拼请求)
      'dynamic_python' → resolver.execute_dynamic_code(tool) → SandboxClient 真跑 (老板 5-9 拍)
      'builtin'        → 等价 static · 兼容老路径
"""

from __future__ import annotations

import json
from typing import Any, Literal, Mapping

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .hermes import ToolRef
from .sandbox import SandboxClient


ToolKind = Literal["builtin", "webhook", "http_api", "dynamic_python"]


class ResolvedTool(BaseModel):
    """解析后的 tool · 含执行所需元信息 (kind / spec / endpoint / code)。"""

    model_config = ConfigDict(frozen=True)

    name: str                             # tool 调用名 (function calling 用)
    kind: ToolKind
    source: str                           # 'static' | 'dynamic'
    static_ref: str | None = None
    tool_id: str | None = None
    spec_json: dict[str, Any] = Field(default_factory=dict)  # JSON Schema
    code_python: str | None = None        # dynamic_python only
    webhook_url: str | None = None        # webhook only
    config: dict[str, Any] = Field(default_factory=dict)


class ToolResolver:
    """tool 解析器 · 静态 registry + 动态 cast-api 双路径。

    static_registry 是 {static_ref: ResolvedTool 字面 dict} · cast-agents lifespan 喂:
      {
        "cast.post": {"name": "cast.post", "kind": "builtin", "spec_json": {...}},
        "meta.create_agent": {"name": "meta.create_agent", "kind": "builtin", "spec_json": {...}},
      }
    """

    def __init__(
        self,
        *,
        static_registry: Mapping[str, dict[str, Any]] | None = None,
        api_base_url: str | None = None,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sandbox_client: SandboxClient | None = None,
    ):
        self.static_registry: dict[str, dict[str, Any]] = dict(static_registry) if static_registry else {}
        self.api_base_url = api_base_url.rstrip("/") if api_base_url else None
        self.sandbox_client = sandbox_client  # 老板 5-9 拍 · cast-agents 注入 AgentRunBackend
        self._client: httpx.AsyncClient | None = None
        if api_base_url:
            client_kwargs: dict = {
                "base_url": self.api_base_url,
                "timeout": timeout,
                "trust_env": False,
            }
            if transport is not None:
                client_kwargs["transport"] = transport
            self._client = httpx.AsyncClient(**client_kwargs)

    async def __aenter__(self) -> "ToolResolver":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def resolve_one(self, ref: ToolRef) -> ResolvedTool:
        if ref.kind == "static":
            if not ref.static_ref:
                raise ValueError("static ToolRef missing static_ref")
            entry = self.static_registry.get(ref.static_ref)
            if entry is None:
                raise KeyError(
                    f"static tool not in registry: {ref.static_ref} "
                    f"(available: {sorted(self.static_registry)})"
                )
            return ResolvedTool(
                name=entry.get("name") or ref.static_ref,
                kind=entry.get("kind", "builtin"),
                source="static",
                static_ref=ref.static_ref,
                spec_json=entry.get("spec_json") or {},
                config=ref.config,
            )

        # dynamic
        if not ref.tool_id:
            raise ValueError("dynamic ToolRef missing tool_id")
        if self._client is None:
            raise RuntimeError("dynamic ToolRef requires api_base_url to be set")

        resp = await self._client.get(f"/api/tools/{ref.tool_id}")
        if resp.status_code == 404:
            raise KeyError(f"dynamic tool not found: {ref.tool_id}")
        resp.raise_for_status()
        row = resp.json()
        spec = row.get("spec_json")
        if isinstance(spec, str):
            try:
                spec = json.loads(spec) if spec else {}
            except json.JSONDecodeError:
                spec = {}
        kind: ToolKind = row.get("kind", "dynamic_python")
        return ResolvedTool(
            name=row.get("name") or ref.tool_id,
            kind=kind,
            source="dynamic",
            tool_id=ref.tool_id,
            spec_json=spec or {},
            code_python=row.get("code_python"),
            webhook_url=row.get("webhook_url"),
            config=ref.config,
        )

    async def resolve(self, refs: list[ToolRef]) -> list[ResolvedTool]:
        out: list[ResolvedTool] = []
        for ref in refs:
            out.append(await self.resolve_one(ref))
        return out

    async def execute_dynamic_code(
        self,
        tool: ResolvedTool,
        *,
        timeout: int = 30,
        env: dict[str, str] | None = None,
    ):
        """sandbox 真跑 dynamic_python tool (老板 5-9 拍 · 只对 kind=dynamic_python).

        Args:
            tool: ResolvedTool (kind=dynamic_python · code_python 非空)
            timeout: 超时秒
            env: 环境变量 (函数 calling 解析后可作为 env 传入)

        Returns:
            sandbox client 返的 RunResult-shape

        Raises:
            RuntimeError: sandbox_client 没注入 / tool kind 不对 / code 空
        """
        if self.sandbox_client is None:
            raise RuntimeError(
                "execute_dynamic_code 需要 sandbox_client · cast-agents lifespan "
                "应该装 SandboxClient (AgentRunBackend) 注入 ToolResolver"
            )
        if tool.kind != "dynamic_python":
            raise RuntimeError(
                f"execute_dynamic_code only for kind=dynamic_python · got {tool.kind}"
            )
        if not tool.code_python:
            raise RuntimeError(
                f"dynamic_python tool {tool.tool_id} has no code_python"
            )
        return await self.sandbox_client.run_python(
            tool.code_python,
            timeout=timeout,
            env=env or {},
        )
