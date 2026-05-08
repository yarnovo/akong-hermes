"""SkillResolver · static + dynamic 解析测试。"""

from __future__ import annotations

import httpx
import pytest

from akong_hermes import SkillRef, SkillResolver


def _mock_transport(skills: dict[str, dict]) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path.startswith("/api/skills/"):
            sid = req.url.path.rsplit("/", 1)[-1]
            if sid in skills:
                return httpx.Response(200, json=skills[sid])
            return httpx.Response(404, json={"detail": "skill not found"})
        return httpx.Response(404, json={"detail": "unmocked"})

    return httpx.MockTransport(handler)


async def test_resolve_static_only() -> None:
    resolver = SkillResolver(static_registry={
        "cast-skills::publish-post": "# 发帖 SOP\n步骤 1: ...\n步骤 2: ...",
    })
    refs = [SkillRef(kind="static", static_ref="cast-skills::publish-post", config={"max": 3})]
    out = await resolver.resolve(refs)
    assert len(out) == 1
    s = out[0]
    assert s.source == "static"
    assert s.name == "publish-post"
    assert s.sop_markdown.startswith("# 发帖 SOP")
    assert s.config["max"] == 3
    assert s.code_python is None
    await resolver.aclose()


async def test_resolve_static_missing_in_registry_raises() -> None:
    resolver = SkillResolver(static_registry={"cast-skills::known": "ok"})
    refs = [SkillRef(kind="static", static_ref="cast-skills::unknown")]
    with pytest.raises(KeyError, match="unknown"):
        await resolver.resolve(refs)
    await resolver.aclose()


async def test_resolve_dynamic_via_api() -> None:
    transport = _mock_transport({
        "sk_001": {
            "id": "sk_001",
            "name": "custom-skill",
            "sop_markdown": "# Custom\n...",
            "code_python": "def run(ctx): return 'ok'",
            "source": "dynamic",
        },
    })
    resolver = SkillResolver(api_base_url="https://api.test", transport=transport)
    refs = [SkillRef(kind="dynamic", skill_id="sk_001")]
    out = await resolver.resolve(refs)
    assert out[0].source == "dynamic"
    assert out[0].name == "custom-skill"
    assert "def run" in out[0].code_python
    await resolver.aclose()


async def test_resolve_dynamic_missing_skill_id_raises() -> None:
    resolver = SkillResolver(api_base_url="https://api.test")
    with pytest.raises(ValueError, match="missing skill_id"):
        await resolver.resolve([SkillRef(kind="dynamic")])
    await resolver.aclose()


async def test_resolve_mixed() -> None:
    transport = _mock_transport({
        "sk_dyn": {"id": "sk_dyn", "name": "dyn", "sop_markdown": "dyn sop"},
    })
    resolver = SkillResolver(
        static_registry={"cast-skills::publish-post": "static sop"},
        api_base_url="https://api.test",
        transport=transport,
    )
    refs = [
        SkillRef(kind="static", static_ref="cast-skills::publish-post"),
        SkillRef(kind="dynamic", skill_id="sk_dyn"),
    ]
    out = await resolver.resolve(refs)
    assert [s.source for s in out] == ["static", "dynamic"]
    assert out[0].sop_markdown == "static sop"
    assert out[1].sop_markdown == "dyn sop"
    await resolver.aclose()


async def test_resolve_dynamic_without_api_base_url_raises() -> None:
    resolver = SkillResolver(static_registry={})
    with pytest.raises(RuntimeError, match="api_base_url"):
        await resolver.resolve([SkillRef(kind="dynamic", skill_id="sk_001")])
