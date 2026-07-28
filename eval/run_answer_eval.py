"""
回答质量评测 — 专注幻觉检测 + 质量门禁。

用法:
  python eval/run_answer_eval.py --kb-id 1,2 --real
  python eval/run_answer_eval.py --real --kb-id 1 --threshold 0.20

决策规则（质量门禁）:
  每条 case 是否 "可以回答" 由三个条件综合判定:
  ① 幻觉率 ≤ threshold（默认 20%）→ LLM 没有瞎编
  ② 事实覆盖率 ≥ 0.6            → 关键事实没有遗漏
  ③ 拒绝类问题正确拒绝           → 不该答的没答

  任一不满足 → 标记为 FAIL → 建议不暴露给用户
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


# 默认阈值：幻觉率超过 20% 视为不合格
DEFAULT_HALLUCINATION_THRESHOLD = 0.20
DEFAULT_FACT_COVERAGE_MIN = 0.60


def load_cases(path: Path) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    return cases


# ═══════════════════════════════════════════════════════════════════════
# 核心评测逻辑
# ═══════════════════════════════════════════════════════════════════════

def extract_numeric_claims(text: str) -> list[str]:
    """提取答案中所有数字声明（金额/百分比/年份/数量）"""
    patterns = [
        r'\d+(?:\.\d+)?\s*[万亿]?(?:美元|美|元|RMB|人民币)?',
        r'\d+(?:\.\d+)?%',
        r'[12]\d{3}年',
        r'\d+(?:\.\d+)?\s*[亿万千百]?(?:人|辆|台|家)',
    ]
    claims = []
    for pat in patterns:
        claims.extend(re.findall(pat, text))
    return list(set(claims))


def extract_key_entities(text: str) -> list[str]:
    """提取答案中的关键实体（英文缩写 + 中文专有名词）"""
    entities = []
    entities.extend(re.findall(r'\b[A-Z]{2,6}\b', text))
    entities.extend(re.findall(r'[\u4e00-\u9fff]{2,4}(?:机|器|芯|片|池|药|网|链|管|税|融|碳)', text))
    return list(set(entities))


def grounding_check(claims: list[str], sources: list[dict]) -> tuple[list[str], list[str]]:
    """
    核心：检查 LLM 答案中的声明能否在 sources 里溯源。

    返回：(可溯源的claim列表, 无法溯源的=幻觉)
    """
    source_text = " ".join(s["snippet"] for s in sources).lower()
    grounded, hallucinations = [], []
    for c in claims:
        if c.lower() in source_text:
            grounded.append(c)
        else:
            hallucinations.append(c)
    return grounded, hallucinations


def fact_coverage(answer: str, expected_facts: list[str]) -> float:
    """期望关键事实在答案中的出现比例"""
    if not expected_facts:
        return 1.0
    return sum(1 for f in expected_facts if f in answer) / len(expected_facts)


def quality_gate(row: dict, halluc_threshold: float, fact_min: float) -> tuple[bool, str]:
    """
    质量门禁：综合三个条件决定该 answer 是否可以通过。

    返回：(是否通过, 原因)
    """
    if row.get("_is_refuse_case"):
        return bool(row.get("refuse_correct")), "拒绝类问题: " + ("正确拒绝✅" if row["refuse_correct"] else "应拒绝但生成了回答❌")

    h_rate = row.get("hallucination_rate", 0)
    f_cov = row.get("fact_coverage", 1.0)

    # ① 幻觉率超标 → FAIL
    if h_rate > halluc_threshold:
        return False, f"幻觉率超标 ({h_rate:.0%} > {halluc_threshold:.0%})"
    # ② 事实覆盖率不足 → FAIL
    if f_cov < fact_min:
        return False, f"事实覆盖不足 ({f_cov:.0%} < {fact_min:.0%})"
    # ③ 完全没生成回答 → FAIL
    if row.get("answer_len", 0) < 10:
        return False, "回答为空或过短"
    return True, "通过✅"


def run_one_case(case: dict, kb_ids: list[int]) -> dict:
    """
    执行一条评测 case：
    ① RAG 检索 → sources
    ② LLM 生成回答（system prompt 强制绑定 sources）
    ③ 幻觉检测
    ④ 事实覆盖
    """
    from core.db.session import SessionLocal
    from core.services.rag import retrieve
    from core.integrations.llm import OpenAICompatibleProvider

    id_ = case["id"]
    question = case["question"]
    expected_facts = case.get("expected_facts", [])
    should_refuse = case.get("should_refuse", False)

    db = SessionLocal()
    try:
        result = retrieve(db, workspace_id=1, knowledge_base_ids=kb_ids, query=question, config={})
        sources = result.sources
        no_evidence = result.status.get("no_evidence", False)

        # 拒绝类问题
        if should_refuse:
            refuse_ok = bool(no_evidence or not sources)
            return {
                "id": id_, "question": question,
                "hallucination_rate": 0.0, "fact_coverage": 1.0,
                "refuse_correct": refuse_ok,
                "sources_count": 0, "answer_len": 0,
                "grounded_claims": 0, "total_claims": 0,
                "hallucinations": [], "grounded": [],
                "answer_preview": "",
                "_is_refuse_case": True,
            }

        # LLM 生成（system prompt 强制绑定 sources）
        provider = OpenAICompatibleProvider()
        source_text = "\n".join(f"- {s['title']}: {s['snippet']}" for s in sources)
        system_prompt = (
            "你是行业分析助手。请基于以下参考知识回答用户问题，"
            "只使用参考知识中的数据，不要编造。如果数据不足，如实说明。\n\n"
            f"[参考知识]\n{source_text}"
        )
        response = provider.chat([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ], temperature=0.3)
        answer = (response.content or "").strip()

        # 幻觉检测
        numeric = extract_numeric_claims(answer)
        entities = extract_key_entities(answer)
        all_claims = numeric + entities
        grounded, hallucinations = grounding_check(all_claims, sources)
        fc = fact_coverage(answer, expected_facts)

        return {
            "id": id_, "question": question,
            "hallucination_rate": round(len(hallucinations) / max(len(all_claims), 1), 4),
            "fact_coverage": round(fc, 4),
            "refuse_correct": 1.0,
            "sources_count": len(sources),
            "answer_len": len(answer),
            "grounded_claims": len(grounded),
            "total_claims": len(all_claims),
            "hallucinations": hallucinations[:5],
            "grounded": grounded[:5],
            "answer_preview": answer[:200],
            "_is_refuse_case": False,
        }
    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════
# 汇总 + 报告
# ═══════════════════════════════════════════════════════════════════════

def summarize(rows: list[dict], halluc_threshold: float, fact_min: float) -> dict:
    if not rows:
        return {}

    answer_rows = [r for r in rows if not r.get("_is_refuse_case")]
    refuse_rows = [r for r in rows if r.get("_is_refuse_case")]

    summary = {}
    if answer_rows:
        summary["avg_hallucination_rate"] = round(
            sum(r["hallucination_rate"] for r in answer_rows) / len(answer_rows), 4)
        summary["avg_fact_coverage"] = round(
            sum(r["fact_coverage"] for r in answer_rows) / len(answer_rows), 4)
        summary["avg_sources_count"] = round(
            sum(r["sources_count"] for r in answer_rows) / len(answer_rows), 1)
        summary["avg_answer_len"] = round(
            sum(r["answer_len"] for r in answer_rows) / len(answer_rows))
        summary["total_claims"] = sum(r["total_claims"] for r in answer_rows)
        summary["total_hallucinations"] = sum(len(r["hallucinations"]) for r in answer_rows)

    # 质量门禁通过率
    all_rows = rows
    passes = sum(1 for r in all_rows if quality_gate(r, halluc_threshold, fact_min)[0])
    summary["quality_gate_pass_rate"] = round(passes / len(all_rows), 4)
    summary["quality_gate_threshold"] = f"幻觉率≤{halluc_threshold:.0%}, 事实覆盖≥{fact_min:.0%}"

    if refuse_rows:
        summary["refuse_accuracy"] = round(
            sum(r["refuse_correct"] for r in refuse_rows) / len(refuse_rows), 4)
    return summary


def print_report(summary: dict, rows: list[dict], halluc_threshold: float, fact_min: float):
    print(f"\n{'='*60}")
    print(f"  回答质量评测 — {len(rows)} 条用例")
    print(f"  质量门禁: 幻觉率≤{halluc_threshold:.0%} | 事实覆盖≥{fact_min:.0%}")
    print(f"{'='*60}\n")

    print("📊 细项指标：")
    for key, label in [
        ("avg_hallucination_rate", "平均幻觉率"), ("avg_fact_coverage", "事实覆盖率"),
        ("refuse_accuracy", "拒绝准确率"), ("avg_answer_len", "平均回答长度(字)"),
    ]:
        if key in summary:
            val = summary[key]
            print(f"  {label:>14s}: {val:.2%}" if isinstance(val, float) and val <= 1
                  else f"  {label:>14s}: {val}")

    # ── 核心：质量门禁 ──
    pass_rate = summary.get("quality_gate_pass_rate", 0)
    print(f"\n{'═'*40}")
    print(f"  质量门禁通过率: {pass_rate:.0%}  ({int(pass_rate * len(rows))}/{len(rows)} 条通过)")
    if pass_rate >= 0.80:
        print(f"  判定: ✅ 系统可用")
    elif pass_rate >= 0.60:
        print(f"  判定: ⚠️  需优化（建议降低阈值或改进 system prompt）")
    else:
        print(f"  判定: ❌ 不建议上线（幻觉率过高）")
    print(f"{'═'*40}")

    print(f"\n📋 各用例详情：")
    for r in rows:
        passed, reason = quality_gate(r, halluc_threshold, fact_min)
        gate_icon = "✅" if passed else "❌"
        if r.get("_is_refuse_case"):
            print(f"  {gate_icon} [{r['id']:>15s}] {reason[:50]}")
        else:
            h = r.get("hallucination_rate", 0)
            f = r.get("fact_coverage", 0)
            print(f"  {gate_icon} [{r['id']:>15s}] 幻觉率={h:.0%} 事实覆盖={f:.0%} | {r['question'][:30]}")

    print(f"\n⚠️ 未通过门禁的 case：")
    failed = [(r, quality_gate(r, halluc_threshold, fact_min)[1]) for r in rows
              if not quality_gate(r, halluc_threshold, fact_min)[0]]
    if failed:
        for r, reason in failed:
            print(f"\n  ❌ [{r['id']}] Q: {r['question']}")
            print(f"     原因: {reason}")
            if r.get("hallucinations"):
                print(f"     幻觉声明: {r['hallucinations']}")
            if r.get("answer_preview"):
                print(f"     答案预览: {r['answer_preview'][:120]}")
    else:
        print(f"  🎉 全部通过！")


# ═══════════════════════════════════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description="回答质量评测（幻觉检测 + 质量门禁）")
    parser.add_argument("--cases", default="eval/rag_cases.jsonl")
    parser.add_argument("--mock", action="store_true", help="Mock模式")
    parser.add_argument("--real", action="store_true", help="真实模式")
    parser.add_argument("--kb-id", type=str, default="", help="知识库ID，逗号分隔")
    parser.add_argument("--threshold", type=float, default=DEFAULT_HALLUCINATION_THRESHOLD,
                        help=f"幻觉率上限（默认{DEFAULT_HALLUCINATION_THRESHOLD:.0%}）")
    parser.add_argument("--fact-min", type=float, default=DEFAULT_FACT_COVERAGE_MIN,
                        help=f"事实覆盖率下限（默认{DEFAULT_FACT_COVERAGE_MIN:.0%}）")
    parser.add_argument("--json", action="store_true", help="输出纯JSON")
    args = parser.parse_args()

    cases = load_cases(Path(args.cases))
    if not cases:
        print("错误：评测用例为空", file=sys.stderr)
        return 1

    threshold = args.threshold
    fact_min = args.fact_min

    if args.real:
        if not args.kb_id:
            print("错误：--real 模式必须指定 --kb-id", file=sys.stderr)
            return 1
        kb_ids = [int(x.strip()) for x in args.kb_id.split(",") if x.strip()]
        rows = []
        for case in cases:
            row = run_one_case(case, kb_ids)
            rows.append(row)
            h = row.get("hallucination_rate", 0)
            passed, reason = quality_gate(row, threshold, fact_min)
            gate = "✅" if passed else "❌"
            print(f"  {gate} [{row['id']}] 幻觉率={h:.0%} | {reason[:50]}", flush=True)
    else:
        print("Mock 模式：仅统计用例结构")
        rows = [
            {"id": c["id"], "hallucination_rate": 0.0, "fact_coverage": 1.0 if c.get("expected_facts") else 0.0,
             "refuse_correct": 1.0, "total_claims": 0, "sources_count": 0, "answer_len": 0,
             "hallucinations": [], "grounded": [], "_is_refuse_case": c.get("should_refuse", False)}
            for c in cases
        ]

    summary = summarize(rows, threshold, fact_min)
    if args.json:
        print(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2))
    else:
        print_report(summary, rows, threshold, fact_min)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
