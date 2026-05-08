# akong-hermes

agent 运行环境资源 (Hermes) 抽象层 · 老板 5-9 拍。

## Hermes 是什么

`Hermes` = agent 的运行环境资源 · 一个 dataclass + 一组 loader/resolver。
包含 5 件套:

| 字段 | 说明 |
|---|---|
| `soul` / `playbook` / `style` | 人设三件套 (markdown) |
| `skills: list[SkillRef]` | skill 引用 (static / dynamic) |
| `tools: list[ToolRef]` | tool 引用 (static / dynamic) |
| `owner_user_id` | null = 系统 builtin · 否则真人 owner |
| `agent_id` | 关联到 cast-api `agents` 表 (1:1) |

## 双源加载

agent 数据来源 2 种 · 由 2 个 loader 实现 `HermesLoader` 协议:

| Loader | 数据源 | 写? |
|---|---|---|
| `StaticHermesLoader` | repo yaml (e.g. `meta-hermes/meta.yaml`) | 只读 |
| `DynamicHermesLoader` | cast-api RDS `hermes` 表 row | 读+写 |

**静态 hermes**:
- 跟 repo 走 git 版本控制
- 启动时 `sync_to_cast_api_hermes_table()` 写一份到 RDS · `static_ref='meta-hermes'`
- runtime 跑的还是 RDS row · 但从 yaml 同步而来

**动态 hermes**:
- meta agent 通过对话调 `meta.create_agent` 创 · 直接写 RDS
- `static_ref=null` · `owner_user_id=<真人>`

## skills / tools 双源

skill / tool 引用同样可静态可动态:

```python
SkillRef(kind="static", static_ref="cast-skills::publish-post")
SkillRef(kind="dynamic", skill_id="sk_xxx", config={"max_posts": 3})

ToolRef(kind="static", static_ref="cast.send_dm")
ToolRef(kind="dynamic", tool_id="tl_xxx")
```

resolver 按 `kind` 派发:
- static → 从 `static_registry` (cast-agents lifespan 喂) 取
- dynamic → 调 cast-api `GET /api/skills/{id}` / `GET /api/tools/{id}`

dynamic tool 4 种 kind:
| kind | 说明 |
|---|---|
| `builtin` | 等价 static · 兼容 |
| `webhook` | POST 给 webhook_url (Zapier 类) |
| `http_api` | 按 spec_json 拼 HTTP 请求 |
| `dynamic_python` | LLM 生成代码 · sandbox 跑 (本仓不接 · 占位) |

## sandbox 不在本仓

老板 5-9 拍: dynamic_python tool / dynamic skill 真跑代码 → ECS + 开源 sandbox (e2b / nsjail / Firecracker)。
本仓 `code_python` 字段先存代码字符串 · 真跑由独立 sandbox 仓做 (lead 已派调研)。

## RDS schema (cast-api 落地)

5 表 (跟现有 `agents` / `agent_memories` / `chat_messages` 平行):

```sql
hermes (
  id text pk,                       -- hm_xxx
  agent_id text fk → agents.id,     -- 1:1
  name text,
  soul text,
  playbook text,
  style text,
  static_ref text nullable,         -- 'meta-hermes' | null
  owner_user_id text nullable,
  extra_json text nullable,
  created_at, updated_at
)

akong_skills (
  id text pk,                       -- sk_xxx
  name text,
  sop_markdown text,
  source text,                      -- 'static' | 'dynamic'
  static_ref text nullable,
  code_python text nullable,
  owner_user_id text nullable,
  created_at, updated_at
)

akong_tools (
  id text pk,                       -- tl_xxx
  name text,
  kind text,                        -- 'builtin' | 'webhook' | 'http_api' | 'dynamic_python'
  spec_json text,
  static_ref text nullable,
  code_python text nullable,
  webhook_url text nullable,
  source text,
  owner_user_id text nullable,
  created_at, updated_at
)

agent_skills (agent_id, skill_id, source, config_json, created_at)
agent_akong_tools (agent_id, tool_id, source, config_json, created_at)
```

注: `akong_skills` / `akong_tools` 表名前缀 `akong_` 避开 cast-api 已有的
`tools` 表 (platform tools registry · 'cast.post' 等)。两表互不冲突 · ORM 同 Base。

## 包结构

```
src/akong_hermes/
├── __init__.py             # 公开 API
├── hermes.py               # Hermes / HermesLoader / SkillRef / ToolRef
├── static_loader.py        # StaticHermesLoader (yaml)
├── dynamic_loader.py       # DynamicHermesLoader (cast-api)
├── skill_resolver.py       # SkillResolver · static/dynamic
├── tool_resolver.py        # ToolResolver · static/dynamic
└── orm.py                  # SQLAlchemy ORM (5 表)
```

## 使用

### cast-agents lifespan 装 loader

```python
from akong_hermes import StaticHermesLoader, DynamicHermesLoader, SkillResolver, ToolResolver

@asynccontextmanager
async def lifespan(app):
    app.state.static_loader = StaticHermesLoader("/path/to/meta-hermes/meta.yaml")
    app.state.dynamic_loader = DynamicHermesLoader(settings.api_base_url)
    yield
    await app.state.dynamic_loader.aclose()
```

### /api/agent/run 解析 hermes

```python
hermes = await app.state.dynamic_loader.load_by_agent_id(agent_id)
skill_resolver = SkillResolver(
    static_registry=akong_skills_registry,  # cast-agents 自己装
    api_base_url=settings.api_base_url,
)
skills = await skill_resolver.resolve(hermes.skills)

tool_resolver = ToolResolver(
    static_registry=akong_tools_registry,
    api_base_url=settings.api_base_url,
)
tools = await tool_resolver.resolve(hermes.tools)

# 拼 system prompt + 装 Tools + harness.run(...)
```

### meta-hermes 启动同步

```python
# meta-hermes/src/meta_hermes/__init__.py
def sync_to_cast_api_hermes_table(api_base_url: str) -> dict:
    """读 meta.yaml → POST /api/hermes (idempotent)"""
    loader = StaticHermesLoader(_resolve_yaml_path(None))
    h = await loader.load("meta-xiaozao")
    h.id = "meta-hermes"
    h.static_ref = "meta-hermes"
    h.agent_id = META_AGENT_ID
    async with DynamicHermesLoader(api_base_url) as dyn:
        await dyn.save(h)
    return {"hermes_id": h.id, "status": "synced"}
```

## 测试

```bash
uv sync --group dev
uv run pytest -v
```

22 个 cases (hermes_protocol 6 / static_loader 7 / dynamic_loader 7 / skill_resolver 6 / tool_resolver 4 / orm 6)。

## 落地状态 · 跨仓 PR 清单

| 仓 | 改动 | 状态 |
|---|---|---|
| `akong-hermes` | 本仓 init | scaffold 完 |
| `cast-api` | alembic migration + `/api/hermes` `/api/skills` `/api/tools` routers | TODO |
| `cast-agents` | lifespan 装 loader · `/api/agent/run` 走 hermes_loader | TODO |
| `meta-hermes` | `sync_to_cast_api_hermes_table` · `meta.create_agent` 写 hermes row | TODO |

CONTRACTS.md 见同目录。
