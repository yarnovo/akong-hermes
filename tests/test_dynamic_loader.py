"""DynamicHermesLoader · mock cast-api · httpx MockTransport。"""

from __future__ import annotations

import json

import httpx
import pytest

from akong_hermes import DynamicHermesLoader, Hermes, SkillRef, ToolRef


def _mock_transport_factory(routes: dict[str, dict]) -> httpx.MockTransport:
    """routes: {(method, path): response_dict_or_status}"""

    state = {"saved": []}  # type: ignore[var-annotated]

    def handler(request: httpx.Request) -> httpx.Response:
        key = (request.method, request.url.path)
        if request.url.path == "/api/hermes" and request.method == "GET":
            owner = request.url.params.get("owner_user_id")
            agent = request.url.params.get("agent_id")
            if owner:
                items = routes.get(("LIST_OWNER", owner), [])
                return httpx.Response(200, json=items)
            if agent:
                items = routes.get(("BY_AGENT", agent), [])
                return httpx.Response(200, json=items)

        if key in routes:
            entry = routes[key]
            return httpx.Response(entry.get("status", 200), json=entry.get("body"))

        # POST /api/hermes (create)
        if request.method == "POST" and request.url.path == "/api/hermes":
            body = json.loads(request.content)
            state["saved"].append(("POST", body))
            return httpx.Response(201, json=body)

        # PUT /api/hermes/{id}
        if request.method == "PUT" and request.url.path.startswith("/api/hermes/"):
            body = json.loads(request.content)
            state["saved"].append(("PUT", body))
            return httpx.Response(200, json=body)

        return httpx.Response(404, json={"detail": f"unmocked: {key}"})

    transport = httpx.MockTransport(handler)
    transport._state = state  # type: ignore[attr-defined]
    return transport


@pytest.fixture()
def loader_with_mock():
    """构造 loader 注入 MockTransport · 不真发网络。"""

    def _build(routes: dict) -> DynamicHermesLoader:
        transport = _mock_transport_factory(routes)
        loader = DynamicHermesLoader("https://api.cast.agentaily.com", transport=transport)
        loader._transport = transport  # type: ignore[attr-defined]
        return loader

    return _build


SAMPLE_ROW = {
    "id": "hm_test123",
    "name": "test-hermes",
    "soul": "i am test",
    "playbook": "do test",
    "style": "concise",
    "owner_user_id": "u01",
    "agent_id": "ag_test",
    "static_ref": None,
    "skills": [
        {"id": "sk_001", "source": "static", "static_ref": "cast-skills::publish-post"},
        {"id": "sk_002", "source": "dynamic", "config": {"x": 1}},
    ],
    "tools": [
        {"id": "tl_001", "source": "static", "static_ref": "cast.post"},
        {"id": "tl_002", "source": "dynamic", "config": '{"y": 2}'},
    ],
    "extra": {"rules": {"max_posts_per_day": 5}},
}


async def test_load_existing(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("GET", "/api/hermes/hm_test123"): {"status": 200, "body": SAMPLE_ROW},
    })
    hermes = await loader.load("hm_test123")
    assert hermes.id == "hm_test123"
    assert hermes.name == "test-hermes"
    assert hermes.owner_user_id == "u01"
    assert len(hermes.skills) == 2
    assert hermes.skills[0].kind == "static"
    assert hermes.skills[0].static_ref == "cast-skills::publish-post"
    assert hermes.skills[1].kind == "dynamic"
    assert hermes.skills[1].skill_id == "sk_002"
    assert hermes.skills[1].config == {"x": 1}
    assert len(hermes.tools) == 2
    assert hermes.tools[0].kind == "static"
    assert hermes.tools[1].kind == "dynamic"
    assert hermes.tools[1].config == {"y": 2}
    await loader.aclose()


async def test_load_missing_raises_keyerror(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("GET", "/api/hermes/missing"): {"status": 404, "body": {"detail": "not found"}},
    })
    with pytest.raises(KeyError, match="missing"):
        await loader.load("missing")
    await loader.aclose()


async def test_save_create_new(loader_with_mock) -> None:
    loader = loader_with_mock({
        # GET 先返 404 → loader POST 创建
        ("GET", "/api/hermes/hm_new"): {"status": 404, "body": {}},
    })
    h = Hermes(
        id="hm_new",
        name="new",
        soul="x",
        skills=[SkillRef(kind="static", static_ref="cast-skills::pub")],
        tools=[ToolRef(kind="dynamic", tool_id="tl_dyn")],
    )
    await loader.save(h)
    saved = loader._transport._state["saved"]  # type: ignore[attr-defined]
    assert len(saved) == 1
    method, body = saved[0]
    assert method == "POST"
    assert body["id"] == "hm_new"
    assert body["skills"][0]["static_ref"] == "cast-skills::pub"
    assert body["tools"][0]["tool_id"] == "tl_dyn"
    await loader.aclose()


async def test_save_update_existing(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("GET", "/api/hermes/hm_existing"): {"status": 200, "body": SAMPLE_ROW},
    })
    h = Hermes(id="hm_existing", name="updated")
    await loader.save(h)
    saved = loader._transport._state["saved"]  # type: ignore[attr-defined]
    assert len(saved) == 1
    method, _ = saved[0]
    assert method == "PUT"
    await loader.aclose()


async def test_list_by_owner(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("LIST_OWNER", "u01"): [SAMPLE_ROW, {**SAMPLE_ROW, "id": "hm_other"}],
    })
    items = await loader.list_by_owner("u01")
    assert len(items) == 2
    assert items[0].id == "hm_test123"
    assert items[1].id == "hm_other"
    await loader.aclose()


async def test_load_by_agent_id_list_response(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("BY_AGENT", "ag_test"): [SAMPLE_ROW],
    })
    h = await loader.load_by_agent_id("ag_test")
    assert h.id == "hm_test123"
    await loader.aclose()


async def test_load_by_agent_id_empty_raises(loader_with_mock) -> None:
    loader = loader_with_mock({
        ("BY_AGENT", "ag_nope"): [],
    })
    with pytest.raises(KeyError):
        await loader.load_by_agent_id("ag_nope")
    await loader.aclose()
