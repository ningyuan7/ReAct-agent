"""Built-in tool implementations with decorator-based registration."""
from __future__ import annotations

from typing import Any, Callable

# ── Registry ──────────────────────────────────────────────────────────
_BUILTIN_REGISTRY: dict[str, dict] = {}


def register_tool(
    name: str,
    *,
    description: str,
    parameters: dict,
) -> Callable:
    """Decorator: register a built-in tool function."""

    def decorator(func: Callable) -> Callable:
        _BUILTIN_REGISTRY[name] = {
            "description": description,
            "parameters": parameters,
            "execute": func,
        }
        return func

    return decorator


def get_registry() -> dict[str, dict]:
    return dict(_BUILTIN_REGISTRY)


# ── Import sub-modules to trigger registration ─────────────────────────
from core.services.tools.builtin import utility  # noqa: F401, E402
from core.services.tools.builtin import industry_analysis  # noqa: F401, E402
