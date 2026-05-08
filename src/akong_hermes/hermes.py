"""Hermes 协议 + 数据类 + 引用结构 (skill / tool ref · static / dynamic)。

设计原则:
  - Hermes 是纯数据 (pydantic dataclass) · 无 IO · 无副作用
  - HermesLoader 是 Protocol (鸭子类型) · static / dynamic 两种实现都满足
  - SkillRef / ToolRef 用 kind 字段区分 static vs dynamic · resolver 按 kind 派发
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


SkillRefKind = Literal["static", "dynamic"]
ToolRefKind = Literal["static", "dynamic"]


class SkillRef(BaseModel):
    """skill 引用 · 静态指向代码包 (e.g. 'cast-skills::publish-post') · 动态指向 RDS skill row id (sk_xxx)。

    static_ref 形式: '<package>::<skill_name>' · resolver 按 :: 拆 package + name 找代码包。
    dynamic skill_id 形式: 'sk_xxx' · resolver 调 cast-api /api/skills/{id} 拉 sop_markdown + code_python。
    """

    model_config = ConfigDict(frozen=True)

    kind: SkillRefKind
    static_ref: str | None = None  # static 必填: 'cast-skills::publish-post'
    skill_id: str | None = None    # dynamic 必填: 'sk_xxx'
    config: dict[str, Any] = Field(default_factory=dict)  # agent_skills.config_json · agent 维度配置覆盖


class ToolRef(BaseModel):
    """tool 引用 · 静态指向代码包注册的 tool id (e.g. 'cast.post') · 动态指向 RDS tool row id (tl_xxx)。"""

    model_config = ConfigDict(frozen=True)

    kind: ToolRefKind
    static_ref: str | None = None  # static 必填: 'cast.post' / 'meta.create_agent'
    tool_id: str | None = None     # dynamic 必填: 'tl_xxx'
    config: dict[str, Any] = Field(default_factory=dict)


class Hermes(BaseModel):
    """agent 的"运行环境资源" · 老板 5-9 拍核心抽象。

    生命周期:
      - 静态 hermes: 从 yaml 加载 · static_ref 标识源 (e.g. 'meta-hermes')
      - 动态 hermes: cast-api RDS hermes 表一行 · meta agent 通过对话创建

    cast-agents runtime 在 /api/agent/run 时:
      1. HermesLoader.load(hermes_id) → Hermes
      2. SkillResolver.resolve(hermes.skills) → list[ResolvedSkill] (含 sop_markdown)
      3. ToolResolver.resolve(hermes.tools) → list[ResolvedTool] (含 spec / code)
      4. 拼 system prompt · 装 Tools · 跑 harness.run()
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str                                # hm_xxx (dynamic) | 'meta-hermes' (static)
    name: str
    soul: str = ""
    playbook: str = ""
    style: str = ""
    skills: list[SkillRef] = Field(default_factory=list)
    tools: list[ToolRef] = Field(default_factory=list)
    owner_user_id: str | None = None       # null = 系统 builtin
    agent_id: str | None = None            # 关联到 cast-api agents 表 · 1:1
    static_ref: str | None = None          # 'meta-hermes' = 静态 · null = 纯动态
    extra: dict[str, Any] = Field(default_factory=dict)  # 平台特定 (rules / metadata 等)


@runtime_checkable
class HermesProtocol(Protocol):
    """Hermes 鸭子类型 · runtime 只依赖这些字段 · 不绑死具体实现。

    cast-agents._agent_def_from_record 等转换器实现此 Protocol 也行。
    """

    id: str
    name: str
    soul: str
    playbook: str
    style: str
    skills: list[SkillRef]
    tools: list[ToolRef]
    owner_user_id: str | None


class HermesLoader(Protocol):
    """Hermes 加载器协议 · static / dynamic 两种实现共用。

    cast-agents lifespan 装一个或多个 loader · /api/agent/run 时按 hermes_id 路由。
    """

    async def load(self, hermes_id: str) -> Hermes:
        """按 id 加载 Hermes · 不存在抛 KeyError"""
        ...

    async def save(self, hermes: Hermes) -> None:
        """持久化 Hermes (dynamic loader 写 RDS · static loader 通常 raise NotImplementedError)"""
        ...

    async def list_by_owner(self, owner_user_id: str) -> list[Hermes]:
        """列某 owner 的所有 hermes · phone-only 自管台账用"""
        ...
