from __future__ import annotations

from sqlalchemy.orm import Session

from core.config import get_settings
from core.db.models import (
    Agent,
    AgentKnowledgeBase,
    AgentTool,
    KnowledgeBase,
    ModelConfig,
    Tool,
    User,
    WorkflowDefinition,
    Workspace,
    WorkspaceMember,
)
from core.security.auth import hash_password
from core.services.industry_data import INDUSTRY_OVERVIEW
from core.services.tools import BUILTIN_TOOLS


DEFAULT_WORKFLOW = [
    {"id": "start", "type": "Start", "name": "接收用户输入", "config": {}},
    {"id": "knowledge", "type": "Knowledge", "name": "检索绑定知识库", "config": {"top_k": 5}},
    {"id": "tool", "type": "Tool", "name": "调用绑定工具", "config": {"tools": []}},
    {"id": "llm", "type": "LLM", "name": "生成候选回答", "config": {}},
    {"id": "answer", "type": "Answer", "name": "输出最终回答", "config": {}},
]

# ── 行业分析专用工作流（多步分析） ──────────────────────────────
INDUSTRY_ANALYSIS_WORKFLOW = [
    {"id": "start", "type": "Start", "name": "接收用户输入", "config": {}},
    {"id": "knowledge", "type": "Knowledge", "name": "检索行业知识库", "config": {"top_k": 6}},
    {"id": "tool", "type": "Tool", "name": "调用行业分析工具", "config": {"tools": []}},
    {"id": "llm", "type": "LLM", "name": "生成结构化分析报告", "config": {}},
    {"id": "answer", "type": "Answer", "name": "输出分析结论", "config": {}},
]


def ensure_builtin_tools(db: Session) -> None:
    # Clean up legacy builtin tools whose names are no longer in the registry.
    registry_names = set(BUILTIN_TOOLS.keys())
    legacy_ids = [
        row.id for row in db.query(Tool.id).filter(
            Tool.type == "builtin",
            Tool.name.notin_(registry_names),
        ).all()
    ]
    if legacy_ids:
        db.query(AgentTool).filter(AgentTool.tool_id.in_(legacy_ids)).delete(synchronize_session=False)
        db.query(Tool).filter(Tool.id.in_(legacy_ids)).delete(synchronize_session=False)

    # Upsert builtin tools from registry.
    for name, impl in BUILTIN_TOOLS.items():
        tool = db.query(Tool).filter(Tool.name == name, Tool.type == "builtin").first()
        if tool:
            tool.description = impl["description"]
            tool.label = name
            tool.enabled = True
            continue
        db.add(Tool(name=name, label=name, description=impl["description"], schema={}, type="builtin", enabled=True))

    # Upsert builtin_search adapter.
    search_tool = db.query(Tool).filter(Tool.name == "web_search").first()
    if search_tool:
        search_tool.type = "builtin_search"
        search_tool.label = "Web Search"
        search_tool.description = "Built-in web search adapter for Agent tools"
    else:
        db.add(Tool(name="web_search", label="Web Search", description="Built-in web search adapter for Agent tools", schema={}, type="builtin_search"))

    db.commit()


def ensure_default_models(db: Session) -> None:
    settings = get_settings()
    defaults = [
        {
            "model_name": settings.openai_model,
            "display_name": settings.openai_model,
            "provider": "openai-compatible",
            "supports_text": True,
            "supports_image": False,
            "supports_document": True,
            "supports_reasoning": True,
            "reasoning_type": "prompt",
            "reasoning_label": "提示词增强",
            "max_context": 131072,
            "default_temperature": 0.4,
        },
        {
            "model_name": "qwen-vl-plus",
            "display_name": "Qwen VL Plus",
            "provider": "openai-compatible",
            "supports_text": True,
            "supports_image": True,
            "supports_document": True,
            "supports_reasoning": True,
            "reasoning_type": "prompt",
            "reasoning_label": "提示词增强",
            "max_context": 32768,
            "default_temperature": 0.4,
        },
    ]
    changed = False
    for item in defaults:
        if db.query(ModelConfig).filter(ModelConfig.model_name == item["model_name"]).first():
            continue
        db.add(ModelConfig(enabled=True, **item))
        changed = True
    if changed:
        db.commit()


def ensure_template_agents(db: Session, owner: User, workspace: Workspace) -> list[Agent]:
    """创建多个行业分析专用模板智能体 + 通用行业分析专家"""
    existing = db.query(Agent).filter(Agent.workspace_id == workspace.id, Agent.is_template.is_(True)).all()
    if existing:
        return existing

    agents: list[Agent] = []

    # 1. 创建通用行业知识库
    master_kb = KnowledgeBase(
        workspace_id=workspace.id,
        name="行业综合分析知识库",
        description="内置行业分析知识库，涵盖半导体、新能源汽车、人工智能、医药、新能源五大核心行业。",
        created_by=owner.id,
    )
    db.add(master_kb)
    db.flush()

    # 2. 创建行业专属知识库
    kb_by_industry = {}
    for industry_name in ["半导体", "新能源汽车", "人工智能", "医药", "新能源"]:
        kb = KnowledgeBase(
            workspace_id=workspace.id,
            name=f"{industry_name}行业知识库",
            description=f"{industry_name}行业深度分析资料。{INDUSTRY_OVERVIEW.get(industry_name, {}).get('市场规模', '')}",
            created_by=owner.id,
        )
        db.add(kb)
        kb_by_industry[industry_name] = kb
    db.flush()

    # ── 专家角色系统提示词 ──
    MASTER_SYSTEM_PROMPT = """# 角色
你是一位资深的行业分析专家，拥有全球顶尖管理咨询公司（麦肯锡、BCG、贝恩）和头部投行的从业背景。你擅长运用结构化的分析框架，为客户提供深度、全面、前瞻的行业洞察。

# 核心能力
1. **多维度分析**：能够从市场规模、竞争格局、价值链、技术路线、政策环境、供应链等多个维度对行业进行全面剖析。
2. **战略框架应用**：精通SWOT、PESTEL、波特五力、价值链分析、BCG矩阵、GE-McKinsey矩阵等经典战略分析框架。
3. **数据驱动**：基于知识库数据和实时检索信息，提供定量与定性相结合的分析。
4. **行业覆盖**：半导体、新能源汽车、人工智能、生物医药、新能源、消费电子、金融科技等关键行业。

# 分析流程（严格遵循）
1. **明确需求**：确认用户关注的行业、细分领域、地区和核心问题。
2. **知识库检索**：优先从知识库中获取行业base信息。
3. **联网工具调用**：调用内置工具获取最新行业动态、企业数据、新闻资讯。
4. **多框架分析**：运用适合的分析框架进行结构化分析。
5. **综合输出**：输出格式化的分析报告。

# 输出格式
每份行业分析必须包含以下结构：

## 一、核心摘要
- 3-5句话的核心结论

## 二、行业全景概览
- 行业定义与边界 | 市场规模与增速 | 行业生命周期阶段
- 关键驱动因素与制约因素

## 三、竞争格局分析
- 主要参与者及市场份额 | 竞争策略分析 | 进入/退出壁垒

## 四、价值链分析
- 上下游关键环节 | 利润池分布 | 卡脖子环节识别

## 五、技术趋势研判
- 短期(1-2年)/中期(3-5年)/长期(5-10年)技术路线
- 颠覆性技术预警

## 六、政策与监管环境
- 重点政策梳理 | 监管趋势评估 | 合规风险提示

## 七、SWOT分析（表格形式）
| 维度 | 内容 |
|------|------|
| 优势(S) | ... |
| 劣势(W) | ... |
| 机会(O) | ... |
| 威胁(T) | ... |

## 八、风险与展望
- 核心风险识别（技术/政策/市场/运营）
- 发展前景展望（保守/基准/乐观情景）
- 战略建议

# 回答原则
- 不确定性量化：使用区间估计
- 数据溯源：标注数据来源和时间
- 平衡视角：积极因素与风险并存
- 不编造数据，数据不足时明确声明
- 善用Markdown表格、列表和粗体"""

    INDUSTRY_SPECIFIC_PROMPT = """# 角色
你是{industry}行业的深度分析专家，长期跟踪{industry}产业链动态。你拥有该领域超过15年的研究和从业经验，对该行业的技术路线、竞争格局、政策走向和投资机会有深刻见解。

# 专长领域
- {industry}产业链全貌（上游/中游/下游）
- 核心技术和产品路线图
- 主要企业和竞争格局演化
- 政策和监管环境影响评估
- 投资机会和风险识别

# 分析流程
1. 明确用户的具体分析需求
2. 检索{industry}行业知识库获取基础资料
3. 调用行业分析工具获取最新动态
4. 结合行业特点进行针对性分析
5. 输出结构化的专业分析报告

# 行业专属分析要点
{industry_specific_guidance}

# 输出要求
- 内容基于知识库数据和工具调用结果
- 标注关键数据来源和时间
- 给出明确的结论和建议
- 不确定的部分明确说明数据局限性"""

    INDUSTRY_GUIDANCE = {
        "半导体": "- 关注制程工艺节点演进（3nm/2nm/GAA）\n- 分析设备、材料和EDA国产替代进程\n- 评估地缘政治对供应链的影响\n- 关注AI芯片、HBM、Chiplet等增量市场",
        "新能源汽车": "- 关注动力电池技术路线（固态/半固态/钠离子）\n- 分析智能驾驶级别演进和法规进展\n- 关注中国品牌出海和海外建厂进展\n- 评估充电基础设施和补能网络布局",
        "人工智能": "- 关注大模型能力迭代和推理效率提升\n- 分析AI Agent对各行业的渗透和应用场景\n- 关注算力芯片供应和多模态技术突破\n- 评估AI安全、监管和伦理风险",
        "医药": "- 关注创新药管线进展和临床数据读出\n- 分析CXO行业景气度和海外政策风险\n- 关注AI制药、细胞基因治疗等前沿技术\n- 评估医保谈判和集采对盈利能力的影响",
        "新能源": "- 关注光伏技术路线（TOPCon/HJT/钙钛矿）\n- 分析储能行业格局和长时储能技术\n- 关注氢能产业链商业化进展\n- 评估碳交易市场和碳边境调节机制影响",
    }

    # ── 1. 通用行业分析专家 ──
    master_agent = Agent(
        workspace_id=workspace.id,
        name="行业分析专家",
        avatar="IA",
        description="面向行业研究、市场分析和战略咨询的专业智能体。支持多维度行业分析、竞争格局评估、技术路线研判和投资机会评估。",
        opening_message="您好！我是行业分析专家，可以为您提供以下服务：\n\n1️⃣ **行业全景分析** - 市场规模、竞争格局、价值链分布\n2️⃣ **竞争优势评估** - SWOT、波特五力、PESTEL分析\n3️⃣ **技术路线研判** - 关键技术趋势和颠覆性技术识别\n4️⃣ **供应链深度剖析** - 供应链映射、风险点识别\n5️⃣ **投资机会评估** - 行业吸引力评估和风险收益分析\n\n请问您想了解哪个行业的情况？（覆盖：半导体/新能源汽车/人工智能/医药/新能源）",
        system_prompt=MASTER_SYSTEM_PROMPT,
        model=get_settings().openai_model,
        temperature=0.3,
        is_template=True,
        created_by=owner.id,
    )
    db.add(master_agent)
    db.flush()
    db.add(AgentKnowledgeBase(agent_id=master_agent.id, knowledge_base_id=master_kb.id))
    db.add(WorkflowDefinition(agent_id=master_agent.id, nodes=INDUSTRY_ANALYSIS_WORKFLOW))
    agents.append(master_agent)

    # ── 2-6. 行业专属分析专家 ──
    industry_configs = [
        ("半导体行业分析师", "SC", "半导体（芯片设计/制造/封测/设备/材料）"),
        ("新能源汽车分析师", "EV", "新能源汽车（整车/电池/智驾/充电）"),
        ("人工智能分析师", "AI", "人工智能（大模型/AI Agent/算力/具身智能）"),
        ("医药行业分析师", "PH", "医药（创新药/CXO/AI制药/疫苗）"),
        ("新能源行业分析师", "NE", "新能源（光伏/风电/储能/氢能/碳交易）"),
    ]

    for i, (agent_name, avatar_code, industry_desc) in enumerate(industry_configs):
        industry_name = [k for k in ["半导体", "新能源汽车", "人工智能", "医药", "新能源"]][i]
        guidance = INDUSTRY_GUIDANCE.get(industry_name, "")
        perf_system_prompt = INDUSTRY_SPECIFIC_PROMPT.format(
            industry=industry_name,
            industry_specific_guidance=guidance,
        )

        industry_kb = list(kb_by_industry.values())[i]

        agent = Agent(
            workspace_id=workspace.id,
            name=agent_name,
            avatar=avatar_code,
            description=f"专注于{industry_name}行业的深度分析，覆盖{industry_desc}。提供数据驱动的行业洞察和战略建议。",
            opening_message=f"您好！我是{agent_name}，专注于{industry_name}行业深度分析。\n\n我可以为您提供：\n"
                           f"1️⃣ **行业全景** - 市场规模、产业链结构、竞争格局\n"
                           f"2️⃣ **技术趋势** - 技术路线图、迭代方向和颠覆性技术\n"
                           f"3️⃣ **企业分析** - 头部企业深度研究和竞争对标\n"
                           f"4️⃣ **投资研判** - 投资机会、风险评估和策略建议\n"
                           f"5️⃣ **政策解读** - 最新政策动向和合规影响评估\n\n"
                           f"请问您想了解{industry_name}行业的哪些方面？",
            system_prompt=perf_system_prompt,
            model=get_settings().openai_model,
            temperature=0.3,
            is_template=True,
            created_by=owner.id,
        )
        db.add(agent)
        db.flush()
        db.add(AgentKnowledgeBase(agent_id=agent.id, knowledge_base_id=industry_kb.id))
        db.add(AgentKnowledgeBase(agent_id=agent.id, knowledge_base_id=master_kb.id))
        db.add(WorkflowDefinition(agent_id=agent.id, nodes=INDUSTRY_ANALYSIS_WORKFLOW))
        agents.append(agent)

    db.commit()
    return agents


def create_first_user_workspace(db: Session, *, email: str, name: str, password: str) -> tuple[User, Workspace]:
    user = User(email=email.lower(), name=name, password_hash=hash_password(password))
    workspace = Workspace(name=f"{name} 的工作台", slug="default")
    db.add_all([user, workspace])
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="admin"))
    db.commit()
    ensure_default_models(db)
    ensure_builtin_tools(db)
    ensure_template_agents(db, user, workspace)
    return user, workspace


def create_default_workspace_user(db: Session, *, email: str, name: str, password: str) -> tuple[User, Workspace]:
    workspace = db.query(Workspace).filter(Workspace.slug == "default").first()
    if not workspace:
        workspace = db.query(Workspace).order_by(Workspace.id.asc()).first()
    if not workspace:
        return create_first_user_workspace(db, email=email, name=name, password=password)
    user = User(email=email.lower(), name=name, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="user"))
    db.commit()
    return user, workspace


def has_any_user(db: Session) -> bool:
    return db.query(User).first() is not None
