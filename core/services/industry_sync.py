"""
行业数据 → 知识库同步模块。

将 industry_data.py 中的结构化数据（行业概览、市场规模、价值链、技术路线图、
政策法规、企业数据库、行业新闻）自动转换为 Markdown 文档，导入知识库。

用途：
1. 首次部署时填充知识库（替代硬编码字典查询）
2. 数据更新时通过知识库上传流程（支持审核和版本回滚）
3. 支持增量同步（只更新变化的文档）
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from core.services.industry_data import (
    COMPANY_DATABASE,
    INDUSTRY_NEWS,
    INDUSTRY_OVERVIEW,
    INDUSTRIES,
    MARKET_SIZING,
    REGULATORY_DATA,
    TECH_ROADMAPS,
    VALUE_CHAINS,
)


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _upsert_document(
    db: Session,
    *,
    kb_id: int,
    filename: str,
    text: str,
    user_id: int | None = None,
) -> KnowledgeDocument:
    """创建或更新知识库文档（基于文件名 + 内容哈希去重）。"""
    digest = _content_hash(text)
    existing = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.knowledge_base_id == kb_id,
            KnowledgeDocument.filename == filename,
        )
        .first()
    )
    if existing:
        if getattr(existing, "digest", None) == digest:
            return existing  # 内容无变化，跳过
        existing.digest = digest
        existing.size_bytes = len(text.encode("utf-8"))
        existing.updated_at = datetime.utcnow()
        # 删除旧 chunks 重新分块
        db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == existing.id).delete()
    else:
        existing = KnowledgeDocument(
            knowledge_base_id=kb_id,
            filename=filename,
            size_bytes=len(text.encode("utf-8")),
            digest=digest,
            created_by=user_id,
        )
        db.add(existing)
        db.flush()

    # 简单分块（每 1000 字符一个 chunk）
    chunks = [text[i : i + 1000] for i in range(0, len(text), 1000)]
    for idx, chunk_text in enumerate(chunks):
        db.add(
            KnowledgeChunk(
                document_id=existing.id,
                chunk_index=idx,
                content=chunk_text.strip(),
            )
        )
    db.commit()
    return existing


def _format_overview(name: str, data: dict[str, Any]) -> str:
    lines = [
        f"# {name}行业全景概览",
        f"",
        f"- **市场规模**: {data.get('市场规模', 'N/A')}",
        f"- **增速**: {data.get('增速', 'N/A')}",
        f"- **中国占比/渗透率**: {data.get('中国占比', data.get('中国渗透率', data.get('全球渗透率', 'N/A')))}",
        f"- **生命周期**: {data.get('生命周期', 'N/A')}",
        f"",
        f"## 核心驱动因素",
    ]
    for d in data.get("核心驱动", []):
        lines.append(f"- {d}")
    lines.append(f"\n## 核心制约因素")
    for c in data.get("核心制约", []):
        lines.append(f"- {c}")
    return "\n".join(lines)


def _format_market(name: str, data: dict[str, Any]) -> str:
    lines = [
        f"# {name}行业市场规模",
        f"",
        f"- **总规模**: {data.get('market_size', 'N/A')} {data.get('unit', '')}",
        f"- **同比增长**: {data.get('yoy_growth', 'N/A')}%",
        f"- **数据来源**: {data.get('source', '综合估算')}",
        f"",
        f"## 细分市场",
    ]
    for seg, val in data.get("segments", {}).items():
        lines.append(f"- {seg}: {val} {data.get('unit', '')}")
    lines.append(f"\n## 关键驱动")
    for d in data.get("key_drivers", []):
        lines.append(f"- {d}")
    return "\n".join(lines)


def _format_value_chain(name: str, data: dict[str, Any]) -> str:
    lines = [f"# {name}行业价值链分析", f""]
    for section_key, section_label in [
        ("upstream", "上游"),
        ("midstream", "中游"),
        ("downstream", "下游"),
    ]:
        items = data.get(section_key, [])
        if items:
            lines.append(f"## {section_label}")
            for item in items:
                if isinstance(item, dict):
                    lines.append(
                        f"- **{item.get('环节', 'N/A')}** - 利润占比: {item.get('利润占比', 'N/A')} | 代表企业: {item.get('代表企业', 'N/A')}"
                    )
    lines.append(f"\n## 利润池分布")
    lines.append(data.get("profit_pool", "暂无数据"))
    lines.append(f"\n## 瓶颈环节")
    lines.append(data.get("bottlenecks", "暂无数据"))
    return "\n".join(lines)


def _format_tech_roadmap(name: str, data: dict[str, Any]) -> str:
    lines = [f"# {name}行业技术路线图", f""]
    for key, label in [
        ("short_term", "短期 (1-2年)"),
        ("medium_term", "中期 (3-5年)"),
        ("long_term", "长期 (5-10年)"),
    ]:
        items = data.get(key, [])
        if items:
            lines.append(f"## {label}")
            for item in items:
                lines.append(f"- {item}")
    lines.append(f"\n## 颠覆性技术")
    for d in data.get("key_disruptions", []):
        lines.append(f"- {d}")
    lines.append(f"\n## 投资启示")
    lines.append(data.get("investment", "暂无"))
    return "\n".join(lines)


def _format_news(name: str, items: list[dict]) -> str:
    lines = [f"# {name}行业最新动态", f""]
    for n in items:
        lines.append(f"- **[{n.get('time', '')}]** {n.get('title', '')} (来源: {n.get('source', '')})")
    return "\n".join(lines)


def _format_regulatory(name: str, items: list[dict]) -> str:
    lines = [f"# {name}行业政策法规", f""]
    for p in items:
        lines.append(f"- **{p.get('政策', 'N/A')}** ({p.get('地区', '')}): {p.get('内容', '')} — 影响: {p.get('影响', '')}")
    return "\n".join(lines)


def _format_company(name: str, data: dict[str, Any]) -> str:
    lines = [
        f"# {name}",
        f"",
        f"- **全称**: {data.get('full_name', name)}",
        f"- **成立**: {data.get('founded', 'N/A')}",
        f"- **总部**: {data.get('headquarters', 'N/A')}",
        f"- **CEO**: {data.get('ceo', 'N/A')}",
        f"- **行业**: {data.get('industry', 'N/A')}",
        f"- **主营业务**: {', '.join(data.get('main_business', []))}",
        f"- **营收(2025)**: {data.get('revenue_2025', 'N/A')}",
        f"- **员工**: {data.get('employees', 'N/A')}",
        f"- **研发投入**: {data.get('rd_spending', 'N/A')}",
        f"- **市场地位**: {data.get('market_position', 'N/A')}",
        f"- **上市**: {data.get('listing', 'N/A')}",
        f"- **主要竞争对手**: {', '.join(data.get('key_competitors', []))}",
        f"- **近期亮点**: {', '.join(data.get('recent_highlights', []))}",
    ]
    return "\n".join(lines)


def sync_industry_data_to_knowledge_base(
    db: Session,
    *,
    knowledge_base_id: int,
    user_id: int | None = None,
    industries: list[str] | None = None,
) -> dict:
    """
    将行业数据中心的结构化数据同步到指定知识库。

    Args:
        db: 数据库会话
        knowledge_base_id: 目标知识库 ID
        user_id: 操作者用户 ID
        industries: 要同步的行业列表，默认全部

    Returns:
        {"synced": 文档数, "skipped": 跳过数, "errors": 错误数}
    """
    target_industries = industries or list(INDUSTRIES.keys())
    synced, skipped, errors = 0, 0, 0

    for name in target_industries:
        if name not in INDUSTRIES:
            continue
        try:
            # 行业概览
            if name in INDUSTRY_OVERVIEW:
                text = _format_overview(name, INDUSTRY_OVERVIEW[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_overview.md", text=text, user_id=user_id)
                synced += 1

            # 市场规模
            if name in MARKET_SIZING:
                text = _format_market(name, MARKET_SIZING[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_market.md", text=text, user_id=user_id)
                synced += 1

            # 价值链
            if name in VALUE_CHAINS:
                text = _format_value_chain(name, VALUE_CHAINS[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_value_chain.md", text=text, user_id=user_id)
                synced += 1

            # 技术路线图
            if name in TECH_ROADMAPS:
                text = _format_tech_roadmap(name, TECH_ROADMAPS[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_tech_roadmap.md", text=text, user_id=user_id)
                synced += 1

            # 行业新闻
            if name in INDUSTRY_NEWS:
                text = _format_news(name, INDUSTRY_NEWS[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_news.md", text=text, user_id=user_id)
                synced += 1

            # 政策法规
            if name in REGULATORY_DATA:
                text = _format_regulatory(name, REGULATORY_DATA[name])
                _upsert_document(db, kb_id=knowledge_base_id, filename=f"{name}_regulatory.md", text=text, user_id=user_id)
                synced += 1

        except Exception:
            errors += 1
            continue

    # 企业数据库（全局同步一次）
    for company_name, data in COMPANY_DATABASE.items():
        try:
            text = _format_company(company_name, data)
            _upsert_document(db, kb_id=knowledge_base_id, filename=f"company_{company_name}.md", text=text, user_id=user_id)
            synced += 1
        except Exception:
            errors += 1

    return {"synced": synced, "skipped": skipped, "errors": errors}
