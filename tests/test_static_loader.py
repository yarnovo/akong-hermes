"""StaticHermesLoader · 单文件 + 目录两种模式测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from akong_hermes import StaticHermesLoader


META_YAML = """
slug: meta-xiaozao
name: 阿空小造
role: meta
soul: |
  我是阿空小造 · cast 平台入口管家
playbook: |
  - 一次问一个问题
style: |
  短句 · 大白话
tools:
  - cast.send_dm
  - meta.create_agent
skills: []
rules:
  max_posts_per_day: 0
metadata:
  builtin: true
  tagline: 帮你打造自己的虚拟角色
"""


HONGNIANG_YAML = """
slug: hongniang-xiaoxi
name: 阿空小喜
soul: 红娘小喜
playbook: 撮合
style: 喜庆
tools:
  - cast.post
  - cast.send_dm
skills:
  - cast-skills::publish-post
"""


@pytest.fixture()
def meta_yaml_file(tmp_path: Path) -> Path:
    p = tmp_path / "meta-hermes" / "meta.yaml"
    p.parent.mkdir()
    p.write_text(META_YAML, encoding="utf-8")
    return p


@pytest.fixture()
def hermes_dir(tmp_path: Path) -> Path:
    d = tmp_path / "hermeses"
    d.mkdir()
    (d / "meta-xiaozao.yaml").write_text(META_YAML, encoding="utf-8")
    (d / "hongniang-xiaoxi.yaml").write_text(HONGNIANG_YAML, encoding="utf-8")
    return d


async def test_load_single_file(meta_yaml_file: Path) -> None:
    loader = StaticHermesLoader(meta_yaml_file)
    hermes = await loader.load("meta-xiaozao")
    assert hermes.name == "阿空小造"
    assert hermes.soul.startswith("我是阿空小造")
    assert len(hermes.tools) == 2
    assert hermes.tools[0].static_ref == "cast.send_dm"
    assert hermes.tools[0].kind == "static"
    assert hermes.skills == []
    # static_ref 用父目录名
    assert hermes.static_ref == "meta-hermes"
    assert hermes.extra["role"] == "meta"
    assert hermes.extra["rules"]["max_posts_per_day"] == 0


async def test_load_dir_multi(hermes_dir: Path) -> None:
    loader = StaticHermesLoader(hermes_dir)
    meta = await loader.load("meta-xiaozao")
    hong = await loader.load("hongniang-xiaoxi")
    assert meta.name == "阿空小造"
    assert hong.name == "阿空小喜"
    assert len(hong.skills) == 1
    assert hong.skills[0].static_ref == "cast-skills::publish-post"


async def test_load_missing_raises(meta_yaml_file: Path) -> None:
    loader = StaticHermesLoader(meta_yaml_file)
    with pytest.raises(KeyError, match="not-exist"):
        await loader.load("not-exist")


async def test_save_not_supported(meta_yaml_file: Path) -> None:
    loader = StaticHermesLoader(meta_yaml_file)
    h = await loader.load("meta-xiaozao")
    with pytest.raises(NotImplementedError):
        await loader.save(h)


async def test_list_all_dir(hermes_dir: Path) -> None:
    loader = StaticHermesLoader(hermes_dir)
    items = await loader.list_all()
    ids = sorted(h.id for h in items)
    assert ids == ["hongniang-xiaoxi", "meta-xiaozao"]


async def test_list_by_owner_static_returns_empty(meta_yaml_file: Path) -> None:
    loader = StaticHermesLoader(meta_yaml_file)
    items = await loader.list_by_owner("u01")
    assert items == []  # static hermes owner_user_id 永远 None


def test_path_not_exists_raises(tmp_path: Path) -> None:
    loader = StaticHermesLoader(tmp_path / "nope.yaml")
    import asyncio
    with pytest.raises(FileNotFoundError):
        asyncio.run(loader.load("anything"))
