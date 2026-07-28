"""
RAG 检索管线 —— 从知识库中找出与用户提问最相关的文档片段。

四阶段管道：
① Redis 缓存检查（相同 query 直接复用）
② Dense 向量检索 + BM25 关键词检索（双路并行）
③ RRF 倒数秩融合（合并两路排序）
④ Rerank 语义精排（LLM 级别相关性，最终排序）
⑤ 证据校验（停用词过滤 + 分数阈值，防"你好"触发假命中）
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import func
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db.models import KnowledgeChunk, KnowledgeDocument
from core.integrations.llm import OpenAICompatibleProvider
from core.integrations import vector_store as vector_store_module
from core.services.rag_cache import redis_store


BM25_BATCH_SIZE = 1000  # 每批从数据库加载的 chunk 数量，避免一次加载上万条撑爆内存


@dataclass
class RagResult:
    """RAG 检索结果"""
    sources: list[dict]  # 检索到的知识片段列表 [{title, snippet, score, ...}]
    status: dict         # 检索状态详情（各阶段匹配数、缓存、证据等）


# ═══════════════════════════════════════════════════════════════════════
# 主入口：retrieve()
# ═══════════════════════════════════════════════════════════════════════

def retrieve(
    db: Session, *, workspace_id: int, knowledge_base_ids: list[int],
    query: str, config: dict, runtime_config: dict | None = None,
) -> RagResult:#返回ragResult
    """
    RAG 检索主函数 —— 按顺序执行四个阶段。

    返回：RagResult(sources=[与query最相关的文档片段], status=检索详细状态)
    """
    settings = get_settings()#基础设置
    started_status = _base_status(query, knowledge_base_ids, config)#初始化状态

    # 没有绑定任何知识库 → 直接返回空
    if not knowledge_base_ids:
        started_status.update({"reason": "no_knowledge_base", "no_evidence": True})
        return RagResult([], started_status)

    # ── 阶段①：Redis 缓存 ──
    # 缓存 key = SHA256(hash值计算)(workspace_id + 知识库ID + query + 文档版本号)
    # 文档版本号变化自动使缓存失效
    cache_key = _cache_key(db, workspace_id=workspace_id, knowledge_base_ids=knowledge_base_ids, query=query, config=config)#去缓存查是否存在key
    if config.get("cache_enabled", True):#查询是否开启缓存，默认是开启缓存的，
        cached = redis_store.get_json(cache_key)#去缓存里查询是否命中key
        if cached.hit and cached.value:#命中就把status更新一下
            status = cached.value.get("status", {})
            status.update({"cache": {"enabled": True, "hit": True, "backend": cached.backend}})
            return RagResult(cached.value.get("sources", []), status)

    # ── 阶段②：Dense + BM25 双路并行检索 ──
    provider = OpenAICompatibleProvider()#双路检索需要embbeding向量化，调用llm网关工具

    # 路 A：Dense 向量检索 —— query → Embedding API → 向量库搜 TOP-20 最相似 chunks
    query_vector = provider.embed(query, runtime_config=runtime_config)#先向量化用户query

    dense_hits = _dense_search(
        workspace_id=workspace_id, knowledge_base_ids=knowledge_base_ids,
        query_vector=query_vector,
        limit=int(config.get("dense_top_k") or settings.rag_dense_top_k),
    )

    # 路 B：BM25 关键词检索 —— jieba 分词 → PostgreSQL 加载所有 chunks → rank-bm25 打分 → TOP-20
    bm25_hits = _bm25_search(
        db, workspace_id=workspace_id, knowledge_base_ids=knowledge_base_ids,
        query=query,
        limit=int(config.get("bm25_top_k") or settings.rag_bm25_top_k),
    )

    # ── 阶段③：RRF 倒数秩融合 ──
    # 公式：score = Σ 1/(k + rank)
    # 在 Dense 和 BM25 都排前列的 chunk 得分最高
    fused_hits = _rrf(dense_hits, bm25_hits, k=int(config.get("rrf_k") or settings.rag_rrf_k))

    # ── 阶段④：Rerank 语义精排 ──
    # 把 RRF 后的候选 chunks + 原始 query 发给 qwen3-rerank → LLM 级别的语义相关性打分
    rerank_applied = False; rerank_error = ""; final_hits = fused_hits
    if config.get("rerank_enabled", settings.rag_rerank_enabled) and fused_hits:
        try:
            final_hits = _rerank(
                provider, query=query, hits=fused_hits,
                top_n=int(config.get("rerank_top_n") or settings.rag_rerank_top_n),
                model=settings.rag_rerank_model,
            )
            rerank_applied = True
        except Exception as exc:
            rerank_error = str(exc)[:240]
            final_hits = fused_hits  # Rerank 失败 → 用 RRF 结果兜底

    # ── 截取 Top-K + 证据校验 ──
    top_k = int(config.get("top_k") or settings.rag_top_k)
    sources = [_source_payload(hit) for hit in final_hits[:top_k]]
    no_evidence = not _has_evidence(sources, query)  # 校验检索结果是否真实相关

    # ── 构建状态报告 ──
    status = started_status | {
        "reason": "available" if sources else "no_match",
        "matched_chunks": len(final_hits),
        "sources_emitted": bool(sources),
        "dense": {"top_k": int(config.get("dense_top_k") or settings.rag_dense_top_k), "matched": len(dense_hits)},
        "bm25": {"top_k": int(config.get("bm25_top_k") or settings.rag_bm25_top_k), "matched": len(bm25_hits)},
        "rrf": {"k": int(config.get("rrf_k") or settings.rag_rrf_k), "matched": len(fused_hits)},
        "rerank": {
            "enabled": bool(config.get("rerank_enabled", settings.rag_rerank_enabled)),
            "applied": rerank_applied, "model": settings.rag_rerank_model, "error": rerank_error or None,
        },
        "cache": {"enabled": bool(config.get("cache_enabled", settings.rag_cache_enabled)), "hit": False,
                   "backend": "redis" if redis_store.available else "none"},
        "no_evidence": no_evidence,
        "refuse_when_no_evidence": bool(config.get("refuse_when_no_evidence", settings.rag_refuse_when_no_evidence)),
        "rag_model": "environment",
    }

    # 写入缓存（下次相同 query 直接用）
    if config.get("cache_enabled", True):
        redis_store.set_json(cache_key, {"sources": sources, "status": status}, settings.rag_cache_ttl_seconds)
    return RagResult(sources, status)


def _base_status(query, knowledge_base_ids, config):
    """初始化检索状态"""
    settings = get_settings()
    return {
        "enabled": True, "knowledge_base_ids": knowledge_base_ids, "query": query,
        "top_k": int(config.get("top_k") or settings.rag_top_k),
        "matched_chunks": 0, "sources_emitted": False, "reason": "started",
    }


# ═══════════════════════════════════════════════════════════════════════
# Dense 向量检索
# ═══════════════════════════════════════════════════════════════════════

def _dense_search(*, workspace_id, knowledge_base_ids, query_vector, limit):
    """Query → Embedding 向量 → 向量库搜最相似的 Top-N chunks"""
    hits = []
    for kb_id in knowledge_base_ids:
        for hit in vector_store_module.vector_store.search(
            query_vector, limit=limit,
            filters={"workspace_id": workspace_id, "knowledge_base_id": kb_id},
        ):
            metadata = hit.metadata or {}
            hits.append({
                "id": metadata.get("chunk_id") or hit.vector_id,
                "vector_id": hit.vector_id, "text": hit.text,
                "score": float(hit.score), "dense_score": float(hit.score),
                "retrieval_channel": "dense", "metadata": metadata,
            })
    return sorted(hits, key=lambda item: item["score"], reverse=True)[:limit]


# ═══════════════════════════════════════════════════════════════════════
# BM25 关键词检索
# ═══════════════════════════════════════════════════════════════════════

def _bm25_search(db, *, workspace_id, knowledge_base_ids, query, limit):
    """jieba 分词 → 全量 chunks 加载 → BM25 打分 → Top-N"""
    # 筛选出指定工作空间和知识库的所有 chunk
    query_chunks = (
        db.query(KnowledgeChunk).filter(
            KnowledgeChunk.workspace_id == workspace_id,
            KnowledgeChunk.knowledge_base_id.in_(knowledge_base_ids)
        )
    )
    total_count = query_chunks.count()
    if total_count == 0:
        return []

    rows_data = []
    tokenized_corpus = []

    # 分批次加载（1000条/批），避免一次加载上万条撑爆内存
    for offset in range(0, total_count, BM25_BATCH_SIZE):
        batch = query_chunks.order_by(KnowledgeChunk.id.asc()).offset(offset).limit(BM25_BATCH_SIZE).all()
        for row in batch:
            tokens = _tokenize(row.text)          # jieba 分词
            tokenized_corpus.append(tokens)
            rows_data.append({
                "id": row.chunk_id or row.vector_id, "vector_id": row.vector_id,
                "text": row.text, "metadata": _row_metadata(row), "tokens": tokens,
            })
        db.expire_all()  # 主动释放 SQLAlchemy 缓存，防止内存持续增长

    # BM25Okapi 打分
    tokenized_query = _tokenize(query)
    scores = _bm25_scores(tokenized_corpus, tokenized_query)

    # 构建结果列表
    hits = []
    query_token_set = set(tokenized_query)
    for data, score in zip(rows_data, scores):
        overlap = query_token_set.intersection(data["tokens"])
        # BM25 分数 ≤ 0 且没有关键词重叠 → 直接丢弃（不相关）
        if score <= 0 and tokenized_query and not overlap:
            continue
        # 有重叠但 BM25 没给分 → 用重叠率补救
        if score <= 0 and overlap:
            score = len(overlap) / max(len(query_token_set), 1)
        hits.append({
            "id": data["id"], "vector_id": data["vector_id"], "text": data["text"],
            "score": float(score), "bm25_score": float(score),
            "retrieval_channel": "bm25", "metadata": data["metadata"],
        })
    return sorted(hits, key=lambda item: item["score"], reverse=True)[:limit]


# ═══════════════════════════════════════════════════════════════════════
# RRF 倒数秩融合
# ═══════════════════════════════════════════════════════════════════════

def _rrf(dense_hits, bm25_hits, *, k):
    """
    RRF 公式: score = Σ 1 / (k + rank)

    效果：两路都排前列的 chunk 得分最高，只有一路高分的不如两路都中等分
    """
    combined: dict[str, dict] = {}
    for channel, hits in (("dense", dense_hits), ("bm25", bm25_hits)):
        for rank, hit in enumerate(hits, start=1):  # rank 从 1 开始
            key = hit["id"]
            item = combined.setdefault(key, {**hit, "score": 0.0, "channels": set()})
            item["score"] += 1 / (k + rank)          # 核心公式
            item["channels"].add(channel)
            if channel == "dense":
                item["dense_score"] = hit.get("dense_score", hit.get("score", 0.0))
            if channel == "bm25":
                item["bm25_score"] = hit.get("bm25_score", hit.get("score", 0.0))
    results = []
    for item in combined.values():
        channels = sorted(item.pop("channels", []))
        item["retrieval_channel"] = "rrf:" + "+".join(channels)  # 标注来源 "rrf:dense+bm25"
        results.append(item)
    return sorted(results, key=lambda item: item["score"], reverse=True)


# ═══════════════════════════════════════════════════════════════════════
# Rerank 语义精排
# ═══════════════════════════════════════════════════════════════════════

def _rerank(provider, *, query, hits, top_n, model):
    """将 RRF 后的候选 chunks 送 Rerank API 做 LLM 级别的语义相关性精排"""
    documents = [hit["text"] for hit in hits]
    ranked = provider.rerank(query, documents, top_n=min(top_n, len(documents)), model=model)
    output = []
    used = set()
    for item in ranked:
        index = item["index"]
        if index < 0 or index >= len(hits) or index in used:
            continue
        used.add(index)
        hit = {**hits[index]}
        hit["score"] = float(item.get("relevance_score", hit.get("score", 0)))
        hit["retrieval_channel"] = "rerank"
        output.append(hit)
    # 未精排到的排在后面
    output.extend(hit for index, hit in enumerate(hits) if index not in used)
    return output


def _source_payload(hit):
    """把检索 hit 格式化为前端友好的 source 结构"""
    metadata = hit.get("metadata") or {}
    title = metadata.get("title") or metadata.get("filename") or f"document-{metadata.get('document_id', '')}".strip("-")
    return {
        "source_id": title, "document_id": metadata.get("document_id"),
        "chunk_id": metadata.get("chunk_id") or hit.get("id"),
        "parent_id": metadata.get("parent_id") or metadata.get("chunk_id") or hit.get("id"),
        "title": title or "knowledge", "page": metadata.get("page"),
        "section": metadata.get("section") or "",
        "snippet": (hit.get("text") or "")[:360],         # 截取前 360 字作为摘要
        "score": float(hit.get("score") or 0),
        "dense_score": float(hit.get("dense_score") or 0),
        "bm25_score": float(hit.get("bm25_score") or 0),
        "retrieval_channel": hit.get("retrieval_channel") or "dense",
    }


def _row_metadata(row):
    """从 KnowledgeChunk ORM 对象提取元数据"""
    metadata = dict(row.metadata_ or {})
    metadata.update({
        "workspace_id": row.workspace_id, "knowledge_base_id": row.knowledge_base_id,
        "document_id": row.document_id, "chunk_id": row.chunk_id or row.vector_id,
        "parent_id": row.parent_id or row.vector_id,
        "title": row.title, "page": row.page, "section": row.section,
        "content_hash": row.content_hash,
    })
    return metadata


def _tokenize(text):
    """中文分词（jieba）→ 小写化 → 去空"""
    try:
        import jieba
        return [token.strip().lower() for token in jieba.lcut(text) if token.strip()]
    except Exception:
        return [token.lower() for token in re.findall(r"[\w\u4e00-\u9fff]+", text)]


def _bm25_scores(corpus, query_tokens):
    """BM25Okapi 打分（优先用 rank-bm25 库，失败时手写 BM25 算法兜底）"""
    if not corpus or not query_tokens:
        return [0.0 for _ in corpus]
    try:
        from rank_bm25 import BM25Okapi
        return [float(score) for score in BM25Okapi(corpus).get_scores(query_tokens)]
    except Exception:
        # 手写 BM25 兜底（BM25Okapi 不可用时）
        doc_count = len(corpus)
        avg_len = sum(len(doc) for doc in corpus) / max(doc_count, 1)
        doc_freq = {}
        for doc in corpus:
            for token in set(doc):
                doc_freq[token] = doc_freq.get(token, 0) + 1
        scores = []
        for doc in corpus:
            score = 0.0; length = len(doc) or 1
            for token in query_tokens:
                freq = doc.count(token)
                if not freq: continue
                idf = math.log((doc_count - doc_freq.get(token, 0) + 0.5) / (doc_freq.get(token, 0) + 0.5) + 1)
                denom = freq + 1.5 * (1 - 0.75 + 0.75 * length / max(avg_len, 1))
                score += idf * (freq * 2.5 / denom)
            scores.append(score)
        return scores


# ═══════════════════════════════════════════════════════════════════════
# 证据校验 —— 防止"你好"这种无意义 query 触发 RAG 假命中
# ═══════════════════════════════════════════════════════════════════════

RAG_CONVERSATIONAL_STOPWORDS = {
    "这个", "那个", "能够", "可以", "帮我", "做什么", "做点什么",
    "功能", "介绍", "自己", "是谁", "谁是", "你好", "您好", "怎么", "如何",
    "什么", "智能体", "机器人", "助手", "客服", "智能", "系统",
    "回答", "问题", "谢谢", "再见", "请问", "关于", "内容", "我们",
    "你们", "他们", "它们", "什么样", "哪些", "哪个", "帮助",
}
"""对话性停用词：这些词即使出现在检索结果里也不代表真实证据"""


def _has_evidence(sources, query):
    """
    三步校验检索结果是否对 query 有真实证据：

    ① 停用词过滤 → 去掉"你好""这个"等无意义词
    ② 关键词重叠 → query 中的实词是否出现在文档片段里？
    ③ 分数阈值   → dense≥0.40 / bm25>0 / rerank≥0.40 任一满足即算有证据
    """
    if not sources:
        return False

    # ① 过滤停用词，只保留有意义的实词
    tokens = [t for t in _tokenize(query)
              if len(t) > 1 and t.lower() not in RAG_CONVERSATIONAL_STOPWORDS]

    snippets = " ".join(s.get("snippet", "") for s in sources).lower()

    # ② 关键词直接重叠 → 有证据
    if tokens and any(t.lower() in snippets for t in tokens):
        return True

    # ③ 没有关键词重叠 → 看检索得分
    for source in sources:
        channel = source.get("retrieval_channel", "")
        if "bm25" in channel and source.get("bm25_score", 0.0) > 0:
            return True
        if "dense" in channel and source.get("dense_score", 0.0) >= 0.40:
            return True
        if "rerank" in channel and (source.get("score", 0.0) >= 0.40 or source.get("dense_score", 0.0) >= 0.40):
            return True
    return False


# ═══════════════════════════════════════════════════════════════════════
# 缓存 Key 生成 —— 文档版本号变化自动使缓存失效
# ═══════════════════════════════════════════════════════════════════════

def _cache_key(db, *, workspace_id, knowledge_base_ids, query, config):
    """生成 RAG 缓存 key：SHA256(workspace + 知识库 + query + 文档版本号)"""
    # 统计每个知识库的文档数量和最后更新时间
    stats = (
        db.query(KnowledgeDocument.knowledge_base_id, func.count(KnowledgeDocument.id), func.max(KnowledgeDocument.updated_at))
        .filter(KnowledgeDocument.knowledge_base_id.in_(knowledge_base_ids))
        .group_by(KnowledgeDocument.knowledge_base_id)
        .all()
    )
    # 拼接成版本字符串 → 任何文档增删改都会导致版本号变化 → 缓存自动失效
    parts = [f"{kb_id}:{count}:{max_updated.isoformat() if max_updated else '0'}"
             for kb_id, count, max_updated in sorted(stats, key=lambda x: x[0])]
    version = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]

    payload = {
        "workspace_id": workspace_id, "knowledge_base_ids": sorted(knowledge_base_ids),
        "query": re.sub(r"\s+", " ", query).strip().lower(),  # 归一化空格
        "version": version, "config": config,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return f"rag:{digest}"
