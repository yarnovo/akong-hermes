"""akong-hermes · agent 运行环境资源抽象 (老板 5-9 拍)。

Hermes = agent 的"运行环境资源" · 包含:
  - soul / playbook / style (人设三件套)
  - skills 列表 (引用 cast-skills / 动态生成)
  - tools 列表 (引用 cast-platform-tools / akong-tools / 动态生成)
  - owner_user_id (null = 系统 builtin · 否则真人 owner)

双源加载:
  - StaticHermesLoader: 从 yaml repo (e.g. meta-hermes/meta.yaml) 加载
  - DynamicHermesLoader: 从 cast-api RDS 加载 (POST/GET /api/hermes)

skills/tools resolver 区分 static (代码包引用) vs dynamic (RDS row · LLM 生成代码)。
本仓不接 sandbox · dynamic_python 字段先存代码字符串 · 真跑由另一个 sandbox 仓做。
"""

from __future__ import annotations

from .hermes import (
    Hermes,
    HermesProtocol,
    HermesLoader,
    SkillRef,
    SkillRefKind,
    ToolRef,
    ToolRefKind,
)
from .static_loader import StaticHermesLoader
from .dynamic_loader import DynamicHermesLoader
from .skill_resolver import ResolvedSkill, SkillResolver
from .tool_resolver import ResolvedTool, ToolResolver
from .sandbox import SandboxClient, SandboxRunResult
from .orm import (
    Base,
    HermesRow,
    SkillRow,
    ToolRow,
    AgentSkillRow,
    AgentToolRow,
)

__all__ = [
    # protocol + dataclass
    "Hermes",
    "HermesProtocol",
    "HermesLoader",
    "SkillRef",
    "SkillRefKind",
    "ToolRef",
    "ToolRefKind",
    # loaders
    "StaticHermesLoader",
    "DynamicHermesLoader",
    # resolvers
    "ResolvedSkill",
    "SkillResolver",
    "ResolvedTool",
    "ToolResolver",
    # sandbox (老板 5-9 拍 · cast-agents 注入 SandboxClient 用)
    "SandboxClient",
    "SandboxRunResult",
    # ORM
    "Base",
    "HermesRow",
    "SkillRow",
    "ToolRow",
    "AgentSkillRow",
    "AgentToolRow",
]
