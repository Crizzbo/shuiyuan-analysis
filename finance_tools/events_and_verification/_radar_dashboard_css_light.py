"""Light theme CSS rules for the event radar dashboard."""

RADAR_CSS_LIGHT_PART = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<title>突发事件雷达监控看板</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
:root {
  --bg-page: #f8fafc;
  --bg-surface: #ffffff;
  --bg-card: #ffffff;
  --bg-subtle: #f1f5f9;
  --border-subtle: #e2e8f0;
  --border-strong: #cbd5e1;
  --text-primary: #0f172a;
  --text-secondary: #334155;
  --text-muted: #64748b;
  --accent: #2563eb;
  --accent-subtle: #eff6ff;
  --p0-badge-bg: #fee2e2;
  --p0-badge-text: #991b1b;
  --p0-border: #f87171;
  --p1-badge-bg: #ffedd5;
  --p1-badge-text: #9a3412;
  --p1-border: #fb923c;
  --p2-badge-bg: #fef9c3;
  --p2-badge-text: #854d0e;
  --p3-badge-bg: #f1f5f9;
  --p3-badge-text: #475569;
  --success: #16a34a;
  --success-bg: #dcfce7;
  --warning: #d97706;
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg-page: #090d16;
    --bg-surface: #0f172a;
    --bg-card: #1e293b;
    --bg-subtle: #182234;
    --border-subtle: #27354f;
    --border-strong: #334155;
    --text-primary: #f8fafc;
    --text-secondary: #cbd5e1;
    --text-muted: #94a3b8;
    --accent: #3b82f6;
    --accent-subtle: #1e3a8a33;
    --p0-badge-bg: #450a0a;
    --p0-badge-text: #fca5a5;
    --p0-border: #ef4444;
    --p1-badge-bg: #431407;
    --p1-badge-text: #fdba74;
    --p1-border: #f97316;
    --p2-badge-bg: #422006;
    --p2-badge-text: #fde047;
    --p3-badge-bg: #1e293b;
    --p3-badge-text: #94a3b8;
    --success: #22c55e;
    --success-bg: #14532d44;
    --warning: #f59e0b;
    color-scheme: dark;
  }
}

:root[data-theme="dark"] {
  --bg-page: #090d16;
  --bg-surface: #0f172a;
  --bg-card: #1e293b;
  --bg-subtle: #182234;
  --border-subtle: #27354f;
  --border-strong: #334155;
  --text-primary: #f8fafc;
  --text-secondary: #cbd5e1;
  --text-muted: #94a3b8;
  --accent: #3b82f6;
  --accent-subtle: #1e3a8a33;
  --p0-badge-bg: #450a0a;
  --p0-badge-text: #fca5a5;
  --p0-border: #ef4444;
  --p1-badge-bg: #431407;
  --p1-badge-text: #fdba74;
  --p1-border: #f97316;
  --p2-badge-bg: #422006;
  --p2-badge-text: #fde047;
  --p3-badge-bg: #1e293b;
  --p3-badge-text: #94a3b8;
  --success: #22c55e;
  --success-bg: #14532d44;
  --warning: #f59e0b;
  color-scheme: dark;
}

* {
  box-sizing: border-box;
}

body {
  background: var(--bg-page);
  color: var(--text-primary);
  font-family: var(--font-sans);
  margin: 0;
  padding-block: 24px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px));
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}

.app-container {
  max-width: 1280px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

/* 顶部导航与状态栏 */
.top-header {
  display: flex;
  flex-direction: column;
  gap: 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 20px 24px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}

@media (min-width: 768px) {
  .top-header {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }
}

.header-branding {
  display: flex;
  align-items: flex-start;
  gap: 14px;
}

.radar-icon-box {
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background: linear-gradient(135deg, #2563eb, #1d4ed8);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #ffffff;
  font-size: 22px;
  flex-shrink: 0;
  box-shadow: 0 4px 10px rgba(37, 99, 235, 0.25);
}

.header-title-block h1 {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.badge-version {
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--accent-subtle);
  color: var(--accent);
  padding: 2px 8px;
  border-radius: 6px;
  border: 1px solid var(--accent);
}

.header-subtitle {
  margin: 4px 0 0 0;
  font-size: 0.85rem;
  color: var(--text-muted);
}

.header-status-capsules {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.capsule {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  padding: 5px 10px;
  border-radius: 20px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-family: var(--font-mono);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--success);
  display: inline-block;
  box-shadow: 0 0 0 2px var(--success-bg);
}

.theme-toggle-btn {
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 0.8rem;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.2s ease;
}
.theme-toggle-btn:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

/* KPI 统计卡片栅格 */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

@media (min-width: 640px) {
  .kpi-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (min-width: 1024px) {
  .kpi-grid {
    grid-template-columns: repeat(6, 1fr);
  }
}

.kpi-tile {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
}

.kpi-label {
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
  margin-bottom: 6px;
}

.kpi-value {
  font-size: 1.5rem;
  font-weight: 700;
  font-family: var(--font-mono);
  color: var(--text-primary);
  line-height: 1.2;
}

.kpi-value.p0-glow {
  color: var(--p0-badge-text);
}

.kpi-hint {
  margin-top: 6px;
  font-size: 0.72rem;
  color: var(--text-muted);
}

/* 重大突发事件紧急警报走廊 (P0/P1) */
.section-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 20px 24px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.section-card.critical-alert-card {
  border-left: 4px solid #ef4444;
}

.section-card.sotp-console-card {
  border-left: 4px solid #2563eb;
  background: linear-gradient(to bottom, var(--bg-surface), var(--bg-subtle) 95%);
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
}

.section-title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
}

.badge-count {
  font-size: 0.75rem;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 12px;
  background: var(--p0-badge-bg);
  color: var(--p0-badge-text);
}

.critical-events-stream {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.alert-item {
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 16px;
  background: var(--bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: transform 0.15s ease, border-color 0.15s ease;
}

.alert-item:hover {
  border-color: var(--border-strong);
}

.alert-item.is-p0 {
  border-left: 4px solid var(--p0-border);
  background: linear-gradient(to right, var(--p0-badge-bg), var(--bg-subtle) 30%);
}

.alert-item.is-p1 {
  border-left: 4px solid var(--p1-border);
}

.alert-topline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.alert-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.severity-pill {
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 4px;
  font-family: var(--font-mono);
  letter-spacing: 0.05em;
}

.severity-pill.P0 {
  background: var(--p0-badge-bg);
  color: var(--p0-badge-text);
  border: 1px solid var(--p0-border);
}
.severity-pill.P1 {
  background: var(--p1-badge-bg);
  color: var(--p1-badge-text);
  border: 1px solid var(--p1-border);
}
.severity-pill.P2 {
  background: var(--p2-badge-bg);
  color: var(--p2-badge-text);
}
.severity-pill.P3 {
  background: var(--p3-badge-bg);
  color: var(--p3-badge-text);
}

.category-tag {
  font-size: 0.72rem;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 4px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.cat-Geopolitical_CrossStrait {
  background: #fdf2f8;
  border-color: #fbcfe8;
  color: #9d174d;
}

.cat-State_Policy_Regulatory {
  background: #f0fdf4;
  border-color: #bbf7d0;
  color: #166534;
}

.cat-Physical_Plant_Disruption {
  background: #fff1f2;
  border-color: #fecdd3;
  color: #9f1239;
}

.cat-Supply_Chain_Chokepoint {
  background: #f0f9ff;
  border-color: #bae6fd;
  color: #0369a1;
}

.cat-Labor_Strikes_Port_Railways {
  background: #fff7ed;
  border-color: #fed7aa;
  color: #c2410c;
}

.cat-Antitrust_Litigation {
  background: #faf5ff;
  border-color: #e9d5ff;
  color: #6b21a8;
}

.cat-Commodity_Physical_Squeeze {
  background: #fefce8;
  border-color: #fef08a;
  color: #854d0e;
}

.cat-CentralBank_Liquidity_FX_Shock {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
}

.cat-Energy_Grid_Blackout_Rationing {
  background: #fffbeb;
  border-color: #fde68a;
  color: #b45309;
}

.cat-Cyber_Critical_Infrastructure {
  background: #f5f3ff;
  border-color: #ddd6fe;
  color: #5b21b6;
}

.cat-Biosecurity_Export_Embargo {
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: #047857;
}

.cat-Critical_Minerals_Export_Permit {
  background: #f8fafc;
  border-color: #cbd5e1;
  color: #334155;
}

.cat-Defense_Procurement_Authorization {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #1e40af;
}

.cat-Climate_Catastrophe_Insurance {
  background: #f0fdfa;
  border-color: #99f6e4;
  color: #0f766e;
}

.cat-Maritime_Insurance_Sanctions {
  background: #fdf4ff;
  border-color: #f0abfc;
  color: #a21caf;
}

.cat-Sovereign_Debt_Liquidity {
  background: #fff1f2;
  border-color: #fecdd3;
  color: #be123c;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .cat-Geopolitical_CrossStrait {
    background: #50072433;
    border-color: #831843;
    color: #f472b6;
  }
  :root:not([data-theme="light"]) .cat-State_Policy_Regulatory {
    background: #052e1633;
    border-color: #14532d;
    color: #4ade80;
  }
  :root:not([data-theme="light"]) .cat-Physical_Plant_Disruption {
    background: #4c051933;
    border-color: #881337;
    color: #fb7185;
  }
  :root:not([data-theme="light"]) .cat-Supply_Chain_Chokepoint {
    background: #082f4933;
    border-color: #0c4a6e;
    color: #38bdf8;
  }
  :root:not([data-theme="light"]) .cat-Labor_Strikes_Port_Railways {
    background: #43140733;
    border-color: #7c2d12;
    color: #fb923c;
  }
  :root:not([data-theme="light"]) .cat-Antitrust_Litigation {
    background: #3b076433;
    border-color: #581c87;
    color: #c084fc;
  }
  :root:not([data-theme="light"]) .cat-Commodity_Physical_Squeeze {
    background: #42200633;
    border-color: #713f12;
    color: #facc15;
  }
  :root:not([data-theme="light"]) .cat-CentralBank_Liquidity_FX_Shock {
    background: #450a0a33;
    border-color: #7f1d1d;
    color: #f87171;
  }
  :root:not([data-theme="light"]) .cat-Energy_Grid_Blackout_Rationing {
    background: #451a0333;
    border-color: #78350f;
    color: #fbbf24;
  }
  :root:not([data-theme="light"]) .cat-Cyber_Critical_Infrastructure {
    background: #2e106533;
    border-color: #4c1d95;
    color: #a78bfa;
  }
  :root:not([data-theme="light"]) .cat-Biosecurity_Export_Embargo {
    background: #064e3b33;
    border-color: #065f46;
    color: #34d399;
  }
  :root:not([data-theme="light"]) .cat-Critical_Minerals_Export_Permit {
    background: #1e293b33;
    border-color: #334155;
    color: #94a3b8;
  }
  :root:not([data-theme="light"]) .cat-Defense_Procurement_Authorization {
    background: #1e3a8a33;
    border-color: #1d4ed8;
    color: #60a5fa;
  }
  :root:not([data-theme="light"]) .cat-Climate_Catastrophe_Insurance {
    background: #134e4a33;
    border-color: #0f766e;
    color: #2dd4bf;
  }
  :root:not([data-theme="light"]) .cat-Maritime_Insurance_Sanctions {
    background: #701a7533;
    border-color: #86198f;
    color: #e879f9;
  }
  :root:not([data-theme="light"]) .cat-Sovereign_Debt_Liquidity {
    background: #4c051933;
    border-color: #9f1239;
    color: #fb7185;
  }
}
"""
