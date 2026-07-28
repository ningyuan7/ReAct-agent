"""
Tools service layer — 完全向后兼容原有 core.services.tools 的所有 import。

拆分结构:
  builtin/        → 内置工具实现（装饰器注册模式）
  crud.py         → 工具 CRUD 操作
  http_tool.py    → HTTP 工具执行与安全校验
  schema.py       → LLM function-calling JSON Schema 生成
"""
from __future__ import annotations

# ── Re-export CRUD ─────────────────────────────────────────────────────
from core.services.tools.crud import (
    create_tool,
    delete_tool,
    execute_tool,
    get_accessible_tool,
    list_available_tools,
    test_tool,
    tool_call_event,
    tool_payload,
    update_tool,
    validate_tool_ids,
)

# ── Re-export schema ──────────────────────────────────────────────────
from core.services.tools.schema import tool_schema_for_llm

# ── Re-export builtin registry (BUILTIN_TOOLS) ───────────────────────
from core.services.tools.builtin import get_registry as _get_registry

BUILTIN_TOOLS = _get_registry()

# ── Re-export builtin tool executors for tests ────────────────────────
from core.services.tools.builtin.utility import (
    exec_calculator as _exec_calculator,
    exec_current_time as _exec_current_time,
    exec_web_reader as _exec_web_reader,
    exec_wikipedia as _exec_wikipedia,
)
from core.services.tools.builtin.industry_analysis import (
    exec_industry_news as _exec_industry_news,
    exec_company_background as _exec_company_background,
    exec_swot_analysis as _exec_swot_analysis,
    exec_pestel_analysis as _exec_pestel_analysis,
    exec_porter_five_forces as _exec_porter_five_forces,
    exec_market_sizing as _exec_market_sizing,
    exec_value_chain_analysis as _exec_value_chain_analysis,
    exec_technical_roadmap as _exec_technical_roadmap,
    exec_regulatory_analysis as _exec_regulatory_analysis,
    exec_supply_chain_mapping as _exec_supply_chain_mapping,
    exec_competitive_landscape as _exec_competitive_landscape,
)

# ── Re-export security utilities ──────────────────────────────────────
from core.services.tools.http_tool import validate_safe_https_url as _validate_safe_https_url

__all__ = [
    "BUILTIN_TOOLS",
    "create_tool",
    "delete_tool",
    "execute_tool",
    "get_accessible_tool",
    "list_available_tools",
    "test_tool",
    "tool_call_event",
    "tool_payload",
    "tool_schema_for_llm",
    "update_tool",
    "validate_tool_ids",
    # Legacy exports for tests
    "_exec_calculator",
    "_exec_current_time",
    "_exec_web_reader",
    "_exec_wikipedia",
    "_exec_industry_news",
    "_exec_company_background",
    "_exec_swot_analysis",
    "_exec_pestel_analysis",
    "_exec_porter_five_forces",
    "_exec_market_sizing",
    "_exec_value_chain_analysis",
    "_exec_technical_roadmap",
    "_exec_regulatory_analysis",
    "_exec_supply_chain_mapping",
    "_exec_competitive_landscape",
]
