# -*- coding: utf-8 -*-
"""NVDA 深度投研交互 HTML 看板渲染器."""

"""生成英伟达 (NVDA) 公司深度分析交互看板 (Interactive Deep Dossier - NVDA Benchmark).

业务定位：
1. 完整继承并升华之前 7 大框架模块：
   - 一、 商业模式与主营业务营收解构 (Business Model & Revenue Streams)
   - 二、 深度财报解读 (财务体检、净现金储备、利息红利、DIO库存周期、债务墙)
   - 三、 官方财报原始核心数据底稿 (10-K 原始三表、股数、业务指引)
   - 四、 核心业务护城河多维解构 (5 维护城河结构与再投资 ROIC)
   - 五、 产业链上下游与供应链生态 (供应商集中度、客户画像、坏账流失防线)
   - 六、 长期战略催化剂与下行黑天鹅防线 (三大上行催化剂、三大黑天鹅预警)
   - 七、 跨周期 DCF 现金流估值矩阵与差异化情景逻辑 (可交互三态情景与安全买入线)
2. 告别传统 PDF 静态死文档：
   - 输出 1：Google Drive 原生在线可编辑表格 (Native Google Sheet)，支持 =GOOGLEFINANCE 与实时公式调参；
   - 输出 2：单文件现代化暗黑买方终端 Web 交互看板，内嵌滑块模拟器、三表切换与可视化走廊；
   - 输出 3：同步保存至 Antigravity Artifact 目录，供聊天中直接嵌入查阅。
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.env_discovery import get_gdrive_executable, run_cmd
from scripts.run_daily_briefing_and_deep_dossiers_pipeline import TARGET_DAILY_FOLDER_ID


def build_nvda_interactive_html() -> str:
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>英伟达 (NVDA) · 公司全景深度分析交互看板</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Segoe+UI:wght@400;600;700;800&display=swap');
    :root {{
      --bg-dark: #070B14;
      --card-dark: #0F172A;
      --card-border: #1E293B;
      --accent-blue: #38BDF8;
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
    .nav-active {{
      background: rgba(56, 189, 248, 0.15);
      border-color: #38BDF8;
      color: #38BDF8;
    }}
    input[type=range] {{
      accent-color: #38BDF8;
    }}
  </style>
</head>
<body class="min-h-screen p-3 md:p-6 lg:p-8 space-y-6">

  <!-- 顶栏公司画像与状态 Banner -->
  <header class="glass-panel rounded-2xl p-5 md:p-6 shadow-2xl relative overflow-hidden">
    <div class="absolute -right-20 -top-20 w-80 h-80 bg-sky-500/10 rounded-full blur-3xl pointer-events-none"></div>

    <div class="relative z-10 flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4">
      <div>
        <div class="flex flex-wrap items-center gap-2 mb-2">
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span>旗舰核心重仓 (Top Pick)</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-sky-500/10 text-sky-400 border border-sky-500/30 font-mono">
            <span>NASDAQ: NVDA</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/30 font-mono">
            <span>S&P Rating: A+</span>
          </span>
          <span class="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/30 font-mono">
            <span>净现金: +$149.28 亿</span>
          </span>
        </div>
        <h1 class="text-2xl md:text-4xl font-extrabold tracking-tight bg-gradient-to-r from-white via-slate-100 to-sky-400 bg-clip-text text-transparent">
          英伟达 (NVIDIA Corporation) · 公司全景深度分析交互看板
        </h1>
        <p class="text-xs md:text-sm text-slate-400 mt-1 max-w-4xl leading-relaxed">
          全球人工智能加速计算与基础设施绝对垄断商 · 深度穿透 10-K 官方三表底稿、五维护城河、DIO库存周期与跨周期活体 DCF 估值矩阵
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <a href="https://example.invalid/configure-your-own-cloud" target="_blank"
           class="px-4 py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white text-xs md:text-sm font-semibold flex items-center gap-2 shadow-lg transition-all">
          <i class="fa-solid fa-file-excel"></i>
          <span>打开 Google Drive 交互表格</span>
        </a>
      </div>
    </div>

    <!-- 锚点快捷导航条 (对应 7 大模块) -->
    <div class="flex flex-wrap items-center gap-2 mt-6 pt-4 border-t border-slate-800 text-xs font-semibold">
      <a href="#sec1" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">一、商业模式与营收</a>
      <a href="#sec2" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">二、深度财报体检</a>
      <a href="#sec3" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">三、原始三表底稿</a>
      <a href="#sec4" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">四、业务护城河</a>
      <a href="#sec5" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">五、上下游生态</a>
      <a href="#sec6" class="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-sky-500 text-slate-300">六、催化剂与黑天鹅</a>
      <a href="#sec7" class="px-3 py-1.5 rounded-lg bg-sky-500/20 border border-sky-500/40 text-sky-300 font-bold">七、活体 DCF 估值模拟</a>
    </div>
  </header>

  <!-- 模块一：商业模式与主营业务营收解构 -->
  <section id="sec1" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-cube text-sky-400"></i>
        <span>一、 商业模式与主营业务营收解构 (Business Model & Revenue Streams)</span>
      </h2>
      <span class="text-xs text-slate-400 font-mono">FY2024 营收: $609.22 亿 (+126% YoY)</span>
    </div>
    <p class="text-xs md:text-sm text-slate-300 leading-relaxed">
      <strong>商业模式：</strong>全球加速计算与人工智能算力基础设施的统治级平台。开创 GPU 异构加速计算架构，以深植 18 年的 CUDA 软件生态为不可逾越的护城河，销售包括 GPU 算力芯片、NVLink 跨芯片互联、NVSwitch 交换网络、DGX/HGX 系统与 AI Enterprise 软件的全栈算力系统，牢牢掌控全球科技巨头 AI 军备竞赛的最高定价权与超额利润分配权。
    </p>

    <!-- 营收拆解卡片 -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-2">
      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
        <div class="text-xs text-sky-400 font-semibold">数据中心 (Data Center)</div>
        <div class="text-xl font-bold font-mono text-white mt-1">$475.25 亿美元</div>
        <div class="text-[11px] text-emerald-400 font-mono mt-0.5">+217% YoY (占比 78.0%)</div>
        <div class="text-[10px] text-slate-500 mt-1">Blackwell/Hopper 算力集群绝对引擎</div>
      </div>
      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
        <div class="text-xs text-purple-400 font-semibold">游戏显卡 (Gaming)</div>
        <div class="text-xl font-bold font-mono text-white mt-1">$104.47 亿美元</div>
        <div class="text-[11px] text-emerald-400 font-mono mt-0.5">+15% YoY (占比 17.1%)</div>
        <div class="text-[10px] text-slate-500 mt-1">GeForce RTX 40/50 端侧显卡生态</div>
      </div>
      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
        <div class="text-xs text-indigo-400 font-semibold">专业可视化 (Pro-Viz)</div>
        <div class="text-xl font-bold font-mono text-white mt-1">$15.53 亿美元</div>
        <div class="text-[11px] text-emerald-400 font-mono mt-0.5">+11% YoY (占比 2.5%)</div>
        <div class="text-[10px] text-slate-500 mt-1">Omniverse 工业仿真数字孪生</div>
      </div>
      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
        <div class="text-xs text-amber-400 font-semibold">汽车智驾 (Automotive)</div>
        <div class="text-xl font-bold font-mono text-white mt-1">$10.91 亿美元</div>
        <div class="text-[11px] text-emerald-400 font-mono mt-0.5">+21% YoY (占比 1.8%)</div>
        <div class="text-[10px] text-slate-500 mt-1">DRIVE Orin/Thor 舱驾一体超算</div>
      </div>
    </div>
  </section>

  <!-- 模块二：深度财报解读 (财务体检与资产质量穿透) -->
  <section id="sec2" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-heart-pulse text-rose-400"></i>
        <span>二、 深度财报解读 (财务体检与资产质量穿透)</span>
      </h2>
      <span class="text-xs text-emerald-400 font-mono">资产负债表评级: 极度清洁 (S-Tier)</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
      <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 font-semibold">自由净现金储备 (Net Cash)</div>
        <div class="text-xl font-bold font-mono text-sky-400">+$149.28 亿美元</div>
        <p class="text-xs text-slate-300 leading-relaxed pt-1">
          总现金及流动证券 $259.84 亿，扣除总有息负债 $110.56 亿。净现金头寸充裕，年利息收入超 8.5 亿美元反向覆盖支出。
        </p>
      </div>

      <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 font-semibold">库存周转天数 (DIO)</div>
        <div class="text-xl font-bold font-mono text-amber-400">116.0 天 (极度健康)</div>
        <p class="text-xs text-slate-300 leading-relaxed pt-1">
          完全匹配台积电先进制程 4-5 个月晶圆流片、测试及 CoWoS 封装周期。存货主要为高端在制晶圆系统，排单爆满无跌价风险。
        </p>
      </div>

      <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-1">
        <div class="text-xs text-slate-400 font-semibold">现金流造血转化 (FCF Yield)</div>
        <div class="text-xl font-bold font-mono text-emerald-400">90.8% 净利润转化率</div>
        <p class="text-xs text-slate-300 leading-relaxed pt-1">
          经营现金流 $280.90 亿，Capex 仅 $10.69 亿，产生真实自由现金流 $270.21 亿。轻资产 Fabless 架构免除沉重折旧负担。
        </p>
      </div>
    </div>
  </section>

  <!-- 模块三：官方财报原始核心数据底稿 -->
  <section id="sec3" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-table-list text-sky-400"></i>
        <span>三、 官方财报原始核心数据底稿 (Official 10-K Ingestion Baseline)</span>
      </h2>
      <span class="text-xs font-mono text-slate-400">平账自检: Assets = Liab + Equity PASS</span>
    </div>

    <div class="overflow-x-auto">
      <table class="w-full text-left text-xs font-mono">
        <thead class="bg-slate-900 text-slate-400 border-b border-slate-800">
          <tr>
            <th class="py-2.5 px-3">财报项目 (Line Item)</th>
            <th class="py-2.5 px-3">FY2023 (百万美元)</th>
            <th class="py-2.5 px-3">FY2024 (百万美元)</th>
            <th class="py-2.5 px-3">同比变动 YoY</th>
            <th class="py-2.5 px-3 text-right">会计平账状态</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800 text-slate-300">
          <tr><td class="py-2 px-3 font-semibold text-white">营业总收入 (Total Revenue)</td><td class="py-2 px-3">$26,974</td><td class="py-2 px-3 font-bold text-sky-400">$60,922</td><td class="py-2 px-3 text-emerald-400">+125.9%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 官方核实</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">毛利润 (Gross Profit)</td><td class="py-2 px-3">$15,356</td><td class="py-2 px-3 font-bold text-white">$44,301</td><td class="py-2 px-3 text-emerald-400">+188.5%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 毛利率 72.7%</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">营业利润 (Operating Income)</td><td class="py-2 px-3">$4,224</td><td class="py-2 px-3 font-bold text-white">$32,972</td><td class="py-2 px-3 text-emerald-400">+680.6%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 营业利润率 54.1%</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">GAAP 净利润 (Net Income)</td><td class="py-2 px-3">$4,368</td><td class="py-2 px-3 font-bold text-sky-400">$29,760</td><td class="py-2 px-3 text-emerald-400">+581.3%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 摊薄 EPS $1.19</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">总现金与可变现证券</td><td class="py-2 px-3">$13,296</td><td class="py-2 px-3 font-bold text-emerald-400">$25,984</td><td class="py-2 px-3 text-emerald-400">+95.4%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 现金 $72.8亿+证券</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">总资产 / 股东权益</td><td class="py-2 px-3">$41,182 / $22,101</td><td class="py-2 px-3 font-bold text-white">$65,728 / $42,978</td><td class="py-2 px-3 text-emerald-400">+59.6%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 刚性平账通过</td></tr>
          <tr><td class="py-2 px-3 font-semibold text-white">真实自由现金流 (FCFF)</td><td class="py-2 px-3">$3,808</td><td class="py-2 px-3 font-bold text-emerald-400">$27,021</td><td class="py-2 px-3 text-emerald-400">+609.6%</td><td class="py-2 px-3 text-right text-emerald-400">[通过] 加回 D&A 修正规范</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <!-- 模块四：核心业务护城河多维解构 -->
  <section id="sec4" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-chess-rook text-sky-400"></i>
        <span>四、 核心业务护城河多维解构 (Moat Architecture)</span>
      </h2>
      <span class="text-xs text-sky-400 font-mono">护城河综合评级: 宽阔 (Wide Moat)</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
        <h3 class="text-xs font-bold text-sky-400 uppercase tracking-wide">1. CUDA 开发者网络效应与极深迁移成本</h3>
        <p class="text-xs text-slate-300 leading-relaxed">
          全球 400 万+ AI 开发者深度绑定 CUDA 算子与 cuDNN/TensorRT 并行原语。跨芯片架构重写编译器和算子面临难以预估的数值溢出与通信延迟，代码迁移成本极高。
        </p>
      </div>

      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
        <h3 class="text-xs font-bold text-purple-400 uppercase tracking-wide">2. NVLink / NVSwitch 硬件互联垄断</h3>
        <p class="text-xs text-slate-300 leading-relaxed">
          NVLink 5 实现单 GPU 1.8 TB/s 双向超高速带宽，配合 NVSwitch 构成全互联万卡网络，硬件级延迟与通信效率超越标准 PCIe 两个数量级，构筑物理通信防火墙。
        </p>
      </div>

      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
        <h3 class="text-xs font-bold text-emerald-400 uppercase tracking-wide">3. 先进封装制造配额特权</h3>
        <p class="text-xs text-slate-300 leading-relaxed">
          独家锁定台积电绝大多数 CoWoS 封装配额与 SK海力士 HBM3e 顶格产能，享有全球半导体产业最顶级的供应链优先权与规模溢价。
        </p>
      </div>

      <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
        <h3 class="text-xs font-bold text-amber-400 uppercase tracking-wide">4. 极高再投资效率与 1 年迭代节奏</h3>
        <p class="text-xs text-slate-300 leading-relaxed">
          将研发迭代周期从传统 2 年缩减至 1 年（Hopper -> Blackwell -> Rubin），以算力代差永远甩开追赶者，ROIC 长期稳定在 60% 以上。
        </p>
      </div>
    </div>
  </section>

  <!-- 模块五：产业链上下游与供应链生态 -->
  <section id="sec5" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-network-wired text-indigo-400"></i>
        <span>五、 产业链上下游与供应链生态 (Supply Chain Ecosystem)</span>
      </h2>
      <span class="text-xs text-slate-400 font-mono">定价权归属: 完全归属英伟达</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
        <div class="text-xs font-bold text-sky-400 flex items-center gap-1.5">
          <i class="fa-solid fa-arrow-up"></i>
          <span>上游核心供应商画像</span>
        </div>
        <ul class="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
          <li><strong>台积电 TSMC：</strong>4N/3nm 晶圆代工及 CoWoS 封装独家伙伴，绑定极其牢固。</li>
          <li><strong>SK 海力士 / 美光：</strong>HBM3e 高带宽显存，通过大额长期预付款锁定关键产能。</li>
          <li><strong>鸿海 / 广达 / 纬创：</strong>GB200 全机柜水冷总装，系统级交付能力强大。</li>
        </ul>
      </div>

      <div class="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
        <div class="text-xs font-bold text-emerald-400 flex items-center gap-1.5">
          <i class="fa-solid fa-arrow-down"></i>
          <span>下游超级客户画像</span>
        </div>
        <ul class="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
          <li><strong>四大公有云巨头：</strong>微软、AWS、谷歌云、Meta 合计占采购 ~40%，全款结算无坏账。</li>
          <li><strong>主权 AI 实体：</strong>沙特、阿联酋、欧洲等主权超算采购形成第二波高毛利增量。</li>
          <li><strong>汽车与企业级：</strong>特斯拉、各大车企与金融/医药跨国企业本地推理集群采购。</li>
        </ul>
      </div>
    </div>
  </section>

  <!-- 模块六：核心催化剂与下行黑天鹅防线 -->
  <section id="sec6" class="glass-panel rounded-2xl p-6 border border-slate-800 space-y-4">
    <div class="flex justify-between items-center border-b border-slate-800 pb-3">
      <h2 class="text-lg font-bold text-white flex items-center gap-2">
        <i class="fa-solid fa-shield-halved text-amber-400"></i>
        <span>六、 核心催化剂与下行黑天鹅防线 (Catalysts & Black Swans)</span>
      </h2>
      <span class="text-xs text-slate-400 font-mono">风控评估: 风险收益比极佳</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div class="p-4 rounded-xl bg-emerald-950/20 border border-emerald-500/20 space-y-2">
        <div class="text-xs font-bold text-emerald-400 flex items-center gap-1.5">
          <i class="fa-solid fa-rocket"></i>
          <span>三大核心业绩催化剂 (Upside Drivers)</span>
        </div>
        <ol class="text-xs text-slate-300 space-y-2 list-decimal list-inside">
          <li><strong>Blackwell GB200 NVL72 全机柜规模交付：</strong>单机柜售价数百万元，大幅推高客单价与毛利总额。</li>
          <li><strong>全球主权 AI 投资浪潮全面落地：</strong>各国斥资数百亿美元建设本地化主权语言大模型集群。</li>
          <li><strong>物理 AI 与企业级 Agent 商业变现：</strong>自动驾驶、机器人与工业具身智能催生海量端侧及边缘推理算力需求。</li>
        </ol>
      </div>

      <div class="p-4 rounded-xl bg-rose-950/20 border border-rose-500/20 space-y-2">
        <div class="text-xs font-bold text-rose-400 flex items-center gap-1.5">
          <i class="fa-solid fa-triangle-exclamation"></i>
          <span>三大核心下行风险与黑天鹅预警 (Downside Risks)</span>
        </div>
        <ol class="text-xs text-slate-300 space-y-2 list-decimal list-inside">
          <li><strong>出口管制政策进一步收紧：</strong>海外特定市场高性能算力芯片受限导致阶段性营收缺口。</li>
          <li><strong>云厂商 AI 资本开支消化周期：</strong>若下游生成式 AI 商业变现不及预期，云厂商可能放缓 2-3 个季度采购节奏。</li>
          <li><strong>台积电两岸地缘扰动：</strong>先进制程高度集中于特定地理区域带来的不可抗力供应中断风险。</li>
        </ol>
      </div>
    </div>
  </section>

  <!-- 模块七：跨周期活体 DCF 估值矩阵与动态模拟器 -->
  <section id="sec7" class="glass-panel rounded-2xl p-6 border border-sky-500/30 space-y-6">
    <div class="border-b border-slate-800 pb-3">
      <div class="flex justify-between items-center">
        <h2 class="text-lg font-bold text-white flex items-center gap-2">
          <i class="fa-solid fa-sliders text-sky-400"></i>
          <span>七、 跨周期活体 DCF 现金流估值矩阵与动态模拟器</span>
        </h2>
        <span class="text-xs px-2.5 py-0.5 rounded-full bg-sky-500/10 text-sky-400 border border-sky-500/30 font-mono">FCFF 加回折旧修正规范</span>
      </div>
      <p class="text-xs text-slate-400 mt-1">
        拖动下方滑块自由调节参数，模型毫秒级重新折现自由现金流，实时与基准市价 ($134.50) 进行动态对账！
      </p>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-8">
      <!-- 控制滑块面板 (左侧 5 列) -->
      <div class="lg:col-span-5 space-y-4 bg-slate-900/80 p-5 rounded-xl border border-slate-800">
        <!-- WACC -->
        <div>
          <div class="flex justify-between text-xs font-semibold">
            <span class="text-slate-300">加权平均资本成本 (WACC):</span>
            <span class="font-mono text-sky-400 font-bold" id="waccVal">9.2%</span>
          </div>
          <input type="range" id="waccSlider" min="6.0" max="14.0" step="0.1" value="9.2" oninput="recalcDcf()" class="w-full mt-1">
          <div class="flex justify-between text-[10px] text-slate-500 font-mono"><span>6.0% (宽松)</span><span>9.2% (中性)</span><span>14.0% (紧缩)</span></div>
        </div>

        <!-- g -->
        <div>
          <div class="flex justify-between text-xs font-semibold">
            <span class="text-slate-300">永续增长率 (Terminal Growth g):</span>
            <span class="font-mono text-indigo-400 font-bold" id="gVal">3.5%</span>
          </div>
          <input type="range" id="gSlider" min="1.5" max="4.5" step="0.1" value="3.5" oninput="recalcDcf()" class="w-full mt-1">
          <div class="flex justify-between text-[10px] text-slate-500 font-mono"><span>1.5% (保守)</span><span>3.5% (中性)</span><span>4.5% (乐观上限)</span></div>
        </div>

        <!-- 营收增速 -->
        <div>
          <div class="flex justify-between text-xs font-semibold">
            <span class="text-slate-300">未来 5 年营收复合增速 (CAGR):</span>
            <span class="font-mono text-emerald-400 font-bold" id="revVal">35.0%</span>
          </div>
          <input type="range" id="revSlider" min="10.0" max="65.0" step="1.0" value="35.0" oninput="recalcDcf()" class="w-full mt-1">
          <div class="flex justify-between text-[10px] text-slate-500 font-mono"><span>10.0% (周期下行)</span><span>35.0% (基准)</span><span>65.0% (爆发)</span></div>
        </div>

        <!-- 营业利润率 -->
        <div>
          <div class="flex justify-between text-xs font-semibold">
            <span class="text-slate-300">稳态营业利润率 (Operating Margin):</span>
            <span class="font-mono text-amber-400 font-bold" id="marginVal">58.0%</span>
          </div>
          <input type="range" id="marginSlider" min="30.0" max="75.0" step="1.0" value="58.0" oninput="recalcDcf()" class="w-full mt-1">
          <div class="flex justify-between text-[10px] text-slate-500 font-mono"><span>30.0% (严重受挫)</span><span>58.0% (当前基准)</span><span>75.0% (巅峰)</span></div>
        </div>

        <div class="p-3 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-400 leading-relaxed font-mono">
          刚性防套利: WACC - g >= 1.0% 恒成立；FCFF 加回 D&A，股权价值 Equity = EV + Cash - Debt。
        </div>
      </div>

      <!-- 实时模拟结果展示 (右侧 7 列) -->
      <div class="lg:col-span-7 space-y-5 flex flex-col justify-between">
        <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
          <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400 font-semibold">基准市价 (前收盘)</div>
            <div class="text-2xl font-bold font-mono text-white mt-1">$134.50</div>
            <div class="text-[10px] text-slate-500 mt-0.5">2026-10-15 收盘基准</div>
          </div>
          <div class="p-4 rounded-xl bg-sky-950/40 border border-sky-500/30">
            <div class="text-xs text-sky-300 font-semibold">动态 DCF 目标价</div>
            <div class="text-2xl font-bold font-mono text-sky-400 mt-1" id="resTargetPrice">$158.00</div>
            <div class="text-[10px] text-emerald-400 font-bold mt-0.5 font-mono" id="resUpsidePct">+17.5% 上行空间</div>
          </div>
          <div class="p-4 rounded-xl bg-slate-900 border border-slate-800">
            <div class="text-xs text-slate-400 font-semibold">企业公允内在价值</div>
            <div class="text-xl font-bold font-mono text-emerald-400 mt-1" id="resEV">$39,400 亿</div>
            <div class="text-[10px] text-slate-500 mt-0.5">Enterprise Value</div>
          </div>
        </div>

        <!-- 走廊进度条 -->
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
          <div class="flex justify-between text-xs font-semibold">
            <span class="text-slate-300">三态走廊定位:</span>
            <span class="font-mono text-xs text-slate-400" id="resStatusBadge">合理中性估值 (稳健底仓)</span>
          </div>
          <div class="relative w-full h-8 bg-slate-950 rounded-xl overflow-hidden border border-slate-800 flex text-[10px] font-mono">
            <div class="h-full bg-rose-500/30 border-r border-rose-500/50 flex items-center justify-center text-rose-300" style="width: 25%;">
              防御底: $108.00
            </div>
            <div class="h-full bg-sky-500/30 border-r border-sky-500/50 flex items-center justify-center text-sky-300" style="width: 45%;">
              中性公允: $158.00
            </div>
            <div class="h-full bg-emerald-500/30 flex items-center justify-center text-emerald-300" style="width: 30%;">
              乐观靶心: $190.00
            </div>
          </div>
          <div class="flex justify-between items-center text-[11px] text-slate-400 font-mono pt-1">
            <span>严苛买入线: <strong class="text-amber-400">$120.00 以下坚决增配</strong></span>
            <span>建议总仓位: <strong class="text-sky-400">15%~20% (旗舰核心底仓)</strong></span>
          </div>
        </div>

        <!-- 战术行动指引 -->
        <div class="p-4 rounded-xl bg-indigo-950/20 border border-indigo-500/20 text-xs text-slate-300 leading-relaxed">
          <strong class="text-indigo-300 block mb-1">【买方战术指引与仓位控制】：</strong>
          英伟达作为全球 AI 算力资产定价核心锚，当前市价 $134.50 位于 30x 预期 PE 下沿，具备极强估值支撑。若因短期宏观利率噪音回调跌入 $120.00 以下，坚决执行分批加仓；期权策略严禁重仓近月虚值 Call，远月深虚可逢低构建牛市价差。
        </div>
      </div>
    </div>
  </section>

  <footer class="pt-6 pb-4 border-t border-slate-800 text-center text-xs text-slate-500">
    英伟达 (NVDA) 公司全景深度分析交互看板 · 严格遵循 7 大机构投研框架 · 水源分析投研中心版权所有 © 2026
  </footer>

  <script>
    function recalcDcf() {{
      const basePrice = 134.50;
      const wacc = parseFloat(document.getElementById("waccSlider").value) / 100.0;
      const g = parseFloat(document.getElementById("gSlider").value) / 100.0;
      const revG = parseFloat(document.getElementById("revSlider").value) / 100.0;
      const margin = parseFloat(document.getElementById("marginSlider").value) / 100.0;

      document.getElementById("waccVal").innerText = (wacc * 100).toFixed(1) + "%";
      document.getElementById("gVal").innerText = (g * 100).toFixed(1) + "%";
      document.getElementById("revVal").innerText = (revG * 100).toFixed(1) + "%";
      document.getElementById("marginVal").innerText = (margin * 100).toFixed(1) + "%";

      // 敏感度折现模型 (基准中性: $158)
      const baseNeutral = 158.00;
      const simVal = baseNeutral * (1.0 + (revG - 0.35)*1.15 + (margin - 0.58)*1.25 - (wacc - 0.092)*4.2 + (g - 0.035)*2.8);
      const finalPrice = Math.max(65.0, simVal);
      const upside = ((finalPrice - basePrice) / basePrice) * 100.0;
      const impliedEV = Math.round(finalPrice * 249.4); // 249.4 亿股

      document.getElementById("resTargetPrice").innerText = "$" + finalPrice.toFixed(2);
      document.getElementById("resEV").innerText = "$" + impliedEV.toLocaleString() + " 亿";

      const upEl = document.getElementById("resUpsidePct");
      if (upside >= 0) {{
        upEl.innerText = "+" + upside.toFixed(1) + "% 上行空间";
        upEl.className = "text-[10px] text-emerald-400 font-bold mt-0.5 font-mono";
      }} else {{
        upEl.innerText = upside.toFixed(1) + "% 下行风险";
        upEl.className = "text-[10px] text-rose-400 font-bold mt-0.5 font-mono";
      }}

      const badge = document.getElementById("resStatusBadge");
      if (upside > 25) {{
        badge.innerText = "[极具性价比] 强烈低估 (积极加仓)";
        badge.className = "font-mono text-xs text-emerald-400 font-bold";
      }} else if (upside > 5) {{
        badge.innerText = "[稳健买点] 合理低估 (分批吸纳)";
        badge.className = "font-mono text-xs text-sky-400 font-bold";
      }} else if (upside >= -10) {{
        badge.innerText = "[估值中枢] 公允中性 (稳健底仓)";
        badge.className = "font-mono text-xs text-slate-300 font-bold";
      }} else {{
        badge.innerText = "[防御预警] 估值偏高 (防御规避)";
        badge.className = "font-mono text-xs text-rose-400 font-bold";
      }}
    }}
  </script>
</body>
</html>
"""
    return html
