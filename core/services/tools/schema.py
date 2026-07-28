"""Tool schema generation for LLM function calling."""
from __future__ import annotations

from core.db.models import Tool
from core.services.tools.builtin import get_registry


def tool_schema_for_llm(tool: Tool) -> dict:
    """Convert a Tool into an OpenAI function-calling JSON Schema."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or tool.label,
            "parameters": _tool_parameters_schema(tool),
        },
    }


def _tool_parameters_schema(tool: Tool) -> dict:
    if tool.type == "builtin":
        registry = get_registry()
        impl = registry.get(tool.name)
        if impl:
            return impl["parameters"]
    if tool.type == "builtin_search":
        return {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词或问题"}},
            "required": ["query"],
        }
    properties: dict = {}
    required: list[str] = []
    for key, spec in (tool.query_schema or {}).items():
        prop = {"type": "string", "description": key}
        if isinstance(spec, dict):
            prop["description"] = spec.get("description") or key
            if spec.get("required"):
                required.append(key)
        properties[key] = prop
    if tool.method in {"POST", "PUT", "PATCH"}:
        for key, spec in (tool.body_schema or {}).items():
            prop = {"type": "string", "description": key}
            if isinstance(spec, dict):
                prop["description"] = spec.get("description") or key
                if spec.get("required"):
                    required.append(key)
            properties[key] = prop
    if not properties:
        properties["input"] = {"type": "string", "description": "传递给工具的输入文本"}
        required = ["input"]
    return {"type": "object", "properties": properties, "required": required[:10]}
