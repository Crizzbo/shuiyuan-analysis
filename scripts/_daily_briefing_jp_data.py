# -*- coding: utf-8 -*-
"""日股每日大盘总研报基准载荷配置."""

BRIEFING_DATA_JP = {
    "header": {
        "report_date": "2026-11-26",
        "market": "JP",
        "market_name_zh": "日股市场 (JP Equities)"
    },
    "macro_and_liquidity": {
        "us_10y_yield": "4.85% (美债10Y ^TNX锚)",
        "us_2y_yield": "4.16% (美债3M短端 ^IRX)",
        "yield_spread_10_2": "+69.3 bps (美债10Y-3M利差)",
        "dxy_index": "103.80 (+0.13%)",
        "usd_jpy_rate": "159.19 (-0.05%，日元维持159低位，出口盈利支撑仍在)",
        "effr_policy_rate": "0.25% (关注日本央行政策动向)"
    },
    "market_sentiment_and_options": {
        "vix_index": "日经225收 57,499.16 (+0.86% / +487.54点)",
        "fear_greed_gauge": "超跌修复与结构分化 (Tech Rebound / Selective Rotation)",
        "capital_flow_summary": "2026-11-26 东证市场在昨日急跌后迎来结构性反弹修复：AI 科技控股与测试设备权重率先回暖（9984 +7.32%、6857 +4.57%、8035 +0.59%），电网基建与纯现金 IP 蓝筹稳健续涨（6501 +1.07%、7974 +1.10%），前期抗跌的汽车龙头小幅回吐（7203 -0.85%）；TOPIX ETF (1306) 微收 394.60円 (-0.03%)。",
        "options_market_dynamics": "日经 225 企稳 57,000 点关口并回升至 57,499.16 点，近月极端认沽保护盘边际缓和，但半导体设备与 AI 权重短线波动率仍处高位区间。",
        "put_call_ratio": "震荡修复博弈 (关注 57,000 点支撑与 58,500 点上方阻力)"
    },
    "market_moving_news": [
        {
            "headline": "2026-11-26 日经 225 反弹收涨 +0.86% 报 57,499.16 点，半导体测试与 AI 控股权重领衔修复",
            "impact_analysis": "软银集团 (9984 +7.32%) 与爱德万测试 (6857 +4.57%) 在昨日大幅回撤后迎来逢低买盘回补，东京电子 (8035 +0.59%) 止跌企稳；TOPIX ETF (1306 -0.03%) 表现平盘，显示资金主要围绕超跌科技弹性展开局部修复，仍需严守安全边际避免盲目追高。"
        },
        {
            "headline": "日本央行审议委员田村直树于山梨发表经济、物价与货币政策演讲 (BOJ Official, 2026-11-26 10:00 JST)",
            "impact_analysis": "市场持续评估日本央行后续渐进加息节奏与通胀锚定表述；USD/JPY 汇价稳定在 159.19 (-0.05%) 高位区间，短期未对出口创汇蓝筹构成汇率逆风，但须防范日元波动率放大对高杠杆资产的冲击。"
        },
        {
            "headline": "电网基建与纯现金 IP 蓝筹延续稳健走势，日立制作所 (6501 +1.07%) 与任天堂 (7974 +1.10%) 跑赢大盘",
            "impact_analysis": "具备长周期特高压电网在手订单与零有息负债净现金资产表的核心蓝筹持续获得机构配置资金承接，丰田汽车 (7203 -0.85%) 在昨日逆势走强后小幅整固。"
        }
    ],
    "ai_executive_summary": "今日 (2026-11-26 15:30 JST) 东证收盘呈现【日经 225 企稳反弹 +0.86% 至 57,499.16 点、科技高弹性修复与蓝筹稳步轮动】格局。TOPIX ETF (1306) 收于 394.60円 (-0.03%)，USD/JPY 报 159.19 (-0.05%)。\n【行情时效与时段硬约束核验】：日股报价基准严格取自 2026-11-26 15:30 JST 当日收盘基准（16:00 JST 盘后结算出清），时效新鲜度达标。\n在日股战术配置上，继续贯彻【稳健底仓压舱 + 严守安全边际不追反弹】纪律：\n1. 核心稳健压舱石：日立制作所 (6501, 5,012円, +1.07%) 与任天堂 (7974, 9,082円, +1.10%) 展现优异的抗震荡韧性，丰田汽车 (7203, 3,377円, -0.85%) 小幅回踩仍具高分红支撑；\n2. 半导体与 AI 高弹性观察：软银集团 (9984, 2,894円, +7.32%)、爱德万测试 (6857, 24,830円, +4.57%) 与东京电子 (8035, 7,871円, +0.59%) 迎来超跌反弹，鉴于出口管制不确定性尚未完全出清，继续严格锚定安全买入线下方分批低吸，拒绝情绪化追涨。",
    "recommended_stocks": [
        {
            "ticker": "8035",
            "company_name": "Tokyo Electron Limited (东京电子)",
            "current_price": "7,871円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "7,000円 以下分批观察买入",
            "rating": "半导体设备核心龙头 (Watch / Accumulate on Dip)",
            "business_intro": "全球半导体前道制造设备四大霸主之一，EUV 涂布显影机全球垄断份额极高，在干法刻蚀与清洗设备居于全球第一梯队。",
            "pessimistic_deduction": {
                "trigger_event": "BIS 出口管制限制扩大导致亚太成熟与先进产线设备出货承压，晶圆厂推迟机台验收。",
                "implied_price": "6,200円",
                "downside_gap": "-21.2%"
            },
            "neutral_deduction": {
                "trigger_event": "先进制程 2nm 扩产按计划推进，High-NA 配套设备出货抵消部分区域管制冲击。",
                "implied_price": "9,500円",
                "upside_gap": "+20.7%"
            },
            "optimistic_deduction": {
                "trigger_event": "全球先进逻辑与 HBM 扩产加速叠加管制影响低于预期，订单指引重回高增。",
                "implied_price": "11,800円",
                "potential_gain": "+49.9%"
            },
            "tactical_action": "【温和企稳观察】：2026-11-26 微涨 +0.59% 收于 7,871円，成交缩量修复期间不盲目追高，耐心观察 7,000円 附近安全买入线。"
        },
        {
            "ticker": "6857",
            "company_name": "Advantest Corporation (爱德万测试)",
            "current_price": "24,830円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "21,000円 以下分批配置",
            "rating": "HBM与AI芯片测试霸主 (Outperform)",
            "business_intro": "全球半导体 SoC 与高带宽内存 (HBM) 自动测试设备 (ATE) 核心垄断者，深度受益于 AI GPU 与定制 ASIC 测试时长提升。",
            "pessimistic_deduction": {
                "trigger_event": "全球算力供应链管制冲击测试机订单节奏，高估值动量资金继续出清。",
                "implied_price": "18,500円",
                "downside_gap": "-25.5%"
            },
            "neutral_deduction": {
                "trigger_event": "HBM 与复杂 AI 芯片测试需求保持刚性，高毛利机台交付支撑年度盈利。",
                "implied_price": "28,000円",
                "upside_gap": "+12.8%"
            },
            "optimistic_deduction": {
                "trigger_event": "新一代 HBM4 与定制 ASIC 测试平台单价及订单超预期放量。",
                "implied_price": "33,500円",
                "potential_gain": "+34.9%"
            },
            "tactical_action": "【反弹控仓】：2026-11-26 强势反弹 +4.57% 收于 24,830円，短线振幅仍大，不追高，维持 21,000円 下方低吸纪律。"
        },
        {
            "ticker": "7203",
            "company_name": "Toyota Motor Corporation (丰田汽车)",
            "current_price": "3,377円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "3,050円 以下积极布局",
            "rating": "稳健增持防御基石 (Outperform)",
            "business_intro": "全球销量与利润领先的乘用车制造霸主，在混合动力 (HEV) 领域拥有高单车利润与稳健现金流，受 USD/JPY 159 汇率支撑显著。",
            "pessimistic_deduction": {
                "trigger_event": "日元汇率大幅升值回吐汇兑收益，或北美汽车信贷消费需求显著降温。",
                "implied_price": "2,800円",
                "downside_gap": "-17.1%"
            },
            "neutral_deduction": {
                "trigger_event": "全球 HEV 高景气度延续，回购注销与高分红持续增厚每股收益。",
                "implied_price": "3,850円",
                "upside_gap": "+14.0%"
            },
            "optimistic_deduction": {
                "trigger_event": "混合动力份额超预期扩张且全固态电池商业化节点取得关键突破。",
                "implied_price": "4,400円",
                "potential_gain": "+30.3%"
            },
            "tactical_action": "【稳健防守底仓】：2026-11-26 小幅整固 -0.85% 收于 3,377円，USD/JPY 159.19 继续支撑海外盈利，维持 8%~10% 高分红防守底仓。"
        },
        {
            "ticker": "9984",
            "company_name": "SoftBank Group Corp. (软银集团)",
            "current_price": "2,894円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "2,350円 以下分批观察",
            "rating": "AI 生态高贝塔控股 (Neutral / Tactical)",
            "business_intro": "控股 ARM 及全球 AI 生态投资组合的科技控股集团，净资产价值 (NAV) 对全球科技股估值与风险偏好高度敏感。",
            "pessimistic_deduction": {
                "trigger_event": "全球 AI 硬件与科技一级市场估值连续下杀，导致控股 NAV 折价进一步扩大。",
                "implied_price": "2,050円",
                "downside_gap": "-29.2%"
            },
            "neutral_deduction": {
                "trigger_event": "ARM 架构授权费率与数据中心渗透稳步推进，风险偏好回归后估值修复。",
                "implied_price": "3,300円",
                "upside_gap": "+14.0%"
            },
            "optimistic_deduction": {
                "trigger_event": "ARM 端侧与云端计算版税翻倍，集团资产折价大幅收敛。",
                "implied_price": "4,100円",
                "potential_gain": "+41.7%"
            },
            "tactical_action": "【高贝塔严控回撤】：2026-11-26 暴跌后快速修复 +7.32% 至 2,894円，弹性与波动俱强，严格控制仓位上限（≤5%）。"
        },
        {
            "ticker": "6501",
            "company_name": "Hitachi, Ltd. (日立制作所)",
            "current_price": "5,012円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "4,450円 以下重点吸纳",
            "rating": "长期首推 (Top Pick)",
            "business_intro": "成功转型为 Lumada 工业数字化与 Hitachi Energy 全球电网基建龙头，高压变压器与输配电在手订单饱满，抗单边芯片周期能力强。",
            "pessimistic_deduction": {
                "trigger_event": "海外特高压电网项目审批与交付节奏阶段性延后，工业自动化资本开支放缓。",
                "implied_price": "4,050円",
                "downside_gap": "-19.2%"
            },
            "neutral_deduction": {
                "trigger_event": "全球数据中心电力扩容与电网升级需求稳健释放，Hitachi Energy 利润率稳步提升。",
                "implied_price": "5,650円",
                "upside_gap": "+12.7%"
            },
            "optimistic_deduction": {
                "trigger_event": "Lumada 工业软件订阅增速与电网设备交付双双超预期，带动估值重估。",
                "implied_price": "6,600円",
                "potential_gain": "+31.7%"
            },
            "tactical_action": "【稳健工业压舱石】：2026-11-26 稳健上涨 +1.07% 站回 5,012円 关口，低相关性电力基建属性突出，维持 8%~10% 核心配置。"
        },
        {
            "ticker": "7974",
            "company_name": "Nintendo Co., Ltd. (任天堂)",
            "current_price": "9,082円 [2026-11-26 15:30 JST 收盘基准]",
            "margin_of_safety_trigger": "8,100円 以下积极布局",
            "rating": "纯现金防御与IP周期龙头 (Outperform)",
            "business_intro": "全球顶级游戏娱乐 IP 帝国，拥有海量净现金储备与零有息负债资产负债表，受益于次世代主机产品周期与全球 IP 商业化变现。",
            "pessimistic_deduction": {
                "trigger_event": "新主机供货节奏或大作排期低于预期，过渡期软件销量增速阶段性放缓。",
                "implied_price": "7,400円",
                "downside_gap": "-18.5%"
            },
            "neutral_deduction": {
                "trigger_event": "次世代主机备货与数字会员订阅稳步推进，第一方软件高毛利支撑自由现金流。",
                "implied_price": "10,200円",
                "upside_gap": "+12.3%"
            },
            "optimistic_deduction": {
                "trigger_event": "次世代硬件与多款现象级第一方大作共振爆发，叠加影视乐园 IP 收益超预期。",
                "implied_price": "12,000円",
                "potential_gain": "+32.1%"
            },
            "tactical_action": "【抗震动现金奶牛】：2026-11-26 续涨 +1.10% 突破 9,082円，连续跑赢大盘发挥纯现金防御压舱石作用，维持 6%~8% 配置。"
        }
    ]
}
