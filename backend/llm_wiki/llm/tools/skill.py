"""Skill tool — execute predefined skills registered in a registry."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable

from llm_wiki.llm.tools.base import Tool


SkillHandler = Callable[..., Any]


class Skill:
    """A predefined skill with a fixed capability."""

    def __init__(
        self,
        name: str,
        description: str,
        handler: SkillHandler,
    ) -> None:
        self.name = name
        self.description = description
        self.handler = handler

    async def run(self, **kwargs: Any) -> str:
        if asyncio.iscoroutinefunction(self.handler):
            result = await self.handler(**kwargs)
        else:
            result = self.handler(**kwargs)
        return str(result)


class SkillRegistry:
    """Registry for predefined skills.

    Skills are named, documented capabilities that the LLM can invoke
    via the skill tool. Each skill has a handler function.
    """

    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        """Register a skill."""
        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill:
        """Get a skill by name."""
        if name not in self._skills:
            available = ", ".join(sorted(self._skills.keys()))
            raise KeyError(
                f"Skill '{name}' not found. Available: {available}"
            )
        return self._skills[name]

    def list_skills(self) -> list[dict[str, str]]:
        """List all registered skills with descriptions."""
        return [
            {"name": s.name, "description": s.description}
            for s in self._skills.values()
        ]

    def to_tool_schemas(self) -> list[dict[str, Any]]:
        """Generate Anthropic tool schemas for all registered skills.

        Each skill is exposed as a tool with its own name and description.
        """
        return [
            {
                "name": s.name,
                "description": s.description,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "args": {
                            "type": "object",
                            "description": (
                                "Arguments for the skill. "
                                "Refer to the skill description for expected fields."
                            ),
                        }
                    },
                    "required": ["args"],
                },
            }
            for s in self._skills.values()
        ]


class SkillTool:
    """Meta-tool that routes to registered skills.

    This tool allows the LLM to invoke any skill from the registry by name.
    Use SkillRegistry.to_tool_schemas() if you want each skill exposed
    as a top-level tool instead.
    """

    name = "skill"
    description = (
        "Execute a predefined skill from the skill registry. "
        "Skills are named capabilities such as 'search_wiki', 'ingest_source', "
        "'generate_summary', etc. Use 'list_skills' to discover available skills."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "skill_name": {
                "type": "string",
                "description": "Name of the skill to execute.",
            },
            "args": {
                "type": "object",
                "description": "Arguments passed to the skill handler.",
                "default": {},
            },
        },
        "required": ["skill_name"],
    }

    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    async def execute(self, arguments: dict[str, Any]) -> str:
        skill_name = arguments.get("skill_name", "")
        args = arguments.get("args", {})

        # Meta-skill: list available skills
        if skill_name == "list_skills":
            skills = self.registry.list_skills()
            return json.dumps(skills, ensure_ascii=False, indent=2)

        try:
            skill = self.registry.get(skill_name)
            result = await skill.run(**args)
            return str(result)
        except Exception as e:
            return f"Error executing skill '{skill_name}': {type(e).__name__}: {e}"
