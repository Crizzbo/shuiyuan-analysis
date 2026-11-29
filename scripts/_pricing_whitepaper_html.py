# -*- coding: utf-8 -*-
"""定价与计量经济学模型体系白皮书 HTML 渲染器."""

def generate_html_content() -> str:
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>水源股票投研系统全量金融定价模型、计算公式原理与升级路线全景白皮书 (2026-10-15)</title>
<style>
  @page {
    size: A4;
    margin: 12mm 14mm 12mm 14mm;
  }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    color: #1a202c;
    background: #ffffff;
    line-height: 1.55;
    font-size: 11.5px;
    margin: 0;
    padding: 0;
  }
  .header {
    border-bottom: 2.5px solid #2b6cb0;
    padding-bottom: 8px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
  }
  .title-main {
    font-size: 20px;
    font-weight: 800;
    color: #1a202c;
    letter-spacing: -0.3px;
  }
  .title-sub {
    font-size: 12px;
    color: #2b6cb0;
    font-weight: 600;
    margin-top: 3px;
  }
  .badge {
    background: #ebf8ff;
    border: 1px solid #bee3f8;
    color: #2b6cb0;
    padding: 3px 8px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
  }
  .section {
    margin-bottom: 16px;
    page-break-inside: avoid;
  }
  .section-title {
    font-size: 14px;
    font-weight: 700;
    color: #2d3748;
    border-bottom: 1.5px solid #e2e8f0;
    padding-bottom: 4px;
    margin-bottom: 10px;
    margin-top: 18px;
    display: flex;
    align-items: center;
  }
  .section-title::before {
    content: "";
    display: inline-block;
    width: 4px;
    height: 14px;
    background: #2b6cb0;
    margin-right: 6px;
    border-radius: 2px;
  }
  .sub-title {
    font-size: 12.5px;
    font-weight: 700;
    color: #2b6cb0;
    margin-top: 10px;
    margin-bottom: 6px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 12px;
    font-size: 10.5px;
  }
  th, td {
    border: 1px solid #e2e8f0;
    padding: 6px 8px;
    text-align: left;
  }
  th {
    background: #f7fafc;
    font-weight: 700;
    color: #4a5568;
  }
  tr:nth-child(even) {
    background: #fcfdfd;
  }
  .formula-box {
    background: #f8fafc;
    border-left: 3px solid #3182ce;
    padding: 8px 12px;
    margin: 8px 0;
    font-family: "Cascadia Code", Consolas, "Courier New", monospace;
    font-size: 11px;
    color: #2d3748;
  }
  .alert-box {
    background: #fffaf0;
    border-left: 3px solid #dd6b20;
    padding: 8px 12px;
    margin: 8px 0;
    font-size: 11px;
    color: #7b341e;
  }
  .success-box {
    background: #f0fff4;
    border-left: 3px solid #38a169;
    padding: 8px 12px;
    margin: 8px 0;
    font-size: 11px;
    color: #22543d;
  }
  .footer {
    border-top: 1px solid #e2e8f0;
    padding-top: 8px;
    margin-top: 20px;
    font-size: 10px;
    color: #a0aec0;
    display: flex;
    justify-content: space-between;
  }
  ul, ol {
    margin-top: 4px;
    margin-bottom: 8px;
    padding-left: 20px;
  }
  li {
    margin-bottom: 4px;
  }
  code {
    background: #edf2f7;
    padding: 1px 4px;
    border-radius: 3px;
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 10.5px;
    color: #c53030;
  }
</style>
</head>
<body>

<div class="header">
  <div>
    <div class="title-main">水源股票投研系统全量金融定价模型、计算公式原理与升级路线全景白皮书</div>
    <div class="title-sub">系统现有 35+ 项定价与量化公式全景梳理 · 底层金融数学原理剖析 · 华尔街买方标准查缺补漏 · 下一代升级工程蓝图</div>
  </div>
  <div class="badge">密级：买方量化投研内部审阅 | 2026-10-15</div>
</div>

<div class="alert-box">
  <strong>【核心导读与整改遵循】</strong>：本白皮书系统性总结了水源投研系统目前在产线上运行的全部 35+ 项定价与量化计算模型（涵盖 DCF、EBO 剩余收益、反向 DCF、rNPV、CRR 美式期权二叉树、Merton 跳跃扩散、做市商负 Gamma、宏观 WACC 传导、巴菲特所有者收益、法证穿透五刀、异动六因子归因等）。同时严格对标华尔街顶级买方机构标准，深度查摆出固定收益信用违约、组合事前在险价值 VaR、蒙特卡洛参数连续分布模拟、期权波动率偏斜曲面以及强周期行业跨周期中枢正常化等 5 大核心缺口，并制定了代码级升级工程实施方案。
</div>

<div class="section-title">第一章：系统现有全量定价与量化模型全景总览 (8 大领域 35+ 项核心模型)</div>
<table>
  <thead>
    <tr>
      <th style="width: 12%;">领域分类</th>
      <th style="width: 15%;">核心定价 / 计算模型</th>
      <th style="width: 28%;">核心功能与买方实战定位</th>
      <th style="width: 25%;">代码落地位置</th>
      <th style="width: 20%;">输出指标概要</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td rowspan="7"><strong>1. 绝对估值与现金流折现</strong></td>
      <td><code>multistage_dcf</code></td>
      <td>多阶段自由现金流折现 (FCFF 使用 WACC / FCFE 使用股权成本)</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>企业价值 EV、股权价值、每股内在价值、终值占比</td>
    </tr>
    <tr>
      <td><code>residual_income</code></td>
      <td>清洁盈余剩余收益模型 (EBO)，账面净资产 + 超额收益折现</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>逐年剩余收益现值、期末超额净现值、每股内在价值</td>
    </tr>
    <tr>
      <td><code>reverse_dcf</code></td>
      <td>现行市价反向二分法推演市场隐含增长率预期</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>隐含复合增长率 (Implied CAGR)、收敛状态</td>
    </tr>
    <tr>
      <td><code>biotech_rnpv</code></td>
      <td>创新药与研发管线风险调整净现值 (POS 概率加权折现)</td>
      <td><code>finance_tools/unit_economics_engine.py</code></td>
      <td>管线 rNPV 总值、净现金、专有平台溢价、每股公允价</td>
    </tr>
    <tr>
      <td><code>reit_bridge</code></td>
      <td>房地产信托调整桥 (Net Income → FFO → AFFO 逐级测算)</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>FFO、AFFO、每股真实可分红造血能力</td>
    </tr>
    <tr>
      <td><code>nav</code></td>
      <td>资产净值重置折现模型 (重置成本法与清算价值测算)</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>资产净值公允价值、每股 NAV 清算底价</td>
    </tr>
    <tr>
      <td><code>hardware_volume_price</code></td>
      <td>硬件制造量价拆解模型 ($P \times Q$ 出货量/ASP/BOM 拆解)</td>
      <td><code>finance_tools/unit_economics_engine.py</code></td>
      <td>各细分线营收、结构性综合毛利率</td>
    </tr>
    <tr>
      <td rowspan="3"><strong>2. 相对估值与预期差</strong></td>
      <td><code>multiple_valuation</code></td>
      <td>企业口径与股权口径目标倍数估值桥 (EV/S, EV/EBITDA, P/E)</td>
      <td><code>finance_tools/valuation.py</code></td>
      <td>EV 目标值、扣除净债务后的每股公允价</td>
    </tr>
    <tr>
      <td><code>peer_benchmark</code></td>
      <td>同赛道对标企业横向排位与分位数折溢价矩阵</td>
      <td><code>finance_tools/peer_benchmark_engine.py</code></td>
      <td>同行中位数倍数、百分位排位 (Percentile)、溢价率</td>
    </tr>
    <tr>
      <td><code>consensus_surprise</code></td>
      <td>卖方与买方暗盘预期差、预测动量与预期透支惩罚</td>
      <td><code>finance_tools/consensus_surprise_engine.py</code></td>
      <td>EPS/营收超预期 %、Whisper 差、透支惩罚阻尼</td>
    </tr>
    <tr>
      <td rowspan="2"><strong>3. 资本成本与宏观冲击</strong></td>
      <td><code>wacc</code></td>
      <td>市值加权平均资本成本模型 (CAPM 股权成本与债务税盾)</td>
      <td><code>finance_tools/basic.py</code></td>
      <td>前瞻加权平均资本成本 (WACC)</td>
    </tr>
    <tr>
      <td><code>macro_shock_transmission</code></td>
      <td>日元套息平仓去杠杆、危机相关性收敛与 WACC 贝塔加压</td>
      <td><code>finance_tools/macro_shock_transmission_engine.py</code></td>
      <td>套息平仓指数、危机相关性乘数、加压后 WACC、折价幅</td>
    </tr>
    <tr>
      <td rowspan="5"><strong>4. 期权定价与微观博弈</strong></td>
      <td><code>crr_tree</code></td>
      <td>Cox-Ross-Rubinstein 美式期权二叉树逆向动态规划</td>
      <td><code>finance_tools/american_option_tree_engine.py</code></td>
      <td>美式期权公允价、提前行权临界价格边界</td>
    </tr>
    <tr>
      <td><code>bsm_european</code></td>
      <td>Black-Scholes-Merton 欧式期权基准解析解</td>
      <td><code>finance_tools/american_option_tree_engine.py</code></td>
      <td>欧式基准价、美式提前行权溢价 (Early Exercise Premium)</td>
    </tr>
    <tr>
      <td><code>merton_jump_diffusion</code></td>
      <td>Merton 泊松跳跃扩散模型 (刻画财报极端跳空厚尾补偿)</td>
      <td><code>finance_tools/american_option_tree_engine.py</code></td>
      <td>跳跃调整后期权价值、尾部暴跌补偿溢价</td>
    </tr>
    <tr>
      <td><code>microstructure_flow</code></td>
      <td>做空比例、回补天数、借券费率与空头轧空脆弱度 (0-100)</td>
      <td><code>finance_tools/microstructure_flow_engine.py</code></td>
      <td>做空占比 %、回补天数 DTC、轧空指数、内部人自购流向</td>
    </tr>
    <tr>
      <td><code>dealer_gamma_drag</code></td>
      <td>做市商负 Gamma 顺周期对冲抛盘与流动性冲击跌幅测算</td>
      <td><code>finance_tools/price_shock_attribution_engine.py</code></td>
      <td>做市商被迫顺势抛售股数、对股价冲击下折美元额</td>
    </tr>
    <tr>
      <td rowspan="4"><strong>5. 商业品质与法证穿透</strong></td>
      <td><code>buffett_owner_earnings</code></td>
      <td>巴菲特所有者收益穿透器 (严厉剥离维护性开支与 SBC 稀释)</td>
      <td><code>finance_tools/business_quality_and_moat_engine.py</code></td>
      <td>真实所有者收益、盈利品质系数 (Quality of Earnings)</td>
    </tr>
    <tr>
      <td><code>forensic_surgical_scalpel</code></td>
      <td>五刀法证级财报穿透手术刀 (受限现金/存货毒性/研发粉饰等)</td>
      <td><code>finance_tools/forensic_surgical_scalpel.py</code></td>
      <td>真实自由现金、存货跌价计提建议、综合估值下折折扣</td>
    </tr>
    <tr>
      <td><code>liquor_consumer_flesh</code></td>
      <td>白酒渠道批价出厂价倒挂指数、合同负债枯竭与提价权评分</td>
      <td><code>finance_tools/business_quality_and_moat_engine.py</code></td>
      <td>批价倒挂幅度 %、经销商打款意愿、真实提价权得分</td>
    </tr>
    <tr>
      <td><code>tech_hardware_flesh</code></td>
      <td>科技硬件存货周转天数 (DIO) 周期见顶与大客户脆弱度诊断</td>
      <td><code>finance_tools/business_quality_and_moat_engine.py</code></td>
      <td>DIO 变动天数、客户集中度脆弱度判定、研发资本化警报</td>
    </tr>
    <tr>
      <td><strong>6. 异动因果归因</strong></td>
      <td><code>price_shock_attribution</code></td>
      <td>股价异动六大微观驱动物理分解方程 (指引/杠杆/增发/SBC等)</td>
      <td><code>finance_tools/price_shock_attribution_engine.py</code></td>
      <td>各驱动因子在每股价格跌幅中贡献的具体美元额</td>
    </tr>
    <tr>
      <td><strong>7. 动态财务三表</strong></td>
      <td><code>integrated_three_statement</code></td>
      <td>资产负债表与现金流闭环联动动态模型与现金跑道耗尽测算</td>
      <td><code>finance_tools/integrated_three_statement_engine.py</code></td>
      <td>动态 OCF/FCF、营运资本占用、现金跑道剩余安全月数</td>
    </tr>
    <tr>
      <td rowspan="2"><strong>8. ETF 与大宗商品</strong></td>
      <td><code>etf_penetration</code></td>
      <td>指数 ETF 前十大成分股重叠度 (Jaccard/HHI) 与六因子暴露雷达</td>
      <td><code>financial_reporting/etf_penetration.py</code></td>
      <td>加权持仓重叠度 %、HHI 集中度、因子得分、复利费率损耗</td>
    </tr>
    <tr>
      <td><code>commodity_gold_framework</code></td>
      <td>黄金 10Y TIPS 实际利率与去美元化央行购金溢价定价模型</td>
      <td><code>financial_reporting/commodity_gold_framework.py</code></td>
      <td>黄金理论中枢、期现货基差、特级金矿 AISC 现金流弹性</td>
    </tr>
  </tbody>
</table>

<div class="section-title">第二章：现有核心计算公式的底层金融数学原理与作用深度剖析</div>

<div class="sub-title">2.1 多阶段现金流折现 (DCF) 与 Gordon 终值模型</div>
<div class="formula-box">
  EV = ∑ [ FCFF_t / (1 + WACC)^t ] + [ FCFF_N * (1 + g) ] / [ (WACC - g) * (1 + WACC)^N ]<br>
  Equity Value = EV - Net Debt = EV - (Total Debt - Unrestricted Cash)
</div>
<p><strong>底层金融学原理</strong>：资产的内在价值等于其在未来整个存续期内所能产生的自由现金流的现值总和。系统将企业生命周期划分为前 5 年显式离散预测期与后续永续成熟期。严格遵守会计口径配比契约：</p>
<ul>
  <li><strong>FCFF 口径</strong>：现金流尚未扣除利息支出，属于全资本提供者，折现率必须使用综合加权资本成本 (WACC)，计算出企业价值 (EV) 后再扣除净负债推导股权价值；</li>
  <li><strong>FCFE 口径</strong>：已扣除利息与净借款还本，完全归属于普通股股东，必须使用股权成本 (r_e) 折现，严禁二次扣除债务；</li>
  <li><strong>金融数学边界加固</strong>：永续增长率 g 必须严格小于折现率，分母硬设 max(0.01, WACC - g) 保护，防止极端参数下发生除零或除负错误；针对巨额回购资不抵债型企业实施有限责任非负保护。</li>
</ul>

<div class="sub-title">2.2 清洁盈余剩余收益模型 (Edwards-Bell-Ohlson, EBO Residual Income)</div>
<div class="formula-box">
  P_0 = B_0 + ∑ [ (NI_t - r_e * B_{t-1}) / (1 + r_e)^t ] + [ (ROE_{terminal} - r_e) * B_N ] / [ (r_e - g_{RI}) * (1 + r_e)^N ]
</div>
<p><strong>底层金融学原理</strong>：源自会计学清洁盈余假定（Clean Surplus Relation，账面净资产变动等于净利润减去净分红）。它表明企业的价值不仅仅等于账面净资产，而是账面净资产加上未来所有年份“超额经济收益（Economic Profit = 实际净利润 - 股东机会成本）”的折现现值。当企业 ROE 大于股权成本 r_e 时，企业在为股东创造真实的经济商誉。</p>

<div class="sub-title">2.3 CRR 美式期权二叉树逆向动态规划与 Merton 跳跃扩散</div>
<div class="formula-box">
  u = e^(σ√Δt), &nbsp; d = 1/u, &nbsp; p = [e^((r - q)Δt) - d] / [u - d]<br>
  V_{i,j} = max( Exercise_Value(S_{i,j}, K), &nbsp; e^(-rΔt) * [p * V_{i+1, j+1} + (1-p) * V_{i+1, j}] )<br>
  Early Exercise Premium = V_{American} - V_{European_BSM}
</div>
<p><strong>底层金融学原理</strong>：标准 Black-Scholes 闭式解只适用于欧式期权，而美股个股期权全为美式期权。在标的资产分配高额股息前夕，深度实值 Call 期权提前行权可以获取股息；在深度实值 Put 期权中，提前行权可以立即获得现金并在无风险利率下赚取利息。CRR 树通过网格离散化与逆向归纳，比较每一节点的“继续持有价值”与“立即行权价值”，精准锁定了<strong>提前行权临界价格边界与溢价金额</strong>。</p>

<div class="sub-title">2.4 巴菲特所有者收益与法证穿透五刀原理</div>
<div class="formula-box">
  Owner Earnings = GAAP Net Income + D&A - Maintenance CapEx - SBC - ΔWorking Capital<br>
  True Operating Income = Reported Operating Income - Capitalized R&D<br>
  Unrestricted Liquid Cash = Reported Cash - Restricted Cash (Notes) - Covenant Minimum
</div>
<p><strong>底层金融学原理</strong>：买方投研坚决不被企业表面会计利润迷惑。巴菲特所有者收益剥离了企业为了维持现有生产力而必须支出的维持性资本开支，并剔除了把员工薪水包装成股票增发的虚假造血 (SBC)；法证五刀进一步从报表附注中抽离出被质押受限的现金，并穿透存货产成品暴增背后的渠道塞货泡沫，直接从终端估值上施加硬核折扣。</p>

<div class="sub-title">2.5 股价异动微观驱动六因子物理分解方程</div>
<div class="formula-box">
  ΔP = ΔP_{guidance} + ΔP_{leverage} + ΔP_{dilution} + ΔP_{sbc} + ΔP_{wacc} + ΔP_{gamma}<br>
  DOL = 1 + [ (1 - margin) * FixedCostRatio ] / margin &nbsp; ⇒ &nbsp; ΔP_{leverage} = P_0 * (ΔRev% * DOL)<br>
  ΔP_{gamma} = 0.5 * (ForcedSellingShares / ADV)^0.6 * P_0
</div>
<p><strong>底层金融学原理</strong>：回答“为什么财报披露或事件发生后，股价会跌去指定金额”。本模型将每股价格落差拆解为经营杠杆 (DOL) 导致的利润非线性坍塌、指引下调对终值折现乘数的缩水、增发折价与货架抛压、以及做市商负 Gamma 在关键行权价被击穿后的顺周期追跌踩踏抛盘。</p>

<div class="section-title">第三章：严格对标华尔街买方顶级量化标准——系统还缺失什么？(5 大核心缺口)</div>

<div class="alert-box">
  <strong>【严厉自我审视】</strong>：尽管系统现有模型库已极具深度，但对比 Citadel、Millennium 等顶级量化与多策略买方标准，我们在固定收益信用风险、事前组合在险价值、连续随机模拟、高阶波动率曲面以及周期正常化估值上存在明显缺口：
</div>

<ol>
  <li><strong>缺口 1：固定收益信用违约与破产风险模型缺失</strong>
    <ul>
      <li><em>现状</em>：仅关注股权视角，负债仅作为扣减项，对高负债企业的信用违约边际极不敏感；</li>
      <li><em>缺失</em>：缺少 <strong>Merton (1974) 结构化信用模型</strong>（将公司股权视为以资产为标的、负债为行权价的看涨期权，求解违约距离 DD 与违约率 EDF）；缺少 <strong>Altman Z-Score 5 因子破产预警模型</strong>；缺少可转债纯债底价与转股权二元拆解定价。</li>
    </ul>
  </li>
  <li><strong>缺口 2：组合事前在险价值 (VaR/CVaR) 与多因子风险归因缺失</strong>
    <ul>
      <li><em>现状</em>：仅有事后夏普率、回撤等统计，缺少事前风险预算与头寸回撤上限约束；</li>
      <li><em>缺失</em>：缺少<strong>在险价值 (VaR) 与条件在险价值 (CVaR / Expected Shortfall)</strong>（参数法、历史模拟法）；缺少 <strong>Fama-French 五因子模型 (FF5) / Barra 风险模型</strong>对个股收益来源（市场、规模、价值、盈利质量、投资模式及特异纯 Alpha）的精确剥离；缺少风险平价 (Risk Parity) 配比算法。</li>
    </ul>
  </li>
  <li><strong>缺口 3：连续概率分布与蒙特卡洛参数随机模拟估值缺失</strong>
    <ul>
      <li><em>现状</em>：DCF 仅有 3 组离散静态情景，无法回答“股价低于内在价值的概率究竟是多少”；</li>
      <li><em>缺失</em>：缺少<strong>蒙特卡洛 10,000 次随机抽样估值模拟 (Monte Carlo DCF)</strong>，缺少将增速、利润率、WACC 设为相关联的随机分布并输出内在价值概率密度 (PDF) 与累积分布 (CDF) 曲线。</li>
    </ul>
  </li>
  <li><strong>缺口 4：波动率全息曲面与高阶希腊字母立体监控缺失</strong>
    <ul>
      <li><em>现状</em>：期权仅测算平价单一 Strike，忽略了全市场挂单形成的波动率偏斜与立体曲面；</li>
      <li><em>缺失</em>：缺少 Delta、Gamma、Vega、Theta、Rho 以及二阶希腊字母 Vanna、Volga 的立体测算；缺少<strong>波动率偏斜与微笑拟合 (Volatility Smile / Skew - SVI or SABR)</strong>，无法实时捕捉大单抢购虚值看跌期权引发的恐慌偏斜陡峭化。</li>
    </ul>
  </li>
  <li><strong>缺口 5：强周期性行业跨周期中枢正常化自由现金流模型缺失</strong>
    <ul>
      <li><em>现状</em>：以最新近 12 个月 FCF 为基期，在半导体存储、航运、大宗商品等行业，周期顶点虚假高估，周期底部严重错杀；</li>
      <li><em>缺失</em>：缺少回顾历史 7~10 年的<strong>中周期正常化自由现金流模型 (Mid-Cycle Normalization FCF)</strong> 与通胀平减的<strong>席勒周期调整市盈率 (Shiller CAPE)</strong>。</li>
    </ul>
  </li>
</ol>

<div class="section-title">第四章：针对不足的下一代系统升级架构设计与代码级工程方案</div>

<p>基于上述缺口，下一代金融核心引擎 (Financial Core Engine v2.0) 正式规划以下 5 个新增独立算法引擎模块：</p>

<div class="sub-title">4.1 升级模块 1：信用风险与破产预警引擎 (`CreditRiskAndSolvencyEngine`)</div>
<div class="formula-box">
  d_1 = [ ln(V_A / D) + (r + 0.5 * σ_A^2) * T ] / [ σ_A * √T ], &nbsp; d_2 = d_1 - σ_A * √T<br>
  Distance to Default (DD) = d_2, &nbsp; Expected Default Frequency (EDF) = N(-d_2)<br>
  Altman Z = 1.2*X1 + 1.4*X2 + 3.3*X3 + 0.6*X4 + 0.999*X5 (Z &lt; 1.81 警戒破产)
</div>
<p><strong>工程落地点</strong>：新建 <code>financial_core/engines/credit_risk_engine.py</code>，为所有覆盖标的输出信用违约距离与破产红牌。</p>

<div class="sub-title">4.2 升级模块 2：蒙特卡洛多参数随机估值模拟引擎 (`MonteCarloValuationEngine`)</div>
<div class="formula-box">
  For k = 1 to 10,000:<br>
  &nbsp;&nbsp;Sample (g_k, margin_k, WACC_k) ~ Correlated_Distribution(Σ)<br>
  &nbsp;&nbsp;Compute DCF_k(g_k, margin_k, WACC_k)<br>
  Output: Median Value, 10th/90th Percentile Corridor, P(Fair_Value &gt; Price)
</div>
<p><strong>工程落地点</strong>：新建 <code>financial_core/engines/monte_carlo_engine.py</code>，输出买方级置信区间与确定性胜率。</p>

<div class="sub-title">4.3 升级模块 3：组合在险价值与多因子风险归因引擎 (`PortfolioRiskAndVaREngine`)</div>
<div class="formula-box">
  VaR_α = - (μ_p - Z_α * σ_p) * Portfolio_Value, &nbsp; CVaR_α = E[ Loss | Loss &gt; VaR_α ]<br>
  R_{i,t} - R_{f,t} = α_i + β_{MKT}*MKT_t + β_{SMB}*SMB_t + β_{HML}*HML_t + β_{RMW}*RMW_t + β_{CMA}*CMA_t + ε_{i,t}
</div>
<p><strong>工程落地点</strong>：新建 <code>financial_core/engines/portfolio_risk_engine.py</code>，实现事前风险预算与 Alpha 纯度检验。</p>

<div class="sub-title">4.4 升级模块 4：波动率全息曲面与高阶希腊字母引擎 (`VolatilitySurfaceGreeksEngine`)</div>
<div class="formula-box">
  Δ = ∂V/∂S, &nbsp; Γ = ∂²V/∂S², &nbsp; Vega = ∂V/∂σ, &nbsp; Θ = ∂V/∂t, &nbsp; Vanna = ∂²V/(∂S∂σ)<br>
  Skew_Slope = [ σ_{IV}(25Δ Put) - σ_{IV}(25Δ Call) ] / σ_{ATM}
</div>
<p><strong>工程落地点</strong>：新建 <code>financial_core/engines/volatility_surface_engine.py</code>，实时捕捉市场恐慌踩踏。</p>

<div class="sub-title">4.5 升级模块 5：周期性企业跨周期正常化估值引擎 (`MidCycleNormalizationEngine`)</div>
<div class="formula-box">
  Normalized FCF = Current Assets * Historical 10Y Asset Turnover * Historical Mid-Cycle Margin - Normalized CapEx<br>
  Shiller CAPE = Current Price / (Average CPI-Adjusted 10Y Earnings)
</div>
<p><strong>工程落地点</strong>：新建 <code>financial_core/engines/mid_cycle_engine.py</code>，平滑强周期行业的估值走廊。</p>

<div class="section-title">第五章：分阶段实施路线图与数据治理验收标准</div>
<table>
  <thead>
    <tr>
      <th style="width: 15%;">推进阶段</th>
      <th style="width: 25%;">攻坚核心任务</th>
      <th style="width: 30%;">交付引擎与新增能力</th>
      <th style="width: 30%;">验收标准与质量门禁</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Phase 3A (立即启动)</strong></td>
      <td>信用风险与蒙特卡洛连续估值强化</td>
      <td>1. <code>CreditRiskAndSolvencyEngine</code><br>2. <code>MonteCarloValuationEngine</code></td>
      <td>针对 STX/BA/SBUX 跑通 Merton 违约距离与 10,000 次蒙特卡洛模拟；增量单测 15 项 100% PASS。</td>
    </tr>
    <tr>
      <td><strong>Phase 3B (次期交付)</strong></td>
      <td>组合在险价值与期权波动率曲面深化</td>
      <td>3. <code>PortfolioRiskAndVaREngine</code><br>4. <code>VolatilitySurfaceGreeksEngine</code></td>
      <td>落地 95%/99% VaR/CVaR 与 FF5 因子分解；输出 Greeks 全家桶与 Skew 监控；回归测试 100% PASS。</td>
    </tr>
    <tr>
      <td><strong>Phase 3C (最终闭环)</strong></td>
      <td>强周期正常化与全资产池自动化流水线</td>
      <td>5. <code>MidCycleNormalizationEngine</code><br>6. 深度档案 Schema v3.0 升级</td>
      <td>全量资产池支持跨周期平滑估值；每日研报自动挂载高危信用警报；流式云同步零阻塞无缝运行。</td>
    </tr>
  </tbody>
</table>

<div class="footer">
  <div>水源股票投研系统 · 架构与金融工程核心工作组</div>
  <div>遵循工程整改规范 Task 01-Task 21 · 严禁无底账假数据 · 报告生成时间：2026-10-15</div>
</div>

</body>
</html>
"""
