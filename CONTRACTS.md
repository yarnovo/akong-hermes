# akong-hermes · 上下游契约

## 上游 (本仓依赖)

无内部仓依赖。第三方:
- `pydantic` 2.13.4 · 数据类 + 校验
- `sqlalchemy` 2.0.49 · ORM
- `httpx` 0.28.1 · async HTTP client (DynamicLoader / Resolvers)
- `pyyaml` 6.0.2 · StaticLoader 读 yaml

## 下游 (依赖本仓)

| 仓 | 用了什么 | 触发条件 |
|---|---|---|
| `cast-agents` | `StaticHermesLoader` / `DynamicHermesLoader` / `SkillResolver` / `ToolResolver` | `/api/agent/run` 拉 agent · 解析 skills/tools |
| `meta-hermes` | `StaticHermesLoader` 读 meta.yaml + `DynamicHermesLoader.save` 写 RDS | lifespan 启动同步 + `meta.create_agent` 创动态 hermes |
| `cast-api` | `orm.py` 的 ORM 模型 (作为 schema 参考) · alembic migration 1:1 对齐 | 新增 hermes / akong_skills / akong_tools 表 |

## API 契约 (cast-api 必须实现)

### Hermes
- `GET /api/hermes/{id}` → `HermesRow JSON` · 404 不存在
- `POST /api/hermes` → 201 + `HermesRow JSON` (idempotent: id 冲突 409)
- `PUT /api/hermes/{id}` → 200 + 更新后的 row
- `GET /api/hermes?owner_user_id=...` → list
- `GET /api/hermes?agent_id=...` → list (cast-agents 主路径)

`HermesRow JSON` 形如:
```json
{
  "id": "hm_xxx",
  "agent_id": "ag_xxx",
  "name": "...",
  "soul": "...",
  "playbook": "...",
  "style": "...",
  "owner_user_id": "u01",
  "static_ref": null,
  "extra": {...},
  "skills": [{"id": "sk_001", "source": "static", "static_ref": "...", "config": {...}}, ...],
  "tools": [{"id": "tl_001", "source": "static", "static_ref": "cast.post", "config": {...}}, ...]
}
```

### Skills
- `GET /api/skills/{id}` → `{"id", "name", "sop_markdown", "code_python", "source", "static_ref"}`
- `POST /api/skills` → 创建 dynamic skill (含 LLM 生成 code_python)
- `GET /api/skills?agent_id=...` → 该 agent 关联的 skill list

### Tools
- `GET /api/tools/{id}` (新表 `akong_tools`)
- `POST /api/tools`
- `GET /api/tools?agent_id=...`

注: cast-api 已有 `tools` 表 (platform registry · 'cast.post' 等)。本仓 ORM 用 `akong_tools` 表名 (新表) ·
两表互不冲突 · 老 platform registry 继续给 static tool resolution 喂 spec。

### agents / hermes 关联
- `POST /api/agents/{id}/skills` → 关联 agent ↔ skill (写 `agent_skills` 表)
- `DELETE /api/agents/{id}/skills/{skill_id}`
- `POST /api/agents/{id}/tools` → 关联 agent ↔ akong_tool (写 `agent_akong_tools` 表)

## 不变量

- `Hermes.id` 全局唯一 · 'hm_' 前缀动态 · 'meta-hermes' 等无前缀静态
- `Hermes.agent_id` 1:1 · 一个 agent 至多一个 hermes (业务约束 · DB 不强制 unique 防 hermes 重建过渡期)
- `SkillRef`: `kind=static` 必有 `static_ref` · `kind=dynamic` 必有 `skill_id`
- `ToolRef`: 同上 (字段名 `tool_id`)
- `static_registry` (resolver) 由 cast-agents lifespan 喂 · 本仓不维护内置 registry

## 影响链路

改本仓任一公开 API → 下游 3 仓 (cast-agents / meta-hermes / cast-api) 必须同步。

```
~/.claude/repos/cast/agents/src/cast_agents/main.py        # /api/agent/run 调 loader/resolver
~/.claude/repos/cast/meta-hermes/src/meta_hermes/__init__.py  # sync_to_cast_api_hermes_table
~/.claude/repos/cast/api/src/cast_api/routers/             # /api/hermes /api/skills /api/tools
~/.claude/repos/cast/api/alembic/versions/                  # migration 加 5 表
```

lead 改后 grep 这 4 处确认下游已跟改。

## SandboxClient (老板 5-9 拍 · 5-9 升级)

`akong_hermes.SandboxClient` Protocol · 解耦 hermes 跟具体 sandbox 实现.

```python
class SandboxClient(Protocol):
    async def run_python(code, timeout=30, env=None) -> SandboxRunResult-shape
    async def run_shell(cmd, timeout=30, env=None) -> SandboxRunResult-shape
    async def aclose() -> None
```

注入点:
- `SkillResolver(..., sandbox_client=...)` · `resolver.execute_dynamic_code(skill, ...)` 调
- `ToolResolver(..., sandbox_client=...)` · 同上 · 仅 kind=dynamic_python 走

实际生产实现:
- `akong_sandbox.AgentRunBackend` · 阿里云 AgentRun (prod 主用)
- `akong_sandbox.LocalDockerBackend` · gVisor + Docker (dev / multi-cloud)

cast-agents lifespan 装具体 backend · 注入 resolver. 本仓不直接 import akong-sandbox
(解耦 · 跟 HermesLoader pattern 一致).

## 不做

- 不维护 platform tools registry (cast-platform-tools / meta-hermes/tools 仓自己做)
- 不暴露 HTTP server (本仓只是库 + ORM model · cast-api 才装 router)
- 不绑死 sandbox 实现 (akong-sandbox 是可选依赖 · 通过 SandboxClient Protocol 注入)
