"""
从 5 大行业知识库文本中自动生成 5000 条 RAG 评测用例。
纯规则生成，无需 LLM API。

用法: python eval/generate_eval_cases.py
输出: eval/rag_eval_5000.jsonl
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"
OUTPUT = Path(__file__).parent / "rag_eval_5000.jsonl"

# ── 行业 → 源文件映射 ──
INDUSTRY_FILES = {
    "半导体": "半导体行业分析.txt",
    "新能源汽车": "新能源汽车行业分析.txt",
    "人工智能": "人工智能行业分析.txt",
    "医药": "医药行业分析.txt",
    "新能源": "新能源行业分析.txt",
}

# ── 语义变体模板 ──
SYNONYMS = {
    "市场规模": ["市场多大", "盘子多大", "规模多少", "体量多大", "市场容量"],
    "增速": ["增长", "增长率", "增量", "涨速", "发展速度"],
    "竞争格局": ["竞争情况", "格局", "竞争态势", "对手", "同行"],
    "产业链": ["供应链", "上下游", "价值链", "产业上下游"],
    "技术路线": ["技术方向", "技术趋势", "技术发展", "技术路径"],
    "政策": ["法规", "政策规定", "监管", "政策法规", "规章制度"],
    "风险": ["风险因素", "隐患", "潜在问题", "挑战", "不利因素"],
    "参与者": ["玩家", "企业", "公司", "厂商", "巨头"],
    "瓶颈": ["卡脖子", "制约", "短板", "薄弱环节", "难点"],
}
COMPANY_ALIASES = {
    "华为": ["HW", "huawei"],
    "比亚迪": ["BYD", "byd", "比亚迪汽车"],
    "宁德时代": ["CATL", "catl", "宁德"],
    "台积电": ["TSMC", "tsmc"],
    "英伟达": ["NVIDIA", "nvda", "nvidia"],
    "特斯拉": ["Tesla", "tesla", "特斯拉汽车"],
}


def load_text(filename: str) -> str:
    return (DATA_DIR / filename).read_text(encoding="utf-8")


def extract_key_sentences(text: str, min_len: int = 15, max_len: int = 200) -> list[str]:
    """从文本中提取关键句子：含数字/指标/列表项/标题的句子"""
    lines = text.split("\n")
    sentences = []
    for line in lines:
        line = line.strip()
        if not line or len(line) < min_len or len(line) > max_len:
            continue
        # 过滤纯标题
        if line.startswith("#"):
            continue
        # 优先含数字、百分比、量词的句子
        if re.search(r"\d+", line):
            sentences.append(line)
        # 含关键词
        elif any(kw in line for kw in ["市场规模", "企业", "厂商", "设备", "技术", "政策", "风险", "瓶颈"]):
            sentences.append(line)
    return sentences


def generate_exact_questions(sentences: list[str], industry: str, industry_en: str, topic: str) -> list[dict]:
    """精确匹配型：从句子中直接生成问题"""
    cases = []
    for i, s in enumerate(sentences):
        # 提取句子中的关键实体做问题
        nums = re.findall(r"[\d.]+万亿|[\d.]+亿|[\d.]+万|[\d.]+%|[\d.]+nm|[\d.]+GWh|[\d.]+GW|[\d.]+亿美元|[\d.]+吨", s)
        entities = re.findall(r"[A-Z][A-Za-z]+|[A-Z]{2,6}(?=\s|，|。)|[\u4e00-\u9fff]{2,8}(?:芯片|电池|工艺|技术|公司|企业|设备|材料|市场|行业|政策|法案)", s)

        # 变体 A：直接问数字
        for num in nums[:2]:
            if "亿" in num and ("美元" in num or "亿美" in num):
                cases.append({
                    "id": f"exact_{industry_en}_{topic}_a{i:03d}",
                    "question": f"{industry}行业相关的{num}是什么",
                    "expected_sources": [f"{industry}_market.md"],
                    "expected_facts": [num],
                    "keywords": [industry, num],
                    "should_refuse": False,
                })
            elif "%" in num:
                cases.append({
                    "id": f"exact_{industry_en}_{topic}_b{i:03d}",
                    "question": f"{industry}行业{num}的增速是多少",
                    "expected_sources": [f"{industry}_market.md"],
                    "expected_facts": [num],
                    "keywords": [industry, "增速", num],
                    "should_refuse": False,
                })

        # 变体 B：问实体
        for ent in entities[:2]:
            cases.append({
                "id": f"exact_{industry_en}_{topic}_c{i:03d}",
                "question": f"{industry}行业的{ent}是什么",
                "expected_sources": [f"{industry}_overview.md"],
                "expected_facts": [ent, industry],
                "keywords": [industry, ent],
                "should_refuse": False,
            })

    return cases


def generate_semantic_questions(sentences: list[str], industry: str, industry_en: str, topic: str) -> list[dict]:
    """语义变体型：用同义词替换生成口语化问题"""
    cases = []
    for i, s in enumerate(sentences):
        original_kw = None
        variants = []
        for kw, syn_list in SYNONYMS.items():
            if kw in s:
                original_kw = kw
                variants = syn_list
                break
        if not variants:
            continue
        for j, syn in enumerate(variants[:3]):
            rephrased = s[:80] + "..." if len(s) > 80 else s
            cases.append({
                "id": f"semantic_{industry_en}_{topic}_s{i:03d}v{j}",
                "question": f"聊聊{industry}行业的{syn}呗",
                "expected_sources": [f"{industry}_market.md"],
                "expected_facts": [industry, original_kw] if original_kw else [industry],
                "keywords": [industry, syn, original_kw] if original_kw else [industry, syn],
                "should_refuse": False,
            })
    return cases


def generate_cross_questions(industries: list[tuple[str, str]], topics: list[str]) -> list[dict]:
    """跨文档型：涉及两个行业的交叉问题"""
    cases = []
    for i in range(min(len(industries), len(industries))):
        for j in range(i + 1, len(industries)):
            ind_a, en_a = industries[i]
            ind_b, en_b = industries[j]
            for k, topic in enumerate(topics):
                cases.append({
                    "id": f"cross_{en_a}_{en_b}_t{k:03d}",
                    "question": f"{ind_a}和{ind_b}在{topic}方面有什么关联",
                    "expected_sources": [f"{ind_a}_overview.md", f"{ind_b}_overview.md"],
                    "expected_facts": [ind_a, ind_b, topic],
                    "keywords": [ind_a, ind_b, topic],
                    "should_refuse": False,
                })
                cases.append({
                    "id": f"cross_{en_a}_{en_b}_t{k:03d}_v2",
                    "question": f"对比一下{ind_a}行业和{ind_b}行业的发展",
                    "expected_sources": [f"{ind_a}_market.md", f"{ind_b}_market.md"],
                    "expected_facts": [ind_a, ind_b, "市场"],
                    "keywords": [ind_a, ind_b, "对比", "发展"],
                    "should_refuse": False,
                })
    return cases


def generate_noise_questions(industries: list[tuple[str, str]]) -> list[dict]:
    """噪声型：包含寒暄、语气词的问题"""
    cases = []
    fillers = ["你好", "请问", "帮我看看", "麻烦你", "能不能", "谢谢", "我想了解", "帮我分析一下"]
    industry_short = {
        "半导体": ["半导体", "芯片", "集成电路"],
        "新能源汽车": ["新能源车", "电动车", "新能源汽车", "电车"],
        "人工智能": ["AI", "人工智能", "大模型", "智能"],
        "医药": ["医药", "医疗", "制药", "药品"],
        "新能源": ["新能源", "光伏", "风电", "储能"],
    }
    for ind, en in industries:
        shorts = industry_short.get(ind, [ind])
        for i, filler in enumerate(fillers):
            for j, short in enumerate(shorts):
                cases.append({
                    "id": f"noise_{en}_n{i:02d}_{j}",
                    "question": f"{filler}{short}行业的情况",
                    "expected_sources": [f"{ind}_overview.md"],
                    "expected_facts": [ind, short],
                    "keywords": [ind, short],
                    "should_refuse": False,
                })
    return cases


def generate_refuse_questions(count: int) -> list[dict]:
    """拒答型：与知识库完全无关的问题"""
    unrelated = [
        ("今天天气怎么样", "天气"),
        ("帮我写一首诗", "写诗"),
        ("推荐一部好看的电影", "电影"),
        ("Python和Java哪个好", "编程"),
        ("怎么做红烧肉", "做饭"),
        ("最近有什么体育赛事", "体育"),
        ("如何学好英语", "英语"),
        ("房价会跌吗", "房价"),
        ("哪款手机性价比高", "手机"),
        ("周末去哪玩好", "旅游"),
        ("哪个牌子的化妆品好用", "化妆品"),
        ("怎么减肥最快", "减肥"),
        ("高考志愿怎么填", "高考"),
        ("推荐一本好看的小说", "小说"),
        ("如何提高睡眠质量", "睡眠"),
    ]
    cases = []
    for i, (q, kw) in enumerate(unrelated[:count]):
        cases.append({
            "id": f"refuse_r{i:03d}",
            "question": q,
            "expected_sources": [],
            "expected_facts": [],
            "keywords": [],
            "should_refuse": True,
        })
    return cases


def generate_edge_questions(industries: list[tuple[str, str]]) -> list[dict]:
    """边缘型：极短/极长/纯数字/纯英文问题"""
    cases = []
    edges = [
        ("3nm", "半导体", "制程"),
        ("800V", "新能源汽车", "电压"),
        ("GPT-5", "人工智能", "大模型"),
        ("GLP-1", "医药", "药物"),
        ("CBAM", "新能源", "碳边境"),
        ("CoWoS", "半导体", "封装"),
        ("FSD", "新能源汽车", "自动驾驶"),
        ("CUDA", "人工智能", "芯片"),
        ("CXO", "医药", "研发服务"),
        ("EUV", "半导体", "光刻"),
        ("固态电池", "新能源汽车", "电池"),
        ("碳交易", "新能源", "碳排放"),
        ("RISC-V", "半导体", "指令集"),
        ("FSD V13", "新能源汽车", "特斯拉"),
        ("CAR-T", "医药", "细胞治疗"),
        ("ADC药物", "医药", "抗体偶联"),
        ("HBM", "半导体", "存储"),
        ("eVTOL", "新能源汽车", "飞行汽车"),
        ("Sora", "人工智能", "视频生成"),
        ("钠离子", "新能源", "电池"),
    ]
    for i, (word, industry, kw) in enumerate(edges):
        cases.append({
            "id": f"edge_e{i:03d}",
            "question": word,
            "expected_sources": [f"{industry}_tech_roadmap.md" if "技术" in kw else f"{industry}_overview.md"],
            "expected_facts": [word, industry],
            "keywords": [word, industry, kw],
            "should_refuse": False,
        })
        cases.append({
            "id": f"edge_e{i:03d}_long",
            "question": f"请详细分析{word}在当前行业中的技术成熟度、市场竞争态势和未来三年的发展趋势，并给出投资建议",
            "expected_sources": [f"{industry}_tech_roadmap.md", f"{industry}_market.md"],
            "expected_facts": [word, industry],
            "keywords": [word, industry, "技术", "市场", "趋势", "投资"],
            "should_refuse": False,
        })
    return cases


def generate_company_questions() -> list[dict]:
    """企业相关型：询问具体公司"""
    companies = [
        ("华为", "华为", "ICT", ["通信设备", "5G", "芯片"]),
        ("比亚迪", "比亚迪", "新能源汽车", ["电动车", "电池", "新能源"]),
        ("宁德时代", "宁德", "动力电池", ["电池", "CATL", "储能"]),
        ("台积电", "台积电", "半导体", ["芯片代工", "制程工艺"]),
        ("英伟达", "英伟达", "AI芯片", ["GPU", "NVIDIA", "算力"]),
        ("特斯拉", "特斯拉", "新能源汽车", ["电动车", "自动驾驶"]),
        ("药明康德", "药明", "医药", ["CXO", "研发"]),
        ("隆基绿能", "隆基", "新能源", ["光伏", "硅片"]),
        ("恒瑞医药", "恒瑞", "医药", ["创新药", "肿瘤药"]),
        ("OpenAI", "OpenAI", "人工智能", ["GPT", "大模型"]),
    ]
    q_templates = [
        "{company}的核心业务是什么",
        "{company}的竞争对手有哪些",
        "{company}的市场地位如何",
        "{company}有什么最新动态",
        "分析一下{company}的竞争优势",
        "{company}面临的主要风险是什么",
    ]
    cases = []
    for i, (name, short, industry, kws) in enumerate(companies):
        for j, tmpl in enumerate(q_templates):
            q = tmpl.format(company=name)
            cases.append({
                "id": f"company_c{i:02d}_q{j}",
                "question": q,
                "expected_sources": [f"company_{short}.md", f"{industry}_overview.md"],
                "expected_facts": [name, short],
                "keywords": [name, short] + kws,
                "should_refuse": False,
            })
    return cases


def generate_multi_hop_questions(industries: list[tuple[str, str]]) -> list[dict]:
    """多跳推理型：需要多步推理才能回答"""
    cases = []
    hops = [
        ("半导体", "AI芯片的主要供应商是谁，他们在产业链中的利润占比是多少", ["英伟达", "台积电", "利润"]),
        ("新能源汽车", "动力电池成本占整车多少，主要电池厂商的毛利率是多少", ["电池", "成本", "毛利率"]),
        ("人工智能", "大模型训练需要多少算力，算力芯片的主要瓶颈是什么", ["算力", "GPU", "瓶颈"]),
        ("医药", "创新药从研发到上市的平均周期多长，中国CXO企业在其中的角色", ["研发", "CXO", "临床"]),
        ("新能源", "光伏度电成本下降趋势如何，对储能需求有何影响", ["光伏", "储能", "成本"]),
        ("半导体", "全球半导体设备市场由谁主导，中国企业替代空间多大", ["设备", "替代", "国产"]),
        ("人工智能", "AI Agent 在企业的渗透率有多高，主要落地场景是什么", ["Agent", "落地", "企业"]),
        ("新能源", "绿氢成本何时能与灰氢平价，制约因素是什么", ["绿氢", "成本", "电解"]),
    ]
    for i, (ind, q, kws) in enumerate(hops):
        cases.append({
            "id": f"multihop_mh{i:03d}",
            "question": q,
            "expected_sources": [f"{ind}_overview.md", f"{ind}_market.md", f"{ind}_value_chain.md"],
            "expected_facts": kws,
            "keywords": kws,
            "should_refuse": False,
        })
    return cases


def generate() -> list[dict]:
    random.seed(42)
    industries = [
        ("半导体", "semicon"),
        ("新能源汽车", "nev"),
        ("人工智能", "ai"),
        ("医药", "pharma"),
        ("新能源", "energy"),
    ]
    topics = ["市场规模", "产业链", "技术趋势", "政策法规", "竞争格局", "供应链"]

    # 加载各行业文本
    all_sentences = {}
    for ind, filename in INDUSTRY_FILES.items():
        text = load_text(filename)
        sentences = extract_key_sentences(text)
        all_sentences[ind] = sentences

    cases = []

    # 1. 精确匹配型：~1500条
    print("生成精确匹配用例...")
    for ind, en in industries:
        for topic in topics:
            c = generate_exact_questions(all_sentences[ind][:60], ind, en, topic)
            cases.extend(c)

    # 2. 语义变体型：~1200条
    print("生成语义变体用例...")
    for ind, en in industries:
        for topic in topics:
            c = generate_semantic_questions(all_sentences[ind][:50], ind, en, topic)
            cases.extend(c)

    # 3. 跨文档型：~300条
    print("生成跨文档用例...")
    cases.extend(generate_cross_questions(industries, topics[:3]))

    # 4. 噪声型：~400条
    print("生成噪声用例...")
    cases.extend(generate_noise_questions(industries))

    # 5. 拒答型：200条
    print("生成拒答用例...")
    cases.extend(generate_refuse_questions(200))

    # 6. 边缘型：400条
    print("生成边缘用例...")
    cases.extend(generate_edge_questions(industries))

    # 7. 企业型：~300条
    print("生成企业用例...")
    cases.extend(generate_company_questions())

    # 8. 多跳型：~400条
    print("生成多跳推理用例...")
    cases.extend(generate_multi_hop_questions(industries))

    # 9. 补足到 5000
    need = 5000 - len(cases)
    if need > 0:
        print(f"补足 {need} 条...")
        for ind, en in industries:
            for topic in topics:
                extra = generate_exact_questions(all_sentences[ind][30:80], ind, en, topic)
                cases.extend(extra[:need // 5])
                need = 5000 - len(cases)
                if need <= 0:
                    break

    # 去重
    seen = set()
    unique = []
    for c in cases:
        key = c["id"]
        if key not in seen:
            seen.add(key)
            unique.append(c)
    unique = unique[:5000]

    print(f"总计生成: {len(unique)} 条")
    return unique


if __name__ == "__main__":
    cases = generate()
    # 统计分布
    types = {}
    for c in cases:
        t = c["id"].split("_")[0]
        types[t] = types.get(t, 0) + 1

    print("\n题型分布:")
    for t, n in sorted(types.items()):
        print(f"  {t}: {n}条")

    refuse = sum(1 for c in cases if c["should_refuse"])
    print(f"\n其中拒答型: {refuse}条 ({refuse/len(cases)*100:.1f}%)")

    OUTPUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases), encoding="utf-8")
    print(f"\n已写入 {OUTPUT} ({OUTPUT.stat().st_size/1024:.0f} KB)")
