"""
工具 CRUD  + 工具执行分发。

三种工具类型：
- builtin: 内置工具（查 industry_data.py 字典 or 计算器等）
- builtin_search: 内置联网搜索（DuckDuckGo）
- http: 用户自定义 HTTP API 工具
"""
from __future__ import annotations

import time

from sqlalchemy import or_
from sqlalchemy.orm import Session

from core.db.models import AgentTool, Tool
from core.security.api_keys import decrypt_api_key, encrypt_api_key
from core.services.tools.http_tool import validate_safe_https_url, execute_http_tool, execute_builtin_search
from core.services.tools.builtin import get_registry  # 从 @register_tool 装饰器注册表读取

TOOL_TYPES = {"builtin", "builtin_search", "http"}
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
AUTH_TYPES = {"none", "bearer", "header", "query"}


# ── 辅助函数 ─────────────────────────────────────────────────────────

def _preview(value, limit: int = 500) -> str:
    """截断预览（防止工具返回太长撑爆日志）"""
    import json
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    return value[:limit]

def _dict_value(value) -> dict:
    return value if isinstance(value, dict) else {}

def _error_code(message: str) -> str:
    """根据错误信息返回错误码"""
    if "HTTPS" in message: return "https_required"
    if "blocked" in message: return "target_blocked"
    if "Timeout" in message or "timeout" in message: return "timeout"
    return "tool_error"

def _auth_value(value) -> dict:
    return value if isinstance(value, dict) else {}


# ═══════════════════════════════════════════════════════════════════════
# 工具序列化
# ═══════════════════════════════════════════════════════════════════════

def tool_payload(tool: Tool) -> dict:
    """将 Tool ORM 对象序列化为前端 JSON"""
    return {
        "id": tool.id, "type": tool.type, "name": tool.name, "label": tool.label,
        "description": tool.description, "enabled": tool.enabled,
        "method": tool.method, "url": tool.url,
        "headers_schema": tool.headers_schema or {},
        "query_schema": tool.query_schema or {},
        "body_schema": tool.body_schema or {},
        "auth": {
            "type": tool.auth_type, "header_name": tool.auth_header_name or None,
            "query_name": tool.auth_query_name or None, "has_secret": bool(tool.encrypted_secret),
        },
        "response_path": tool.response_path, "timeout_seconds": tool.timeout_seconds,
        "search_options": tool.search_options or {},
        "created_by": tool.user_id,
        "created_at": tool.created_at.isoformat() if tool.created_at else None,
        "updated_at": tool.updated_at.isoformat() if tool.updated_at else None,
    }


# ═══════════════════════════════════════════════════════════════════════
# 工具查询
# ═══════════════════════════════════════════════════════════════════════

def list_available_tools(db: Session, *, workspace_id: int, user_id: int) -> list[Tool]:
    """列出工作空间内可用工具（内置工具 + 用户创建的工具）"""
    return (
        db.query(Tool)
        .filter(
            or_(Tool.workspace_id.is_(None), Tool.workspace_id == workspace_id),  # 内置 or 本工作空间
            or_(Tool.user_id.is_(None), Tool.user_id == user_id),                 # 系统 or 本用户
        )
        .order_by(Tool.id.asc())
        .all()
    )


def get_accessible_tool(db: Session, *, workspace_id: int, user_id: int, tool_id: int) -> Tool | None:
    """获取单个工具（权限校验）"""
    return (
        db.query(Tool)
        .filter(Tool.id == tool_id,
                or_(Tool.workspace_id.is_(None), Tool.workspace_id == workspace_id),
                or_(Tool.user_id.is_(None), Tool.user_id == user_id))
        .first()
    )


def _tool_name_exists(db, *, workspace_id, user_id, name):
    """检查工具名是否已存在"""
    return db.query(Tool.id).filter(
        Tool.name == name,
        or_(Tool.workspace_id.is_(None), Tool.workspace_id == workspace_id),
        or_(Tool.user_id.is_(None), Tool.user_id == user_id),
    ).first() is not None


# ═══════════════════════════════════════════════════════════════════════
# 工具创建 / 更新 / 删除
# ═══════════════════════════════════════════════════════════════════════

def _tool_fields(payload, *, partial=False, existing=None):
    """校验并提取工具字段（新建和更新共用）"""
    data = {key: value for key, value in payload.items() if value is not None}
    current_type = existing.type if existing else "http"
    tool_type = str(data.get("type", current_type)).strip() if ("type" in data or not partial) else current_type
    if tool_type not in TOOL_TYPES:
        raise ValueError("Unsupported tool type")
    if tool_type == "builtin":
        raise ValueError("Built-in tools can only be managed by the system")

    result = {}
    if "type" in data or not partial:
        result["type"] = tool_type
    for key in ["name", "label", "description"]:
        if key in data or (not partial and key in {"name", "label"}):
            value = str(data.get(key, "")).strip()
            if key in {"name", "label"} and not value:
                raise ValueError("Invalid tool config")
            result[key] = value
    for key in ["headers_schema", "query_schema", "body_schema", "search_options"]:
        if key in data:
            result[key] = _dict_value(data[key])
        elif not partial and key in {"headers_schema", "query_schema", "body_schema", "search_options"}:
            result[key] = {}
    if "enabled" in data or not partial:
        result["enabled"] = bool(data.get("enabled", True))

    # HTTP 工具专用字段
    if tool_type == "http":
        method = str(data.get("method", existing.method if existing else "GET")).strip().upper()
        if method not in HTTP_METHODS:
            raise ValueError("Unsupported HTTP method")
        result["method"] = method
        if "url" in data or not partial:
            url = str(data.get("url", existing.url if existing else "")).strip()
            validate_safe_https_url(url)  # ← SSRF 安全校验
            result["url"] = url
        auth = _auth_value(data.get("auth")) if "auth" in data else {}
        auth_type = str(auth.get("type", existing.auth_type if existing else "none")).strip() or "none"
        if auth_type not in AUTH_TYPES:
            raise ValueError("Unsupported auth type")
        result["auth_type"] = auth_type
        result["auth_header_name"] = str(auth.get("header_name", existing.auth_header_name if existing else "Authorization")).strip() or "Authorization"
        result["auth_query_name"] = str(auth.get("query_name", existing.auth_query_name if existing else "")).strip()
        if "secret" in auth:
            secret = str(auth.get("secret") or "").strip()
            if not secret: raise ValueError("Tool secret cannot be empty")
            result["secret"] = secret
        if auth.get("clear_secret"): result["clear_secret"] = True
        result["response_path"] = str(data.get("response_path", existing.response_path if existing else "$")).strip() or "$"
        timeout = int(data.get("timeout_seconds", existing.timeout_seconds if existing else 10))
        if timeout < 1 or timeout > 30:
            raise ValueError("Timeout must be between 1 and 30 seconds")
        result["timeout_seconds"] = timeout
    else:
        result.setdefault("method", "GET"); result.setdefault("url", "")
        result.setdefault("auth_type", "none"); result.setdefault("auth_header_name", "Authorization")
        result.setdefault("auth_query_name", ""); result.setdefault("response_path", "$")
        result.setdefault("timeout_seconds", 10)
    return result


def create_tool(db, *, workspace_id, user_id, payload):
    """创建工具"""
    data = _tool_fields(payload)
    if _tool_name_exists(db, workspace_id=workspace_id, user_id=user_id, name=data["name"]):
        raise ValueError("Tool name already exists")
    secret = data.pop("secret", None)
    tool = Tool(workspace_id=workspace_id, user_id=user_id,
                encrypted_secret=encrypt_api_key(secret) if secret else "", **data)
    db.add(tool); db.commit(); db.refresh(tool)
    return tool


def update_tool(db, *, tool, payload):
    """更新工具（内置工具不可修改）"""
    if tool.user_id is None:
        raise ValueError("Built-in tools cannot be modified")
    data = _tool_fields(payload, partial=True, existing=tool)
    if "name" in data and data["name"] != tool.name and _tool_name_exists(db, workspace_id=tool.workspace_id, user_id=tool.user_id, name=data["name"]):
        raise ValueError("Tool name already exists")
    secret = data.pop("secret", None)
    clear_secret = bool(data.pop("clear_secret", False))
    for key, value in data.items():
        setattr(tool, key, value)
    if clear_secret:
        tool.encrypted_secret = ""
    elif secret is not None:
        tool.encrypted_secret = encrypt_api_key(secret)
    db.commit(); db.refresh(tool)
    return tool


def delete_tool(db, *, tool):
    """删除工具（内置工具不可删除，被 Agent 使用的工具不可删除）"""
    if tool.user_id is None:
        raise ValueError("Built-in tools cannot be deleted")
    if db.query(AgentTool.id).filter(AgentTool.tool_id == tool.id).first():
        raise ValueError("Tool is in use")
    db.delete(tool); db.commit()


def validate_tool_ids(db, *, workspace_id, user_id, tool_ids):
    """批量校验工具 ID 是否可用"""
    for tool_id in tool_ids:
        tool = get_accessible_tool(db, workspace_id=workspace_id, user_id=user_id, tool_id=tool_id)
        if not tool or not tool.enabled:
            raise ValueError("Tool is not available")


def test_tool(tool, *, input_data=None, body=None):
    """测试工具（前端配置时用）"""
    started = time.monotonic()
    try:
        output = execute_tool(tool, {"input": input_data or {}, "body": body})
        return {
            "ok": True, "tool_id": tool.id, "tool_type": tool.type,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "status_code": output.get("status_code"), "content_type": output.get("content_type"),
            "result_preview": output.get("result_preview", ""), "result_json": output.get("result_json"),
        }
    except ValueError as exc:
        return {
            "ok": False, "tool_id": tool.id, "tool_type": tool.type,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error_code": _error_code(str(exc)), "message": str(exc),
        }


# ═══════════════════════════════════════════════════════════════════════
# 工具执行分发 —— ReAct 循环中调用的入口
# ═══════════════════════════════════════════════════════════════════════

def execute_tool(tool: Tool, context: dict) -> dict:
    """
    根据工具类型分发执行：

    builtin → _execute_builtin_tool()    # 从 @register_tool 注册表找实现
    builtin_search → execute_builtin_search()  # DuckDuckGo 搜索
    http → execute_http_tool()            # 用户自定义 HTTP API
    """
    if not tool.enabled:
        raise ValueError("Tool is disabled")
    if tool.type == "builtin":
        return _execute_builtin_tool(tool, context)
    if tool.type == "builtin_search":
        return execute_builtin_search(tool, context)
    if tool.type == "http":
        return execute_http_tool(tool, context)
    raise ValueError("Unsupported tool type")


def _execute_builtin_tool(tool, context):
    """
    执行内置工具。

    流程：
    ① 从 @register_tool 注册表找到工具实现函数
    ② 传参执行
    ③ 拼接统一返回格式（附加 tool_name / tool_type / status_code）
    """
    registry = get_registry()
    impl = registry.get(tool.name)
    if not impl:
        raise ValueError(f"Built-in tool '{tool.name}' is not available")
    input_data = context.get("input")
    if isinstance(input_data, dict):
        return impl["execute"](input_data) | {"tool": tool.name, "tool_type": "builtin", "status_code": 200, "content_type": "application/json"}
    return impl["execute"]({}) | {"tool": tool.name, "tool_type": "builtin", "status_code": 200, "content_type": "application/json"}


# ═══════════════════════════════════════════════════════════════════════
# 工具调用事件（前端 SSE 展示用）
# ═══════════════════════════════════════════════════════════════════════

def tool_call_event(tool, result, *, status="success", input_preview="", error_code=None):
    """生成工具调用的 SSE 事件数据"""
    return {
        "tool_id": tool.id, "tool_name": tool.name, "tool_type": tool.type,
        "status": status, "latency_ms": result.get("latency_ms", 0),
        "input_preview": _preview(input_preview),
        "result_preview": _preview(result.get("result_preview") or result.get("content") or ""),
        "error_code": error_code,
    }
