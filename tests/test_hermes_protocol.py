"""Hermes 数据类 + Protocol + SkillRef / ToolRef 基础测试。"""

from __future__ import annotations

from akong_hermes import Hermes, HermesProtocol, SkillRef, ToolRef


def test_skill_ref_static() -> None:
    ref = SkillRef(kind="static", static_ref="cast-skills::publish-post")
    assert ref.kind == "static"
    assert ref.static_ref == "cast-skills::publish-post"
    assert ref.skill_id is None
    assert ref.config == {}


def test_skill_ref_dynamic_with_config() -> None:
    ref = SkillRef(kind="dynamic", skill_id="sk_abc123", config={"max_posts": 3})
    assert ref.kind == "dynamic"
    assert ref.skill_id == "sk_abc123"
    assert ref.config["max_posts"] == 3


def test_tool_ref_static_meta() -> None:
    ref = ToolRef(kind="static", static_ref="meta.create_agent")
    assert ref.static_ref == "meta.create_agent"
    assert ref.tool_id is None


def test_hermes_minimal() -> None:
    h = Hermes(id="hm_xxx", name="阿空小造")
    assert h.id == "hm_xxx"
    assert h.skills == []
    assert h.tools == []
    assert h.owner_user_id is None
    assert h.static_ref is None
    assert h.agent_id is None


def test_hermes_full() -> None:
    h = Hermes(
        id="meta-hermes",
        name="阿空小造",
        soul="...",
        playbook="...",
        style="...",
        skills=[SkillRef(kind="static", static_ref="cast-skills::publish-post")],
        tools=[
            ToolRef(kind="static", static_ref="cast.send_dm"),
            ToolRef(kind="dynamic", tool_id="tl_xyz"),
        ],
        owner_user_id="u01",
        agent_id="ag_builtin_meta-xiaozao",
        static_ref="meta-hermes",
        extra={"role": "meta", "rules": {"max_posts_per_day": 0}},
    )
    assert len(h.skills) == 1
    assert len(h.tools) == 2
    assert h.tools[0].kind == "static"
    assert h.tools[1].kind == "dynamic"
    assert h.extra["role"] == "meta"


def test_hermes_protocol_duck_typing() -> None:
    """Hermes 实例满足 HermesProtocol (runtime_checkable)"""
    h = Hermes(id="hm_x", name="x")
    assert isinstance(h, HermesProtocol)
