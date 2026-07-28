"""
工作流引擎 —— 整个 Agent 系统的核心调度器。

职责：
1. 按顺序执行 5 个节点（Start → Knowledge → Tool → LLM → Answer）
2. 每个节点之间通过 context 字典传递数据
3. 支持流式（SSE）和非流式两种输出模式
4. 内建请求级工具缓存、节点耗时追踪、可插拔节点注册
"""
from __future__ import annotations

from datetime import datetime
import threading
import time
from types import SimpleNamespace

from callable import Callable
from sqlalchemy.orm import Session

from core.db.models import (
    Agent, AgentVersion, Message,
     Run, RunStep, Session as ChatSession, SessionMemory,
    Tool,
)
from core.integrations.llm import OpenAICompatibleProvider
from core.services.agents import get_agent_detail, normalize_memory, normalize_rag, normalize_tool_policy

from core.services.memory import auto_update_profile_from_dialog, format_profile_memory, get_memory_profile, memory_used_event
from core.services.models import resolve_agent_model

from core.services.uploads import get_workspace_uploads
from core.services.user_models import (
    resolve_user_model_config, user_model_runtime_config,
)
from core.services import web_search as web_search_service
from core.services.quality_gate import quality_gate
from core.services.web_search import WebSearchError


# ═══════════════════════════════════════════════════════════════════════
# 节点注册表 —— 用装饰器注册工作流节点，替代硬编码 if/elif 分发
# ═══════════════════════════════════════════════════════════════════════

_NODE_HANDLERS: dict[str, Callable] = {}
"""节点类型 → 处理函数的映射表，如 {"Start": _handle_start, "Tool": _handle_tool}"""


def register_node(node_type: str):
    """
    装饰器：将函数注册为工作流节点处理器。
    用法: @register_node("Start") → 函数自动加入 _NODE_HANDLERS
    """
    def decorator(func):
        _NODE_HANDLERS[node_type] = func
        return func
    return decorator
@register_node("Start")
def _handle_start(runner, agent, node, context):
    return {"input": context.get("input", "")}

@register_node("Knowledge")
def _handle_knowledge(runner, agent, node, context):
    from core.services.rag import retrieve
    if not agent.knowledge_base_ids:
        return {"sources": [], "rag_status": {"enabled": False, "reason": "no_knowledge_base"}}
    rag_config = context.get("rag_config") or {}
    result = retrieve(runner.db, workspace_id=agent.workspace_id, knowledge_base_ids=agent.knowledge_base_ids, query=context.get("input", ""), config=rag_config, runtime_config=agent.runtime_config)
    return {"sources": result.sources, "rag_status": result.status}

@register_node("Tool")
def _handle_tool(runner, agent, node, context):
    import json
    from core.services.tools import execute_tool, tool_schema_for_llm
    tools = runner._runtime_tools(agent, node)
    if not tools:
        return {"tool_outputs": []}
    tool_schemas = [tool_schema_for_llm(t) for t in tools]
    max_iterations = 8
    react_messages = [
        {"role": "system", "content": agent.system_prompt or "你是一个智能助手。"},
        {"role": "user", "content": context.get("input", "")},
    ]
    all_outputs = []
    final_draft = ""
    for iteration in range(max_iterations):
        response = runner.provider.chat(react_messages, model=agent.model, temperature=agent.temperature, runtime_config=agent.runtime_config, tools=tool_schemas)
        if response.content:
            react_messages.append({"role": "assistant", "content": response.content})
        if not response.tool_calls:
            final_draft = response.content or ""
            break
        def _exec_one(tc, rcache):
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            try:
                arguments = json.loads(func.get("arguments", "{}"))
            except json.JSONDecodeError:
                arguments = {}
            tool_obj = next((t for t in tools if t.name == tool_name), None)
            if not tool_obj:
                return {"tool": tool_name, "content": '{"error": "tool not found"}'}
            ck = (tool_name, json.dumps(arguments, sort_keys=True))
            cached = rcache.get(ck)
            if cached is not None:
                return dict(cached, _cache_hit=True)
            try:
                result = execute_tool(tool_obj, {"input": arguments})
            except Exception as exc:
                result = {"tool": tool_name, "content": json.dumps({"error": str(exc)[:300]}), "status_code": 500}
            result["tool"] = tool_name
            rcache[ck] = result
            return result
        from concurrent.futures import ThreadPoolExecutor, as_completed
        batch = []
        with ThreadPoolExecutor(max_workers=min(len(response.tool_calls), 5)) as pool:
            futures = {pool.submit(_exec_one, tc, runner._tool_cache): tc for tc in response.tool_calls}
            for future in as_completed(futures):
                batch.append(future.result())
        all_outputs.extend(batch)
        tool_block = "\n".join("工具" + r["tool"] + "返回：" + (r.get("content") or "")[:800] for r in batch)
        react_messages.append({"role": "tool", "content": tool_block})
    else:
        final_resp = runner.provider.chat(react_messages, model=agent.model, temperature=agent.temperature, runtime_config=agent.runtime_config)
        final_draft = final_resp.content or ""
    return {"tool_outputs": all_outputs, "draft": final_draft, "tool_stats": {"iterations": iteration + 1, "calls": len(all_outputs)}}

@register_node("LLM")
def _handle_llm(runner, agent, node, context):
    messages = runner._llm_messages(agent, context)
    try:
        response = runner.provider.chat(messages, model=agent.model, temperature=agent.temperature, runtime_config=agent.runtime_config)
        draft = response.content or ""
    except Exception as exc:
        return {"draft": "", "llm_error": str(exc)[:200]}
    return runner._llm_output(agent, context, draft) | {"draft": draft}

@register_node("Answer")
def _handle_answer(runner, agent, node, context):
    answer = context.get("answer") or context.get("draft") or ""
    sources = [*context.get("sources", []), *context.get("web_sources", [])]
    
    # 质量门禁校验
    qc = quality_gate(answer, sources)
    
    return {
        "answer": answer,
        "sources": sources,
        "quality_check": qc,
    }



def default_workflow() -> list[dict]:
    """默认 5 节点线性流水线"""
    return [
        {"id": "start", "type": "Start", "name": "接收用户输入", "config": {}},
        {"id": "knowledge", "type": "Knowledge", "name": "检索绑定知识库", "config": {"top_k": 4}},
        {"id": "tool", "type": "Tool", "name": "调用绑定工具", "config": {"tools": []}},
        {"id": "llm", "type": "LLM", "name": "生成候选回答", "config": {}},
        {"id": "answer", "type": "Answer", "name": "输出最终回答", "config": {}},
    ]


# ═══════════════════════════════════════════════════════════════════════
# WorkflowRunner —— 工作流执行器
# ═══════════════════════════════════════════════════════════════════════

class WorkflowRunner:
    """
    工作流执行器 —— 整个 Agent 的"发动机"。

    两种运行模式：
    - run(): 非流式，一次性返回完整结果
    - run_events(): 流式，用 yield 逐事件推送（SSE 用）

    核心数据结构 context: dict —— 在节点间传递的共享字典
      {input, sources, tool_outputs, draft, memory_summary, profile_memory, ...}
    """

    def __init__(self, db: Session) -> None:
        self.db = db                                   # 数据库会话
        self.provider = OpenAICompatibleProvider()     # LLM 网关（调大模型用）
        self._tool_cache: dict[tuple, dict] = {}       # 请求级工具缓存，避免同轮重复调用

    # ═════════════════════════════════════════════════════════════════
    # 公开 API
    # ═════════════════════════════════════════════════════════════════

    def run(
        self, *, agent: Agent, chat_session: ChatSession, user_message: str,
        mode: str = "draft", variables: dict | None = None,
        rag_enabled: bool | None = None, rag_options: dict | None = None,
        thinking_enabled: bool | None = None, search_enabled: bool | None = None,
        attachments: list[dict] | None = None,
    ) -> tuple[Run, str, list[dict], list[dict]]:
        """
        非流式执行完整工作流。

        流程：
        1. 准备阶段：解析 Agent 配置（草稿/发布）、附件、模型能力
        2. 记忆加载：从 DB 读 SessionMemory（短期）+ AgentMemoryProfile（长期）
        3. 构建 context：将所有上下文打包成一个字典
        4. 遍历节点：逐个执行，每个节点的输出更新 context
        5. 对话结束：更新 SessionMemory（生成摘要）
        6. 返回：Run 记录 + 最终答案 + 引用来源 + 步骤明细
        """
        # ── 准备阶段 ──
        # 解析 Agent 的运行时配置（草稿 or 发布版本快照）
        runtime = self._runtime_agent(agent, mode, chat_session.user_id)
        # 获取用户上传的附件（文档/图片）
        upload_ids = [str(item.get("id")) for item in attachments or [] if item.get("id")]

        uploads = get_workspace_uploads(self.db, workspace_id=agent.workspace_id, upload_ids=upload_ids)
        # 校验模型是否支持文档输入
        self._validate_model_capabilities(runtime.capability_config, uploads)
        # 判断深度思考和联网搜索是否启用
        thinking_status = self._thinking_status(runtime.capability_config, thinking_enabled)
        search_status = self._search_status(user_message, search_enabled)
        # 合并 Agent 默认配置 + 用户请求覆盖
        rag_config = normalize_rag({**dict(runtime.settings.get("rag") or {}), **dict(rag_options or {})})
        effective_rag_enabled = rag_config["enabled_by_default"] if rag_enabled is None else bool(rag_enabled)
        # 创建 Run 记录（一条完整的运行日志）
        run = Run(workspace_id=agent.workspace_id, agent_id=agent.id, session_id=chat_session.id, status="running")
        self.db.add(run); self.db.flush(); self.db.commit(); self.db.refresh(run)

        # ── 记忆加载 ──
        memory = self._session_memory(chat_session.id)                             # 短期：会话摘要
        profile_memory = get_memory_profile(self.db, workspace_id=agent.workspace_id,
                                            user_id=chat_session.user_id, agent_id=agent.id)  # 长期：用户画像
        profile_memory_text = format_profile_memory(profile_memory)                # 格式化成 LLM 可读文本
        profile_memory_event = memory_used_event(profile_memory, session_summary_used=bool(memory and memory.summary))

        # ── 构建上下文字典 ──
        context = self._build_context(user_message, runtime, effective_rag_enabled, rag_config, rag_enabled,
                                       thinking_status, search_status, memory, profile_memory_text, uploads)

        # ── 执行工作流节点 ──
        steps = []
        for node in runtime.workflow:                       # 遍历 5 个节点
            node_started = time.monotonic()                 # 计时开始
            output = self._execute_node(runtime, node, context)  # 通过注册表分发节点执行
            # 第一个节点时附加记忆/思考/搜索状态事件
            if not steps:
                output.setdefault("events", []).append({"event": "memory_used", "data": profile_memory_event})
                output.setdefault("events", []).append({"event": "thinking_status", "data": thinking_status})
                output.setdefault("events", []).append({"event": "search_status", "data": self._search_status_event(search_status)})
            events = output.pop("events", [])               # 提取 SSE 事件（用于前端实时展示）
            context.update(output)                          # 节点输出合并到共享上下文（下一节点可见）
            node_latency = int((time.monotonic() - node_started) * 1000)  # 节点耗时
            step = self._persist_step(run, node, user_message, output, node_latency)  # 持久化 RunStep
            steps.append({"id": step.id, "node_id": step.node_id, "node_type": step.node_type,
                           "status": step.status, "output": output, "events": events})

        # ── 最终回答 + 更新记忆 ──
        final_answer = context.get("answer") or context.get("draft") or "当前智能体没有生成回答。"
        if context.get("memory_enabled"):
            self._update_session_memory(chat_session.id, user_message, final_answer,
                                         int(runtime.settings.get("memory", {}).get("max_messages", 12)))
            # 自动更新长期画像（静默，不阻断对话）
            auto_update_profile_from_dialog(
                self.db, workspace_id=agent.workspace_id, user_id=chat_session.user_id,
                agent_id=agent.id, user_message=user_message, answer_preview=final_answer,
                provider=self.provider,
            )
        run.status = "succeeded"; run.completed_at = datetime.utcnow(); self.db.commit()
        return run, final_answer, [*context.get("sources", []), *context.get("web_sources", [])], steps

    def run_events(self, *, agent: Agent, chat_session: ChatSession, user_message: str,
                   mode: str = "draft", variables: dict | None = None,
                   rag_enabled: bool | None = None, rag_options: dict | None = None,
                   thinking_enabled: bool | None = None, search_enabled: bool | None = None,
                   attachments: list[dict] | None = None):
        """
        流式执行工作流 —— 前端 SSE 消费。

        与 run() 的关键区别：
        - LLM 节点用 yield from 逐 token 推送，前端打字机效果
        - 其他节点 yield step 事件，前端展示节点状态
        - 最后 yield complete 事件，前端收尾
        """
        runtime, run, context = self._start_run(
            agent=agent, chat_session=chat_session, user_message=user_message, mode=mode,
            variables=variables, rag_enabled=rag_enabled, rag_options=rag_options,
            thinking_enabled=thinking_enabled, search_enabled=search_enabled, attachments=attachments)
        steps = []
        for node in runtime.workflow:
            node_started = time.monotonic()
            if node["type"] == "LLM":
                # LLM 节点用流式：逐 token 推送
                output = yield from self._stream_llm_node(runtime, node, context)
            else:
                # 其他节点非流式：同步返回结果
                output = self._execute_node(runtime, node, context)
            if not steps:
                output.setdefault("events", []).append({"event": "memory_used", "data": context.get("profile_memory_used", {})})
                output.setdefault("events", []).append({"event": "thinking_status", "data": context.get("thinking_status", {})})
                output.setdefault("events", []).append({"event": "search_status", "data": self._search_status_event(context.get("search_status", {}))})
            events = output.pop("events", [])
            context.update(output)
            node_latency = int((time.monotonic() - node_started) * 1000)
            step = self._persist_step(run, node, user_message, output, node_latency)
            step_payload = {"id": step.id, "node_id": step.node_id, "node_type": step.node_type,
                            "status": step.status, "output": output, "events": events}
            steps.append(step_payload)
            yield {"event": "step", "step": step_payload}  # ← SSE 推送：节点完成事件
        final_answer = context.get("answer") or context.get("draft") or "当前智能体没有生成回答。"
        if context.get("memory_enabled"):
            self._update_session_memory(chat_session.id, user_message, final_answer,
                                         int(runtime.settings.get("memory", {}).get("max_messages", 12)))
            self._schedule_profile_update(workspace_id=agent.workspace_id,
                                           user_id=chat_session.user_id, agent_id=agent.id,
                                           user_message=user_message, answer=final_answer)
        run.status = "succeeded"; run.completed_at = datetime.utcnow(); self.db.commit()
        yield {"event": "complete", "run": run, "answer": final_answer,
               "sources": [*context.get("sources", []), *context.get("web_sources", [])], "steps": steps}

    # ═════════════════════════════════════════════════════════════════
    # 节点分发与流式 LLM
    # ═════════════════════════════════════════════════════════════════

    def _execute_node(self, agent, node: dict, context: dict) -> dict:
        """
        通过注册表查找节点处理器并执行。
        从硬编码 if/elif 改为查表，新增节点类型只需 @register_node 装饰器。
        """
        handler = _NODE_HANDLERS.get(node["type"])
        if not handler:
            return {}
        try:
            return handler(self, agent, node, context)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception(
                "Node '%s' failed: %s", node["type"], exc
            )
            return {
                "_error": f"{node['type']} node failed: {exc}",
                f"{node['type'].lower()}_error": str(exc)[:200],
            }

    def _stream_llm_node(self, agent, node: dict, context: dict):
        """
        LLM 节点的流式实现。
        如果 Tool 节点已经生成了 draft（工具调用循环结束时有回答），
        则直接分块推送 draft；否则调 LLM 流式 API 逐 token 推送。
        """
        draft = context.get("draft", "")
        if draft:
            # Tool 节点已经生成了最终回答 → 分块推送（24 字/块）
            for index in range(0, len(draft), 24):
                yield {"event": "token", "content": draft[index : index + 24]}
            return self._llm_output(agent, context, draft)
        # 没有 draft → 调 LLM 流式 API
        messages = self._llm_messages(agent, context)
        chunks = []
        for token in self.provider.chat_stream(messages, model=agent.model, temperature=agent.temperature, runtime_config=agent.runtime_config):
            chunks.append(token)
            yield {"event": "token", "content": token}  # ← 逐 token SSE 推送
        draft = "".join(chunks)
        return self._llm_output(agent, context, draft)

    # ═════════════════════════════════════════════════════════════════
    # 持久化 + Debug 信息
    # ═════════════════════════════════════════════════════════════════

    def _persist_step(self, run: Run, node: dict, user_message: str, output: dict, latency_ms: int) -> RunStep:
        """将每个节点的执行结果持久化到 RunStep 表，附带 _debug 字段供排查"""
        step = RunStep(
            run_id=run.id, node_id=node["id"], node_type=node["type"],
            status="succeeded", input={"input": user_message},
            output={
                **output,
                "_debug": {
                    "latency_ms": latency_ms,            # 该节点耗时（毫秒）
                    "cache_hit": output.get("_cache_hit", False),  # 是否命中缓存
                    "node_type": node["type"],
                },
            },
        )
        self.db.add(step); self.db.flush(); self.db.commit(); self.db.refresh(step)
        return step

    # ═════════════════════════════════════════════════════════════════
    # 上下文构建
    # ═════════════════════════════════════════════════════════════════

    def _build_context(self, user_message, runtime, rag_enabled, rag_config, rag_enabled_override,
                       thinking_status, search_status, memory, profile_memory_text, uploads):
        """构建工作流共享上下文字典 —— 所有节点通过这个字典交换数据"""
        return {
            "input": user_message,                        # 用户本轮输入
            "sources": [],                                # RAG 检索到的知识片段（Knowledge 节点填充）
            "tool_outputs": [],                           # 工具调用结果（Tool 节点填充）
            "draft": "",                                  # LLM 生成的草稿回答（Tool/LLM 节点填充）
            "variables": self._merge_variables(runtime.settings.get("variables", []), {}),
            "memory_summary": memory.summary if memory else "",       # 短期记忆：会话摘要
            "profile_memory": profile_memory_text,                    # 长期记忆：用户画像
            "profile_memory_used": memory_used_event(
                get_memory_profile(self.db, workspace_id=runtime.workspace_id, user_id=None, agent_id=runtime.id),
                session_summary_used=bool(memory and memory.summary)),
            "memory_enabled": normalize_memory(runtime.settings.get("memory")).get("enabled", False),
            "rag_enabled": rag_enabled,
            **({"rag_enabled_request": rag_enabled_override} if rag_enabled_override is not None else {}),
            "rag_top_k": rag_config["top_k"], "rag_config": rag_config,
            "thinking_enabled": thinking_status["enabled"], "thinking_status": thinking_status,
            "search_enabled": search_status["enabled"], "search_status": search_status,
            "web_sources": search_status.get("sources", []), "uploads": uploads,
        }

    def _start_run(self, *, agent, chat_session, user_message, mode, variables, rag_enabled, rag_options,
                   thinking_enabled, search_enabled, attachments):
        """
        run_events() 的准备阶段（和 run() 里的准备逻辑复用）。
        返回 (运行时Agent对象, Run记录, 上下文字典)
        """
        runtime = self._runtime_agent(agent, mode, chat_session.user_id)

        upload_ids = [str(item.get("id")) for item in attachments or [] if item.get("id")]

        uploads = get_workspace_uploads(self.db, workspace_id=agent.workspace_id, upload_ids=upload_ids)

        self._validate_model_capabilities(runtime.capability_config, uploads)
        #思考模式选择
        thinking_status = self._thinking_status(runtime.capability_config, thinking_enabled)
        #联网搜索状态
        search_status = self._search_status(user_message, search_enabled)
        #rag知识库配置标准化
        rag_config = normalize_rag({**dict(runtime.settings.get("rag") or {}), **dict(rag_options or {})})
        effective_rag_enabled = rag_config["enabled_by_default"] if rag_enabled is None else bool(rag_enabled)

        #本轮运行日志
        run = Run(workspace_id=agent.workspace_id, agent_id=agent.id, session_id=chat_session.id, status="running")
        self.db.add(run); self.db.flush(); self.db.commit(); self.db.refresh(run)
        memory = self._session_memory(chat_session.id)
        profile_memory = get_memory_profile(self.db, workspace_id=agent.workspace_id, user_id=chat_session.user_id, agent_id=agent.id)
        profile_memory_text = format_profile_memory(profile_memory)
        profile_memory_event = memory_used_event(profile_memory, session_summary_used=bool(memory and memory.summary))

        context = self._build_context(user_message, runtime, effective_rag_enabled, rag_config, rag_enabled,
                                       thinking_status, search_status, memory, profile_memory_text, uploads)
        context["profile_memory_used"] = profile_memory_event
        return runtime, run, context

    # ═════════════════════════════════════════════════════════════════
    # LLM 消息构建（知识 + 工具 + 记忆 + 变量 → 拼成 system prompt）
    # ═════════════════════════════════════════════════════════════════

    def _llm_messages(self, agent, context: dict) -> list[dict]:
        """
        构建发给 LLM 的消息列表 = system prompt + user message。

        system prompt 由多段拼接而成：
        1. Agent 角色定义（system_prompt）
        2. 深度思考提示（如果启用）
        3. 联网搜索结果
        4. RAG 知识片段
        5. 工具调用结果
        6. 用户变量
        7. 会话记忆摘要（短期记忆）
        8. 附件上下文
        9. 长期记忆（用户画像）
        """
        source_text = "\n".join(f"- {item['title']}: {item['snippet']}" for item in context.get("sources", []))
        web_source_text = self._web_source_text(context.get("web_sources", []))
        tool_text = "\n".join(f"- {item['tool']}: {item['content']}" for item in context.get("tool_outputs", []))
        variable_text = "\n".join(f"- {key}: {value}" for key, value in context.get("variables", {}).items())
        attachment_text = self._attachment_text(context.get("uploads", []))
        thinking_blocks = [msg["content"] for msg in self._thinking_messages(context)] if self._thinking_messages(context) else []
        system_parts = [
            agent.system_prompt or "你是一个自定义智能体。",     # Agent 角色
            *thinking_blocks,                                   # 深度思考提示
            f"Web search results for this turn:\n{web_source_text or 'None'}",
            f"可用知识片段：\n{source_text or '无'}",             # RAG 结果
            f"工具输出：\n{tool_text or '无'}",                  # 工具调用结果
            f"用户变量：\n{variable_text or '无'}",
            f"会话记忆摘要：\n{context.get('memory_summary') or '无'}",  # 短期记忆
            f"本轮附件上下文：\n{attachment_text or '无'}",
            f"Long-term Agent memory:\n{context.get('profile_memory') or 'None'}",  # 长期记忆
        ]
        system_content = "\n\n".join(part for part in system_parts if part.strip())
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": self._user_content(context["input"], context.get("uploads", []))},
        ]

    def _llm_output(self, agent, context: dict, draft: str) -> dict:
        """LLM 节点的输出元数据"""
        return {
            "draft": draft,
            "used_memory": bool(context.get("memory_summary")),
            "used_profile_memory": bool(context.get("profile_memory")),
            "attachment_count": len(context.get("uploads", [])),
            "model": agent.model,
            "mock": self.provider.last_chat_mock,       # 是否用的 Mock 模式
            "thinking_enabled": bool(context.get("thinking_enabled")),
            "thinking_type": (context.get("thinking_status") or {}).get("type", "none"),
            "search_enabled": bool(context.get("search_enabled")),
            "search_result_count": len(context.get("web_sources", [])),
        }

    # ═════════════════════════════════════════════════════════════════
    # Agent 运行时对象构建（草稿 vs 发布版本快照）
    # ═════════════════════════════════════════════════════════════════

    def _runtime_agent(self, agent: Agent, mode: str, user_id: int):
        """
        根据 mode 构建运行时 Agent 对象。

        mode="draft":     从 Agent 关联表实时读取最新配置
        mode="published": 从 AgentVersion.snapshot 读取发布时的冻结快照
                          → 线上版本不受后续编辑影响
        """
        if mode == "published" and not agent.published_version_id:
            mode = "draft"  # 没发布过 → 自动降级为草稿
        if mode not in {"draft", "published"}:
            raise ValueError("mode must be draft or published")

        if mode == "published":
            # 从发布快照恢复配置
            if not agent.published_version_id:
                raise ValueError("当前智能体还没有发布版本")
            version = self.db.get(AgentVersion, agent.published_version_id)
            if not version:
                raise ValueError("发布版本不存在")
            snapshot = version.snapshot or {}  # ← 完整 JSON 快照
            source = {
                "system_prompt": snapshot.get("system_prompt", agent.system_prompt),
                "model_id": snapshot.get("model_id", agent.model_id),
                "model": snapshot.get("model", agent.model),
                "temperature": snapshot.get("temperature", agent.temperature),
                "knowledge_base_ids": snapshot.get("knowledge_base_ids") or [],
                "tool_ids": [tool.get("id") for tool in snapshot.get("tools", []) if tool.get("id")],
                "workflow": snapshot.get("workflow") or default_workflow(),
                "variables": snapshot.get("variables") or [],
                "memory": normalize_memory(snapshot.get("memory")),
                "rag": normalize_rag(snapshot.get("rag")),
                "tool_policy": normalize_tool_policy(snapshot.get("tool_policy")),
                "user_model_config_id": snapshot.get("user_model_config_id", agent.user_model_config_id),
            }
        else:
            # 从数据库关联表实时读取
            detail = get_agent_detail(self.db, agent)
            source = {
                "system_prompt": agent.system_prompt, "model_id": agent.model_id,
                "model": agent.model, "temperature": agent.temperature,
                "knowledge_base_ids": detail.get("knowledge_base_ids") or [],
                "tool_ids": [tool.get("id") for tool in detail.get("tools", []) if tool.get("id")],
                "workflow": detail.get("workflow") or default_workflow(),
                "variables": detail.get("variables") or [],
                "memory": normalize_memory(detail.get("memory")),
                "rag": normalize_rag(detail.get("rag")),
                "tool_policy": normalize_tool_policy(detail.get("tool_policy")),
                "user_model_config_id": agent.user_model_config_id,
            }

        # 读取用户私有模型配置（如果有）
        user_model_config = self._user_model_config(user_id, source["user_model_config_id"])
        runtime_config = user_model_runtime_config(user_model_config) if user_model_config else None
        # 用 SimpleNamespace 包装成对象（方便 . 访问属性）
        return SimpleNamespace(
            id=agent.id, workspace_id=agent.workspace_id,
            system_prompt=source["system_prompt"], model_id=source["model_id"],
            user_model_config_id=source["user_model_config_id"],
            model=(runtime_config or {}).get("chat_model") or source["model"],
            temperature=source["temperature"],
            knowledge_base_ids=source["knowledge_base_ids"],
            tool_ids=source["tool_ids"],
            workflow=source["workflow"],
            model_config=self._model_config(source["model_id"], source["model"]),
            user_model_config=user_model_config, runtime_config=runtime_config,
            capability_config=user_model_config or self._model_config(source["model_id"], source["model"]),
            settings={"variables": source["variables"], "memory": source["memory"],
                       "rag": source["rag"], "tool_policy": source["tool_policy"]},
        )

    def _model_config(self, model_id, model_name):
        return resolve_agent_model(self.db, model_id=model_id, model_name=model_name)

    def _user_model_config(self, user_id, config_id):
        if config_id is None: return None
        return resolve_user_model_config(self.db, user_id=user_id, config_id=config_id, enabled_only=True)

    def _validate_model_capabilities(self, model, uploads):
        """校验模型是否支持用户上传的附件类型"""
        if not model: return
        has_document = any(upload.kind == "document" for upload in uploads)
        if has_document and not getattr(model, "supports_document", True):
            raise ValueError("Selected model does not support document input")

    def _thinking_status(self, model, requested):
        """判断深度思考是否可用（支持原生推理 / 提示词增强 / 不支持三种模式）"""
        reasoning_type = str(getattr(model, "reasoning_type", "none") or "none")
        if reasoning_type not in {"native", "prompt", "none"}: reasoning_type = "none"
        supports = bool(getattr(model, "supports_reasoning", False)) and reasoning_type != "none"
        label = str(getattr(model, "reasoning_label", "") or self._reasoning_label(reasoning_type))
        if not requested:
            return {"enabled": False, "requested": False, "type": reasoning_type, "label": label, "reason": "not_requested"}
        if not supports:
            return {"enabled": False, "requested": True, "type": "none", "label": self._reasoning_label("none"), "reason": "model_not_supported"}
        return {"enabled": True, "requested": True, "type": reasoning_type, "label": label, "reason": "enabled"}

    def _thinking_messages(self, context):
        """生成深度思考的 system prompt 附加内容"""
        status = context.get("thinking_status") or {}
        if not status.get("enabled"): return []
        if status.get("type") == "prompt":
            return [{"role": "system", "content": "本轮已开启深度思考模式，但当前模型使用提示词增强，不是原生推理。请先进行更周全的分析，检查关键假设、约束、风险和反例，再给出清晰答案。不要输出隐藏推理链，只输出必要的结论、依据和可执行步骤。"}]
        return [{"role": "system", "content": "本轮已开启原生深度思考能力。请给出经过审慎推理后的答案，不要输出隐藏推理链。"}]

    @staticmethod
    def _reasoning_label(t): return {"native": "深度思考", "prompt": "提示词增强", "none": "不支持"}.get(t, "不支持")

    def _search_status(self, query, requested):
        """执行联网搜索（DuckDuckGo）并返回状态"""
        if not requested:
            return {"enabled": False, "requested": False, "query": query, "provider": "duckduckgo_html",
                    "matched_results": 0, "sources_emitted": False, "items": [], "sources": [], "reason": "not_requested"}
        try:
            result = web_search_service.search_web(query)
            sources = web_search_service.search_items_as_sources(result.get("items", []))
            return {"enabled": bool(sources), "requested": True, "query": result.get("query", query),
                    "provider": result.get("provider", "duckduckgo_html"), "matched_results": len(sources),
                    "sources_emitted": bool(sources), "items": result.get("items", []), "sources": sources,
                    "latency_ms": result.get("latency_ms", 0), "reason": "enabled" if sources else "no_results"}
        except WebSearchError as exc:
            return {"enabled": False, "requested": True, "query": query, "provider": "duckduckgo_html",
                    "matched_results": 0, "sources_emitted": False, "items": [], "sources": [],
                    "reason": str(exc)}

    # ── 辅助方法 ──

    def _search_status_event(self, status): return {k: v for k, v in status.items() if k != "sources"}

    def _web_source_text(self, sources):
        """联网搜索结果格式化为 LLM 可读文本"""
        lines = []
        for i, item in enumerate(sources, 1):
            lines.append(f"{i}. {item.get('title') or f'Result {i}'}\nURL: {item.get('url') or ''}\nSnippet: {item.get('snippet') or ''}")
        return "\n\n".join(lines)

    def _runtime_tools(self, agent, node):
        """从数据库查出 Agent 绑定的启用工具"""
        tool_ids = getattr(agent, "tool_ids", []) or []
        if tool_ids:
            return self.db.query(Tool).filter(Tool.id.in_(tool_ids), Tool.enabled.is_(True)).order_by(Tool.id.asc()).all()
        return []

    def _attachment_text(self, uploads):
        """附件格式化为 LLM 可读文本"""
        lines = []
        for upload in uploads:
            if upload.kind == "document": lines.append(f"[{upload.filename}]\n{upload.text[:6000]}")
            elif upload.kind == "image": lines.append(f"[Image: {upload.filename}]")
        return "\n\n".join(lines)

    def _user_content(self, text, uploads):
        """构建用户消息内容（支持多模态图片）"""
        image_uploads = [u for u in uploads if u.kind == "image"]
        if not image_uploads: return text
        content = [{"type": "text", "text": text}]
        for upload in image_uploads:
            content.append({"type": "image_url", "image_url": {"url": upload.data_url}})
        return content

    def _merge_variables(self, definitions, provided):
        """合并 Agent 预定义变量 + 用户传入变量"""
        merged = {}
        for d in definitions:
            key = d.get("key")
            if key: merged[key] = provided.get(key, d.get("default_value"))
        for k, v in provided.items():
            if k not in merged: merged[k] = v
        return merged

    # ═════════════════════════════════════════════════════════════════
    # 会话记忆（短期记忆）
    # ═════════════════════════════════════════════════════════════════

    def _schedule_profile_update(self, *, workspace_id, user_id, agent_id, user_message, answer):
        """后台线程异步更新长期画像，不阻塞对话响应。"""
        provider = OpenAICompatibleProvider()  # 独立实例，避免线程冲突
        def _run():
            from core.db.session import SessionLocal
            db = SessionLocal()
            try:
                auto_update_profile_from_dialog(
                    db, workspace_id=workspace_id, user_id=user_id,
                    agent_id=agent_id, user_message=user_message,
                    answer_preview=answer, provider=provider,
                )
            except Exception:
                pass
            finally:
                db.close()
        threading.Thread(target=_run, daemon=True).start()

    def _session_memory(self, session_id):
        return self.db.query(SessionMemory).filter(SessionMemory.session_id == session_id).first()

    def _update_session_memory(self, session_id, user_message, answer, max_messages):
        """Updated: incremental summary strategy.
        Only regenerates the session summary every 4 new messages
        to reduce LLM calls. Falls back to truncation on LLM failure."""
        memory = self._session_memory(session_id)
        if not memory:
            memory = SessionMemory(session_id=session_id, summary='', message_count=0)
            self.db.add(memory)
        prev_count = memory.message_count
        memory.message_count += 2
        if not hasattr(memory, '_last_summary_count') or memory._last_summary_count is None:
            memory._last_summary_count = prev_count

        SUMMARY_INTERVAL = 4
        if memory.message_count - memory._last_summary_count < SUMMARY_INTERVAL:
            return

        recent = (self.db.query(Message).filter(Message.session_id == session_id)
                  .order_by(Message.id.desc()).limit(max_messages * 2).all())[::-1]
        if not recent:
            memory.summary = ''
            memory._last_summary_count = memory.message_count
            return

        dialog_lines = [f'User: {msg.content}' if msg.role == 'user' else f'Assistant: {msg.content}' for msg in recent]
        old_summary, dialog_text = memory.summary, '\n'.join(dialog_lines)

        try:
            summary_prompt = (
                'Summarize the core information below in concise Chinese (100-200 chars):\n'
                f'Previous summary: {old_summary or "(none)"}\n\n'
                f'Recent dialog:\n{dialog_text}')
            response = self.provider.chat([{'role': 'user', 'content': summary_prompt}], temperature=0.1)
            if response.content:
                memory.summary = response.content.strip()[:600]
                memory._last_summary_count = memory.message_count
                return
        except Exception:
            pass

        seed = f'{old_summary}\n{dialog_text}'.strip()
        lines_inner = [l for l in seed.splitlines() if l.strip()]
        memory.summary = '\n'.join(lines_inner[-max_messages:])[:1200]
        memory._last_summary_count = memory.message_count



