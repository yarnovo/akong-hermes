"""ORM · sqlite 内存 verify 5 表 schema + 关联表插入。

注意: orm.py 用本仓独立 Base · 但 hermes 表外键到 agents.id / users.id (cast-api 的) ·
本测试为了 sqlite 自洽 · 创建临时 agents / users 表 · 验 ORM 自身正确即可。
"""

from __future__ import annotations

from sqlalchemy import Column, String, create_engine
from sqlalchemy.orm import Session

from akong_hermes import (
    AgentSkillRow,
    AgentToolRow,
    Base,
    HermesRow,
    SkillRow,
    ToolRow,
)


# stub 表只定义一次 · 避免 SQLAlchemy "Table already defined" 报错
class _StubAgent(Base):  # type: ignore[misc]
    __tablename__ = "agents"
    id = Column(String(32), primary_key=True)


class _StubUser(Base):  # type: ignore[misc]
    __tablename__ = "users"
    id = Column(String(32), primary_key=True)


def _make_engine_with_stub_fk():
    """sqlite 内存 + 起 agents/users 临时表满足 FK 约束。"""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    return engine, _StubAgent, _StubUser


def test_create_hermes_row() -> None:
    engine, StubAgent, StubUser = _make_engine_with_stub_fk()
    with Session(engine) as s:
        s.add(StubAgent(id="ag_test"))
        s.add(StubUser(id="u01"))
        s.commit()

        h = HermesRow(
            id="hm_test",
            agent_id="ag_test",
            name="test-hermes",
            soul="i am",
            playbook="do",
            style="short",
            owner_user_id="u01",
            static_ref=None,
        )
        s.add(h)
        s.commit()

        loaded = s.get(HermesRow, "hm_test")
        assert loaded is not None
        assert loaded.name == "test-hermes"
        assert loaded.created_at is not None


def test_create_skill_row_static_and_dynamic() -> None:
    engine, _, StubUser = _make_engine_with_stub_fk()
    with Session(engine) as s:
        s.add(StubUser(id="u01"))
        s.commit()

        s.add(SkillRow(
            id="sk_static",
            name="publish-post",
            sop_markdown="# pub sop",
            source="static",
            static_ref="cast-skills::publish-post",
        ))
        s.add(SkillRow(
            id="sk_dyn",
            name="custom",
            sop_markdown="# custom",
            source="dynamic",
            code_python="def run(): pass",
            owner_user_id="u01",
        ))
        s.commit()

        rows = s.query(SkillRow).order_by(SkillRow.id).all()
        assert len(rows) == 2
        assert rows[0].source == "dynamic"
        assert rows[0].code_python == "def run(): pass"
        assert rows[1].source == "static"
        assert rows[1].static_ref == "cast-skills::publish-post"


def test_create_tool_row_4_kinds() -> None:
    engine, _, _ = _make_engine_with_stub_fk()
    with Session(engine) as s:
        for tid, kind, payload in [
            ("tl_b", "builtin", {}),
            ("tl_w", "webhook", {"webhook_url": "https://h.x"}),
            ("tl_h", "http_api", {}),
            ("tl_d", "dynamic_python", {"code_python": "def run(): pass"}),
        ]:
            s.add(ToolRow(
                id=tid,
                name=tid,
                kind=kind,
                spec_json="{}",
                **payload,
            ))
        s.commit()

        rows = {r.id: r for r in s.query(ToolRow).all()}
        assert rows["tl_w"].webhook_url == "https://h.x"
        assert rows["tl_d"].code_python == "def run(): pass"
        assert rows["tl_b"].kind == "builtin"


def test_agent_skill_link() -> None:
    engine, StubAgent, _ = _make_engine_with_stub_fk()
    with Session(engine) as s:
        s.add(StubAgent(id="ag_x"))
        s.add(SkillRow(id="sk_x", name="x", source="static"))
        s.commit()

        s.add(AgentSkillRow(
            agent_id="ag_x",
            skill_id="sk_x",
            source="static",
            config_json='{"max":5}',
        ))
        s.commit()

        link = s.get(AgentSkillRow, ("ag_x", "sk_x"))
        assert link is not None
        assert link.config_json == '{"max":5}'


def test_agent_tool_link() -> None:
    engine, StubAgent, _ = _make_engine_with_stub_fk()
    with Session(engine) as s:
        s.add(StubAgent(id="ag_y"))
        s.add(ToolRow(id="tl_y", name="y", kind="builtin"))
        s.commit()

        s.add(AgentToolRow(
            agent_id="ag_y",
            tool_id="tl_y",
            source="static",
        ))
        s.commit()

        link = s.get(AgentToolRow, ("ag_y", "tl_y"))
        assert link is not None
        assert link.source == "static"


def test_all_5_tables_created() -> None:
    """smoke: 5 表都被 Base.metadata 创建。"""
    engine, _, _ = _make_engine_with_stub_fk()
    tables = set(Base.metadata.tables.keys())
    expected = {
        "hermes", "akong_skills", "akong_tools",
        "agent_skills", "agent_akong_tools",
        "agents", "users",  # stub
    }
    assert expected.issubset(tables)
