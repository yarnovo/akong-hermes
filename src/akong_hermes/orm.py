"""SQLAlchemy ORM · cast-api 的 hermes/skills/tools/agent_skills/agent_tools 5 表。

Base 用本仓自带 declarative_base · cast-api 落地时把 5 个 Mapped 类按 mixin 拷过去 (或共享 Base) ·
不直接 import cast-api · 防双向依赖。

字段约定见 akong-hermes README.md §schema · 跟 cast-api alembic migration 1:1 对齐。
"""

from __future__ import annotations

from datetime import datetime, UTC

from sqlalchemy import ForeignKey, Index, String, Text, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """本仓独立 Base · cast-api 落地时 either 复用 cast_api.db.Base 或共享本 Base。"""


class HermesRow(Base):
    """hermes 表 · agent 的运行环境资源 (1:1 to agents)。

    static_ref:
      - null  = 纯动态 hermes (meta.create_agent 创的)
      - 'meta-hermes' / etc = 静态 hermes 落地副本 (sync_to_cast_api 时插入)
    """

    __tablename__ = "hermes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # hm_xxx | 'meta-hermes'
    agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    soul: Mapped[str] = mapped_column(Text, default="")
    playbook: Mapped[str] = mapped_column(Text, default="")
    style: Mapped[str] = mapped_column(Text, default="")
    static_ref: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    extra_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class SkillRow(Base):
    """skills 表 · static + dynamic 混存。

    source='static': static_ref 必填 (e.g. 'cast-skills::publish-post') · code_python null
    source='dynamic': code_python 必填 (LLM 生成) · static_ref null
    """

    __tablename__ = "akong_skills"  # 避开 cast-skills 包同名

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # sk_xxx
    name: Mapped[str] = mapped_column(String(128))
    sop_markdown: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="static", index=True)
    static_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_python: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ToolRow(Base):
    """tools 表 · static + dynamic 混存。

    跟 cast-api 现有 tools 表 (id='cast.post' / 'meta.create_agent') 不冲突 · 用新表 'akong_tools' 名 ·
    cast-api 老表保留 (作为 platform tools registry · scope='normal'/'meta-only') ·
    新表 'akong_tools' 是 hermes-绑定 tools (包括 webhook / http_api / dynamic_python)。

    cast-agents resolver 时:
      - static ToolRef.static_ref='cast.post' → 老 tools 表 (platform registry)
      - dynamic ToolRef.tool_id='tl_xxx'      → 本表
    """

    __tablename__ = "akong_tools"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # tl_xxx
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32), default="builtin")
    # 'builtin' | 'webhook' | 'http_api' | 'dynamic_python'
    spec_json: Mapped[str] = mapped_column(Text, default="{}")  # JSON Schema
    static_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_python: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="static", index=True)
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AgentSkillRow(Base):
    """agent ↔ skill 关联表 (多对多 + config_json 维度配置)。"""

    __tablename__ = "agent_skills"
    __table_args__ = (
        Index("ix_agent_skills_agent_skill", "agent_id", "skill_id"),
    )

    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), primary_key=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("akong_skills.id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), default="static")  # static | dynamic
    config_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # agent 维度配置覆盖
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentToolRow(Base):
    """agent ↔ akong_tool 关联表 · 跟 cast-api 老 agent_tools 表 (PK 是 tools.id) 不冲突 ·
    本表 PK 是 akong_tools.id · 命名 agent_akong_tools 区分。
    """

    __tablename__ = "agent_akong_tools"
    __table_args__ = (
        Index("ix_agent_akong_tools_agent_tool", "agent_id", "tool_id"),
    )

    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), primary_key=True)
    tool_id: Mapped[str] = mapped_column(ForeignKey("akong_tools.id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), default="static")
    config_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
