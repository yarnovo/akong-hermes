"""StaticHermesLoader · 从 yaml 文件 / yaml 目录加载 Hermes。

典型用法:
  - meta-hermes 仓 src/meta_hermes/meta.yaml → 加载成 Hermes(id='meta-hermes', static_ref='meta-hermes')
  - 未来其他静态 agent 库 (e.g. cast-builtin-hermeses/) 同样支持 · 一目录多 yaml

约定 yaml schema:
  slug: meta-xiaozao              # 必 · 转 hermes_id
  name: 阿空小造
  soul: |
    ...
  playbook: |
    ...
  style: |
    ...
  skills:                         # 可选 · 元素是字符串 'cast-skills::publish-post'
    - cast-skills::publish-post
  tools:                          # 可选 · 元素是字符串 'cast.send_dm'
    - cast.send_dm
    - meta.create_agent
  rules: {...}                    # 可选 · 进 Hermes.extra['rules']
  metadata: {...}                 # 可选 · 进 Hermes.extra['metadata']
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import yaml

from .hermes import Hermes, SkillRef, ToolRef


def _yaml_to_hermes(data: dict[str, Any], *, hermes_id: str | None = None, static_ref: str | None = None) -> Hermes:
    """yaml dict → Hermes · 纯函数 · 测试用。

    Args:
        data: yaml.safe_load 出的 dict
        hermes_id: 显式覆盖 id · 不传则用 data['slug'] 或 data['id']
        static_ref: 静态源标识 (e.g. 'meta-hermes') · 默认等于 hermes_id
    """
    hid = hermes_id or data.get("id") or data.get("slug")
    if not hid:
        raise ValueError("yaml missing 'slug' or 'id' field · cannot derive hermes_id")
    sref = static_ref or hid

    skills_raw = data.get("skills") or []
    skills = [
        SkillRef(kind="static", static_ref=str(s)) if isinstance(s, str)
        else SkillRef(kind="static", static_ref=str(s.get("ref")), config=s.get("config") or {})
        for s in skills_raw
    ]

    tools_raw = data.get("tools") or []
    tools = [
        ToolRef(kind="static", static_ref=str(t)) if isinstance(t, str)
        else ToolRef(kind="static", static_ref=str(t.get("ref")), config=t.get("config") or {})
        for t in tools_raw
    ]

    extra: dict[str, Any] = {}
    if data.get("rules"):
        extra["rules"] = data["rules"]
    if data.get("metadata"):
        extra["metadata"] = data["metadata"]
    if data.get("role"):
        extra["role"] = data["role"]

    return Hermes(
        id=hid,
        name=data.get("name") or hid,
        soul=data.get("soul") or "",
        playbook=data.get("playbook") or "",
        style=data.get("style") or "",
        skills=skills,
        tools=tools,
        owner_user_id=None,           # 静态 hermes = 系统 builtin · 真人 spawn 时实例化为 dynamic
        static_ref=sref,
        extra=extra,
    )


class StaticHermesLoader:
    """从一个 yaml 文件 (单 hermes) 或 yaml 目录 (多 hermes) 加载。

    模式:
      - 单文件: yaml_path 指向 .yaml 文件 · load() 只支持该文件的 hermes_id
      - 目录: yaml_path 指向目录 · 递归找所有 *.yaml · 每个文件一个 hermes
    """

    def __init__(self, yaml_path: Path | str):
        self.yaml_path = Path(yaml_path)
        self._cache: dict[str, Hermes] = {}
        self._loaded = False

    def _load_all_sync(self) -> dict[str, Hermes]:
        """同步加载 · IO 一次性 · 缓存到 self._cache"""
        if self._loaded:
            return self._cache

        cache: dict[str, Hermes] = {}
        if self.yaml_path.is_file():
            with self.yaml_path.open(encoding="utf-8") as f:
                data = yaml.safe_load(f)
            # 单文件模式 · static_ref 用文件 stem (e.g. 'meta.yaml' → 'meta')
            sref = self.yaml_path.stem
            # 但若父目录名更有意义 (e.g. 'meta-hermes/meta.yaml' → 'meta-hermes') 用父目录
            parent = self.yaml_path.parent.name
            if parent and parent != "src":
                sref = parent
            h = _yaml_to_hermes(data, static_ref=sref)
            cache[h.id] = h
        elif self.yaml_path.is_dir():
            for yf in sorted(self.yaml_path.rglob("*.yaml")):
                with yf.open(encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                h = _yaml_to_hermes(data, static_ref=yf.stem)
                cache[h.id] = h
        else:
            raise FileNotFoundError(f"yaml_path does not exist: {self.yaml_path}")

        self._cache = cache
        self._loaded = True
        return cache

    async def load(self, hermes_id: str) -> Hermes:
        cache = await asyncio.to_thread(self._load_all_sync)
        if hermes_id not in cache:
            raise KeyError(f"static hermes not found: {hermes_id} (available: {list(cache.keys())})")
        return cache[hermes_id]

    async def save(self, hermes: Hermes) -> None:
        raise NotImplementedError("StaticHermesLoader is read-only · use DynamicHermesLoader to write RDS")

    async def list_by_owner(self, owner_user_id: str) -> list[Hermes]:
        """static hermes owner 永远 None · 一个 owner_user_id 都不匹配。"""
        cache = await asyncio.to_thread(self._load_all_sync)
        return [h for h in cache.values() if h.owner_user_id == owner_user_id]

    async def list_all(self) -> list[Hermes]:
        """列所有静态 hermes · phone-only 台账 / 调试用 (Protocol 之外)"""
        cache = await asyncio.to_thread(self._load_all_sync)
        return list(cache.values())
