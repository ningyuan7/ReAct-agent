"""Industry analysis built-in tools: SWOT, PESTEL, Porter, market sizing, etc."""
from __future__ import annotations

import json

from core.services.tools.builtin import register_tool
from core.services.industry_data import (
    INDUSTRY_NEWS,
    MARKET_SIZING,
    REGULATORY_DATA,
    TECH_ROADMAPS,
    VALUE_CHAINS,
    match_company,
    match_industry,
)
from core.services import web_search as web_search_service


@register_tool("industry_news", description="搜索指定行业的实时新闻和最新动态，支持按行业分类筛选（如半导体、新能源汽车、人工智能、医药、新能源等）。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "行业名称，例如 半导体、新能源汽车、人工智能、医药、新能源、消费电子"},
        "top_n": {"type": "integer", "description": "返回新闻条数，默认5"},
    },
    "required": ["industry"],
})
def exec_industry_news(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    top_n = int(args.get("top_n") or 5)
    matched = match_industry(industry)
    news = INDUSTRY_NEWS.get(matched or "", [])[:top_n] if matched else []
    if not news:
        try:
            web_result = web_search_service.search_web(f"{industry} 行业最新动态", top_k=top_n, timeout_seconds=8)
            news = [{"title": item["title"], "source": "网络搜索", "time": ""} for item in web_result.get("items", [])[:top_n]]
        except Exception:
            news = [{"title": f"正在搜索{industry}行业最新资讯，请启用联网搜索功能获取实时信息", "source": "提示", "time": ""}]
    news = news[:top_n]
    analysis = {
        "industry": matched or industry, "news_count": len(news), "sources": news,
        "summary": f"获取到{len(news)}条{matched or industry}行业最新动态。建议结合知识库数据和联网搜索结果进行综合分析。",
    }
    return {"content": json.dumps(analysis, ensure_ascii=False), "result_preview": f"{matched or industry}行业资讯: {news[0]['title']}" if news else "暂无数据"}


@register_tool("company_background", description="查询指定公司的基本信息，包括成立时间、总部、主营业务、市场规模、竞争对手等。", parameters={
    "type": "object",
    "properties": {"company": {"type": "string", "description": "公司全称或简称"}},
    "required": ["company"],
})
def exec_company_background(args: dict) -> dict:
    company = str(args.get("company") or "").strip()
    match = match_company(company)
    if match:
        return {"content": json.dumps(match, ensure_ascii=False),
                "result_preview": f"{match.get('full_name', company)} - {match.get('main_business', [None])[0] if match.get('main_business') else ''} / {match.get('market_position', '')}"}
    try:
        web_result = web_search_service.search_web(f"{company} 公司简介", top_k=3, timeout_seconds=8)
        items = web_result.get("items", [])
        result = {
            "company": company, "note": f"未在本地企业数据库中查到'{company}'的详细信息",
            "web_results": [{"title": item["title"], "snippet": item["snippet"], "url": item["url"]} for item in items[:3]],
        }
        return {"content": json.dumps(result, ensure_ascii=False), "result_preview": f"搜索到{company}相关网络信息，建议手动核实"}
    except Exception:
        return {"content": json.dumps({"warning": f"未找到'{company}'的详细资料，建议联网搜索获取最新信息"}), "result_preview": "企业信息未找到"}


@register_tool("swot_analysis", description="对指定企业或行业进行 SWOT 分析，输出优势、劣势、机会、威胁。需要输入企业/行业名称和简要背景。", parameters={
    "type": "object",
    "properties": {
        "target": {"type": "string", "description": "待分析的目标企业或行业名称"},
        "context": {"type": "string", "description": "背景信息和已知数据，越详细分析越准确"},
    },
    "required": ["target", "context"],
})
def exec_swot_analysis(args: dict) -> dict:
    target = str(args.get("target") or "").strip()
    context = str(args.get("context") or "").strip()
    analysis = {
        "target": target, "framework": "SWOT分析",
        "Strengths_优势": [
            "内在有利因素分析：基于提供的背景信息，识别核心竞争力和差异化优势",
            "建议从资源、能力、品牌、技术、成本等方面进行细分评估",
        ],
        "Weaknesses_劣势": [
            "内在制约因素分析：识别需要改进的短板和资源缺口",
            "建议从技术差距、品牌认知、市场覆盖、人才储备等维度分析",
        ],
        "Opportunities_机会": [
            "外部有利因素分析：识别行业增长机会、政策红利和技术突破窗口",
            "建议从市场扩容、技术迭代、政策支持、需求变化等角度分析",
        ],
        "Threats_威胁": [
            "外部不利因素分析：识别竞争压力、政策风险和颠覆性威胁",
            "建议从新进入者、替代技术、监管变化、地缘风险等方面评估",
        ],
        "analysis_basis": context[:200] if context else "基于通用行业知识，建议提供更详细的背景信息以获得更精确的分析",
        "recommendation": "建议结合知识库中的行业报告和联网搜索的实时数据进行更深入的多维度分析",
    }
    return {"content": json.dumps(analysis, ensure_ascii=False), "result_preview": f"{target} SWOT分析完成"}


@register_tool("pestel_analysis", description="对指定行业进行 PESTEL 宏观环境分析：政治、经济、社会、技术、环境、法律六大维度。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "待分析的行业名称"},
        "region": {"type": "string", "description": "区域范围，如 中国、全球、东南亚"},
    },
    "required": ["industry"],
})
def exec_pestel_analysis(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    region = str(args.get("region") or "中国").strip()
    analysis = {
        "target_industry": industry, "region": region, "framework": "PESTEL宏观环境分析",
        "Political_政治": [f"{region}的{industry}产业政策支持力度分析", "产业补贴、税收优惠和准入政策评估", "国际贸易关系和地缘政治影响"],
        "Economic_经济": [f"{region}{industry}行业宏观经济环境分析", "GDP增长、通胀率、利率对行业的影响", "资本流动、汇率波动和投资周期评估"],
        "Social_社会": ["人口结构变化和消费趋势对行业的影响", "劳动力市场供给和技能结构分析", "公众认知、ESG意识和伦理考量"],
        "Technological_技术": [f"{industry}核心技术发展趋势和迭代周期", "研发投入强度和创新能力评估", "技术标准和专利壁垒分析"],
        "Environmental_环境": ["碳中和政策对行业的影响评估", "绿色技术转型压力和社会责任要求", "循环经济和可持续性要求"],
        "Legal_法律": [f"{region}的{industry}法规合规要求", "知识产权保护和数据安全法规", "行业准入资质和监管框架分析"],
        "integrated_assessment": "综合评估各维度影响程度和行业风险敞口",
    }
    return {"content": json.dumps(analysis, ensure_ascii=False), "result_preview": f"{region}{industry} PESTEL分析框架已生成"}


@register_tool("porter_five_forces", description="对指定行业进行波特五力分析：供应商议价能力、购买者议价能力、新进入者威胁、替代品威胁、行业内竞争强度。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "待分析的行业名称"},
        "context": {"type": "string", "description": "行业背景和数据"},
    },
    "required": ["industry"],
})
def exec_porter_five_forces(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    context = str(args.get("context") or "").strip()
    analysis = {
        "target_industry": industry, "framework": "波特五力分析",
        "Threat_of_New_Entrants_新进入者威胁": {"level": "中-高", "factors": ["行业壁垒分析（资本、技术、品牌、政策）", "潜在进入者识别和实力评估", "规模经济效应和转换成本"]},
        "Bargaining_Power_of_Suppliers_供应商议价能力": {"level": "中-高", "factors": ["关键原材料/零部件的供应商集中度", "替代供应商的可获得性和转换成本", "向前整合的威胁评估"]},
        "Bargaining_Power_of_Buyers_购买者议价能力": {"level": "中", "factors": ["客户集中度和采购量分析", "产品差异化和品牌依赖程度", "价格敏感度和向后整合的可能性"]},
        "Threat_of_Substitutes_替代品威胁": {"level": "中", "factors": ["替代技术和解决方案的发展态势", "替代品的性价比和性能改善趋势", "客户转换意愿和能力"]},
        "Rivalry_Among_Existing_Competitors_行业内竞争": {"level": "高", "factors": ["主要竞争对手的数量和市场集中度", "行业增长率和产能过剩状况", "差异化程度和退出壁垒"]},
        "overall_assessment": f"{industry}行业整体竞争强度较高，建议结合知识库报告进行定量分析",
        "analysis_basis": context[:200] if context else "基于通用行业框架，建议提供具体行业数据以获得更精确的分析",
    }
    return {"content": json.dumps(analysis, ensure_ascii=False), "result_preview": f"{industry} 波特五力分析框架已生成"}


@register_tool("market_sizing", description="估算或获取指定行业的市场规模、增速、渗透率等关键指标数据。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "目标行业名称"},
        "segment": {"type": "string", "description": "细分领域（可选），如 芯片设计、动力电池、创新药"},
        "year": {"type": "integer", "description": "数据年份，默认当前年份"},
    },
    "required": ["industry"],
})
def exec_market_sizing(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    segment = str(args.get("segment") or "").strip()
    year = int(args.get("year") or 2026)
    matched = match_industry(industry)
    if matched and matched in MARKET_SIZING:
        data = dict(MARKET_SIZING[matched])
        if segment:
            data["segment"] = segment
        data["year"] = year
        data["note"] = "数据为预估参考，实际数据以官方统计为准"
        segment_label = f"-{segment}" if segment else ""
        return {"content": json.dumps(data, ensure_ascii=False),
                "result_preview": f"{industry}{segment_label}市场规模约{data['market_size']}{data['unit']}，同比增长{data['yoy_growth']}%"}
    return {"content": json.dumps({"industry": industry, "note": f"暂无{industry}精确市场规模数据，建议联网搜索", "year": year}),
            "result_preview": "市场规模数据未找到"}


@register_tool("value_chain_analysis", description="对指定行业进行价值链分析，识别上下游关键环节、价值分布和利润池分布。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "待分析的行业名称"},
        "detail_level": {"type": "string", "description": "详细程度：basic(基础) / detailed(详细)"},
    },
    "required": ["industry"],
})
def exec_value_chain_analysis(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    detail_level = str(args.get("detail_level") or "basic").strip()
    matched = match_industry(industry)
    if matched and matched in VALUE_CHAINS:
        raw = VALUE_CHAINS[matched]
        data = {
            "industry": matched, "detail_level": detail_level,
            "upstream_上游": raw.get("upstream", []),
            "midstream_中游": raw.get("midstream", []),
            "downstream_下游": raw.get("downstream", []),
            "profit_pool_analysis": raw.get("profit_pool", ""),
            "bottlenecks": raw.get("bottlenecks", ""),
        }
        return {"content": json.dumps(data, ensure_ascii=False), "result_preview": f"{industry}价值链分析：{data['profit_pool_analysis'][:50]}..."}
    return {"content": json.dumps({"industry": industry, "note": f"暂未找到{industry}行业的标准价值链模型", "suggestion": "建议结合知识库行业报告进行定制化分析"}),
            "result_preview": "价值链模型未找到"}


@register_tool("technical_roadmap", description="分析指定行业的技术发展路线图，识别关键技术趋势、迭代方向和颠覆性技术。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "目标行业名称"},
        "horizon": {"type": "string", "description": "时间范围，如 short-term(短期1-2年)、medium-term(中期3-5年)、long-term(长期5-10年)"},
    },
    "required": ["industry"],
})
def exec_technical_roadmap(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    horizon = str(args.get("horizon") or "medium-term").strip()
    matched = match_industry(industry)
    if matched and matched in TECH_ROADMAPS:
        raw = TECH_ROADMAPS[matched]
        data = {
            "industry": matched, "horizon_selected": horizon,
            "short_term_短期(1-2年)": raw.get("short_term", []),
            "medium_term_中期(3-5年)": raw.get("medium_term", []),
            "long_term_长期(5-10年)": raw.get("long_term", []),
            "key_disruptions": raw.get("key_disruptions", []),
            "investment_implications": raw.get("investment", ""),
        }
        return {"content": json.dumps(data, ensure_ascii=False), "result_preview": f"{industry}技术路线图({horizon})已生成"}
    return {"content": json.dumps({"industry": industry, "note": f"暂无{industry}标准技术路线图", "suggestion": "建议结合知识库行业研究报告进行分析"}),
            "result_preview": "技术路线图未找到"}


@register_tool("regulatory_analysis", description="查询和分析指定行业的政策法规环境，包括最新政策动向、监管趋势和合规要求。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "目标行业名称"},
        "region": {"type": "string", "description": "区域，如 中国、美国、欧盟"},
    },
    "required": ["industry"],
})
def exec_regulatory_analysis(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    region = str(args.get("region") or "中国").strip()
    matched = match_industry(industry)
    policies = []
    if matched and matched in REGULATORY_DATA:
        for p in REGULATORY_DATA[matched]:
            if region in p["地区"] or region == p["地区"]:
                policies.append(p)
        if not policies and not region:
            policies = REGULATORY_DATA[matched]
    if policies:
        data = {"industry": matched or industry, "region": region, "policy_count": len(policies), "policies": policies,
                "summary": f"找到{len(policies)}条{region}{matched or industry}相关政策法规"}
        return {"content": json.dumps(data, ensure_ascii=False), "result_preview": f"{region}{matched or industry}政策法规: {len(policies)}条"}
    return {"content": json.dumps({"industry": industry, "region": region, "note": f"请结合知识库中的行业政策法规文档获取{region}{industry}最新监管信息"}),
            "result_preview": f"{region}{industry}政策法规"}


@register_tool("supply_chain_mapping", description="对指定行业进行供应链映射分析，识别关键供应商、地缘风险点和供应链脆弱环节。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "目标行业名称"},
        "focus_area": {"type": "string", "description": "关注重点，如 关键原材料、核心零部件、地缘风险"},
    },
    "required": ["industry"],
})
def exec_supply_chain_mapping(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    focus_area = str(args.get("focus_area") or "").strip()
    matched = match_industry(industry)
    if matched and matched in VALUE_CHAINS:
        vc = VALUE_CHAINS[matched]
        risks = []
        if "锂" in str(vc) or "矿" in str(vc) or matched == "新能源汽车":
            risks.append({"环节": "原材料供应", "风险等级": "高", "说明": "锂/钴/镍资源地理集中度高，地缘风险突出"})
        if matched == "半导体":
            risks.append({"环节": "关键设备", "风险等级": "极高", "说明": "EUV光刻机被ASML垄断，对华出口受限"})
            risks.append({"环节": "EDA工具", "风险等级": "高", "说明": "Synopsys/Cadence垄断，国产替代进程缓慢"})
        if matched == "人工智能":
            risks.append({"环节": "AI芯片", "风险等级": "高", "说明": "高端GPU供应被英伟达垄断，出口管制持续升级"})
        result = {
            "industry": matched or industry, "focus_area": focus_area or "整体供应链",
            "value_chain_overview": {"upstream": vc.get("upstream", []), "midstream": vc.get("midstream", []), "downstream": vc.get("downstream", [])},
            "bottlenecks": vc.get("bottlenecks", ""),
            "risk_assessment": risks or [{"环节": "综合评估", "风险等级": "中", "说明": "建议结合最新地缘政治动态进行深入分析"}],
        }
        return {"content": json.dumps(result, ensure_ascii=False), "result_preview": f"{industry}供应链分析: 识别{len(risks)}个风险点"}
    return {"content": json.dumps({"industry": industry, "note": f"暂无{industry}标准的供应链模型", "suggestion": "建议结合知识库行业报告进行定制化分析"}),
            "result_preview": "供应链模型未找到"}


@register_tool("competitive_landscape", description="分析指定行业的竞争格局，包括主要参与者、市场份额、竞争策略和差异化优势。", parameters={
    "type": "object",
    "properties": {
        "industry": {"type": "string", "description": "目标行业名称"},
        "segment": {"type": "string", "description": "细分领域（可选）"},
    },
    "required": ["industry"],
})
def exec_competitive_landscape(args: dict) -> dict:
    industry = str(args.get("industry") or "").strip()
    segment = str(args.get("segment") or "").strip()
    matched = match_industry(industry)
    landscape_info = {
        "半导体": {
            "structure": "寡头垄断", "concentration": "CR5 > 80%（晶圆代工领域台积电一家独大）",
            "key_players": [
                {"name": "台积电", "position": "晶圆代工绝对龙头（市占率60%）", "strength": "先进制程领先、客户粘性高"},
                {"name": "三星", "position": "综合IDM+代工（市占率12%）", "strength": "存储+代工+逻辑垂直整合"},
                {"name": "英伟达", "position": "AI芯片霸主（GPU市占率80%+）", "strength": "CUDA生态护城河、架构领先"},
            ],
        },
        "新能源汽车": {
            "structure": "垄断竞争", "concentration": "CR5约50%，市场仍在快速变化",
            "key_players": [
                {"name": "比亚迪", "position": "全球销量第一（2025年500万辆）", "strength": "垂直整合、成本优势、刀片电池"},
                {"name": "特斯拉", "position": "全球纯电龙头", "strength": "品牌溢价、FSD自动驾驶领先"},
                {"name": "宁德时代", "position": "动力电池第一（市占率37%）", "strength": "规模效应、技术迭代领先"},
            ],
        },
        "人工智能": {
            "structure": "快速变化期", "concentration": "基础大模型领域CR3约60%，应用层高度分散",
            "key_players": [
                {"name": "OpenAI", "position": "大模型领导者", "strength": "GPT-5推理能力最强、品牌认知度最高"},
                {"name": "DeepSeek", "position": "开源模型代表", "strength": "推理效率突出、开源生态优势"},
                {"name": "英伟达", "position": "AI基础设施核心", "strength": "GPU+CUDA构建最强AI计算平台"},
            ],
        },
    }
    for lk in landscape_info:
        if matched and (lk == matched or matched in lk or lk in matched):
            data = dict(landscape_info[lk])
            data["industry"] = lk
            data["segment"] = segment or "全行业"
            return {"content": json.dumps(data, ensure_ascii=False), "result_preview": f"{industry}竞争格局: {data['structure']}"}
    return {"content": json.dumps({"industry": industry, "note": f"暂无{industry}竞争格局数据，建议联网搜索或结合知识库分析"}),
            "result_preview": "竞争格局数据未找到"}
