"""DynamicHermesLoader · 调 cast-api /api/hermes 拉/写 Hermes RDS row。

httpx.AsyncClient · trust_env=False (FC 容器不沾系统代理 · 跟现有 cast-api 调用对齐)。

cast-api endpoints (本仓 Phase 2 落地):
  GET    /api/hermes/{id}                 → HermesRow JSON
  POST   /api/hermes                       → 创建 dynamic hermes
  PUT    /api/hermes/{id}                  → 更新 (全量 / PATCH semantic 由 cast-api 决定)
  GET    /api/hermes?owner_user_id=...     → list
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from .hermes import Hermes, SkillRef, ToolRef


def _row_to_hermes(row: dict[str, Any]) -> Hermes:
    """cast-api hermes row JSON → Hermes 实例。

    skills / tools 在 cast-api 层从 agent_skills / agent_tools 关联表 join 出来 · 已经是 list。
    每条 skill row: {id: 'sk_xxx', source: 'static'|'dynamic', static_ref: ..., config_json: '{...}'}
    """
    skills_raw = row.get("skills") or []
    skills: list[SkillRef] = []
    for s in skills_raw:
        cfg = s.get("config") or {}
        if isinstance(cfg, str):
            try:
                cfg = json.loads(cfg) if cfg else {}
            except json.JSONDecodeError:
                cfg = {}
        kind = s.get("source") or s.get("kind") or "static"
        if kind == "static":
            skills.append(SkillRef(kind="static", static_ref=s.get("static_ref") or s.get("ref"), config=cfg))
        else:
            skills.append(SkillRef(kind="dynamic", skill_id=s.get("id") or s.get("skill_id"), config=cfg))

    tools_raw = row.get("tools") or []
    tools: list[ToolRef] = []
    for t in tools_raw:
        cfg = t.get("config") or {}
        if isinstance(cfg, str):
            try:
                cfg = json.loads(cfg) if cfg else {}
            except json.JSONDecodeError:
                cfg = {}
        kind = t.get("source") or t.get("kind") or "static"
        if kind == "static":
            tools.append(ToolRef(kind="static", static_ref=t.get("static_ref") or t.get("ref"), config=cfg))
        else:
            tools.append(ToolRef(kind="dynamic", tool_id=t.get("id") or t.get("tool_id"), config=cfg))

    return Hermes(
        id=row["id"],
        name=row.get("name") or row["id"],
        soul=row.get("soul") or "",
        playbook=row.get("playbook") or "",
        style=row.get("style") or "",
        skills=skills,
        tools=tools,
        owner_user_id=row.get("owner_user_id"),
        agent_id=row.get("agent_id"),
        static_ref=row.get("static_ref"),
        extra=row.get("extra") or {},
    )


def _hermes_to_body(hermes: Hermes) -> dict[str, Any]:
    """Hermes → cast-api body (POST/PUT)"""
    return {
        "id": hermes.id,
        "name": hermes.name,
        "soul": hermes.soul,
        "playbook": hermes.playbook,
        "style": hermes.style,
        "owner_user_id": hermes.owner_user_id,
        "agent_id": hermes.agent_id,
        "static_ref": hermes.static_ref,
        "skills": [
            {
                "kind": s.kind,
                "static_ref": s.static_ref,
                "skill_id": s.skill_id,
                "config": s.config,
            }
            for s in hermes.skills
        ],
        "tools": [
            {
                "kind": t.kind,
                "static_ref": t.static_ref,
                "tool_id": t.tool_id,
                "config": t.config,
            }
            for t in hermes.tools
        ],
        "extra": hermes.extra,
    }


class DynamicHermesLoader:
    """RDS-backed loader · 调 cast-api endpoints。

    用法:
      loader = DynamicHermesLoader("https://api.cast.agentaily.com")
      hermes = await loader.load("hm_xxx")
      ...
      await loader.aclose()  # 关闭底层 httpx.AsyncClient

    或 async context manager:
      async with DynamicHermesLoader("...") as loader:
          ...
    """

    def __init__(
        self,
        api_base_url: str,
        *,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        """构造 loader。

        Args:
            api_base_url: cast-api 地址
            timeout: httpx timeout
            transport: 可选 · 测试用 httpx.MockTransport 注入 · 不发真网络
        """
        self.api_base_url = api_base_url.rstrip("/")
        client_kwargs: dict = {
            "base_url": self.api_base_url,
            "timeout": timeout,
            "trust_env": False,  # FC 容器不沾系统代理
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = httpx.AsyncClient(**client_kwargs)

    async def __aenter__(self) -> "DynamicHermesLoader":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def load(self, hermes_id: str) -> Hermes:
        resp = await self._client.get(f"/api/hermes/{hermes_id}")
        if resp.status_code == 404:
            raise KeyError(f"hermes not found: {hermes_id}")
        resp.raise_for_status()
        return _row_to_hermes(resp.json())

    async def save(self, hermes: Hermes) -> None:
        body = _hermes_to_body(hermes)
        # 先 GET · 存在 → PUT · 不存在 → POST (idempotent upsert)
        existing = await self._client.get(f"/api/hermes/{hermes.id}")
        if existing.status_code == 200:
            r = await self._client.put(f"/api/hermes/{hermes.id}", json=body)
        else:
            r = await self._client.post("/api/hermes", json=body)
        r.raise_for_status()

    async def list_by_owner(self, owner_user_id: str) -> list[Hermes]:
        resp = await self._client.get(f"/api/hermes?owner_user_id={owner_user_id}")
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, dict):
            rows = rows.get("hermes") or rows.get("items") or []
        return [_row_to_hermes(r) for r in rows]

    async def load_by_agent_id(self, agent_id: str) -> Hermes:
        """cast-agents /api/agent/run 的主路径: agent_id 找对应 hermes (1:1)。

        cast-api 在 GET /api/hermes?agent_id=xxx 返单个对象 · 或在 GET /api/agents/{id}/hermes 返单个。
        """
        resp = await self._client.get(f"/api/hermes?agent_id={agent_id}")
        if resp.status_code == 404:
            raise KeyError(f"hermes for agent {agent_id} not found")
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            if not data:
                raise KeyError(f"hermes for agent {agent_id} not found")
            return _row_to_hermes(data[0])
        if isinstance(data, dict) and data.get("hermes"):
            items = data["hermes"]
            if not items:
                raise KeyError(f"hermes for agent {agent_id} not found")
            return _row_to_hermes(items[0])
        return _row_to_hermes(data)
