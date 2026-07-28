"""
RAG 评测运行器。

支持两种模式：
  --mock     零依赖 Mock 评测（不调 API，只统计用例结构）
  --real     真实 RAG 检索评测（需数据库 + Embedding API）
  --kb-id    指定知识库 ID（--real 模式下必须提供，多个用逗号分隔）

输出指标：Recall@K / Precision@K / MRR / 分阶段耗时
"""
from __future__ import annotations

import argparse
import json
import time
import sys
from pathlib import Path


# ═══════════════════════════════════════════════════════════════════════
# 评测指标计算
# ═══════════════════════════════════════════════════════════════════════

def recall_at_k(hits: list[dict], expected_files: list[str], k: int) -> float:
    """Top-K 中命中的期望文件数 / 总期望文件数（行业关键词匹配）"""
    if not expected_files:
        return 1.0
    hit_filenames = [
        (h.get("metadata", {}).get("filename", "") or h.get("title", "")).lower()
        for h in hits[:k]
    ]
    # 从期望文件名提取行业关键词：半导体_market.md → 半导体, market
    matched = 0
    for ef in expected_files:
        parts = ef.lower().replace(".md", "").replace(".txt", "").split("_")
        for hf in hit_filenames:
            if any(part in hf for part in parts if part):
                matched += 1
                break
    return matched / len(expected_files)


def precision_at_k(hits: list[dict], expected_files: list[str], k: int) -> float:
    """Top-K 中相关文档占比（关键词匹配）"""
    if not hits[:k]:
        return 0.0
    hit_filenames = [
        (h.get("metadata", {}).get("filename", "") or h.get("title", "")).lower()
        for h in hits[:k]
    ]
    matched = 0
    for ef in expected_files:
        parts = ef.lower().replace(".md", "").replace(".txt", "").split("_")
        for hf in hit_filenames:
            if any(part in hf for part in parts if part):
                matched += 1
                break
    return matched / min(k, len(hits))


def mrr(hits: list[dict], expected_files: list[str]) -> float:
    """MRR = 平均(1 / 第一个命中的排名)（关键词匹配）"""
    if not expected_files:
        return 1.0
    hit_filenames = [
        (h.get("metadata", {}).get("filename", "") or h.get("title", "")).lower()
        for h in hits
    ]
    for rank, hf in enumerate(hit_filenames, 1):
        for ef in expected_files:
            parts = ef.lower().replace(".md", "").replace(".txt", "").split("_")
            if any(part in hf for part in parts if part):
                return 1.0 / rank
    return 0.0


def keyword_hit_score(hits: list[dict], keywords: list[str]) -> float:
    """关键词在检索结果中的覆盖度"""
    if not keywords:
        return 1.0
    all_text = " ".join(h.get("snippet", "") or h.get("text", "") for h in hits).lower()
    matched = sum(1 for kw in keywords if kw.lower() in all_text)
    return matched / len(keywords)


# ═══════════════════════════════════════════════════════════════════════
# 用例加载
# ═══════════════════════════════════════════════════════════════════════

def load_cases(path: Path) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    return cases


# ═══════════════════════════════════════════════════════════════════════
# Mock 评测（不调 API）
# ═══════════════════════════════════════════════════════════════════════

def run_mock_case(case: dict) -> dict:
    question = case.get("question", "")
    expected_sources = case.get("expected_sources", [])
    keywords = case.get("keywords", [])
    should_refuse = bool(case.get("should_refuse"))
    id_ = case.get("id", "")

    # 无拒绝期望时，假设命中
    source_hit = 1.0 if expected_sources and not should_refuse else 0.0
    kw_hit = (1.0 if all(kw.lower() in (question + " " + " ".join(expected_sources)).lower()
                         for kw in keywords) else 0.0) if keywords else 1.0
    refuse_ok = 1.0 if should_refuse else 0.0

    return {
        "id": id_, "question": question,
        "recall@3": source_hit, "recall@5": source_hit,
        "precision@3": source_hit, "precision@5": source_hit,
        "mrr": source_hit, "keyword_hit": kw_hit,
        "refuse_correct": refuse_ok,
    }


# ═══════════════════════════════════════════════════════════════════════
# 真实 RAG 评测
# ═══════════════════════════════════════════════════════════════════════

def run_real_cases(cases: list[dict], kb_ids: list[int]) -> list[dict]:
    """
    真实调用 RAG 管线 → 每条 case 输出 5 个指标 + 分阶段耗时。
    需要：已启动的数据库 + 已填充文档的知识库 + Embedding API（或 Mock LLM）。
    """
    from core.db.session import SessionLocal
    from core.services.rag import retrieve

    db = SessionLocal()
    try:
        rows = []
        for case in cases:
            id_ = case.get("id", "")
            question = case["question"]
            expected = case.get("expected_sources", [])
            keywords = case.get("keywords", [])
            should_refuse = bool(case.get("should_refuse"))

            # ── 执行检索 + 计时 ──
            started = time.monotonic()
            result = retrieve(
                db, workspace_id=1,
                knowledge_base_ids=kb_ids,
                query=question,
                config={},
            )
            total_ms = int((time.monotonic() - started) * 1000)
            sources = result.sources
            status = result.status

            # ── 计算指标 ──
            r3 = recall_at_k(sources, expected, 3)
            r5 = recall_at_k(sources, expected, 5)
            p3 = precision_at_k(sources, expected, 3)
            p5 = precision_at_k(sources, expected, 5)
            m = mrr(sources, expected)
            kw_hit = keyword_hit_score(sources, keywords)
            refuse_ok = 1.0 if should_refuse and (status.get("no_evidence") or not sources) else 0.0

            rows.append({
                "id": id_, "question": question,
                "recall@3": round(r3, 4), "recall@5": round(r5, 4),
                "precision@3": round(p3, 4), "precision@5": round(p5, 4),
                "mrr": round(m, 4), "keyword_hit": round(kw_hit, 4),
                "refuse_correct": refuse_ok,
                "matched_chunks": status.get("matched_chunks", 0),
                "sources_count": len(sources),
                "dense_matched": status.get("dense", {}).get("matched", 0),
                "bm25_matched": status.get("bm25", {}).get("matched", 0),
                "rrf_matched": status.get("rrf", {}).get("matched", 0),
                "rerank_applied": status.get("rerank", {}).get("applied", False),
                "cache_hit": status.get("cache", {}).get("hit", False),
                "no_evidence": status.get("no_evidence", False),
                "total_ms": total_ms,
            })
        return rows
    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════
# 汇总统计
# ═══════════════════════════════════════════════════════════════════════

def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {}
    metric_keys = ["recall@3", "recall@5", "precision@3", "precision@5", "mrr", "keyword_hit", "refuse_correct"]
    summary = {}
    for key in metric_keys:
        vals = [r[key] for r in rows if key in r]
        summary[key] = round(sum(vals) / len(vals), 4) if vals else 0.0

    # 真实模式附加耗时统计
    if "total_ms" in rows[0]:
        timings = [r.get("total_ms", 0) for r in rows]
        summary["avg_latency_ms"] = round(sum(timings) / len(timings))
        summary["max_latency_ms"] = max(timings)
        summary["min_latency_ms"] = min(timings)

        # 缓存命中率
        cache_hits = sum(1 for r in rows if r.get("cache_hit"))
        summary["cache_hit_rate"] = round(cache_hits / len(rows), 2)

        # Rerank 覆盖率
        rerank_applied = sum(1 for r in rows if r.get("rerank_applied"))
        summary["rerank_coverage"] = round(rerank_applied / len(rows), 2)

    return summary


def print_report(summary: dict, rows: list[dict], mode: str):
    """打印可读报告"""
    print(f"\n{'='*60}")
    print(f"  RAG 评测报告 ({mode.upper()} 模式) — {len(rows)} 条用例")
    print(f"{'='*60}\n")

    print("📊 核心指标：")
    for key in ["recall@3", "recall@5", "precision@3", "precision@5", "mrr", "keyword_hit"]:
        if key in summary:
            print(f"  {key:>14s}: {summary[key]:.2%}")
    if "refuse_correct" in summary:
        print(f"  {'refuse_correct':>14s}: {summary['refuse_correct']:.2%}")

    if "avg_latency_ms" in summary:
        print(f"\n⏱ 性能：")
        print(f"  平均延迟: {summary['avg_latency_ms']}ms")
        print(f"  最小/最大: {summary['min_latency_ms']}ms / {summary['max_latency_ms']}ms")
        print(f"  缓存命中率: {summary.get('cache_hit_rate', 0):.0%}")
        print(f"  Rerank 覆盖率: {summary.get('rerank_coverage', 0):.0%}")

    # 分场景统计
    print(f"\n📋 分场景详情：")
    by_scene = {}
    for r in rows:
        scene = r["id"].rsplit("_", 1)[0]
        by_scene.setdefault(scene, []).append(r)
    for scene, scene_rows in sorted(by_scene.items()):
        s = summarize(scene_rows)
        rec5 = s.get("recall@5", 0)
        mr = s.get("mrr", 0)
        lat = f"{s.get('avg_latency_ms','–')}ms" if "avg_latency_ms" in s else "–"
        print(f"  {scene:>12s}: {len(scene_rows)}条 | recall@5={rec5:.2%} | mrr={mr:.2%} | latency={lat}")

    # 最差 case
    print(f"\n⚠️ 低分案例 (recall@5 < 0.5)：")
    low = [r for r in rows if r.get("recall@5", 1.0) < 0.5]
    if low:
        for r in low:
            print(f"  [{r['id']}] {r['question'][:40]} → recall@5={r['recall@5']:.0%}, mrr={r['mrr']:.0%}")
    else:
        print(f"  🎉 所有 case 召回率 ≥ 50%！")


# ═══════════════════════════════════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description="RAG 评测运行器")
    parser.add_argument("--cases", default="eval/rag_cases.jsonl", help="评测用例文件路径")
    parser.add_argument("--mock", action="store_true", help="Mock 模式（不调 API）")
    parser.add_argument("--real", action="store_true", help="真实 RAG 检索模式")
    parser.add_argument("--kb-id", type=str, default="", help="知识库 ID 列表，逗号分隔（--real 模式必填）")
    parser.add_argument("--json", action="store_true", help="输出纯 JSON（用于脚本消费）")
    args = parser.parse_args()

    cases = load_cases(Path(args.cases))
    if not cases:
        print("错误：评测用例为空", file=sys.stderr)
        return 1

    # ── Mock 模式 ──
    if args.mock or (not args.real):
        mode = "mock"
        rows = [run_mock_case(c) for c in cases]
    # ── 真实模式 ──
    else:
        mode = "real"
        if not args.kb_id:
            print("错误：--real 模式必须用 --kb-id 指定知识库 ID（如 --kb-id 1,2）", file=sys.stderr)
            return 1
        kb_ids = [int(x.strip()) for x in args.kb_id.split(",") if x.strip()]
        rows = run_real_cases(cases, kb_ids)

    summary = summarize(rows)

    if args.json:
        print(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2))
    else:
        print_report(summary, rows, mode)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
