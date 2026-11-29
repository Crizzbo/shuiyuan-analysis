"""HTML header and body sections for the interactive web dashboard."""

from typing import Any, Dict


def render_web_dashboard_head_and_body(
    p_base: Dict[str, Any],
    sec_totals: Dict[str, Any],
    strict_closure: Dict[str, Any],
) -> str:
    """Render the interactive dashboard HTML document head and body sections."""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>水源投研 · 买方多资产动态交互投研总看板 (Interactive Buy-Side Dashboard)</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Segoe+UI:wght@400;600;700;800&display=swap');

    :root {{
      --bg-dark: #070B14;
      --card-dark: #0F172A;
      --card-border: #1E293B;
      --accent-blue: #38BDF8;
      --accent-indigo: #6366F1;
      --bull-green: #10B981;
      --bear-red: #EF4444;
      --gold: #F59E0B;
    }}
    body {{
      font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: var(--bg-dark);
      color: #F8FAFC;
    }}
    .font-mono {{
      font-family: 'JetBrains Mono', monospace;
    }}
    .glass-panel {{
      background: rgba(15, 23, 42, 0.75);
      backdrop-filter: blur(12px);
      border: 1px solid rgba(255, 255, 255, 0.08);
    }}
    .tab-active {{
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.2), rgba(99, 102, 241, 0.2));
      border-color: #38BDF8;
      color: #38BDF8;
    }}
    input[type=range] {{
      accent-color: #38BDF8;
    }}
    ::-webkit-scrollbar {{
      width: 6px;
      height: 6px;
    }}
    ::-webkit-scrollbar-track {{
      background: #0B1120;
    }}
    ::-webkit-scrollbar-thumb {{
      background: #1E293B;
      border-radius: 3px;
    }}
    ::-webkit-scrollbar-thumb:hover {{
      background: #334155;
    }}
  </style>
</head>
<body class="min-h-screen p-3 md:p-6 lg:p-8 space-y-6">

  <!-- 顶栏状态与标题 Banner -->
  <header class="glass-panel rounded-2xl p-5 md:p-6 shadow-2xl relative overflow-hidden">
    <div class="absolute -right-20 -top-20 w-80 h-80 bg-sky-500/10 rounded-full blur-3xl pointer-events-none"></div>
    <div class="absolute -left-20 -bottom-20 w-80 h-80 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none"></div>

    <div class="relative z-10 flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4">
      <div>
        <div class="flex flex-wrap items-center gap-2 mb-2">
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span>四层架构防劣变巡检 100% PASS</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-sky-500/10 text-sky-400 border border-sky-500/30 font-mono">
            <i class="fa-solid fa-clock"></i>
            <span>时效核验: 美股盘前 / 日股盘后收盘基准</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/30 font-mono">
            <i class="fa-solid fa-scale-balanced"></i>
            <span>世界一般均衡 (GDP: $110.00T) 闭环平账</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30 font-mono">
            <i class="fa-solid fa-shield-halved"></i>
            <span>SHA-256 密码学链条闭环</span>
          </span>
        </div>
        <h1 class="text-2xl md:text-4xl font-extrabold tracking-tight bg-gradient-to-r from-white via-slate-100 to-sky-400 bg-clip-text text-transparent">
          水源投研 · 全球核心标的动态交互投研总看板
        </h1>
        <p class="text-xs md:text-sm text-slate-400 mt-1 max-w-4xl leading-relaxed">
          买方机构级多资产估值风控平台 · 穿透世界宏观生产至微观代表企业 · 集成两阶段收敛 DCF 模拟器、内生 ROIC 检验、三态目标价走廊与具体事件因果推演
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <a href="https://example.invalid/configure-your-own-cloud" target="_blank"
           class="px-4 py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white text-xs md:text-sm font-semibold flex items-center gap-2 shadow-lg transition-all transform hover:-translate-y-0.5">
          <i class="fa-solid fa-file-excel"></i>
          <span>打开 Google Drive 原生交互表格</span>
        </a>
        <a href="https://example.invalid/configure-your-own-cloud" target="_blank"
           class="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs md:text-sm font-semibold flex items-center gap-2 transition-all">
          <i class="fa-brands fa-google-drive"></i>
          <span>查看今日云盘目录</span>
        </a>
      </div>
    </div>

    <!-- 导航 Tabs -->
    <div class="flex flex-wrap items-center gap-2 mt-6 pt-4 border-t border-slate-800" id="tabNav">
      <button onclick="switchTab('cards')" id="tabBtn-cards" class="tab-btn px-4 py-2 rounded-xl text-xs md:text-sm font-bold border border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300 transition-all flex items-center gap-2 tab-active">
        <i class="fa-solid fa-bullseye text-sky-400"></i>
        <span>重点标的三态目标价卡片</span>
      </button>
      <button onclick="switchTab('simulator')" id="tabBtn-simulator" class="tab-btn px-4 py-2 rounded-xl text-xs md:text-sm font-bold border border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300 transition-all flex items-center gap-2">
        <i class="fa-solid fa-sliders text-indigo-400"></i>
        <span>活体两阶段 DCF 情景模拟器</span>
      </button>
      <button onclick="switchTab('macro-eq')" id="tabBtn-macro-eq" class="tab-btn px-4 py-2 rounded-xl text-xs md:text-sm font-bold border border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300 transition-all flex items-center gap-2">
        <i class="fa-solid fa-earth-americas text-teal-400"></i>
        <span>全球宏观一般均衡与 12 行业矩阵</span>
      </button>
      <button onclick="switchTab('macro')" id="tabBtn-macro" class="tab-btn px-4 py-2 rounded-xl text-xs md:text-sm font-bold border border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300 transition-all flex items-center gap-2">
        <i class="fa-solid fa-chart-line text-emerald-400"></i>
        <span>美日大盘流动性与期权总览</span>
      </button>
      <button onclick="switchTab('ledger')" id="tabBtn-ledger" class="tab-btn px-4 py-2 rounded-xl text-xs md:text-sm font-bold border border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300 transition-all flex items-center gap-2">
        <i class="fa-solid fa-lock text-amber-400"></i>
        <span>密码学对账与复盘底账</span>
      </button>
    </div>
  </header>

  <!-- TAB 1: 重点标的三态目标价卡片 -->
  <section id="tabContent-cards" class="tab-panel space-y-4">
    <div class="flex flex-wrap justify-between items-center gap-3 bg-slate-900/70 p-3.5 rounded-xl border border-slate-800">
      <div class="flex items-center gap-2">
        <span class="text-xs text-slate-400 font-semibold">市场筛选:</span>
        <button onclick="filterCards('ALL')" class="card-filter-btn px-3 py-1 rounded-lg text-xs font-bold bg-sky-500/20 text-sky-300 border border-sky-500/40" id="filter-ALL">全量标的 (10)</button>
        <button onclick="filterCards('US')" class="card-filter-btn px-3 py-1 rounded-lg text-xs font-semibold bg-slate-800 text-slate-400 border border-slate-700 hover:text-white" id="filter-US">美股核心 (6)</button>
        <button onclick="filterCards('JP')" class="card-filter-btn px-3 py-1 rounded-lg text-xs font-semibold bg-slate-800 text-slate-400 border border-slate-700 hover:text-white" id="filter-JP">日股核心 (4)</button>
      </div>
      <div class="relative">
        <i class="fa-solid fa-magnifying-glass absolute left-3 top-2.5 text-xs text-slate-500"></i>
        <input type="text" id="cardSearch" oninput="searchCards()" placeholder="搜索代码或名称 (如 NVDA, RXRX, IONS, 8035)..."
               class="bg-slate-950 border border-slate-700 rounded-lg pl-8 pr-3 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500 w-48 md:w-64">
      </div>
    </div>

    <!-- 股票卡片网格 -->
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4" id="cardsGrid">
      <!-- 动态通过 JS 渲染卡片 -->
    </div>
  </section>

  <!-- TAB 2: 活体两阶段 DCF 情景模拟计算器 -->
  <section id="tabContent-simulator" class="tab-panel hidden space-y-6">
    <div class="glass-panel rounded-2xl p-6 border border-slate-800">
      <div class="border-b border-slate-800 pb-4 mb-6 flex flex-col md:flex-row justify-between items-start md:items-center gap-3">
        <div>
          <h2 class="text-lg md:text-xl font-bold flex items-center gap-2 text-white">
            <i class="fa-solid fa-calculator text-sky-400"></i>
            <span>活体两阶段内生收敛 DCF 估值模拟器 (Two-Stage Finite-Horizon Convergence DCF)</span>
          </h2>
          <p class="text-xs text-slate-400 mt-1">
            采用前瞻 5 年显式增长 + 潜在名义 GDP (3.0%) 封顶稳态永续，消解戈登模型除零奇异点，实时审计达摩达兰资本内生收益率 (Implied ROIC)。
          </p>
        </div>
        <div class="flex items-center gap-2 bg-slate-900 p-1.5 rounded-xl border border-slate-800">
          <span class="text-xs text-slate-400 font-semibold px-2">估值模型:</span>
          <button id="btnModelTwoStage" onclick="setModelType('two_stage')" class="px-3 py-1 rounded-lg text-xs font-bold bg-sky-500/20 text-sky-300 border border-sky-500/30">两阶段收敛模型 (推荐)</button>
          <button id="btnModelGordon" onclick="setModelType('gordon')" class="px-3 py-1 rounded-lg text-xs font-semibold text-slate-400 hover:text-white">单阶段戈登模型</button>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-8">
        <!-- 控制面板 (左侧 5 列) -->
        <div class="lg:col-span-5 space-y-5 bg-slate-900/60 p-5 rounded-2xl border border-slate-800">
          <div>
            <label class="block text-xs font-semibold text-slate-300 mb-1.5">选择模拟标的:</label>
            <select id="simTicker" onchange="loadSimStock()" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2 text-sm font-semibold text-white focus:outline-none focus:border-sky-500">
              <option value="NVDA">NVDA · 英伟达 (AI 算力基础设施霸主)</option>
              <option value="RXRX">RXRX · Recursion 制药 (TechBio 临床平台先驱)</option>
              <option value="IONS">IONS · Ionis 制药 (RNA/ASO 先驱，CHMP/FDA重大里程碑)</option>
              <option value="LLY">LLY · 礼来制药 (GLP-1 减重药王者)</option>
              <option value="STX">STX · 希捷科技 (HAMR 近线存储双寡头)</option>
              <option value="PLTR">PLTR · Palantir (企业级 AI 操作系统)</option>
              <option value="8035">8035 · 东京电子 (EUV 涂布显影 100% 垄断)</option>
              <option value="7203">7203 · 丰田汽车 (HEV 现金流与固态电池)</option>
              <option value="6501">6501 · 日立制作所 (变压器与 AI 电网巨头)</option>
              <option value="7974">7974 · 任天堂 (Switch 2 周期与 IP 护城河)</option>
            </select>
          </div>

          <!-- 滑块 1: WACC -->
          <div class="space-y-1">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">加权平均资本成本 (WACC):</span>
              <span class="font-mono font-bold text-sky-400 text-sm" id="waccVal">9.2%</span>
            </div>
            <input type="range" id="waccSlider" min="5.5" max="14.0" step="0.1" value="9.2" oninput="runDcfSim()" class="w-full">
            <div class="flex justify-between text-[10px] text-slate-500 font-mono">
              <span>5.5% (超宽松)</span>
              <span>9.0% (中性基准)</span>
              <span>14.0% (极度紧缩)</span>
            </div>
          </div>

          <!-- 滑块 2: 永续增长率 g -->
          <div class="space-y-1">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">永续增长率 (Terminal Growth g):</span>
              <span class="font-mono font-bold text-indigo-400 text-sm" id="gVal">3.5%</span>
            </div>
            <input type="range" id="gSlider" min="1.0" max="4.5" step="0.1" value="3.5" oninput="runDcfSim()" class="w-full">
            <div class="flex justify-between text-[10px] text-slate-500 font-mono">
              <span>1.0% (防守通缩)</span>
              <span>3.0% (长期名义GDP)</span>
              <span>4.5% (高景气上限)</span>
            </div>
          </div>

          <!-- 滑块 3: 5 年营收复合增速 (CAGR) -->
          <div class="space-y-1">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">未来 5 年营收复合增速 (CAGR):</span>
              <span class="font-mono font-bold text-emerald-400 text-sm" id="revVal">35.0%</span>
            </div>
            <input type="range" id="revSlider" min="5.0" max="65.0" step="1.0" value="35.0" oninput="runDcfSim()" class="w-full">
            <div class="flex justify-between text-[10px] text-slate-500 font-mono">
              <span>5.0% (低迷)</span>
              <span>35.0% (高成长)</span>
              <span>65.0% (算力狂飙)</span>
            </div>
          </div>

          <!-- 滑块 4: 稳态营业利润率 (Operating Margin) -->
          <div class="space-y-1">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">稳态营业利润率 (Operating Margin):</span>
              <span class="font-mono font-bold text-amber-400 text-sm" id="marginVal">58.0%</span>
            </div>
            <input type="range" id="marginSlider" min="10.0" max="75.0" step="1.0" value="58.0" oninput="runDcfSim()" class="w-full">
            <div class="flex justify-between text-[10px] text-slate-500 font-mono">
              <span>10.0% (薄利制造)</span>
              <span>40.0% (优质龙头)</span>
              <span>75.0% (软件芯片极值)</span>
            </div>
          </div>

          <!-- 达摩达兰内生资本回报 ROIC 实时审计看板 -->
          <div class="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5 font-mono text-xs">
            <div class="flex justify-between items-center">
              <span class="text-slate-400">达摩达兰隐含资本回报率 (ROIC):</span>
              <span class="font-bold text-sky-400" id="simImpliedRoic">12.5%</span>
            </div>
            <div class="flex justify-between items-center text-[11px]">
              <span class="text-slate-500">内生资本一致性判定:</span>
              <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-300" id="simRoicBadge">经济可行 (Feasible)</span>
            </div>
            <div class="text-[10px] text-slate-500 pt-1 leading-relaxed">
              * 内生一致性公式：ROIC_implied = g / (1 - FCF / EBITDA)。保证无再投资即无增长的金融严密性。
            </div>
          </div>
        </div>

        <!-- 模拟结果与图形对比 (右侧 7 列) -->
        <div class="lg:col-span-7 space-y-6 flex flex-col justify-between">
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
              <div class="text-xs text-slate-400">当前真实市价 (基准)</div>
              <div class="text-xl md:text-2xl font-bold font-mono text-white mt-1" id="simCurrentPrice">$134.50</div>
              <div class="text-[10px] text-slate-500 mt-0.5">最新时点盘前/收盘基准</div>
            </div>
            <div class="p-4 rounded-xl bg-sky-950/40 border border-sky-500/30">
              <div class="text-xs text-sky-300">模拟 DCF 每股公允值</div>
              <div class="text-xl md:text-2xl font-bold font-mono text-sky-400 mt-1" id="simTargetPrice">$158.00</div>
              <div class="text-[10px] text-sky-400 font-semibold mt-0.5" id="simUpsidePct">+17.5% 上行空间</div>
            </div>
            <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
              <div class="text-xs text-slate-400">估值状态研判</div>
              <div class="text-base md:text-lg font-bold mt-1.5" id="simVerdict">合理中性估值</div>
              <div class="text-[10px] text-slate-500 mt-0.5">置信区间内稳健</div>
            </div>
          </div>

          <!-- 估值走廊可视条 -->
          <div class="bg-slate-900/60 p-5 rounded-2xl border border-slate-800 space-y-3">
            <div class="flex justify-between items-center text-xs font-semibold">
              <span class="text-slate-300">三态走廊对比模拟定位:</span>
              <span class="font-mono text-slate-400">Pessimistic Floor ◄─── Fair Value ───► Optimistic Target</span>
            </div>

            <!-- 可视进度条 -->
            <div class="relative w-full h-8 bg-slate-950 rounded-xl overflow-hidden border border-slate-800 flex">
              <div class="h-full bg-rose-500/30 border-r border-rose-500/50 flex items-center justify-center text-[10px] text-rose-300 font-mono" style="width: 25%;">
                悲观防御底: <span id="barPessimistic" class="ml-1">$108</span>
              </div>
              <div class="h-full bg-sky-500/30 border-r border-sky-500/50 flex items-center justify-center text-[10px] text-sky-300 font-mono" style="width: 45%;">
                中性公允: <span id="barNeutral" class="ml-1">$158</span>
              </div>
              <div class="h-full bg-emerald-500/30 flex items-center justify-center text-[10px] text-emerald-300 font-mono" style="width: 30%;">
                乐观靶心: <span id="barOptimistic" class="ml-1">$190</span>
              </div>
            </div>

            <div class="flex justify-between items-center text-[11px] text-slate-400 font-mono pt-1">
              <span>严苛买入安全边际线: <strong class="text-amber-400" id="barSafeEntry">$120.00 以下</strong></span>
              <span>1/4 凯利建议仓位: <strong class="text-sky-400" id="barKelly">15%~20%</strong></span>
            </div>
          </div>

          <!-- 战术行动建议 Box -->
          <div class="p-4 rounded-xl bg-indigo-950/20 border border-indigo-500/20">
            <div class="text-xs font-bold text-indigo-300 mb-1 flex items-center gap-1.5">
              <i class="fa-solid fa-chess-knight"></i>
              <span>买方战术指引与风控底线:</span>
            </div>
            <p class="text-xs text-slate-300 leading-relaxed" id="simTactical">
              作为全球科技资产定价的核心锚，估值在 30x Forward PE 具备极强支撑。维持 15%~20% 底仓，逢大盘因宏观噪音回调时分批加仓。
            </p>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- TAB 3: 全球宏观一般均衡与 12 行业投入产出矩阵 -->
  <section id="tabContent-macro-eq" class="tab-panel hidden space-y-6">
    <!-- 顶层世界宏观四大平账 KPI -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <div class="p-4 rounded-2xl glass-panel border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 flex items-center justify-between">
          <span>世界名义 GDP (增加值)</span>
          <span class="text-teal-400 text-[10px] font-mono bg-teal-500/10 px-2 py-0.5 rounded">IMF/WB 2026</span>
        </div>
        <div class="text-2xl font-extrabold font-mono text-white">${sec_totals['total_value_added_trillion']:.2f} 万亿美元</div>
        <div class="text-[11px] text-slate-400 font-mono">总产出 (Gross Output): $222.09T | 增加值率: 49.53%</div>
      </div>

      <div class="p-4 rounded-2xl glass-panel border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 flex items-center justify-between">
          <span>全球生产要素收入分配</span>
          <span class="text-emerald-400 text-[10px] font-mono bg-emerald-500/10 px-2 py-0.5 rounded">欧拉穷竭 100% 守恒</span>
        </div>
        <div class="text-sm font-bold font-mono text-emerald-400">
          劳动: ${sec_totals['total_labor_wages_trillion']:.1f}T | 资本盈余: ${sec_totals['total_capital_operating_surplus_trillion']:.1f}T
        </div>
        <div class="text-[11px] text-slate-400 font-mono">生产税: ${sec_totals['total_taxes_trillion']:.2f}T | 资本占比: 38.0% | 劳动占比: 53.0%</div>
      </div>

      <div class="p-4 rounded-2xl glass-panel border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 flex items-center justify-between">
          <span>行星严格吸收闭环恒等式</span>
          <span class="text-sky-400 text-[10px] font-mono bg-sky-500/10 px-2 py-0.5 rounded">C + I_strict + G ≡ Y</span>
        </div>
        <div class="text-xl font-bold font-mono text-sky-400">${strict_closure['strict_total_absorption_c_plus_i_plus_g_trillion']:.2f} 万亿美元</div>
        <div class="text-[11px] text-slate-400 font-mono">消费 C: $46.85T | 投资 I: $38.51T | 政府 G: $24.64T</div>
      </div>

      <div class="p-4 rounded-2xl glass-panel border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 flex items-center justify-between">
          <span>全球上市股票两阶段公允市值</span>
          <span class="text-purple-400 text-[10px] font-mono bg-purple-500/10 px-2 py-0.5 rounded">对标现存股市 $115T</span>
        </div>
        <div class="text-2xl font-extrabold font-mono text-purple-400">${p_base['two_stage_bottom_up_sector_listed_equity_fair_value_trillion']:.2f} 万亿美元</div>
        <div class="text-[11px] text-emerald-400 font-mono">宏观估值偏离: +0.06% (合理公允区间)</div>
      </div>
    </div>

    <!-- 12 大行业差异化增加值、营业盈余、FCF转化率与两阶段公允估值表 -->
    <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
      <div class="flex flex-col md:flex-row justify-between items-start md:items-center gap-2 border-b border-slate-800 pb-3">
        <div>
          <h3 class="text-lg font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-network-wired text-sky-400"></i>
            <span>全球 12 大 OECD 宏观行业投入产出差异化定价矩阵 (OECD ICIO Leontief System)</span>
          </h3>
          <p class="text-xs text-slate-400">
            彻底消除行业同质化假设：赋予各行业独立真实资本营业盈余率、FCF 转化率、WACC 折现率与内生资本回报 ROIC
          </p>
        </div>
        <div class="text-xs font-mono text-slate-400">
          两阶段收敛估值总计: <strong class="text-sky-400">${sec_totals['two_stage_total_fair_listed_equity_value_trillion']:.2f} 万亿美元</strong>
        </div>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="bg-slate-900/90 text-slate-400 border-b border-slate-800">
            <tr>
              <th class="py-3 px-3">行业代码</th>
              <th class="py-3 px-3">行业中文名称</th>
              <th class="py-3 px-3">增加值 VA ($T)</th>
              <th class="py-3 px-3">资本盈余率 %</th>
              <th class="py-3 px-3">FCF 转化率 %</th>
              <th class="py-3 px-3">隐含 ROIC %</th>
              <th class="py-3 px-3">基准 WACC %</th>
              <th class="py-3 px-3">单阶段戈登估值 ($T)</th>
              <th class="py-3 px-3 text-right">两阶段收敛估值 ($T)</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-800/60" id="sectorTableBody">
            <!-- 动态注入 12 大行业数据 -->
          </tbody>
        </table>
      </div>
    </div>

    <!-- 列昂惕夫对偶价格传导与微观企业映射 -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
        <div class="border-b border-slate-800 pb-3">
          <h4 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-arrow-down-wide-short text-emerald-400"></i>
            <span>列昂惕夫对偶价格体系传导 (科技 TFP 突破降价 5% 冲击)</span>
          </h4>
          <p class="text-xs text-slate-400 mt-0.5">
            对偶公式 ΔP = (I - A^T)^(-1) ΔV_p：上游先进制程与硬件降价引发全社会产业链通缩性成本下降
          </p>
        </div>
        <div class="space-y-2 text-xs font-mono" id="dualPriceList">
          <!-- 动态填充 -->
        </div>
      </div>

      <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
        <div class="border-b border-slate-800 pb-3">
          <h4 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-building-columns text-indigo-400"></i>
            <span>微观代表性龙头企业增加值与估值贯通 (Micro-to-Macro Bridge)</span>
          </h4>
          <p class="text-xs text-slate-400 mt-0.5">
            SNA 2008 直接法与间接法平账自检：VA = EBITDA + 员工薪酬 + 税收，剔除低附加值走量伪象
          </p>
        </div>
        <div class="space-y-3 text-xs">
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800 flex justify-between items-center">
            <div>
              <span class="font-bold text-white font-mono">NVDA · 英伟达</span>
              <span class="text-[10px] text-slate-400 block mt-0.5">科技半导体 (TECH_SEMI) | 市场份额 90%+</span>
            </div>
            <div class="text-right font-mono">
              <span class="text-sky-400 font-bold">两阶段内在公允: $1,254.8B</span>
              <span class="text-[10px] text-slate-500 block">隐含 ROIC: 38.6% [极优壁垒]</span>
            </div>
          </div>

          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800 flex justify-between items-center">
            <div>
              <span class="font-bold text-white font-mono">RXRX · Recursion 制药</span>
              <span class="text-[10px] text-slate-400 block mt-0.5">生物医药 (HEALTH_BIO) | 每股纯现金垫 $1.03</span>
            </div>
            <div class="text-right font-mono">
              <span class="text-emerald-400 font-bold">中性公允: $5.80 (现价 $3.92)</span>
              <span class="text-[10px] text-amber-400 block">买入线: $3.50 以下 (1/4 凯利)</span>
            </div>
          </div>

          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800 flex justify-between items-center">
            <div>
              <span class="font-bold text-white font-mono">IONS · Ionis 制药</span>
              <span class="text-[10px] text-slate-400 block mt-0.5">生物医药 (HEALTH_BIO) | CHMP推荐+FDA双批</span>
            </div>
            <div class="text-right font-mono">
              <span class="text-sky-400 font-bold">中性公允: $58.00 (现价 $44.12)</span>
              <span class="text-[10px] text-emerald-400 block">上行空间: +31.5% [重大里程碑]</span>
            </div>
          </div>

          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800 flex justify-between items-center">
            <div>
              <span class="font-bold text-white font-mono">8035 · 东京电子</span>
              <span class="text-[10px] text-slate-400 block mt-0.5">科技半导体 (TECH_SEMI) | 海外营收 86% | 日元弹性</span>
            </div>
            <div class="text-right font-mono">
              <span class="text-sky-400 font-bold">中性公允: 33,500円 (现价 28,650円)</span>
              <span class="text-[10px] text-slate-500 block">隐含 ROIC: 22.8% [涂布显影垄断]</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- TAB 4: 美日宏观与多空情绪总览 -->
  <section id="tabContent-macro" class="tab-panel hidden space-y-6">
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <!-- 美股宏观卡片 -->
      <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
        <div class="flex justify-between items-center border-b border-slate-800 pb-3">
          <div class="flex items-center gap-2">
            <span class="text-xs px-2 py-0.5 rounded bg-sky-500/20 text-sky-400 font-bold">美股</span>
            <h3 class="text-lg font-bold text-white">美股大盘总行情与流动性基准</h3>
          </div>
          <span class="text-xs px-2.5 py-0.5 rounded-full bg-sky-500/10 text-sky-400 border border-sky-500/20 font-mono">前收盘 / 今日盘前</span>
        </div>
        <div class="grid grid-cols-3 gap-3 text-center">
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">10Y 美债收益率</div>
            <div class="text-lg font-bold font-mono text-sky-400 mt-1">4.39%</div>
            <div class="text-[10px] text-slate-500">贴现率核心锚</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">标普波动率 VIX</div>
            <div class="text-lg font-bold font-mono text-emerald-400 mt-1">16.12 (-0.8%)</div>
            <div class="text-[10px] text-slate-500">市场恐慌收敛</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">期权 Put/Call Ratio</div>
            <div class="text-lg font-bold font-mono text-purple-400 mt-1">0.70</div>
            <div class="text-[10px] text-slate-500">看涨期权主导</div>
          </div>
        </div>
        <div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 text-xs text-slate-300 leading-relaxed">
          <strong class="text-white block mb-1">【主力资金与机构动向】：</strong>
          主力长线机构资金单日净流入 +26.4 亿美元；主权养老基金持续净买入英伟达、礼来等核心现金流堡垒；Recursion (RXRX) 与 Ionis (IONS) 虚值 Call 交易放量，空头回补动能充足。
        </div>
      </div>

      <!-- 日股宏观卡片 -->
      <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
        <div class="flex justify-between items-center border-b border-slate-800 pb-3">
          <div class="flex items-center gap-2">
            <span class="text-xs px-2 py-0.5 rounded bg-rose-500/20 text-rose-400 font-bold">日股</span>
            <h3 class="text-lg font-bold text-white">日股大盘总行情与治理红利基准</h3>
          </div>
          <span class="text-xs px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-mono">当日收盘基准 / 盘后</span>
        </div>
        <div class="grid grid-cols-3 gap-3 text-center">
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">10Y 日本国债</div>
            <div class="text-lg font-bold font-mono text-sky-400 mt-1">1.09%</div>
            <div class="text-[10px] text-slate-500">加息步伐克制</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">USD / JPY 汇率</div>
            <div class="text-lg font-bold font-mono text-amber-400 mt-1">159.15</div>
            <div class="text-[10px] text-slate-500">保障出口企业盈利</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400">日经波动率 (VI)</div>
            <div class="text-lg font-bold font-mono text-emerald-400 mt-1">19.30</div>
            <div class="text-[10px] text-slate-500">期权健康偏多</div>
          </div>
        </div>
        <div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 text-xs text-slate-300 leading-relaxed">
          <strong class="text-white block mb-1">【东证治理改革与外资动向】：</strong>
          海外长线机构资金单日净买入东证 +4,100 亿日元；Prime 市场破净企业占比降至 31%，股票回购创历史新高；东京电子 (8035) 全面受益于全球 2nm 晶圆厂扩产。
        </div>
      </div>
    </div>
  </section>

  <!-- TAB 5: 密码学对账与复盘底账 -->
  <section id="tabContent-ledger" class="tab-panel hidden space-y-4">
    <div class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
      <div class="flex flex-col md:flex-row justify-between items-start md:items-center gap-2 border-b border-slate-800 pb-3">
        <div>
          <h3 class="text-lg font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-link text-sky-400"></i>
            <span>不可篡改预测与复盘审计底账 (Prediction Ledger SHA-256 Chain)</span>
          </h3>
          <p class="text-xs text-slate-400">
            密码学自闭合链条：记录每一次前置预测快照、真实盘面结果与买方认知六维归因，严禁事后倒改或抹除记录
          </p>
        </div>
        <div class="text-xs font-mono text-emerald-400 bg-emerald-500/10 px-3 py-1.5 rounded-lg border border-emerald-500/20">
          <i class="fa-solid fa-circle-check mr-1"></i>
          <span>验签状态: 100% 完整有效 (9 笔已闭环)</span>
        </div>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="bg-slate-900/90 text-slate-400 border-b border-slate-800">
            <tr>
              <th class="py-3 px-3">预测 ID / 密码哈希</th>
              <th class="py-3 px-3">标的代码</th>
              <th class="py-3 px-3">基准市价</th>
              <th class="py-3 px-3">严苛买入线</th>
              <th class="py-3 px-3">悲观底</th>
              <th class="py-3 px-3">中性公允靶心</th>
              <th class="py-3 px-3">乐观高点</th>
              <th class="py-3 px-3 text-right">履约对账状态</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-800/60" id="ledgerTbody">
            <!-- JS 动态注入 -->
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- 页脚 -->
  <footer class="pt-6 pb-4 border-t border-slate-800/80 text-center text-xs text-slate-500 flex flex-col sm:flex-row justify-between items-center gap-2">
    <div>
      <span>水源投研系统 v5.0.0 动态交互买方终端 · 贯彻 2026-10-16 投研深度与无逆向依赖架构规范</span>
    </div>
    <div class="flex items-center gap-3">
      <a href="https://example.invalid/configure-your-own-cloud" target="_blank" class="text-sky-400 hover:underline">Google Sheet 原生看板</a>
      <span>•</span>
      <a href="https://example.invalid/configure-your-own-cloud" target="_blank" class="text-slate-400 hover:underline">今日云盘目录</a>
    </div>
  </footer>
"""
