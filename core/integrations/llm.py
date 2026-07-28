"""
LLM 网关 —— 整个系统与外部 AI 模型通信的唯一入口。

职责：
1. 封装 chat / stream / embed / rerank 四大能力
2. 自动选择 API Key 和 Base URL（DashScope / DeepSeek / 自定义）
3. Mock 模式下返回假数据，无需真实 Key 即可调试
4. 基于 urllib 原生 HTTP，零第三方 SDK 依赖
"""
from __future__ import annotations

import hashlib
import json
import random
import socket
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from core.config import get_settings

# 阿里 DashScope 的 OpenAI 兼容地址（默认提供商）
DASHSCOPE_COMPATIBLE_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
OPENAI_COMPATIBLE_DEFAULT_BASE = DASHSCOPE_COMPATIBLE_BASE


@dataclass
class ChatResponse:
    """LLM 返回的简化数据结构"""
    content: str | None = None          # 普通文本回答
    tool_calls: list[dict] | None = None  # Function Calling 的工具调用请求


class OpenAICompatibleProvider:
    """OpenAI 兼容协议的 LLM 网关。

    用法：
        provider = OpenAICompatibleProvider()
        # 非流式
        resp = provider.chat(messages, model="qwen-plus", tools=schemas)
        # 流式
        for token in provider.chat_stream(messages):
            print(token, end="")
        # 向量化
        vec = provider.embed("半导体行业分析")
        # 精排
        ranked = provider.rerank("市场规模", ["doc1", "doc2", "doc3"])
    """

    def __init__(self) -> None:
        self.last_chat_mock = False    # 上一次 chat 是否用了 Mock
        self.last_embed_mock = False   # 上一次 embed 是否用了 Mock

    # ═════════════════════════════════════════════════════════════════
    # 公开 API
    # ═════════════════════════════════════════════════════════════════

    def chat(
        self, messages: list[dict], *, model: str | None = None,
        temperature: float = 0.4, runtime_config: dict | None = None,
        tools: list[dict] | None = None,
    ) -> ChatResponse:
        """
        非流式 LLM 调用，支持 Function Calling。

        MOCK 模式：
        - 有 tools → 返回假 tool_call，调第一个工具
        - 无 tools → 返回 "Mock answer for: 用户输入"
        """
        settings = get_settings()
        api_key = self._api_key(settings, runtime_config, purpose="chat")

        # ── Mock 模式：不调 API，返回假数据 ──
        if settings.mock_llm:
            self.last_chat_mock = True
            user_text = self._content_text(next((m["content"] for m in reversed(messages) if m.get("role") == "user"), ""))
            if tools:
                # 有工具菜单 → 假装 LLM 决定调第一个工具
                tool_names = [t.get("function", {}).get("name", "") for t in tools]
                return ChatResponse(tool_calls=[{
                    "id": f"mock_call_{hashlib.md5(user_text.encode()).hexdigest()[:8]}",
                    "type": "function",
                    "function": {"name": tool_names[0], "arguments": json.dumps({"query": user_text[:120]}, ensure_ascii=False)},
                }])
            # 无工具 → 返回模拟文本回答
            context_hint = " ".join(self._content_text(m.get("content", ""))[:160] for m in messages if m.get("role") == "system")
            return ChatResponse(content=f"Mock answer for: {user_text}\n\nContext summary: {context_hint[:220]}")

        if not api_key:
            raise RuntimeError("Chat model API key is not configured")
        self.last_chat_mock = False

        # ── 真实调用 ──
        url = self._api_base(settings, runtime_config, purpose="chat").rstrip("/") + "/chat/completions"
        payload = {
            "model": model or (runtime_config or {}).get("chat_model") or settings.openai_model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools              # Function Calling 工具列表
            payload["tool_choice"] = "auto"       # LLM 自动决定是否调工具
        data = self._post_json(url, payload, api_key)
        return self._parse_chat_response(data)     # 解析返回（提取 content + tool_calls）

    def chat_stream(
        self, messages: list[dict], *, model: str | None = None,
        temperature: float = 0.4, runtime_config: dict | None = None,
        tools: list[dict] | None = None,
    ) -> Iterable[str]:
        """
        流式 LLM 调用，逐 token yield，前端打字机效果。

        与 chat() 的区别：payload 里 stream=True，HTTP 响应用 SSE 逐行解析。
        """
        settings = get_settings()
        api_key = self._api_key(settings, runtime_config, purpose="chat")

        if settings.mock_llm:
            # Mock 流式：先用非流式 chat() 生成假内容，再分块推送
            self.last_chat_mock = True
            text = self.chat(messages, model=model, temperature=temperature, runtime_config=runtime_config, tools=tools)
            if text.tool_calls:
                yield json.dumps({"tool_calls": text.tool_calls}, ensure_ascii=False)
                return
            for index in range(0, len(text.content or ""), 24):  # 每次推 24 字
                yield (text.content or "")[index : index + 24]
            return

        if not api_key:
            raise RuntimeError("Chat model API key is not configured")
        self.last_chat_mock = False

        url = self._api_base(settings, runtime_config, purpose="chat").rstrip("/") + "/chat/completions"
        payload = {
            "model": model or (runtime_config or {}).get("chat_model") or settings.openai_model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,  # ← 关键：启用流式
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        yield from self._post_json_stream(url, payload, api_key)  # SSE 逐 token 推送

    def embed(self, text: str, *, runtime_config: dict | None = None) -> list[float]:
        """
        文本向量化（RAG 检索第一步用）。

        Mock 模式：用 SHA256 哈希模拟 32 维向量（-1~1 随机分布）
        """
        settings = get_settings()
        api_key = self._api_key(settings, runtime_config, purpose="embedding")

        if settings.mock_llm:
            self.last_embed_mock = True
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            return [((digest[i % len(digest)] / 255.0) * 2) - 1 for i in range(32)]

        if not api_key:
            raise RuntimeError("Embedding API key is not configured")
        self.last_embed_mock = False

        url = self._api_base(settings, runtime_config, purpose="embedding").rstrip("/") + "/embeddings"
        payload = {"model": settings.openai_embedding_model, "input": text}
        data = self._post_json(url, payload, api_key)
        return data["data"][0]["embedding"]

    def rerank(self, query: str, documents: list[str], *, top_n: int | None = None, model: str | None = None) -> list[dict]:
        """
        语义精排 —— 对候选文档用 LLM 级别相关性打分（RAG 最后一步用）。

        Mock 模式：用关键词重叠率模拟打分
        """
        settings = get_settings()
        api_key = self._api_key(settings, purpose="rerank")
        if not documents:
            return []

        if settings.mock_llm:
            # 简单关键词重叠率打分
            query_terms = {term.lower() for term in query.split() if term.strip()}
            ranked = []
            for index, document in enumerate(documents):
                text = document.lower()
                score = sum(1 for term in query_terms if term in text) / max(len(query_terms), 1)
                ranked.append({"index": index, "relevance_score": float(score)})
            return sorted(ranked, key=lambda item: item["relevance_score"], reverse=True)[:top_n or len(documents)]

        if not api_key:
            raise RuntimeError("Rerank API key is not configured")

        url = self._api_base(settings, purpose="rerank").rstrip("/") + "/rerank"
        payload = {
            "model": model or settings.rag_rerank_model,
            "query": query,
            "documents": documents,
            **({"top_n": top_n} if top_n else {}),
        }
        data = self._post_json(url, payload, api_key)
        # 兼容不同 rerank API 的返回格式
        results = data.get("results") or data.get("data") or []
        normalized = []
        for item in results:
            if not isinstance(item, dict):
                continue
            index = item.get("index", item.get("document_index"))
            if index is None:
                document = item.get("document")
                if document in documents:
                    index = documents.index(document)
            if index is None:
                continue
            score = item.get("relevance_score", item.get("score", item.get("rank_score", 0)))
            normalized.append({"index": int(index), "relevance_score": float(score or 0)})
        return normalized[:top_n or len(normalized)]

    # ═════════════════════════════════════════════════════════════════
    # 响应解析
    # ═════════════════════════════════════════════════════════════════

    def _parse_chat_response(self, data: dict) -> ChatResponse:
        """
        解析 LLM 返回的 JSON，提取 content 和 tool_calls。
        LLM 可能同时返回文本和 tool_calls（如"我先查下数据" + tool_call）
        """
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content")
        raw_tool_calls = message.get("tool_calls") or []

        if raw_tool_calls:
            # LLM 要求调工具
            tool_calls = []
            for tc in raw_tool_calls:
                func = tc.get("function") or {}
                tool_calls.append({
                    "id": tc.get("id") or "",
                    "type": tc.get("type") or "function",
                    "function": {
                        "name": func.get("name") or "",
                        "arguments": func.get("arguments") or "{}",  # JSON 字符串参数
                    },
                })
            return ChatResponse(content=content or None, tool_calls=tool_calls)
        return ChatResponse(content=str(content) if content else "")

    # ═════════════════════════════════════════════════════════════════
    # API Key / Base URL 自动选择
    # ═════════════════════════════════════════════════════════════════

    def _api_key(self, settings, runtime_config: dict | None = None, *, purpose: str = "chat") -> str | None:
        """
        自动选择 API Key。

        优先级：
        1. 用户私有模型 → runtime_config["api_key"]（最高优先）
        2. 按用途匹配 → embedding/rerank 专用 Key
        3. chat 模式 → 根据 Base URL 自动判断 DashScope / DeepSeek
        """
        # 用户自带的 Key 最高优先
        if runtime_config and purpose == "chat" and runtime_config.get("api_key"):
            return str(runtime_config["api_key"]).strip() or None

        # Embedding 和 Rerank 有独立的 Key 配置
        if purpose == "embedding" and settings.embedding_api_key:
            return settings.embedding_api_key.strip() or None
        if purpose == "rerank" and settings.rerank_api_key:
            return settings.rerank_api_key.strip() or None

        if purpose == "chat":
            base = (settings.openai_api_base or "").rstrip("/")
            # 判断 BASE_URL 指到了哪个提供商 → 用对应的 Key
            if settings.dashscope_api_key and base == DASHSCOPE_COMPATIBLE_BASE.rstrip("/"):
                return settings.dashscope_api_key.strip() or None
            if settings.deepseek_api_key and (base == settings.deepseek_api_base.rstrip("/") or settings.openai_model == settings.deepseek_model):
                return settings.deepseek_api_key.strip() or None
            if settings.openai_api_key:
                return settings.openai_api_key.strip() or None
            return (settings.dashscope_api_key or settings.deepseek_api_key or "").strip() or None
        return (settings.openai_api_key or settings.dashscope_api_key or "").strip() or None

    def _api_base(self, settings, runtime_config: dict | None = None, *, purpose: str = "chat") -> str:
        """
        自动选择 Base URL。

        优先级：用户私有 URL > 专用 embedding/rerank URL > chat 自动判断
        """
        if runtime_config and purpose == "chat" and runtime_config.get("base_url"):
            return str(runtime_config["base_url"]).strip()
        if purpose == "embedding" and settings.embedding_api_base:
            return settings.embedding_api_base
        if purpose == "rerank" and settings.rerank_api_base:
            return settings.rerank_api_base
        if purpose == "chat" and settings.deepseek_api_key and (
            (settings.openai_api_base or "").rstrip("/") == settings.deepseek_api_base.rstrip("/")
            or settings.openai_model == settings.deepseek_model
        ):
            return settings.deepseek_api_base
        base = (settings.openai_api_base or "").strip()
        if settings.dashscope_api_key and (not base or base.rstrip("/") == OPENAI_COMPATIBLE_DEFAULT_BASE.rstrip("/")):
            return DASHSCOPE_COMPATIBLE_BASE
        return base or OPENAI_COMPATIBLE_DEFAULT_BASE

    # ═════════════════════════════════════════════════════════════════
    # HTTP 层：urllib 原生实现
    # ═════════════════════════════════════════════════════════════════

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        """Check if an error is transient and worth retrying."""
        if isinstance(exc, urllib.error.HTTPError):
            return exc.code in (429,) or (500 <= exc.code < 600)
        return isinstance(exc, (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError))

    def _retry_call(self, fn: Callable, *args, max_retries: int = 3, **kwargs):
        """Call fn(*args, **kwargs) with exponential backoff retry.

        Retries on transient errors (429, 5xx, timeout, connection).
        Backoff: 1s -> 2s -> 4s + random jitter up to 25%.
        Final failure re-raises the original exception.
        """
        last_exc = None
        for attempt in range(max_retries + 1):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                last_exc = exc
                if not self._is_transient_error(exc) or attempt == max_retries:
                    raise
                delay = (2 ** attempt) * (1 + random.random() * 0.25)
                time.sleep(delay)
        # Should not reach here, but just in case
        if last_exc:
            raise last_exc

    def _post_json(self, url: str, payload: dict, api_key: str, *, timeout_seconds: int = 60) -> dict:
        """非流式 HTTP POST → 返回完整 JSON"""
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:800]
            raise RuntimeError(f"Model call failed: HTTP {exc.code}. {detail}") from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError) as exc:
            raise RuntimeError(f"Model call failed: cannot connect to {url}. {exc}") from exc

    def _post_json_stream(self, url: str, payload: dict, api_key: str) -> Iterable[str]:
        """
        SSE 流式 HTTP POST → 逐行解析 → yield token。

        LLM 流式返回格式（Server-Sent Events）：
        data: {"choices":[{"delta":{"content":"半"}}]}
        data: {"choices":[{"delta":{"content":"导"}}]}
        data: [DONE]
        """
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "Accept": "text/event-stream",
            },
            method="POST",
        )
        retry_count = 0
        max_retries = 3
        while True:
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    for raw_line in response:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        payload_text = line.removeprefix("data:").strip()
                        if payload_text == "[DONE]":
                            return
                        try:
                            data = json.loads(payload_text)
                        except json.JSONDecodeError:
                            continue
                        token = self._stream_delta(data)
                        if token:
                            yield token
                return  # Stream completed successfully
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:800]
                if exc.code in (429,) or (500 <= exc.code < 600):
                    if retry_count < max_retries:
                        retry_count += 1
                        delay = (2 ** retry_count) * (1 + random.random() * 0.25)
                        time.sleep(delay)
                        continue
                raise RuntimeError(f"Model call failed: HTTP {exc.code}. {detail}") from exc
            except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError) as exc:
                if retry_count < max_retries:
                    retry_count += 1
                    delay = (2 ** retry_count) * (1 + random.random() * 0.25)
                    time.sleep(delay)
                    continue
                raise RuntimeError(f"Model call failed: cannot connect to {url}. {exc}") from exc

    def _stream_delta(self, data: dict) -> str:
        """
        从 SSE 事件中提取 token 文本。

        兼容多种格式：
        - choices[0].delta.content（OpenAI 标准）
        - choices[0].delta.content[]（多模态内容列表）
        - choices[0].text（部分 API 兼容格式）
        """
        choices = data.get("choices") or []
        if not choices:
            return ""
        first = choices[0] or {}
        delta = first.get("delta") or {}
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):  # 多模态 token
                parts = []
                for item in content:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        parts.append(item["text"])
                return "".join(parts)
        # 回退兼容
        message = first.get("message") or {}
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"]
        text = first.get("text")
        return text if isinstance(text, str) else ""

    def _content_text(self, content) -> str:
        """提取消息中的纯文本（用于 Mock 模式显示）"""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                elif isinstance(item, dict) and item.get("type") == "image_url":
                    parts.append("[image]")
            return " ".join(parts)
        return str(content)
