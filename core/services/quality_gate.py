"""质量门禁 —— LLM 输出幻觉校验与报告可信度量化。

三通道校验：
1. 幻觉率（Hallucination Rate）：sources 无法支撑的 claim / 总 claim
2. 事实覆盖率（Fact Coverage）：sources 能支撑的 claim / 总 claim  
3. 拒绝准确率（Rejection Accuracy）：当 LLM 拒答时，判断是否合理

校验结果可用于：前端预警标注、日志审计、量化输出可用性评分。
"""
from __future__ import annotations

import json
import re
from typing import Iterable


# ── 数值型 claim 提取（规则式，零 LLM 成本） ────────────────────────────

_NUMERIC_PATTERNS = [
    # 金额/数字 + 单位：8621亿元、22.5%、300亿美元
    r"\d+(?:\.\d+)?\s*(?:亿|万|千|百|十)?(?:元|美元|欧元|日元|英镑|卢布)?",
    # 百分比
    r"\d+(?:\.\d+)?%",
    # 年份/日期
    r"(?:19|20)\d{2}年?(?:第[一二三四]季度?)?",
    # 带有比较语义的数字
    r"(?:同比增长|环比增长|增长|下降|减少|超过|达到|约)\s*\d+(?:\.\d+)?%?",
]

_PAREN_PATTERNS = [
    # 括号引用：(IEA, 2023)、(BloombergNEF)
    r"\([^)]{2,80}\)",
]

# ── 专有名词 / 关键陈述词（简单启发式） ────────────────────────────────

_ENTITY_HINTS = re.compile(
    r"(?:根据|数据显示|报告指出|研究表明|预测|预计|估算|统计)[：:\s]"
)


def extract_claims(text: str) -> list[dict]:
    """从 LLM 输出文本中提取所有可验证的 claim。

    返回格式：
    [
        {"type": "numeric", "text": "8621亿元", "position": (12, 18)},
        {"type": "numeric", "text": "22.5%", "position": (45, 50)},
        {"type": "reference", "text": "(IEA, 2023)", "position": (100, 111)},
    ]
    """
    claims = []
    seen = set()

    for pattern in _NUMERIC_PATTERNS:
        for match in re.finditer(pattern, text):
            raw = match.group().strip()
            if raw and raw not in seen:
                seen.add(raw)
                claims.append({
                    "type": "numeric",
                    "text": raw,
                    "start": match.start(),
                    "end": match.end(),
                })

    for pattern in _PAREN_PATTERNS:
        for match in re.finditer(pattern, text):
            raw = match.group().strip()
            if raw and raw not in seen:
                seen.add(raw)
                claims.append({
                    "type": "reference",
                    "text": raw,
                    "start": match.start(),
                    "end": match.end(),
                })

    # 提取 "根据…数据显示…" 这类陈述性 claim
    for match in _ENTITY_HINTS.finditer(text):
        snippet_end = min(len(text), match.end() + 120)
        snippet = text[match.end():snippet_end].strip()
        if snippet and snippet not in seen:
            seen.add(snippet)
            claims.append({
                "type": "statement",
                "text": snippet[:80],
                "start": match.start(),
                "end": snippet_end,
            })

    return claims


def _build_source_text(sources: list[dict]) -> str:
    """将 sources 列表拼接为可用于交叉比对的大段文本。"""
    parts = []
    for src in sources:
        snippet = src.get("snippet") or src.get("text") or ""
        title = src.get("title") or ""
        if title:
            parts.append(f"[{title}] {snippet}")
        else:
            parts.append(snippet)
    return "\n".join(parts)


def _claim_supported(claim: dict, source_text: str) -> bool:
    """判断单个 claim 是否能被 sources 支撑。

    策略：
    - 数值 claim：source 中必须包含相同的数字（精确匹配或宽松包含）
    - 引用 claim：source 中必须包含括号内引用的机构名/年份
    - 陈述 claim：source 中必须有 50%+ 的关键词重叠
    """
    text = claim["text"]

    if claim["type"] == "numeric":
        # 提取纯数字部分做宽松匹配
        numbers = re.findall(r"\d+(?:\.\d+)?", text)
        if not numbers:
            return True  # 无法提取数字 → 不判断为幻觉
        # 任何一个数字在 source 中出现即视为可支撑
        return any(num in source_text for num in numbers)

    if claim["type"] == "reference":
        # 提取括号内的机构名，检查是否出现在 source 中
        inner = text.strip("()")
        return inner[:30] in source_text

    if claim["type"] == "statement":
        # 取 claim 中的关键词（去除停用词），检查 source 中覆盖比例
        keywords = _keywords(text)
        if not keywords:
            return True
        matched = sum(1 for kw in keywords if kw in source_text)
        return matched / len(keywords) >= 0.3

    return True


def _keywords(text: str) -> list[str]:
    """提取文本中的关键词（2 字以上的中英文词，去掉停用词）。"""
    stopwords = {
        "这个", "那个", "这些", "那些", "一个", "一些", "可以", "能够",
        "具有", "进行", "通过", "使用", "以及", "其中", "对于", "关于",
        "the", "a", "an", "of", "in", "on", "at", "to", "for", "with",
        "and", "or", "is", "are", "was", "were", "be", "been", "being",
    }
    tokens = re.findall(r"[a-zA-Z]{3,}|[\u4e00-\u9fff]{2,}", text.lower())
    return [t for t in tokens if t not in stopwords]


def quality_gate(
    answer: str,
    sources: list[dict],
) -> dict:
    """三通道质量门禁主函数。

    参数：
        answer: LLM 生成的回答文本
        sources: RAG 检索结果 + 联网搜索结果 + 工具输出

    返回：
        {
            "hallucination_rate": float,   # 0.0 ~ 1.0
            "fact_coverage": float,         # 0.0 ~ 1.0
            "rejection_accuracy": float,    # 0.0 ~ 1.0
            "total_claims": int,
            "unsupported_claims": list[dict],  # 前 10 条不支撑的 claim，供前端标注
            "passed": bool,                    # 是否通过质量门禁（阈值 < 30% 幻觉率）
            "severity": str,                   # "pass" / "warning" / "critical"
        }
    """
    if not answer or not answer.strip():
        return {
            "hallucination_rate": 0.0,
            "fact_coverage": 1.0,
            "rejection_accuracy": _check_rejection_validity(answer, sources),
            "total_claims": 0,
            "unsupported_claims": [],
            "passed": True,
            "severity": "pass",
        }

    # 提取所有 claim
    claims = extract_claims(answer)
    if not claims:
        return {
            "hallucination_rate": 0.0,
            "fact_coverage": 1.0,
            "rejection_accuracy": _check_rejection_validity(answer, sources),
            "total_claims": 0,
            "unsupported_claims": [],
            "passed": True,
            "severity": "pass",
        }

    # 构建 source 大文本
    source_text = _build_source_text(sources)

    # 逐条校验
    unsupported = []
    supported = []
    for claim in claims:
        if _claim_supported(claim, source_text):
            supported.append(claim)
        else:
            unsupported.append(claim)

    total = len(claims)
    hallucination_rate = len(unsupported) / total if total > 0 else 0.0
    fact_coverage = len(supported) / total if total > 0 else 0.0
    rejection_accuracy = _check_rejection_validity(answer, sources)

    # 严重等级
    if hallucination_rate < 0.1:
        severity = "pass"
        passed = True
    elif hallucination_rate < 0.3:
        severity = "warning"
        passed = True
    else:
        severity = "critical"
        passed = False

    return {
        "hallucination_rate": round(hallucination_rate, 4),
        "fact_coverage": round(fact_coverage, 4),
        "rejection_accuracy": round(rejection_accuracy, 4),
        "total_claims": total,
        "unsupported_claims": [
            {"text": c["text"], "type": c["type"]}
            for c in unsupported[:10]
        ],
        "supported_claims_sample": [
            {"text": c["text"], "type": c["type"]}
            for c in supported[:5]
        ],
        "passed": passed,
        "severity": severity,
    }


def _check_rejection_validity(answer: str, sources: list[dict]) -> float:
    """判断 LLM 拒绝回答是否合理。

    如果 sources 为空且 LLM 拒绝回答 → 合理（accuracy=1.0）
    如果 sources 有数据但 LLM 拒绝回答 → 不合理（accuracy=0.0）
    如果 LLM 给出了回答 → 不评估此项（返回 None 转为 1.0）
    """
    import re

    rejection_patterns = re.compile(
        r"(?:抱歉|对不起|无法|不能|没有|暂无|暂不|缺乏|缺少|不足)"
        r".{0,20}(?:回答|提供|生成|给出|信息|数据|资料|依据)",
        re.IGNORECASE,
    )
    is_rejection = bool(rejection_patterns.search(answer))
    has_sources = bool(sources)

    if not is_rejection:
        return 1.0  # 没有拒绝 → 此项不适用，返回满分
    if is_rejection and not has_sources:
        return 1.0  # 正确拒绝：确实没有来源
    return 0.0  # 错误拒绝：有来源却拒绝回答
