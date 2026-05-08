"""SkillResolver · 把 SkillRef 列表 (static + dynamic 混) 解析成可消费的 ResolvedSkill。

调用方:
  cast-agents /api/agent/run · 拉到 Hermes 后 · resolver.resolve(hermes.skills) → list[ResolvedSkill]
  → 拼 system prompt 时把 sop_markdown 拼进去。

static skill 解析:
  - SkillRef.static_ref = 'cast-skills::publish-post'
  - 需要外部传入 static_registry: dict[str, str]  (key='cast-skills::publish-post' value=sop_markdown)
  - 通常 cast-agents lifespan 调 akong_skills.default_registry().to_static_dict() 喂进来

dynamic skill 解析:
  - SkillRef.skill_id = 'sk_xxx'
  - 调 cast-api GET /api/skills/{id} 拿 sop_markdown + code_python

sandbox 真跑 dynamic skill code (老板 5-9 拍):
  - cast-agents lifespan 装 SandboxClient (AgentRunBackend) 注入 resolver
  - resolver 拿到 ResolvedSkill (含 code_python) 后 · 在 LLM tool turn 时调
    resolver.execute_dynamic_code(resolved_skill, env=...) 真跑 code · 返 stdout/exit_code
"""

from __future__ import annotations

from typing import Any, Mapping

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .hermes import SkillRef
from .sandbox import SandboxClient


class ResolvedSkill(BaseModel):
    """解析后的 skill · 包含 sop_markdown (LLM 拼 prompt 用) + code_python (sandbox 跑 · 本仓不接)。"""

    model_config = ConfigDict(frozen=True)

    name: str
    sop_markdown: str
    source: str                          # 'static' | 'dynamic'
    static_ref: str | None = None
    skill_id: str | None = None
    code_python: str | None = None       # dynamic only · LLM 生成代码
    config: dict[str, Any] = Field(default_factory=dict)


class SkillResolver:
    """skill 解析器 · 静态 registry + 动态 cast-api 双路径。

    Args:
        static_registry: {static_ref: sop_markdown} · 不传则不支持 static 引用
        api_base_url: cast-api 地址 · 不传则不支持 dynamic 引用
    """

    def __init__(
        self,
        *,
        static_registry: Mapping[str, str] | None = None,
        api_base_url: str | None = None,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sandbox_client: SandboxClient | None = None,
    ):
        self.static_registry: dict[str, str] = dict(static_registry) if static_registry else {}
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

    async def __aenter__(self) -> "SkillResolver":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def resolve_one(self, ref: SkillRef) -> ResolvedSkill:
        if ref.kind == "static":
            if not ref.static_ref:
                raise ValueError("static SkillRef missing static_ref")
            sop = self.static_registry.get(ref.static_ref)
            if sop is None:
                raise KeyError(
                    f"static skill not in registry: {ref.static_ref} "
                    f"(available: {sorted(self.static_registry)})"
                )
            # static_ref 形式 'cast-skills::publish-post' · name 取 :: 后半
            name = ref.static_ref.split("::", 1)[-1]
            return ResolvedSkill(
                name=name,
                sop_markdown=sop,
                source="static",
                static_ref=ref.static_ref,
                config=ref.config,
            )

        # dynamic
        if not ref.skill_id:
            raise ValueError("dynamic SkillRef missing skill_id")
        if self._client is None:
            raise RuntimeError("dynamic SkillRef requires api_base_url to be set")

        resp = await self._client.get(f"/api/skills/{ref.skill_id}")
        if resp.status_code == 404:
            raise KeyError(f"dynamic skill not found: {ref.skill_id}")
        resp.raise_for_status()
        row = resp.json()
        return ResolvedSkill(
            name=row.get("name") or ref.skill_id,
            sop_markdown=row.get("sop_markdown") or "",
            source="dynamic",
            skill_id=ref.skill_id,
            code_python=row.get("code_python"),
            config=ref.config,
        )

    async def resolve(self, refs: list[SkillRef]) -> list[ResolvedSkill]:
        """解析整个 SkillRef 列表 · 返同顺序。

        当前串行 (skills 数量通常 < 10) · 未来可并行 asyncio.gather。
        失败 raise · 调用方按需 try/except 降级。
        """
        out: list[ResolvedSkill] = []
        for ref in refs:
            out.append(await self.resolve_one(ref))
        return out

    async def execute_dynamic_code(
        self,
        skill: ResolvedSkill,
        *,
        timeout: int = 30,
        env: dict[str, str] | None = None,
    ):
        """sandbox 真跑 dynamic skill 的 code_python (老板 5-9 拍).

        Args:
            skill: ResolvedSkill (kind=dynamic · code_python 非空)
            timeout: 超时秒
            env: 环境变量

        Returns:
            sandbox client 返的 RunResult-shape (stdout / stderr / exit_code 等)

        Raises:
            RuntimeError: sandbox_client 没注入 / skill 不是 dynamic / code_python 空
        """
        if self.sandbox_client is None:
            raise RuntimeError(
                "execute_dynamic_code 需要 sandbox_client · cast-agents lifespan "
                "应该装 SandboxClient (AgentRunBackend) 注入 SkillResolver"
            )
        if skill.source != "dynamic":
            raise RuntimeError(
                f"execute_dynamic_code only for dynamic skill · got source={skill.source}"
            )
        if not skill.code_python:
            raise RuntimeError(
                f"dynamic skill {skill.skill_id} has no code_python · cast-api 没存"
            )
        return await self.sandbox_client.run_python(
            skill.code_python,
            timeout=timeout,
            env=env or {},
        )
