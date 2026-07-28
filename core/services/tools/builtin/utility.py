"""General-purpose built-in tools: current_time, calculator, web_reader, wikipedia."""
from __future__ import annotations

import ast
import json
import math as _math
import operator as _operator
import re
import urllib.parse
from datetime import datetime, timezone as _timezone

import requests

from core.services.tools.builtin import register_tool

_BUILTIN_OPS = {
    "+": _operator.add, "-": _operator.sub, "*": _operator.mul, "/": _operator.truediv,
    "**": _operator.pow, "%": _operator.mod, "//": _operator.floordiv,
}
_BUILTIN_FUNCS = {
    "abs": abs, "round": round, "min": min, "max": max, "sum": sum,
    "int": int, "float": float, "pow": _operator.pow,
    "sqrt": _math.sqrt, "log": _math.log, "log10": _math.log10,
    "sin": _math.sin, "cos": _math.cos, "tan": _math.tan,
    "pi": _math.pi, "e": _math.e,
}


# ── Safe expression evaluator ─────────────────────────────────────────
class SafeEvalVisitor(ast.NodeVisitor):
    def __init__(self, allowed_funcs, allowed_ops):
        self.allowed_funcs = allowed_funcs
        self.allowed_ops = allowed_ops

    def visit_Expression(self, node):
        return self.visit(node.body)

    def visit_BinOp(self, node):
        left = self.visit(node.left)
        right = self.visit(node.right)
        op_type = type(node.op)
        if op_type not in self.allowed_ops:
            raise ValueError(f"Operator {op_type.__name__} is not allowed")
        return self.allowed_ops[op_type](left, right)

    def visit_UnaryOp(self, node):
        operand = self.visit(node.operand)
        op_type = type(node.op)
        if op_type not in self.allowed_ops:
            raise ValueError(f"Operator {op_type.__name__} is not allowed")
        return self.allowed_ops[op_type](operand)

    def visit_Constant(self, node):
        if not isinstance(node.value, (int, float)):
            raise ValueError("Only numeric constants are allowed")
        return node.value

    def visit_Num(self, node):
        return node.n

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Dynamic function calls are blocked")
        func_name = node.func.id
        if func_name not in self.allowed_funcs:
            raise ValueError(f"Function {func_name} is not allowed")
        args = [self.visit(arg) for arg in node.args]
        result = self.allowed_funcs[func_name](*args)
        if not isinstance(result, (int, float)):
            raise ValueError("Function returned a non-numeric value")
        return result

    def visit_Name(self, node):
        if node.id in self.allowed_funcs:
            val = self.allowed_funcs[node.id]
            if isinstance(val, (int, float)):
                return val
        raise ValueError(f"Variable or Name {node.id} is not supported")

    def generic_visit(self, node):
        raise ValueError(f"Syntax node {type(node).__name__} is blocked for security")


def clean_html(html: str) -> str:
    html = re.sub(r'<(script|style|nav|footer|header|iframe|noscript)[^>]*>([\s\S]*?)<\/\1>', '', html, flags=re.I)
    text = re.sub(r'<[^>]+>', '\n', html)
    text = text.replace('&nbsp;', ' ').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&').replace('&quot;', '"')
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


# ── Tool implementations ──────────────────────────────────────────────

@register_tool("current_time", description="获取当前日期和时间，支持折算全球时区。", parameters={
    "type": "object",
    "properties": {"timezone": {"type": "string", "description": "时区名称，例如 Asia/Shanghai、America/New_York。"}},
    "required": [],
})
def exec_current_time(args: dict) -> dict:
    tz_name = str(args.get("timezone") or "").strip()
    now = datetime.now(_timezone.utc)
    if tz_name:
        try:
            from zoneinfo import ZoneInfo
            now = datetime.now(ZoneInfo(tz_name))
        except Exception:
            return {
                "content": json.dumps({"error": f"Unknown timezone: {tz_name}", "utc": now.isoformat()}, ensure_ascii=False),
                "result_preview": f"Unknown timezone: {tz_name}",
            }
    formatted = now.strftime("%Y-%m-%d %H:%M:%S %Z")
    payload = {"datetime": now.isoformat(), "formatted": formatted, "timezone": tz_name or "UTC", "weekday": now.strftime("%A"), "timestamp": int(now.timestamp())}
    text = json.dumps(payload, ensure_ascii=False)
    return {"content": text, "result_preview": formatted}


@register_tool("calculator", description="安全计算数学表达式。支持 + - * / ** % // 和常用函数 abs/round/min/max/sqrt/sin/cos/tan/log。", parameters={
    "type": "object",
    "properties": {"expression": {"type": "string", "description": "计算表达式，例如 'sqrt(144) * 3'"}},
    "required": ["expression"],
})
def exec_calculator(args: dict) -> dict:
    expr = str(args.get("expression") or "").strip()
    if not expr:
        return {"content": json.dumps({"error": "No expression provided"}), "result_preview": "Error: empty expression"}
    sanitized = expr.replace("^", "**")
    try:
        allowed_ops = {
            ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
            ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
            ast.Pow: lambda a, b: a ** b, ast.Mod: lambda a, b: a % b,
            ast.FloorDiv: lambda a, b: a // b,
            ast.USub: lambda a: -a, ast.UAdd: lambda a: +a,
        }
        visitor = SafeEvalVisitor(_BUILTIN_FUNCS, allowed_ops)
        tree = ast.parse(sanitized, mode="eval")
        result = visitor.visit(tree)
        if not isinstance(result, (int, float)):
            raise ValueError("Expression evaluated to a non-numeric result")
    except Exception as exc:
        return {"content": json.dumps({"error": str(exc)}), "result_preview": f"Error: {exc}"}
    text = json.dumps({"expression": expr, "result": result}, ensure_ascii=False)
    return {"content": text, "result_preview": f"{expr} = {result}"}


@register_tool("web_reader", description="输入网页 URL，抓取网页主体正文内容并过滤广告杂讯。", parameters={
    "type": "object",
    "properties": {"url": {"type": "string", "description": "待深度阅读解析的网页 URL 完整地址。"}},
    "required": ["url"],
})
def exec_web_reader(args: dict) -> dict:
    url = str(args.get("url") or "").strip()
    if not url:
        return {"content": json.dumps({"error": "URL cannot be empty"}), "result_preview": "Error: Empty URL"}
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code != 200:
            return {"content": json.dumps({"error": f"Failed to fetch page. HTTP status: {resp.status_code}"}), "result_preview": f"HTTP Error: {resp.status_code}"}
        content = clean_html(resp.text)
        title_match = re.search(r'<title[^>]*>([\s\S]*?)<\/title>', resp.text, re.I)
        title = title_match.group(1).strip() if title_match else "Unknown Title"
        payload = {"title": title, "url": url, "content_preview": content[:3000]}
        return {"content": json.dumps(payload, ensure_ascii=False), "result_preview": f"Read Page OK: {title}"}
    except Exception as e:
        return {"content": json.dumps({"error": str(e)}), "result_preview": f"Scrape Error: {str(e)}"}


@register_tool("wikipedia", description="百度/Google之外的知识补充，免 Key 搜索维基百科返回高价值百科摘要条目。", parameters={
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "百科条目检索词"},
        "lang": {"type": "string", "description": "语言，默认 zh"},
    },
    "required": ["query"],
})
def exec_wikipedia(args: dict) -> dict:
    query = str(args.get("query") or "").strip()
    lang = str(args.get("lang") or "zh").strip().lower()
    if not query:
        return {"content": json.dumps({"error": "Query cannot be empty"}), "result_preview": "Error: Empty Query"}
    try:
        url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(query)}"
        resp = requests.get(url, headers={"User-Agent": "LingshuAgent/1.0"}, timeout=6)
        if resp.status_code == 200:
            data = resp.json()
            payload = {
                "title": data.get("title"), "extract": data.get("extract"),
                "description": data.get("description"),
                "content_urls": data.get("content_urls", {}).get("desktop", {}).get("page"),
            }
            return {"content": json.dumps(payload, ensure_ascii=False), "result_preview": data.get("extract", "")[:120]}
        return {"content": json.dumps({"error": "Wiki entry not found"}), "result_preview": "No results"}
    except Exception as e:
        return {"content": json.dumps({"error": str(e)}), "result_preview": f"Wiki Error: {str(e)}"}
