"""HTML assembler for the event radar monitoring dashboard."""

from scripts._radar_dashboard_css_light import RADAR_CSS_LIGHT_PART
from scripts._radar_dashboard_css_dark import RADAR_CSS_DARK_PART


def render_radar_dashboard_html(
    *,
    total_scanned: int,
    noise_filter_rate: float,
    total_summarized: int,
    total_major: int,
    total_tokens: int,
    avg_tokens_per_scanned: float,
    token_saving_rate: float,
    events_json: str,
    cycles_json: str,
    stats_json: str,
    sotp_profiles_json: str,
    sotp_impacts_json: str,
) -> str:
    """Render the full HTML string for the radar dashboard."""
    return RADAR_CSS_LIGHT_PART + RADAR_CSS_DARK_PART + f"""<body>

<div class="app-container">
  <!-- 顶部导航与状态栏 -->
  <header class="top-header">
    <div class="header-branding">
      <div class="radar-icon-box">⚡</div>
      <div class="header-title-block">
        <h1>
          突发事件雷达监控看板
          <span class="badge-version">Phase 1 + 2 全息架构</span>
        </h1>
        <p class="header-subtitle">
          微观事实秒级收集 · 2-B模型提纯 · SQLite持久化 · SOTP多业务分部因果穿透
        </p>
      </div>
    </div>
    <div class="header-status-capsules">
      <div class="capsule">
        <span class="dot"></span>
        <span>探针: Google DNS (8.8.8.8:53) 1.15ms</span>
      </div>
      <div class="capsule">
        <span>时段: 美股盘前 (Pre-Market 5m)</span>
      </div>
      <div class="capsule">
        <span>SOTP引擎: 官方10-K/20-F分部平账</span>
      </div>
      <button class="theme-toggle-btn" id="themeToggleBtn" onclick="toggleTheme()">
        <span>🌓</span>
        <span id="themeLabel">深浅模式</span>
      </button>
    </div>
  </header>

  <!-- KPI 核心效能指标卡片 -->
  <section class="kpi-grid">
    <div class="kpi-tile">
      <div class="kpi-label">资讯流扫描总量</div>
      <div class="kpi-value" id="kpiScanned">{total_scanned}</div>
      <div class="kpi-hint">全天候时段自适应扫描</div>
    </div>
    <div class="kpi-tile">
      <div class="kpi-label">物理初筛拦截率</div>
      <div class="kpi-value" style="color: var(--success);">{noise_filter_rate:.1f}%</div>
      <div class="kpi-hint">0-Token 过滤无关噪音</div>
    </div>
    <div class="kpi-tile">
      <div class="kpi-label">2-B模型提纯摘要</div>
      <div class="kpi-value" id="kpiSummarized">{total_summarized}</div>
      <div class="kpi-hint">80~120 Token 极度压缩</div>
    </div>
    <div class="kpi-tile">
      <div class="kpi-label">P0/P1重大事件触发</div>
      <div class="kpi-value p0-glow" id="kpiMajor">{total_major}</div>
      <div class="kpi-hint">100% 触发下游深研</div>
    </div>
    <div class="kpi-tile">
      <div class="kpi-label">累计消耗Token</div>
      <div class="kpi-value" id="kpiTokens">{total_tokens}</div>
      <div class="kpi-hint">平均每篇仅 {avg_tokens_per_scanned:.1f} Token</div>
    </div>
    <div class="kpi-tile">
      <div class="kpi-label">综合Token节省率</div>
      <div class="kpi-value" style="color: var(--accent);">{token_saving_rate:.1f}%</div>
      <div class="kpi-hint">相较全量直发大模型</div>
    </div>
  </section>

  <!-- P0/P1 重大突发事件紧急警报走廊 -->
  <section class="section-card critical-alert-card">
    <div class="section-header">
      <h2 class="section-title">
        <span>🚨 重大突发事件熔断警报专区</span>
        <span class="badge-count" id="majorCountBadge">{total_major} 条紧急重大</span>
      </h2>
      <div style="font-size: 0.8rem; color: var(--text-muted);">
        系统级(P0) 与 主线级(P1) 事件必须前置拉响警报，自动派发至第二阶段业务分部(SOTP)与因果图谱深研
      </div>
    </div>

    <div class="critical-events-stream" id="criticalEventsContainer">
      <!-- 动态由 JavaScript 渲染重大事件 -->
    </div>
  </section>

  <!-- ========================================================
       【第二阶段核心】多业务分部 (SOTP) 突发事件因果穿透决策台
       ======================================================== -->
  <section class="section-card sotp-console-card">
    <div class="section-header">
      <h2 class="section-title">
        <span>⚡ 多业务分部 (SOTP) 突发事件因果穿透决策台</span>
      </h2>
      <div style="font-size: 0.8rem; color: var(--text-muted);">
        拒绝单一行业笼统贴签 · 穿透官方 10-K / 20-F 分部营收权重 · 库存天数 (DIO) 吸收 · 下游转嫁权冲销
      </div>
    </div>

    <!-- 交互控制条：标的切换与事件选择 -->
    <div class="sotp-controls-bar">
      <div class="sotp-ticker-selector">
        <span style="font-size: 0.82rem; font-weight: 600; color: var(--text-muted);">分析标的:</span>
        <button class="ticker-btn active" id="btnTickerMSFT" onclick="selectSotpTicker('MSFT')">
          <span>微软 (MSFT)</span>
          <span style="font-size: 0.72rem; font-weight: normal; opacity: 0.8;">三大主营分部</span>
        </button>
        <button class="ticker-btn" id="btnTickerTSM" onclick="selectSotpTicker('TSM')">
          <span>台积电 (TSM)</span>
          <span style="font-size: 0.72rem; font-weight: normal; opacity: 0.8;">四大主力分部</span>
        </button>
      </div>

      <div style="display: flex; align-items: center; gap: 8px;">
        <span style="font-size: 0.82rem; font-weight: 600; color: var(--text-muted);">联动事件:</span>
        <select id="sotpEventSelector" class="sotp-event-select" onchange="onSotpEventChange(this.value)">
          <!-- 动态填充重大事件选项 -->
        </select>
      </div>
    </div>

    <!-- 企业级整体财务冲击与买方决策卡 -->
    <div class="sotp-summary-card" id="sotpSummaryCard">
      <!-- 动态渲染 -->
    </div>

    <!-- 各业务分部加总平账细分表 -->
    <div>
      <div style="margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center;">
        <h3 style="margin: 0; font-size: 0.95rem; font-weight: 600; color: var(--text-primary);">
          📊 分部加总 (SOTP) 损益平账明细
        </h3>
        <span style="font-size: 0.75rem; color: var(--text-muted);">
          刚性平账自检：各分部营收权重加总严格等于 100%
        </span>
      </div>
      <div class="table-responsive">
        <table class="event-table" id="sotpSegmentTable">
          <thead>
            <tr>
              <th>分部标识</th>
              <th>主营业务分部名称</th>
              <th>年度营收 (M$)</th>
              <th>营收权重 (Ws)</th>
              <th>事件暴露度 (Es)</th>
              <th>DIO库存缓冲</th>
              <th>成本转嫁权</th>
              <th>营业利润净影响 (ΔEBIT)</th>
              <th>买方因果推演逻辑</th>
            </tr>
          </thead>
          <tbody id="sotpSegmentTbody">
            <!-- 动态渲染 -->
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- SQLite 数据库实时交互探索器 -->
  <section class="section-card">
    <div class="section-header">
      <h2 class="section-title">
        <span>🗄️ SQLite 数据库事件账本 (radar_events)</span>
      </h2>
      <div style="font-size: 0.8rem; color: var(--text-muted);">
        底层存储: <code>data/ledger/event_radar.sqlite3</code> · 包含完整时间线、信源、事实及提纯契约
      </div>
    </div>

    <!-- AI 浏览器定向补数任务指南横幅 -->
    <div class="browser-checklist-banner">
      <div>
        <span>📋 <strong>AI 浏览器定向补数任务清单已就绪:</strong> 针对未核实传闻与重大事实，已生成 16 大全景维度官方监管/交易所/发行人定向查验卷宗指南。</span>
      </div>
      <a href="reports/radar_browser_checklist.md" target="_blank" class="checklist-link-btn">查看补数清单 SOP ↗</a>
    </div>

    <!-- 检索与过滤工具栏 -->
    <div class="filter-toolbar">
      <div style="display: flex; flex-direction: column; gap: 8px;">
        <div class="filter-group">
          <span style="font-size: 0.75rem; font-weight: 600; color: var(--text-muted); margin-right: 4px;">事件烈度:</span>
          <button class="filter-btn active" onclick="setSeverityFilter('ALL', this)">全部</button>
          <button class="filter-btn" onclick="setSeverityFilter('MAJOR_ONLY', this)">🔴 仅重大 (P0+P1)</button>
          <button class="filter-btn" onclick="setSeverityFilter('P0', this)">P0 系统级</button>
          <button class="filter-btn" onclick="setSeverityFilter('P1', this)">P1 主线级</button>
          <button class="filter-btn" onclick="setSeverityFilter('P2', this)">P2 常规级</button>
          <button class="filter-btn" onclick="setSeverityFilter('P3', this)">P3 边缘级</button>
        </div>
        <div class="filter-group" id="categoryFilterGroup">
          <span style="font-size: 0.75rem; font-weight: 600; color: var(--text-muted); margin-right: 4px;">收集维度:</span>
          <button class="filter-btn active" onclick="setCategoryFilter('ALL', this)">全部维度</button>
          <button class="filter-btn" onclick="setCategoryFilter('Geopolitical_CrossStrait', this)">🌐 地缘海峡</button>
          <button class="filter-btn" onclick="setCategoryFilter('State_Policy_Regulatory', this)">📜 州级政策</button>
          <button class="filter-btn" onclick="setCategoryFilter('Physical_Plant_Disruption', this)">💥 物理破坏</button>
          <button class="filter-btn" onclick="setCategoryFilter('Supply_Chain_Chokepoint', this)">🚢 供应链咽喉</button>
          <button class="filter-btn" onclick="setCategoryFilter('Labor_Strikes_Port_Railways', this)">🛑 工会罢工</button>
          <button class="filter-btn" onclick="setCategoryFilter('Antitrust_Litigation', this)">⚖️ 反垄断/337</button>
          <button class="filter-btn" onclick="setCategoryFilter('Commodity_Physical_Squeeze', this)">🛢️ 大宗逼仓</button>
          <button class="filter-btn" onclick="setCategoryFilter('CentralBank_Liquidity_FX_Shock', this)">🏦 央行流动性</button>
          <button class="filter-btn" onclick="setCategoryFilter('Energy_Grid_Blackout_Rationing', this)">⚡ 能源电网</button>
          <button class="filter-btn" onclick="setCategoryFilter('Cyber_Critical_Infrastructure', this)">💻 工控网络</button>
          <button class="filter-btn" onclick="setCategoryFilter('Biosecurity_Export_Embargo', this)">🧬 生物安全</button>
          <button class="filter-btn" onclick="setCategoryFilter('Critical_Minerals_Export_Permit', this)">⛏️ 关键矿产</button>
          <button class="filter-btn" onclick="setCategoryFilter('Defense_Procurement_Authorization', this)">🛡️ 国防军工</button>
          <button class="filter-btn" onclick="setCategoryFilter('Climate_Catastrophe_Insurance', this)">🌪️ 极端气象</button>
          <button class="filter-btn" onclick="setCategoryFilter('Maritime_Insurance_Sanctions', this)">⚓ 海运保赔</button>
          <button class="filter-btn" onclick="setCategoryFilter('Sovereign_Debt_Liquidity', this)">🏛️ 主权债务</button>
        </div>
        <div class="filter-group" id="credibilityFilterGroup">
          <span style="font-size: 0.75rem; font-weight: 600; color: var(--text-muted); margin-right: 4px;">信源权威:</span>
          <button class="filter-btn active" onclick="setCredibilityFilter('ALL', this)">全部信源</button>
          <button class="filter-btn" onclick="setCredibilityFilter('TIER1_2', this)">🏛️ 官方法定/主体公报</button>
          <button class="filter-btn" onclick="setCredibilityFilter('TIER3', this)">📰 专业通讯社</button>
          <button class="filter-btn" onclick="setCredibilityFilter('RUMOR', this)">⚠️ 待核传闻(熔断)</button>
        </div>
      </div>
      <input
        type="text"
        id="searchInput"
        class="search-input"
        placeholder="搜索事件标题、涉及实体、物理冲击或信源..."
        oninput="handleSearch()"
      />
    </div>

    <!-- 事件数据表格 -->
    <div class="table-responsive">
      <table class="event-table" id="eventTable">
        <thead>
          <tr>
            <th>烈度</th>
            <th>分类</th>
            <th>信源与权威度</th>
            <th>发布/收集时间</th>
            <th>事件标题与事实核心</th>
            <th>波及业务分部</th>
            <th>持续期</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody id="eventTableBody">
          <!-- 动态渲染 -->
        </tbody>
      </table>
      <div id="emptyMessage" class="empty-state" style="display: none;">
        未匹配到符合条件的事件记录
      </div>
    </div>
  </section>

  <!-- 定时巡检时序与看门狗审计日志 -->
  <section class="section-card cycle-card">
    <div class="section-header">
      <h2 class="section-title">
        <span>⏱️ 定时巡检时序与看门狗审计 (collection_cycles)</span>
      </h2>
      <div style="font-size: 0.8rem; color: var(--text-muted);">
        自适应频率调度 · 断网自发检测 · 0-Token 命中率与 Token 消耗审计
      </div>
    </div>

    <div class="table-responsive">
      <table class="event-table">
        <thead>
          <tr>
            <th>巡检轮次 ID</th>
            <th>巡检时间戳 (UTC)</th>
            <th>交易时段</th>
            <th>状态</th>
            <th>看门狗探针节点</th>
            <th>探针延迟</th>
            <th>扫描资讯数</th>
            <th>初筛命中</th>
            <th>模型摘要</th>
            <th>P0/P1重大</th>
            <th>消耗Token</th>
          </tr>
        </thead>
        <tbody id="cycleTableBody">
          <!-- 动态渲染 -->
        </tbody>
      </table>
    </div>
  </section>
</div>

<script>
// 注入从 SQLite 导出的数据源 (SSOT)
const RAW_EVENTS = {events_json};
const RAW_CYCLES = {cycles_json};
const RAW_STATS = {stats_json};
const SOTP_PROFILES = {sotp_profiles_json};
const SOTP_IMPACTS = {sotp_impacts_json};

let currentSeverityFilter = "ALL";
let currentCategoryFilter = "ALL";
let currentCredibilityFilter = "ALL";
let currentSearchQuery = "";
let expandedRowIds = new Set();

// 8 大信息收集维度配置与语义映射
const CATEGORY_CONFIG = {{
  "Geopolitical_CrossStrait": {{ name: "地缘海峡博弈", icon: "🌐", cls: "cat-Geopolitical_CrossStrait" }},
  "State_Policy_Regulatory": {{ name: "各州产业政策与负荷", icon: "📜", cls: "cat-State_Policy_Regulatory" }},
  "Physical_Plant_Disruption": {{ name: "核心物理设施破坏", icon: "💥", cls: "cat-Physical_Plant_Disruption" }},
  "Supply_Chain_Chokepoint": {{ name: "供应链咽喉要道", icon: "🚢", cls: "cat-Supply_Chain_Chokepoint" }},
  "Labor_Strikes_Port_Railways": {{ name: "码头铁路工会罢工", icon: "🛑", cls: "cat-Labor_Strikes_Port_Railways" }},
  "Antitrust_Litigation": {{ name: "反垄断诉讼与337专利", icon: "⚖️", cls: "cat-Antitrust_Litigation" }},
  "Commodity_Physical_Squeeze": {{ name: "实物大宗现货逼仓", icon: "🛢️", cls: "cat-Commodity_Physical_Squeeze" }},
  "CentralBank_Liquidity_FX_Shock": {{ name: "央行流动性与套息平仓", icon: "🏦", cls: "cat-CentralBank_Liquidity_FX_Shock" }},
  "Energy_Grid_Blackout_Rationing": {{ name: "能源电网与限电", icon: "⚡", cls: "cat-Energy_Grid_Blackout_Rationing" }},
  "Cyber_Critical_Infrastructure": {{ name: "要害工控网络瘫痪", icon: "💻", cls: "cat-Cyber_Critical_Infrastructure" }},
  "Biosecurity_Export_Embargo": {{ name: "生物安全与原药查扣", icon: "🧬", cls: "cat-Biosecurity_Export_Embargo" }},
  "Critical_Minerals_Export_Permit": {{ name: "战略矿产出口许可", icon: "⛏️", cls: "cat-Critical_Minerals_Export_Permit" }},
  "Defense_Procurement_Authorization": {{ name: "国防军工采购授权", icon: "🛡️", cls: "cat-Defense_Procurement_Authorization" }},
  "Climate_Catastrophe_Insurance": {{ name: "极端气象与再保险", icon: "🌪️", cls: "cat-Climate_Catastrophe_Insurance" }},
  "Maritime_Insurance_Sanctions": {{ name: "海运保赔与制裁扣押", icon: "⚓", cls: "cat-Maritime_Insurance_Sanctions" }},
  "Sovereign_Debt_Liquidity": {{ name: "主权债务与国债流动性", icon: "🏛️", cls: "cat-Sovereign_Debt_Liquidity" }},
  "Other_Macro_Event": {{ name: "宏观常规参考", icon: "📢", cls: "cat-Other" }},
}};

function renderCategoryBadge(categoryKey) {{
  const conf = CATEGORY_CONFIG[categoryKey] || {{ name: categoryKey, icon: "🏷️", cls: "" }};
  return `<span class="category-tag ${{conf.cls}}">${{conf.icon}} ${{conf.name}}</span>`;
}}

// 信源权威度与鉴真状态徽章
function renderCredibilityBadge(evt) {{
  const tier = evt.credibility_tier || "Tier3_Mainstream_Wire";
  const status = evt.verification_status || "Corroborated_Report";
  if (status === "Unverified_Rumor") {{
    return `<span class="cred-badge cred-Tier4_Public_Flash_Social">⚠️ 待核传闻 (0.45)</span>`;
  }}
  if (tier.includes("Tier1")) {{
    return `<span class="cred-badge cred-Tier1_Official_Regulatory">🏛️ 权威法定 (1.0)</span>`;
  }} else if (tier.includes("Tier2")) {{
    return `<span class="cred-badge cred-Tier2_Official_Disclosure">🏢 主体公报 (0.9)</span>`;
  }} else if (tier.includes("Tier3")) {{
    return `<span class="cred-badge cred-Tier3_Mainstream_Wire">📰 专业通讯 (0.8)</span>`;
  }} else {{
    return `<span class="cred-badge cred-Tier4_Public_Flash_Social">💬 社交快讯 (0.45)</span>`;
  }}
}}

// SOTP 交互状态
let selectedSotpTicker = "MSFT";
let selectedSotpEventId = "";

// 格式化时间显示
function formatTime(isoString) {{
  if (!isoString) return "-";
  try {{
    const d = new Date(isoString);
    return d.toISOString().replace("T", " ").substring(0, 19);
  }} catch (e) {{
    return isoString;
  }}
}}

// 渲染 P0/P1 重大事件警报走廊
function renderCriticalAlerts() {{
  const container = document.getElementById("criticalEventsContainer");
  const majorEvents = RAW_EVENTS.filter(e => e.severity_level === "P0" || e.severity_level === "P1" || e.requires_deep_analysis);

  if (majorEvents.length === 0) {{
    container.innerHTML = '<div class="empty-state">当前未触发 P0/P1 级重大事件警报</div>';
    return;
  }}

  container.innerHTML = majorEvents.map(evt => {{
    const isP0 = evt.severity_level === "P0";
    const segments = Array.isArray(evt.affected_business_segments)
      ? evt.affected_business_segments
      : JSON.parse(evt.affected_business_segments || "[]");
    const entities = Array.isArray(evt.involved_entities)
      ? evt.involved_entities
      : JSON.parse(evt.involved_entities || "[]");

    return `
      <div class="alert-item ${{isP0 ? 'is-p0' : 'is-p1'}}">
        <div class="alert-topline">
          <div class="alert-meta">
            <span class="severity-pill ${{evt.severity_level}}">${{evt.severity_level}} ${{isP0 ? '系统级冲击' : '主线级冲击'}}</span>
            ${{renderCategoryBadge(evt.category)}}
            ${{renderCredibilityBadge(evt)}}
            <span class="source-name">📢 ${{evt.source_name}}</span>
          </div>
          <div class="time-stamp">入库时间: ${{formatTime(evt.collected_at)}}</div>
        </div>

        <h3 class="alert-title">${{evt.title}}</h3>

        <div class="impact-box">
          <div class="impact-title">
            <span>💥 微观物理事实与冲击:</span>
          </div>
          <div>${{evt.micro_physical_impact}}</div>
        </div>

        <div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px;">
          <div class="tag-list">
            <span style="font-size: 0.75rem; color: var(--text-muted); font-weight: 600;">波及分部:</span>
            ${{segments.map(s => `<span class="segment-badge">${{s}}</span>`).join('')}}
            <span style="font-size: 0.75rem; color: var(--text-muted); font-weight: 600; margin-left: 6px;">核心实体:</span>
            ${{entities.map(en => `<span class="entity-badge">${{en}}</span>`).join('')}}
            <span style="font-size: 0.75rem; color: var(--text-muted); margin-left: 6px;">持续期: <strong>${{evt.estimated_duration}}</strong></span>
          </div>
          <div class="deep-trigger-notice">
            <span>🚨 已拉响警报：触发第二阶段 SOTP 业务分部深度穿透</span>
          </div>
        </div>
      </div>
    `;
  }}).join("");
}}

// ========================================================
// SOTP 业务分部穿透决策台交互逻辑 (Phase 2)
// ========================================================
function initSotpSelector() {{
  const selector = document.getElementById("sotpEventSelector");
  const majorEvents = RAW_EVENTS.filter(e => e.severity_level === "P0" || e.severity_level === "P1" || e.requires_deep_analysis);

  if (majorEvents.length === 0) return;

  selector.innerHTML = majorEvents.map((evt, idx) => {{
    const isRumor = evt.verification_status === "Unverified_Rumor";
    const rumorPrefix = isRumor ? "⚠️[传闻熔断] " : "";
    return `
      <option value="${{evt.event_id}}">
        [${{evt.severity_level}}] ${{rumorPrefix}}${{evt.title.substring(0, 30)}}...
      </option>
    `;
  }}).join("");

  // 默认选中第一条重大事件
  selectedSotpEventId = majorEvents[0].event_id;
  selector.value = selectedSotpEventId;
  renderSotpConsole();
}}

function selectSotpTicker(ticker) {{
  selectedSotpTicker = ticker;
  document.getElementById("btnTickerMSFT").classList.toggle("active", ticker === "MSFT");
  document.getElementById("btnTickerTSM").classList.toggle("active", ticker === "TSM");
  renderSotpConsole();
}}

function onSotpEventChange(eventId) {{
  selectedSotpEventId = eventId;
  renderSotpConsole();
}}

function renderSotpConsole() {{
  const summaryContainer = document.getElementById("sotpSummaryCard");
  const tbody = document.getElementById("sotpSegmentTbody");

  const impactData = (SOTP_IMPACTS[selectedSotpEventId] && SOTP_IMPACTS[selectedSotpEventId][selectedSotpTicker]) || null;
  const profile = SOTP_PROFILES[selectedSotpTicker];

  if (!profile) return;

  // 1. 渲染企业级总账与决策卡
  if (!impactData) {{
    summaryContainer.innerHTML = '<div class="empty-state">当前事件对所选标的未产生分部级实质影响</div>';
    tbody.innerHTML = '<tr><td colspan="9" class="empty-state">无受波及分部</td></tr>';
    return;
  }}

  const isCircuitBreaker = impactData.recommended_action === "BLOCKED_BY_RUMOR_CIRCUIT_BREAKER";
  const isPositive = impactData.total_operating_income_impact > 0;
  const isZero = Math.abs(impactData.total_operating_income_impact) < 0.01;
  const ebitClass = isCircuitBreaker ? 'num-neutral' : (isZero ? 'num-neutral' : (isPositive ? 'num-positive' : 'num-negative'));

  const actionTextMap = {{
    "BUY_ON_OVERSOLD_NOISE": "🟢 恐慌错杀买入点 (BUY_ON_OVERSOLD)",
    "MONITOR_INVENTORY_BUFFER": "🟡 监控库存抵御天数 (MONITOR_DIO)",
    "EXPEDITE_EXPANSION_OVERWEIGHT": "🚀 结构性利好增配 (EXPEDITE_EXPANSION)",
    "DOWNGRADE_AND_HEDGE": "🔴 利润承压对冲 (DOWNGRADE_HEDGE)",
    "BLOCKED_BY_RUMOR_CIRCUIT_BREAKER": "🛑 待核传闻熔断拦截 (CIRCUIT_BREAKER)",
  }};

  const actionDisplay = actionTextMap[impactData.recommended_action] || impactData.recommended_action;

  summaryContainer.innerHTML = `
    <div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 10px;">
      <div>
        <div style="font-size: 1.15rem; font-weight: 700; color: var(--text-primary); display: flex; align-items: center; gap: 8px;">
          <span>${{profile.company_name}} (${{profile.ticker}})</span>
          <span style="font-size: 0.8rem; font-weight: normal; color: var(--text-muted);">${{profile.fiscal_year}} 官方底账</span>
        </div>
        <div style="font-size: 0.8rem; color: var(--text-muted); margin-top: 2px;">
          总营收: $${{profile.total_revenue.toLocaleString()}}M · 营运利润 (EBIT): $${{profile.total_operating_income.toLocaleString()}}M · 稀释股本: ${{profile.diluted_shares.toLocaleString()}}M股
        </div>
      </div>
      <div>
        <span class="action-badge action-${{impactData.recommended_action}}">${{actionDisplay}}</span>
      </div>
    </div>

    <div class="sotp-metrics-row">
      <div class="sotp-metric-box">
        <span class="sotp-metric-title">全公司营业利润净影响 (ΔEBIT)</span>
        <span class="sotp-metric-num ${{ebitClass}}">
          ${{isCircuitBreaker ? '0.0 M$' : (isPositive ? '+' : '') + impactData.total_operating_income_impact.toFixed(1) + ' M$'}}
        </span>
        <span style="font-size: 0.72rem; color: var(--text-muted); margin-top: 2px;">
          ${{isCircuitBreaker ? '变动率: 0.00% (传闻熔断锁止)' : '变动率: ' + (impactData.ebit_impact_percentage >= 0 ? '+' : '') + (impactData.ebit_impact_percentage * 100).toFixed(2) + '%'}}
        </span>
      </div>

      <div class="sotp-metric-box">
        <span class="sotp-metric-title">摊薄每股收益影响 (ΔEPS)</span>
        <span class="sotp-metric-num ${{ebitClass}}">
          ${{isCircuitBreaker ? '0.000 $/股' : (isPositive ? '+' : '') + impactData.eps_impact.toFixed(3) + ' $/股'}}
        </span>
        <span style="font-size: 0.72rem; color: var(--text-muted); margin-top: 2px;">
          ${{isCircuitBreaker ? '已前置阻断计算' : '扣除 ' + (profile.effective_tax_rate * 100).toFixed(0) + '% 实际所得税'}}
        </span>
      </div>

      <div class="sotp-metric-box">
        <span class="sotp-metric-title">DCF 估值靶心折让幅度</span>
        <span class="sotp-metric-num ${{ebitClass}}">
          ${{isCircuitBreaker ? '0.00%' : (impactData.valuation_target_discount_pct >= 0 ? '+' : '') + (impactData.valuation_target_discount_pct * 100).toFixed(2) + '%'}}
        </span>
        <span style="font-size: 0.72rem; color: var(--text-muted); margin-top: 2px;">
          ${{isCircuitBreaker ? '基准情景维持不变' : '考虑 1.2x 经营杠杆折现敏感度'}}
        </span>
      </div>

      <div class="sotp-metric-box">
        <span class="sotp-metric-title">业务分部抗压韧性</span>
        <span class="sotp-metric-num ${{isCircuitBreaker ? 'num-neutral' : 'num-positive'}}">
          ${{isCircuitBreaker ? '熔断锁止' : impactData.segment_impacts.filter(s => s.exposure_score < 0.1).length + ' / ' + impactData.segment_impacts.length}}
        </span>
        <span style="font-size: 0.72rem; color: var(--text-muted); margin-top: 2px;">
          ${{isCircuitBreaker ? '待法定信源核验' : '独立未受波及主营分部'}}
        </span>
      </div>
    </div>

    <div class="sotp-narrative-box" style="${{isCircuitBreaker ? 'border-left-color: #ef4444; background: var(--p0-badge-bg);' : ''}}">
      <strong>买方决策评述：</strong> ${{impactData.focal_summary}}
    </div>
  `;

  // 2. 渲染各业务分部细分表格
  if (isCircuitBreaker) {{
    tbody.innerHTML = `
      <tr>
        <td colspan="9" class="empty-state" style="padding: 24px 16px; text-align: center; color: #b91c1c;">
          <div style="font-size: 1.05rem; font-weight: 700; margin-bottom: 6px;">🛑 待核传闻熔断门禁已激活 (Rumor Circuit Breaker Active)</div>
          <div style="font-size: 0.85rem; color: var(--text-muted); max-width: 680px; margin: 0 auto; line-height: 1.5;">
            当前突发事件来源于未经官方核验的社交网络/公开快讯 (Tier 4)，买方多业务分部 (SOTP) 深度因果计算引擎已坚决启动前置熔断拦截，阻断一切损益折让推演与调仓信号。
            <br>
            <strong>处置指引：</strong> 请通过法定信源核验工具 <code>scripts/confirm_event_verification.py</code> 导入监管公报原文并完成 SHA-256 验签后，系统将自动解除熔断并执行深度损益测算。
          </div>
        </td>
      </tr>
    `;
  }} else if (!impactData.segment_impacts || impactData.segment_impacts.length === 0) {{
    tbody.innerHTML = '<tr><td colspan="9" class="empty-state">当前事件对所选标的主营分部无直接暴露影响</td></tr>';
  }} else {{
    tbody.innerHTML = impactData.segment_impacts.map(s => {{
      const segEbit = s.operating_income_impact;
      const isSegPos = segEbit > 0;
      const isSegZero = Math.abs(segEbit) < 0.01;
      const colorStyle = isSegZero ? 'color: var(--text-muted);' : (isSegPos ? 'color: var(--success); font-weight: 700;' : 'color: #ef4444; font-weight: 700;');

      // 查找该分部的官方权重
      const origSeg = profile.segments.find(x => x.segment_id === s.segment_id);
      const weightStr = origSeg ? `${{(origSeg.revenue_weight * 100).toFixed(1)}}%` : "-";
      const revStr = origSeg ? `$${{origSeg.revenue.toLocaleString()}}` : "-";
      const dioStr = origSeg ? `${{origSeg.inventory_buffer_days}} 天` : "-";
      const passStr = origSeg ? `${{(origSeg.cost_pass_through_power * 100).toFixed(0)}}%` : "-";

      return `
        <tr>
          <td class="mono-cell">${{s.segment_id}}</td>
          <td style="font-weight: 600; color: var(--text-primary);">${{s.segment_name}}</td>
          <td class="mono-cell">${{revStr}}</td>
          <td class="mono-cell" style="font-weight: 600;">${{weightStr}}</td>
          <td class="mono-cell" style="color: ${{s.exposure_score > 0.5 ? 'var(--p0-badge-text)' : 'inherit'}}; font-weight: 600;">
            ${{(s.exposure_score * 100).toFixed(0)}}%
          </td>
          <td class="mono-cell">${{dioStr}}</td>
          <td class="mono-cell">${{passStr}}</td>
          <td class="mono-cell" style="${{colorStyle}}">
            ${{isSegPos ? '+' : ''}}${{segEbit.toFixed(2)}} M$
          </td>
          <td style="font-size: 0.78rem; color: var(--text-secondary); max-width: 320px;">
            ${{s.rationale}}
          </td>
        </tr>
      `;
    }}).join("");
  }}
}}

// 渲染 SQLite 事件表格
function renderEventTable() {{
  const tbody = document.getElementById("eventTableBody");
  const emptyMsg = document.getElementById("emptyMessage");

  const filtered = RAW_EVENTS.filter(evt => {{
    // 1. 烈度过滤
    if (currentSeverityFilter === "MAJOR_ONLY") {{
      if (evt.severity_level !== "P0" && evt.severity_level !== "P1" && !evt.requires_deep_analysis) return false;
    }} else if (currentSeverityFilter !== "ALL") {{
      if (evt.severity_level !== currentSeverityFilter) return false;
    }}

    // 2. 收集维度过滤 (8大核心维度)
    if (currentCategoryFilter !== "ALL") {{
      if (evt.category !== currentCategoryFilter) return false;
    }}

    // 3. 信源权威度过滤
    if (currentCredibilityFilter === "TIER1_2") {{
      const tier = evt.credibility_tier || "";
      if (!tier.includes("Tier1") && !tier.includes("Tier2")) return false;
    }} else if (currentCredibilityFilter === "TIER3") {{
      const tier = evt.credibility_tier || "";
      if (!tier.includes("Tier3")) return false;
    }} else if (currentCredibilityFilter === "RUMOR") {{
      if (evt.verification_status !== "Unverified_Rumor") return false;
    }}

    // 4. 关键词检索
    if (currentSearchQuery) {{
      const q = currentSearchQuery.toLowerCase();
      const combined = `${{evt.title}} ${{evt.micro_physical_impact}} ${{evt.source_name}} ${{evt.category}} ${{JSON.stringify(evt.involved_entities)}} ${{JSON.stringify(evt.affected_business_segments)}}`.toLowerCase();
      if (!combined.includes(q)) return false;
    }}

    return true;
  }});

  if (filtered.length === 0) {{
    tbody.innerHTML = "";
    emptyMsg.style.display = "block";
    return;
  }}
  emptyMsg.style.display = "none";

  let html = "";
  filtered.forEach(evt => {{
    const isExpanded = expandedRowIds.has(evt.event_id);
    const segments = Array.isArray(evt.affected_business_segments)
      ? evt.affected_business_segments
      : JSON.parse(evt.affected_business_segments || "[]");

    html += `
      <tr>
        <td>
          <span class="severity-pill ${{evt.severity_level}}">${{evt.severity_level}}</span>
        </td>
        <td>
          ${{renderCategoryBadge(evt.category)}}
        </td>
        <td class="mono-cell">
          <div style="font-weight: 600; margin-bottom: 3px;">${{evt.source_name}}</div>
          <div>${{renderCredibilityBadge(evt)}}</div>
        </td>
        <td class="mono-cell">
          <div>${{formatTime(evt.published_at)}}</div>
          <div style="color: var(--text-muted); font-size: 0.7rem;">收集: ${{formatTime(evt.collected_at)}}</div>
        </td>
        <td class="event-title-cell">
          <div>${{evt.title}}</div>
          <div style="font-size: 0.75rem; color: var(--text-muted); font-weight: normal; margin-top: 3px;">
            ${{evt.micro_physical_impact}}
          </div>
        </td>
        <td>
          <div class="tag-list">
            ${{segments.map(s => `<span class="segment-badge">${{s}}</span>`).join('')}}
          </div>
        </td>
        <td class="mono-cell">${{evt.estimated_duration}}</td>
        <td>
          <button class="expand-btn" onclick="toggleExpand('${{evt.event_id}}')">
            ${{isExpanded ? '收起 ▲' : '详情/JSON ▼'}}
          </button>
        </td>
      </tr>
    `;

    if (isExpanded) {{
      const jsonStr = JSON.stringify(evt, null, 2);
      html += `
        <tr class="detail-row">
          <td colspan="8">
            <div style="padding: 10px 4px; display: flex; flex-direction: column; gap: 8px;">
              <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: var(--text-muted);">
                <span><strong>SHA-256排重指纹:</strong> <code>${{evt.raw_hash}}</code></span>
                <span><strong>数据库主键:</strong> <code>${{evt.event_id}}</code></span>
              </div>
              <div style="display: flex; gap: 16px; font-size: 0.75rem; background: var(--bg-surface); padding: 6px 10px; border-radius: 4px; border: 1px solid var(--border-subtle);">
                <span><strong>信源权威层级:</strong> <code>${{evt.credibility_tier || '未知'}}</code></span>
                <span><strong>信任评分:</strong> <code>${{evt.credibility_score || 0.8}}</code></span>
                <span><strong>核验状态:</strong> <code>${{evt.verification_status || '未知'}}</code></span>
                <span><strong>鉴真说明:</strong> ${{evt.verification_note || '-'}}</span>
              </div>
              <div>
                <strong style="font-size: 0.78rem;">原始快讯正文底稿:</strong>
                <div style="font-size: 0.8rem; color: var(--text-secondary); background: var(--bg-surface); padding: 8px 12px; border-radius: 4px; border: 1px solid var(--border-subtle); margin-top: 4px;">
                  ${{evt.raw_content || '无正文'}}
                </div>
              </div>
              <div>
                <strong style="font-size: 0.78rem;">2-B统一模型提纯JSON对象:</strong>
                <pre class="json-preview-box">${{jsonStr}}</pre>
              </div>
            </div>
          </td>
        </tr>
      `;
    }}
  }});

  tbody.innerHTML = html;
}}

// 渲染巡检时序日志
function renderCycleTable() {{
  const tbody = document.getElementById("cycleTableBody");
  if (!RAW_CYCLES || RAW_CYCLES.length === 0) {{
    tbody.innerHTML = '<tr><td colspan="11" class="empty-state">暂无巡检轮次记录</td></tr>';
    return;
  }}

  tbody.innerHTML = RAW_CYCLES.map(c => `
    <tr>
      <td class="mono-cell">${{c.cycle_id}}</td>
      <td class="mono-cell">${{formatTime(c.cycle_timestamp)}}</td>
      <td>
        <span class="category-tag">${{c.market_session}}</span>
      </td>
      <td>
        <span style="color: var(--success); font-weight: 600; font-size: 0.75rem;">● ${{c.status}}</span>
      </td>
      <td class="mono-cell">${{c.active_probe_node}}</td>
      <td class="mono-cell">${{c.probe_latency_ms.toFixed(2)}} ms</td>
      <td class="mono-cell" style="font-weight: 600;">${{c.scanned_count}}</td>
      <td class="mono-cell">${{c.filtered_in_count}}</td>
      <td class="mono-cell">${{c.summarized_count}}</td>
      <td class="mono-cell" style="color: ${{c.p0_p1_triggered_count > 0 ? 'var(--p0-badge-text)' : 'inherit'}}; font-weight: 700;">
        ${{c.p0_p1_triggered_count}}
      </td>
      <td class="mono-cell" style="color: var(--accent); font-weight: 600;">${{c.estimated_tokens_consumed}}</td>
    </tr>
  `).join("");
}}

// 过滤交互函数
function setSeverityFilter(level, btn) {{
  currentSeverityFilter = level;
  btn.parentElement.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderEventTable();
}}

function setCategoryFilter(cat, btn) {{
  currentCategoryFilter = cat;
  btn.parentElement.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderEventTable();
}}

function setCredibilityFilter(cred, btn) {{
  currentCredibilityFilter = cred;
  btn.parentElement.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderEventTable();
}}

function handleSearch() {{
  currentSearchQuery = document.getElementById("searchInput").value.trim();
  renderEventTable();
}}

function toggleExpand(eventId) {{
  if (expandedRowIds.has(eventId)) {{
    expandedRowIds.delete(eventId);
  }} else {{
    expandedRowIds.add(eventId);
  }}
  renderEventTable();
}}

// 主题切换
function toggleTheme() {{
  const htmlEl = document.documentElement;
  const currentTheme = htmlEl.getAttribute("data-theme");
  const nextTheme = currentTheme === "dark" ? "light" : "dark";
  htmlEl.setAttribute("data-theme", nextTheme);
  document.getElementById("themeLabel").innerText = nextTheme === "dark" ? "深色模式" : "浅色模式";
}}

// 页面初始化
document.addEventListener("DOMContentLoaded", () => {{
  renderCriticalAlerts();
  initSotpSelector();
  renderEventTable();
  renderCycleTable();
}});
</script>
</body>
</html>
"""
