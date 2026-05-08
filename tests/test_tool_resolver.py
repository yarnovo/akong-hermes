"""ToolResolver · static + dynamic 解析测试。"""

from __future__ import annotations

import httpx
import pytest

from akong_hermes import ToolRef, ToolResolver


def _mock_transport(tools: dict[str, dict]) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path.startswith("/api/tools/"):
            tid = req.url.path.rsplit("/", 1)[-1]
            if tid in tools:
                return httpx.Response(200, json=tools[tid])
            return httpx.Response(404, json={"detail": "tool not found"})
        return httpx.Response(404, json={"detail": "unmocked"})

    return httpx.MockTransport(handler)


async def test_resolve_static_builtin() -> None:
    resolver = ToolResolver(static_registry={
        "cast.post": {
            "name": "cast.post",
            "kind": "builtin",
            "spec_json": {"type": "object", "properties": {"content": {"type": "string"}}},
        },
    })
    refs = [ToolRef(kind="static", static_ref="cast.post")]
    out = await resolver.resolve(refs)
    assert out[0].name == "cast.post"
    assert out[0].kind == "builtin"
    assert out[0].source == "static"
    assert out[0].spec_json["type"] == "object"
    await resolver.aclose()


async def test_resolve_dynamic_python() -> None:
    transport = _mock_transport({
        "tl_001": {
            "id": "tl_001",
            "name": "custom_calc",
            "kind": "dynamic_python",
            "spec_json": '{"type":"object","properties":{"x":{"type":"number"}}}',
            "code_python": "def run(x): return x * 2",
        },
    })
    resolver = ToolResolver(api_base_url="https://api.test", transport=transport)
    out = await resolver.resolve([ToolRef(kind="dynamic", tool_id="tl_001")])
    t = out[0]
    assert t.kind == "dynamic_python"
    assert t.source == "dynamic"
    assert t.code_python == "def run(x): return x * 2"
    assert t.spec_json["type"] == "object"
    await resolver.aclose()


async def test_resolve_dynamic_webhook() -> None:
    transport = _mock_transport({
        "tl_hook": {
            "id": "tl_hook",
            "name": "send_to_zap",
            "kind": "webhook",
            "spec_json": {"type": "object"},
            "webhook_url": "https://hooks.zapier.com/abc",
        },
    })
    resolver = ToolResolver(api_base_url="https://api.test", transport=transport)
    out = await resolver.resolve([ToolRef(kind="dynamic", tool_id="tl_hook")])
    assert out[0].kind == "webhook"
    assert out[0].webhook_url == "https://hooks.zapier.com/abc"
    await resolver.aclose()


async def test_resolve_static_missing_raises() -> None:
    resolver = ToolResolver(static_registry={"cast.post": {"name": "cast.post"}})
    with pytest.raises(KeyError, match="cast.unknown"):
        await resolver.resolve([ToolRef(kind="static", static_ref="cast.unknown")])
    await resolver.aclose()
