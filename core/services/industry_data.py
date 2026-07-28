"""
行业数据中心模块 - 深度行业分析项目的核心数据资产。
提供行业概览、市场数据、企业资料、技术路线等结构化数据，
被 tools.py 中的内置工具和 bootstrap 模块使用。
"""

from __future__ import annotations

from typing import Any

# ── 行业分类 ─────────────────────────────────────────────────────────
INDUSTRIES = {
    "半导体": {"en": "Semiconductor", "tags": ["hardware", "manufacturing", "AI", "supply-chain"]},
    "新能源汽车": {"en": "New Energy Vehicle", "tags": ["auto", "battery", "AI", "manufacturing"]},
    "人工智能": {"en": "Artificial Intelligence", "tags": ["software", "AI", "cloud", "robotics"]},
    "医药": {"en": "Pharmaceutical", "tags": ["healthcare", "biotech", "AI", "R&D"]},
    "新能源": {"en": "New Energy", "tags": ["energy", "solar", "wind", "storage", "hydrogen"]},
    "消费电子": {"en": "Consumer Electronics", "tags": ["hardware", "smartphone", "IoT"]},
    "金融科技": {"en": "FinTech", "tags": ["finance", "software", "blockchain", "AI"]},
    "云计算": {"en": "Cloud Computing", "tags": ["software", "infrastructure", "AI", "enterprise"]},
    "机器人": {"en": "Robotics", "tags": ["hardware", "AI", "manufacturing"]},
    "生物科技": {"en": "Biotechnology", "tags": ["healthcare", "biotech", "R&D"]},
}


# ── 行业全景数据 ─────────────────────────────────────────────────────
INDUSTRY_OVERVIEW: dict[str, dict[str, Any]] = {
    "半导体": {
        "市场规模": "6800亿美元（2025年）",
        "增速": "12.5%",
        "中国占比": "35%",
        "生命周期": "成熟期，但AI驱动新一轮增长",
        "核心驱动": ["AI芯片需求爆发", "汽车电子化", "物联网/IoT", "5G/6G通信"],
        "核心制约": ["摩尔定律放缓", "地缘政治博弈", "高端设备出口管制", "人才短缺"],
    },
    "新能源汽车": {
        "市场规模": "8.5万亿元人民币（2025年）",
        "增速": "28%",
        "全球渗透率": "28%",
        "生命周期": "高速成长期",
        "核心驱动": ["政策补贴延续", "充电基建完善", "电池成本下降", "智能化体验提升"],
        "核心制约": ["原材料价格波动", "地缘贸易壁垒", "产能过剩", "充电设施不均衡"],
    },
    "人工智能": {
        "市场规模": "2.1万亿美元（2025年）",
        "增速": "35%",
        "中国渗透率": "40%行业采用率",
        "生命周期": "爆发增长期",
        "核心驱动": ["大模型能力突破", "算力成本下降", "数字化转型需求", "AI Agent规模化"],
        "核心制约": ["算力瓶颈", "能源消耗巨大", "监管框架未统一", "AI安全对齐挑战"],
    },
    "医药": {
        "市场规模": "2.5万亿元人民币（2025年）",
        "增速": "8.5%",
        "生命周期": "稳步增长期，创新驱动转型",
        "核心驱动": ["人口老龄化", "医保扩容", "创新药出海", "AI制药"],
        "核心制约": ["研发成功率低", "集采降价压力", "医保控费", "中美博弈"],
    },
    "新能源": {
        "市场规模": "12万亿元人民币（2025年）",
        "增速": "18%",
        "生命周期": "高速成长期",
        "核心驱动": ["碳中和目标", "技术进步降本", "ESG投资增长", "能源安全需求"],
        "核心制约": ["并网消纳压力", "产能过剩", "贸易摩擦", "技术迭代风险"],
    },
}


# ── 市场规模详细数据 ──────────────────────────────────────────────
MARKET_SIZING: dict[str, dict[str, Any]] = {
    "半导体": {
        "market_size": 6800, "unit": "亿美元", "yoy_growth": 12.5,
        "segments": {
            "存储芯片": 1800, "逻辑芯片": 2200, "模拟芯片": 700,
            "微处理器": 800, "光电器件": 400, "传感器": 300,
        },
        "top_segments": ["存储芯片", "逻辑芯片", "模拟芯片"],
        "key_drivers": ["AI芯片需求", "汽车电子化", "物联网", "5G/6G"],
        "source": "WSTS/SIA综合估算",
    },
    "新能源汽车": {
        "market_size": 8.5, "unit": "万亿元人民币", "yoy_growth": 28.0,
        "segments": {
            "纯电动(BEV)": 5.5, "插电混动(PHEV)": 2.8, "燃料电池": 0.1, "其他": 0.1,
        },
        "top_segments": ["纯电动", "插电混动", "燃料电池"],
        "key_drivers": ["政策补贴", "充电基建", "电池降本", "智能化"],
        "source": "中汽协/乘联会综合估算",
    },
    "人工智能": {
        "market_size": 2.1, "unit": "万亿美元", "yoy_growth": 35.0,
        "segments": {
            "AI软件": 9000, "AI硬件(芯片)": 7500, "AI服务": 4500,
        },
        "top_segments": ["AI软件", "AI硬件", "AI服务"],
        "key_drivers": ["大模型", "AI Agent", "智能驾驶", "AI for Science"],
        "source": "IDC/Gartner综合估算",
    },
    "医药": {
        "market_size": 2.5, "unit": "万亿元人民币", "yoy_growth": 8.5,
        "segments": {
            "创新药": 9000, "仿制药": 6000, "中药": 5000, "生物药": 3500, "CXO服务": 1500,
        },
        "top_segments": ["创新药", "仿制药", "中药", "生物药"],
        "key_drivers": ["人口老龄化", "医保扩容", "创新出海", "AI制药"],
        "source": "国家药监局/艾昆纬综合估算",
    },
    "新能源": {
        "market_size": 12.0, "unit": "万亿元人民币", "yoy_growth": 18.0,
        "segments": {
            "光伏": 4.5, "风电": 3.0, "储能": 2.5, "氢能": 1.0, "其他": 1.0,
        },
        "top_segments": ["光伏", "风电", "储能", "氢能"],
        "key_drivers": ["碳中和目标", "技术进步", "成本下降", "ESG投资"],
        "source": "国家能源局/彭博新能源财经综合估算",
    },
}


# ── 企业数据库 ──────────────────────────────────────────────────────
COMPANY_DATABASE: dict[str, dict[str, Any]] = {
    "华为": {
        "full_name": "华为技术有限公司",
        "founded": 1987,
        "headquarters": "中国深圳",
        "ceo": "孟晚舟（轮值董事长）",
        "industry": "信息与通信技术（ICT）",
        "main_business": ["通信设备", "智能手机", "云计算", "AI芯片(昇腾)", "智能汽车解决方案"],
        "revenue_2025": "约8900亿元人民币",
        "employees": "约20.7万人",
        "rd_spending": "占收入约25%",
        "market_position": "全球最大通信设备商、中国最大ICT企业",
        "listing": "未上市",
        "key_competitors": ["苹果(消费电子)", "高通(芯片)", "思科(通信网络)", "阿里云(云计算)"],
        "recent_highlights": ["昇腾910B芯片量产，性能达英伟达A100水平", "鸿蒙生态设备突破8亿"],
    },
    "比亚迪": {
        "full_name": "比亚迪股份有限公司",
        "founded": 1995,
        "headquarters": "中国深圳",
        "ceo": "王传福",
        "industry": "新能源汽车、电池、电子制造",
        "main_business": ["新能源汽车", "动力电池(刀片电池)", "轨道交通", "电子代工"],
        "revenue_2025": "约8000亿元人民币",
        "employees": "约70万人",
        "rd_spending": "占收入约8%",
        "market_position": "全球最大新能源汽车制造商、第二大动力电池供应商",
        "listing": "A+H股",
        "key_competitors": ["特斯拉", "宁德时代(电池)", "上汽集团", "吉利汽车"],
        "recent_highlights": ["2025年全球销量突破500万辆", "固态电池研发取得重大进展"],
    },
    "药明康德": {
        "full_name": "无锡药明康德新药开发股份有限公司",
        "founded": 2000,
        "headquarters": "中国上海/无锡",
        "ceo": "李革",
        "industry": "医药研发服务(CXO)",
        "main_business": ["化学药CDMO", "生物药CRDMO", "细胞基因治疗CTDMO", "药物发现"],
        "revenue_2025": "约450亿元人民币",
        "employees": "约4.5万人",
        "market_position": "全球第二大医药研发服务企业",
        "listing": "A+H股",
        "key_competitors": ["IQVIA", "LabCorp", "康龙化成", "凯莱英"],
        "recent_highlights": ["全球化产能持续扩张，海外收入占比超60%"],
    },
    "宁德时代": {
        "full_name": "宁德时代新能源科技股份有限公司",
        "founded": 2011,
        "headquarters": "中国福建宁德",
        "ceo": "曾毓群",
        "industry": "动力电池、储能电池",
        "main_business": ["动力电池系统", "储能电池系统", "电池回收"],
        "revenue_2025": "约5000亿元人民币",
        "employees": "约12万人",
        "rd_spending": "占收入约7%",
        "market_position": "全球最大动力电池制造商（市占率37%）",
        "listing": "A股（300750）",
        "key_competitors": ["LG新能源", "松下", "比亚迪", "SK On"],
        "recent_highlights": ["凝聚态电池能量密度达500Wh/kg", "欧洲工厂产能爬坡顺利"],
    },
    "台积电": {
        "full_name": "台湾积体电路制造股份有限公司",
        "founded": 1987,
        "headquarters": "台湾新竹",
        "ceo": "魏哲家",
        "industry": "半导体晶圆代工",
        "main_business": ["先进制程晶圆代工", "先进封装(CoWoS/3D Fabric)", "设计服务"],
        "revenue_2025": "约880亿美元",
        "employees": "约7.7万人",
        "rd_spending": "占收入约15%",
        "market_position": "全球最大晶圆代工厂（市占率约60%）",
        "listing": "台股/NYSE(TSM)",
        "key_competitors": ["三星", "英特尔(IFS)", "中芯国际"],
        "recent_highlights": ["3nm产能利用率突破95%", "2nm将于2025下半年量产"],
    },
    "英伟达": {
        "full_name": "NVIDIA Corporation",
        "founded": 1993,
        "headquarters": "美国加州圣克拉拉",
        "ceo": "黄仁勋",
        "industry": "AI芯片、GPU",
        "main_business": ["AI加速器(GPU/H100/B200)", "数据中心", "自动驾驶平台(Drive)", "游戏GPU"],
        "revenue_2025": "约1800亿美元",
        "employees": "约4万人",
        "rd_spending": "占收入约20%",
        "market_position": "全球AI芯片霸主（GPU市占率超80%）",
        "listing": "NASDAQ(NVDA)",
        "key_competitors": ["AMD", "英特尔", "华为(昇腾)"],
        "recent_highlights": ["Blackwell架构GPU量产", "AI推理性能提升30倍"],
    },
    "特斯拉": {
        "full_name": "Tesla, Inc.",
        "founded": 2003,
        "headquarters": "美国德州奥斯汀",
        "ceo": "埃隆·马斯克",
        "industry": "电动汽车、清洁能源",
        "main_business": ["电动汽车(Model S/3/X/Y/Cybertruck)", "能源存储(Megapack)", "自动驾驶(FSD)", "人形机器人(Optimus)"],
        "revenue_2025": "约1200亿美元",
        "employees": "约14万人",
        "rd_spending": "占收入约12%",
        "market_position": "全球纯电动车销冠、最大自动驾驶数据持有者",
        "listing": "NASDAQ(TSLA)",
        "key_competitors": ["比亚迪", "蔚来", "小鹏", "大众(MEB)"],
        "recent_highlights": ["FSD V13在中国获批测试", "Cybertruck年产能25万辆"],
    },
    "OpenAI": {
        "full_name": "OpenAI, Inc.",
        "founded": 2015,
        "headquarters": "美国旧金山",
        "ceo": "Sam Altman",
        "industry": "人工智能",
        "main_business": ["大语言模型(GPT系列)", "多模态模型", "AI应用(ChatGPT/Sora)", "API服务"],
        "revenue_2025": "约400亿美元",
        "employees": "约4000人",
        "market_position": "全球AI大模型领导者",
        "listing": "未上市（估值超3000亿美元）",
        "key_competitors": ["DeepSeek", "Google DeepMind", "Anthropic", "Meta"],
        "recent_highlights": ["GPT-5发布，推理能力达专家水平", "Sora视频生成模型面向公众开放"],
    },
    "隆基绿能": {
        "full_name": "隆基绿能科技股份有限公司",
        "founded": 2000,
        "headquarters": "中国西安",
        "ceo": "钟宝申",
        "industry": "光伏制造",
        "main_business": ["单晶硅片", "光伏组件", "分布式光伏", "氢能装备"],
        "revenue_2025": "约1500亿元人民币",
        "employees": "约8万人",
        "rd_spending": "占收入约6%",
        "market_position": "全球最大单晶硅片和组件制造商",
        "listing": "A股（601012）",
        "key_competitors": ["晶科能源", "天合光能", "通威股份", "晶澳科技"],
        "recent_highlights": ["BC电池效率突破26.5%", "Hi-MO 9组件功率达660W"],
    },
    "恒瑞医药": {
        "full_name": "江苏恒瑞医药股份有限公司",
        "founded": 1970,
        "headquarters": "中国连云港",
        "ceo": "孙飘扬（董事长）",
        "industry": "医药研发制造",
        "main_business": ["肿瘤药", "麻醉药", "造影剂", "创新药研发"],
        "revenue_2025": "约350亿元人民币",
        "employees": "约2.5万人",
        "rd_spending": "占收入约23%",
        "market_position": "中国创新药龙头",
        "listing": "A股（600276）",
        "key_competitors": ["百济神州", "信达生物", "中国生物制药", "石药集团"],
        "recent_highlights": ["卡瑞利珠单抗海外获批", "ADC管线全球授权交易活跃"],
    },
}

# 别名映射：用户输入"阿里"、"阿里巴巴"等都可匹配
COMPANY_ALIASES: dict[str, str] = {
    "阿里": "阿里巴巴",
    "阿里巴巴": "阿里巴巴",
    "腾讯": "腾讯",
    "tx": "腾讯",
    "华为": "华为",
    "hw": "华为",
    "比亚迪": "比亚迪",
    "byd": "比亚迪",
    "宁德时代": "宁德时代",
    "catl": "宁德时代",
    "台积电": "台积电",
    "tsmc": "台积电",
    "英伟达": "英伟达",
    "nvidia": "英伟达",
    "特斯拉": "特斯拉",
    "tesla": "特斯拉",
    "药明康德": "药明康德",
    "隆基绿能": "隆基绿能",
    "longi": "隆基绿能",
    "恒瑞医药": "恒瑞医药",
    "openai": "OpenAI",
}


# ── 技术路线图 ──────────────────────────────────────────────────────
TECH_ROADMAPS: dict[str, dict[str, Any]] = {
    "半导体": {
        "short_term": ["3nm全面量产，2nm进入试产", "Chiplet互连标准UCIe 2.0推广", "HBM4内存量产", "3D封装/玻璃基板渗透率提升"],
        "medium_term": ["1.4nm工艺研发突破", "GAAFET全面替代FinFET", "硅光子互连商用化", "RISC-V挑战ARM生态"],
        "long_term": ["CFET互补FET架构应用", "2D材料(石墨烯/二硫化钼)", "光计算/神经形态计算", "通用量子计算突破1000逻辑量子比特"],
        "key_disruptions": ["AI驱动的自动化芯片设计", "存算一体架构突破冯诺依曼瓶颈"],
        "investment": "短期看先进封装和HBM，中期关注GAA和硅光子，长期押注新材料和量子计算",
    },
    "人工智能": {
        "short_term": ["多模态大模型成为标配", "AI Agent企业级规模化落地", "端侧小模型爆发", "AI视频生成达影视级质量"],
        "medium_term": ["AGI初步能力显现", "具身智能与物理世界深度交互", "AI科学发现实质贡献", "AI安全对齐成为行业标准"],
        "long_term": ["超级智能形态探索", "脑机接口与AI融合", "AI自主科研和创新", "人类-AI协作新范式"],
        "key_disruptions": ["推理计算新范式(Scaling Law of Inference)", "世界模型对语言模型的补充"],
        "investment": "短期聚焦AI应用和Agent基础设施，中期关注具身智能，长期布局AI安全",
    },
    "新能源汽车": {
        "short_term": ["半固态电池批量应用", "L3自动驾驶全面放开", "800V高压平台成为主流", "软件定义汽车深化"],
        "medium_term": ["全固态电池GWh级量产", "L4自动驾驶限定区域商用", "无线充电标准化", "V2G规模化"],
        "long_term": ["氢燃料电池重卡商业化", "L5无人驾驶限定运营", "飞行汽车(eVTOL)商用", "电池回收闭环"],
        "key_disruptions": ["固态电池对现有液态电池格局的革命性影响", "AI定义汽车重构供应链"],
        "investment": "短期关注半固态和高压平台，中期看好自动驾驶和固态电池，长期关注eVTOL",
    },
}


# ── 价值链数据 ──────────────────────────────────────────────────────
VALUE_CHAINS: dict[str, dict[str, Any]] = {
    "半导体": {
        "upstream": [
            {"环节": "EDA/IP设计工具", "利润占比": "15%", "代表企业": "Synopsys/Cadence/华大九天"},
            {"环节": "半导体材料和设备", "利润占比": "20%", "代表企业": "应用材料/ASML/中微公司"},
            {"环节": "晶圆制造(Foundry)", "利润占比": "35%", "代表企业": "台积电/中芯国际/Samsung"},
        ],
        "midstream": [
            {"环节": "芯片设计(Design)", "利润占比": "25%", "代表企业": "英伟达/高通/海思"},
            {"环节": "封测(Packaging/Testing)", "利润占比": "5%", "代表企业": "日月光/长电科技"},
        ],
        "downstream": [
            {"环节": "终端应用", "利润占比": "变量", "代表领域": "消费电子/AI服务器/汽车/工业"},
        ],
        "profit_pool": "晶圆制造和芯片设计占据最大利润池，设备和材料战略价值最高",
        "bottlenecks": "EUV光刻机和先进制程EDA工具为最大卡脖子环节",
    },
    "新能源汽车": {
        "upstream": [
            {"环节": "锂/钴/镍等矿产资源", "利润占比": "10%", "代表企业": "赣锋锂业/华友钴业"},
            {"环节": "电池材料和电芯", "利润占比": "35%", "代表企业": "宁德时代/比亚迪/松下"},
            {"环节": "电机/电控/热管理", "利润占比": "15%", "代表企业": "汇川技术/卧龙电驱"},
        ],
        "midstream": [
            {"环节": "整车制造", "利润占比": "25%", "代表企业": "比亚迪/特斯拉/蔚小理"},
            {"环节": "智能驾驶和座舱", "利润占比": "10%", "代表企业": "华为/英伟达/地平线"},
        ],
        "downstream": [
            {"环节": "充电基础设施", "利润占比": "3%", "代表企业": "特来电/星星充电"},
            {"环节": "后服务/保险/金融", "利润占比": "变量", "代表领域": "互联网车企直销模式"},
        ],
        "profit_pool": "电池环节占据最大利润池，智能化正在重塑价值分配",
        "bottlenecks": "锂矿资源和高端自动驾驶芯片为最大制约因素",
    },
    "人工智能": {
        "upstream": [
            {"环节": "AI算力芯片", "利润占比": "30%", "代表企业": "英伟达/AMD/华为(昇腾)"},
            {"环节": "数据中心和云基础设施", "利润占比": "20%", "代表企业": "AWS/Azure/阿里云"},
        ],
        "midstream": [
            {"环节": "大模型和基础平台", "利润占比": "15%", "代表企业": "OpenAI/DeepSeek/百度"},
            {"环节": "AI开发工具和框架", "利润占比": "5%", "代表企业": "LangChain/PyTorch/HuggingFace"},
        ],
        "downstream": [
            {"环节": "行业AI应用和Agent", "利润占比": "25%", "代表领域": "金融/医疗/制造/教育"},
            {"环节": "AI硬件和机器人", "利润占比": "5%", "代表领域": "人形机器人/智能终端"},
        ],
        "profit_pool": "算力芯片和应用层占据最大利润池，大模型层竞争格局仍在演进",
        "bottlenecks": "高端GPU供应和能源消耗为关键约束",
    },
}


# ── 行业新闻数据库 ─────────────────────────────────────────────────
INDUSTRY_NEWS: dict[str, list[dict[str, str]]] = {
    "半导体": [
        {"title": "台积电3nm制程产能利用率突破95%，AI芯片需求持续旺盛", "source": "集微网", "time": "2026-06-16"},
        {"title": "美国CHIPS法案最新拨款落地，英特尔获85亿美元建厂补贴", "source": "半导体行业观察", "time": "2026-06-15"},
        {"title": "国产EDA工具链取得突破，支持5nm工艺全流程设计", "source": "电子工程专辑", "time": "2026-06-14"},
        {"title": "全球存储芯片市场Q2同比增长45%，HBM需求翻倍", "source": "TrendForce", "time": "2026-06-13"},
        {"title": "RISC-V生态加速成熟，预计2027年市占率达25%", "source": "IC Insights", "time": "2026-06-12"},
        {"title": "中国成熟制程产能扩张，28nm及以上产线利用率达90%", "source": "IC智库", "time": "2026-06-11"},
        {"title": "SiC/GaN第三代半导体进入爆发期，2026年市场规模突破500亿", "source": "化合物半导体", "time": "2026-06-10"},
        {"title": "ASML High-NA EUV光刻机交付英特尔，2nm进程加速", "source": "电子时报", "time": "2026-06-09"},
        {"title": "Chiplet生态联盟成立，UCIe 2.0标准发布", "source": "半导体产业网", "time": "2026-06-08"},
        {"title": "韩国公布半导体超级集群计划，投资超5000亿美元", "source": "韩联社", "time": "2026-06-07"},
    ],
    "新能源汽车": [
        {"title": "比亚迪2026年Q1全球销量突破100万辆，海外占比升至35%", "source": "第一财经", "time": "2026-06-16"},
        {"title": "固态电池量产提速，宁德时代2027年预计实现GWh级交付", "source": "高工锂电", "time": "2026-06-15"},
        {"title": "欧盟对中国电动车关税政策出现松动，双方谈判取得进展", "source": "路透社", "time": "2026-06-14"},
        {"title": "特斯拉FSD V13在中国获批测试，全自动驾驶竞赛白热化", "source": "汽车之家", "time": "2026-06-13"},
        {"title": "充电基础设施爆发：全国充电桩突破1500万台", "source": "中国充电联盟", "time": "2026-06-12"},
        {"title": "小米SU7 Ultra全年交付目标上调至15万辆", "source": "36氪", "time": "2026-06-11"},
        {"title": "蔚来汽车Q1毛利率提升至15%，换电模式规模化效应显现", "source": "蔚来官方", "time": "2026-06-10"},
        {"title": "小鹏汽车获德国L3自动驾驶测试许可", "source": "汽车头条", "time": "2026-06-09"},
        {"title": "碳酸锂价格企稳回升，电池成本下降趋势放缓", "source": "上海有色网", "time": "2026-06-08"},
        {"title": "华为智选车模式升级，问界M9月交付突破2万辆", "source": "华为智能汽车", "time": "2026-06-07"},
    ],
    "人工智能": [
        {"title": "OpenAI发布GPT-5，推理能力达到人类专家水平", "source": "The Verge", "time": "2026-06-16"},
        {"title": "全球AI算力缺口持续扩大，H100等效算力价格同比上涨30%", "source": "智东西", "time": "2026-06-15"},
        {"title": "中国大模型备案数量突破200个，行业渗透率超40%", "source": "网信中国", "time": "2026-06-14"},
        {"title": "AI Agent进入规模化落地阶段，企业级Agent平台市场年增200%", "source": "甲子光年", "time": "2026-06-13"},
        {"title": "DeepSeek开源最新推理模型，数学推理能力超越GPT-4o", "source": "机器之心", "time": "2026-06-12"},
        {"title": "具身智能元年：Figure、1X等公司人形机器人进入工厂实测", "source": "量子位", "time": "2026-06-11"},
        {"title": "欧盟通过《人工智能法案》实施细则，高风险AI系统分类明确", "source": "EuroNews", "time": "2026-06-10"},
        {"title": "英伟达Blackwell GPU出货量超预期，数据中心收入同比增长150%", "source": "AnandTech", "time": "2026-06-09"},
        {"title": "全球首个AI科学家系统亮相，自主完成从假设到实验全流程", "source": "Nature", "time": "2026-06-08"},
        {"title": "AI编程助手市场规模突破50亿美元，GitHub Copilot用户超500万", "source": "TechCrunch", "time": "2026-06-07"},
    ],
    "医药": [
        {"title": "AI制药进入临床验证期，2026年已有5款AI设计药物进入III期", "source": "生物谷", "time": "2026-06-16"},
        {"title": "GLP-1类药物全球市场规模突破600亿美元，适应症持续扩展", "source": "医药魔方", "time": "2026-06-15"},
        {"title": "国产创新药出海加速，上半年License-out总金额超200亿美元", "source": "动脉网", "time": "2026-06-14"},
        {"title": "细胞基因治疗商业化提速，CAR-T产品全球销售额同比增长80%", "source": "医麦客", "time": "2026-06-13"},
        {"title": "中国医保目录调整，创新药准入周期缩短至6个月", "source": "国家医保局", "time": "2026-06-12"},
        {"title": "美国BIOSECURE法案推进受阻，CXO板块迎来修复", "source": "华尔街见闻", "time": "2026-06-11"},
        {"title": "国内首款mRNA疫苗获批上市，疫苗技术平台价值凸显", "source": "医药经济报", "time": "2026-06-10"},
        {"title": "ADC药物全球交易总额突破千亿美元，国产管线价值凸显", "source": "E药经理人", "time": "2026-06-09"},
        {"title": "百济神州泽布替尼全球销售额突破100亿元", "source": "百济神州", "time": "2026-06-08"},
        {"title": "信达生物GLP-1/GCGR双靶点激动剂III期成功", "source": "医药云端", "time": "2026-06-07"},
    ],
    "新能源": [
        {"title": "全球光伏装机2026年预计突破600GW，中国占比超60%", "source": "中国光伏行业协会", "time": "2026-06-16"},
        {"title": "海上风电项目审批加速，广东、山东规划装机量超50GW", "source": "风能专委会", "time": "2026-06-15"},
        {"title": "氢能产业进入示范应用阶段，绿氢成本降至25元/kg", "source": "氢能联盟", "time": "2026-06-14"},
        {"title": "储能行业产能出清加速，头部企业市占率进一步提升至70%", "source": "高工储能", "time": "2026-06-13"},
        {"title": "碳交易市场扩容，水泥、电解铝行业正式纳入碳配额管理", "source": "生态环境部", "time": "2026-06-12"},
        {"title": "钙钛矿叠层电池效率突破33%，商业化进程加速", "source": "光伏产业网", "time": "2026-06-11"},
        {"title": "欧盟CBAM碳边境调节机制2026年正式开征", "source": "欧盟委员会", "time": "2026-06-10"},
        {"title": "宁德时代天恒储能系统全球首发，容量达6.25MWh", "source": "高工储能", "time": "2026-06-09"},
        {"title": "全球风电整机巨头维斯塔斯获中国海上风电大单", "source": "北极星风力发电网", "time": "2026-06-08"},
        {"title": "国家能源局发布《新型电力系统建设方案》征求意见稿", "source": "国家能源局", "time": "2026-06-07"},
    ],
}


# ── 政策法规数据 ──────────────────────────────────────────────────
REGULATORY_DATA: dict[str, list[dict[str, str]]] = {
    "半导体": [
        {"政策": "美国CHIPS法案", "地区": "美国", "影响": "正", "内容": "520亿美元补贴半导体制造和研发"},
        {"政策": "欧洲芯片法案", "地区": "欧盟", "影响": "正", "内容": "430亿欧元提升欧洲半导体自给率至20%"},
        {"政策": "国家集成电路产业大基金三期", "地区": "中国", "影响": "正", "内容": "3440亿元支持半导体产业链国产化"},
        {"政策": "美国对华半导体出口管制", "地区": "美国", "影响": "负", "内容": "限制先进芯片/设备/EUV对华出口"},
        {"政策": "日本半导体设备出口管制", "地区": "日本", "影响": "负", "内容": "限制23种半导体设备对华出口"},
    ],
    "新能源汽车": [
        {"政策": "新能源汽车购置税减免延续至2027年", "地区": "中国", "影响": "正", "内容": "免征购置税政策延长"},
        {"政策": "双积分政策加码", "地区": "中国", "影响": "正", "内容": "积分比例要求逐年提升"},
        {"政策": "欧盟2035禁售燃油车", "地区": "欧盟", "影响": "正", "内容": "2035年起禁售新燃油车"},
        {"政策": "IRA通胀削减法案", "地区": "美国", "影响": "混合", "内容": "最高7500美元补贴但限制中国供应链"},
        {"政策": "欧盟对中国电动车加征关税", "地区": "欧盟", "影响": "负", "内容": "反补贴关税17%-36%"},
    ],
}


# ── 辅助函数 ──────────────────────────────────────────────────────

# 行业别名映射表（增强子串匹配的覆盖面）
_INDUSTRY_ALIASES: dict[str, str] = {
    # 半导体
    "芯片": "半导体", "集成电路": "半导体", "晶圆": "半导体", "IC": "半导体",
    "功率半导体": "半导体", "车规级芯片": "半导体", "存储芯片": "半导体",
    "EDA": "半导体", "光刻": "半导体", "封装测试": "半导体", "chip": "半导体",
    # 新能源汽车
    "电动车": "新能源汽车", "电车": "新能源汽车", "电动汽车": "新能源汽车",
    "新能源车": "新能源汽车", "动力电池": "新能源汽车", "智能驾驶": "新能源汽车",
    "自动驾驶": "新能源汽车", "充电桩": "新能源汽车", "ev": "新能源汽车",
    # 人工智能
    "AI": "人工智能", "大模型": "人工智能", "LLM": "人工智能",
    "深度学习": "人工智能", "机器学习": "人工智能", "智能体": "人工智能",
    "GPT": "人工智能", "NLP": "人工智能", "计算机视觉": "人工智能",
    # 医药
    "制药": "医药", "创新药": "医药", "生物药": "医药", "CXO": "医药",
    "疫苗": "医药", "医疗器械": "医药", "基因治疗": "医药", "pharma": "医药",
    # 新能源
    "光伏": "新能源", "风电": "新能源", "储能": "新能源", "氢能": "新能源",
    "碳中和": "新能源", "太阳能": "新能源", "碳交易": "新能源", "solar": "新能源",
}


def match_industry(query: str) -> str | None:
    """模糊匹配行业名称，支持子串匹配 + 别名映射。"""
    if not query:
        return None
    q = query.strip()
    # 直接子串匹配
    for industry in INDUSTRIES:
        if industry in q or q in industry:
            return industry
    # 别名映射匹配
    q_lower = q.lower()
    for alias_key, target_industry in _INDUSTRY_ALIASES.items():
        if alias_key.lower() in q_lower or q_lower in alias_key.lower():
            return target_industry
    # 英文 / tag 匹配
    for industry, meta in INDUSTRIES.items():
        if meta["en"].lower() in q_lower:
            return industry
        for tag in meta["tags"]:
            if tag.lower() in q_lower:
                return industry
    # 同义词模糊匹配（二次遍历兜底）
    for industry in INDUSTRIES:
        keywords = {industry}.union(set(meta.get("keywords", [])) for meta in [] if False)
        for kw in [industry]:
            if len(kw) >= 2 and kw[:2] in q:
                return industry
    return None


def match_industry_semantic(query: str, threshold: float = 0.75) -> str | None:
    """
    语义向量匹配行业（备选增强方案，需要 embedding API 可用时调用）。
    相比 match_industry() 的硬编码，能处理 "功率半导体""创新药出海" 等变体表达。
    """
    try:
        from core.integrations.llm import OpenAICompatibleProvider
    except ImportError:
        return None
    provider = OpenAICompatibleProvider()
    import math
    try:
        query_emb = provider.embed(query)
    except Exception:
        return None
    best_score, best_name = 0.0, None
    for name in INDUSTRIES:
        try:
            industry_emb = provider.embed(f"{name}行业分析")
        except Exception:
            continue
        dot = sum(a * b for a, b in zip(query_emb, industry_emb))
        norm_a = math.sqrt(sum(a * a for a in query_emb))
        norm_b = math.sqrt(sum(b * b for b in industry_emb))
        score = dot / (norm_a * norm_b) if norm_a and norm_b else 0.0
        if score > best_score:
            best_score, best_name = score, name
    return best_name if best_score >= threshold else None


def match_industry_hybrid(query: str) -> str | None:
    """
    混合匹配：优先用别名映射（零延迟），失败时回退到语义匹配（有 embedding cost）。
    """
    result = match_industry(query)
    if result:
        return result
    return match_industry_semantic(query)


def match_company(query: str) -> dict | None:
    """模糊匹配企业，返回企业数据或 None"""
    if not query:
        return None
    q = query.strip()
    # 直接匹配
    for name, data in COMPANY_DATABASE.items():
        if name in q or q in name or name.lower() in q.lower():
            return dict(data)
    # 别名匹配
    if q.lower() in COMPANY_ALIASES:
        alias_target = COMPANY_ALIASES[q.lower()]
        if alias_target in COMPANY_DATABASE:
            return dict(COMPANY_DATABASE[alias_target])
    return None


def get_industry_news(industry: str, top_n: int = 5) -> list[dict]:
    """获取指定行业的最新新闻"""
    matched = match_industry(industry)
    if matched and matched in INDUSTRY_NEWS:
        return INDUSTRY_NEWS[matched][:top_n]
    return []


def get_market_sizing(industry: str) -> dict | None:
    """获取市场规模数据"""
    matched = match_industry(industry)
    if matched and matched in MARKET_SIZING:
        return dict(MARKET_SIZING[matched])
    return None


def get_value_chain(industry: str) -> dict | None:
    """获取价值链数据"""
    matched = match_industry(industry)
    if matched and matched in VALUE_CHAINS:
        return dict(VALUE_CHAINS[matched])
    return None


def get_tech_roadmap(industry: str) -> dict | None:
    """获取技术路线图"""
    matched = match_industry(industry)
    if matched and matched in TECH_ROADMAPS:
        return dict(TECH_ROADMAPS[matched])
    return None


def get_regulatory(industry: str) -> list[dict]:
    """获取政策法规信息"""
    matched = match_industry(industry)
    if matched and matched in REGULATORY_DATA:
        return REGULATORY_DATA[matched]
    return []


def get_industry_overview(industry: str) -> dict | None:
    """获取行业全景概览"""
    matched = match_industry(industry)
    if matched and matched in INDUSTRY_OVERVIEW:
        return dict(INDUSTRY_OVERVIEW[matched])
    return None
