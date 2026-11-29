"""Dark theme CSS rules and head close for the event radar dashboard."""

RADAR_CSS_DARK_PART = """
:root[data-theme="dark"] .cat-Geopolitical_CrossStrait {
  background: #50072433;
  border-color: #831843;
  color: #f472b6;
}
:root[data-theme="dark"] .cat-State_Policy_Regulatory {
  background: #052e1633;
  border-color: #14532d;
  color: #4ade80;
}
:root[data-theme="dark"] .cat-Physical_Plant_Disruption {
  background: #4c051933;
  border-color: #881337;
  color: #fb7185;
}
:root[data-theme="dark"] .cat-Supply_Chain_Chokepoint {
  background: #082f4933;
  border-color: #0c4a6e;
  color: #38bdf8;
}
:root[data-theme="dark"] .cat-Labor_Strikes_Port_Railways {
  background: #43140733;
  border-color: #7c2d12;
  color: #fb923c;
}
:root[data-theme="dark"] .cat-Antitrust_Litigation {
  background: #3b076433;
  border-color: #581c87;
  color: #c084fc;
}
:root[data-theme="dark"] .cat-Commodity_Physical_Squeeze {
  background: #42200633;
  border-color: #713f12;
  color: #facc15;
}
:root[data-theme="dark"] .cat-CentralBank_Liquidity_FX_Shock {
  background: #450a0a33;
  border-color: #7f1d1d;
  color: #f87171;
}
:root[data-theme="dark"] .cat-Energy_Grid_Blackout_Rationing {
  background: #451a0333;
  border-color: #78350f;
  color: #fbbf24;
}
:root[data-theme="dark"] .cat-Cyber_Critical_Infrastructure {
  background: #2e106533;
  border-color: #4c1d95;
  color: #a78bfa;
}
:root[data-theme="dark"] .cat-Biosecurity_Export_Embargo {
  background: #064e3b33;
  border-color: #065f46;
  color: #34d399;
}
:root[data-theme="dark"] .cat-Critical_Minerals_Export_Permit {
  background: #1e293b33;
  border-color: #334155;
  color: #94a3b8;
}
:root[data-theme="dark"] .cat-Defense_Procurement_Authorization {
  background: #1e3a8a33;
  border-color: #1d4ed8;
  color: #60a5fa;
}
:root[data-theme="dark"] .cat-Climate_Catastrophe_Insurance {
  background: #134e4a33;
  border-color: #0f766e;
  color: #2dd4bf;
}
:root[data-theme="dark"] .cat-Maritime_Insurance_Sanctions {
  background: #701a7533;
  border-color: #86198f;
  color: #e879f9;
}
:root[data-theme="dark"] .cat-Sovereign_Debt_Liquidity {
  background: #4c051933;
  border-color: #9f1239;
  color: #fb7185;
}

/* 信源权威度分级徽章样式 */
.cred-badge {
  font-size: 0.72rem;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 4px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.cred-Tier1_Official_Regulatory {
  background: #eff6ff;
  color: #1e40af;
  border: 1px solid #bfdbfe;
}
.cred-Tier2_Official_Disclosure {
  background: #f0fdf4;
  color: #166534;
  border: 1px solid #bbf7d0;
}
.cred-Tier3_Mainstream_Wire {
  background: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
}
.cred-Tier4_Public_Flash_Social {
  background: #fee2e2;
  color: #991b1b;
  border: 1px solid #f87171;
}
.rumor-circuit-breaker {
  background: #fee2e2;
  color: #991b1b;
  border: 1px solid #fca5a5;
  font-size: 0.7rem;
  padding: 2px 6px;
  border-radius: 4px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

/* 补数任务指南横幅 */
.browser-checklist-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-left: 4px solid var(--accent);
  padding: 10px 14px;
  border-radius: 8px;
  margin-bottom: 14px;
  font-size: 0.82rem;
  color: var(--text-secondary);
}
.checklist-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--accent);
  color: #ffffff;
  padding: 4px 10px;
  border-radius: 6px;
  text-decoration: none;
  font-size: 0.75rem;
  font-weight: 600;
}
.checklist-link-btn:hover {
  opacity: 0.9;
}

.source-name {
  font-size: 0.75rem;
  color: var(--text-muted);
  font-family: var(--font-mono);
}

.time-stamp {
  font-size: 0.75rem;
  color: var(--text-muted);
  font-family: var(--font-mono);
}

.alert-title {
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
}

.impact-box {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 0.85rem;
  color: var(--text-secondary);
}

.impact-title {
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  font-size: 0.82rem;
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.segment-badge {
  font-size: 0.72rem;
  background: var(--accent-subtle);
  color: var(--accent);
  border: 1px solid rgba(37, 99, 235, 0.2);
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}

.entity-badge {
  font-size: 0.72rem;
  background: var(--bg-surface);
  color: var(--text-secondary);
  border: 1px solid var(--border-subtle);
  padding: 2px 8px;
  border-radius: 4px;
}

.deep-trigger-notice {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--p0-badge-text);
  background: var(--p0-badge-bg);
  padding: 3px 8px;
  border-radius: 4px;
  align-self: flex-start;
}

/* ========================================================
   SOTP 多业务分部穿透决策台专用样式 (Phase 2)
   ======================================================== */
.sotp-controls-bar {
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 12px 16px;
}

@media (min-width: 768px) {
  .sotp-controls-bar {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }
}

.sotp-ticker-selector {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.ticker-btn {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  padding: 6px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.15s ease;
}
.ticker-btn:hover {
  border-color: var(--accent);
  color: var(--text-primary);
}
.ticker-btn.active {
  background: var(--accent);
  color: #ffffff;
  border-color: var(--accent);
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.25);
}

.sotp-event-select {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  padding: 7px 12px;
  border-radius: 6px;
  font-size: 0.82rem;
  max-width: 480px;
  outline: none;
  font-family: var(--font-sans);
}

.sotp-summary-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.sotp-metrics-row {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
@media (min-width: 768px) {
  .sotp-metrics-row {
    grid-template-columns: repeat(4, 1fr);
  }
}

.sotp-metric-box {
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
}
.sotp-metric-title {
  font-size: 0.72rem;
  color: var(--text-muted);
  text-transform: uppercase;
  font-weight: 600;
}
.sotp-metric-num {
  font-size: 1.35rem;
  font-weight: 700;
  font-family: var(--font-mono);
  margin-top: 4px;
}
.num-positive {
  color: var(--success);
}
.num-negative {
  color: #ef4444;
}
.num-neutral {
  color: var(--text-secondary);
}

.action-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 6px;
  letter-spacing: 0.02em;
}
.action-BUY_ON_OVERSOLD_NOISE {
  background: #dcfce7;
  color: #15803d;
  border: 1px solid #86efac;
}
.action-MONITOR_INVENTORY_BUFFER {
  background: #fef9c3;
  color: #854d0e;
  border: 1px solid #fde047;
}
.action-EXPEDITE_EXPANSION_OVERWEIGHT {
  background: #dbeafe;
  color: #1d4ed8;
  border: 1px solid #93c5fd;
}
.action-DOWNGRADE_AND_HEDGE {
  background: #fee2e2;
  color: #b91c1c;
  border: 1px solid #fca5a5;
}
.action-BLOCKED_BY_RUMOR_CIRCUIT_BREAKER {
  background: #fef2f2;
  color: #991b1b;
  border: 1px solid #f87171;
}

:root[data-theme="dark"] .action-BUY_ON_OVERSOLD_NOISE {
  background: rgba(34, 197, 94, 0.2);
  color: #86efac;
  border: 1px solid #22c55e;
}
:root[data-theme="dark"] .action-MONITOR_INVENTORY_BUFFER {
  background: rgba(234, 179, 8, 0.2);
  color: #fde047;
  border: 1px solid #eab308;
}
:root[data-theme="dark"] .action-EXPEDITE_EXPANSION_OVERWEIGHT {
  background: rgba(59, 130, 246, 0.2);
  color: #93c5fd;
  border: 1px solid #3b82f6;
}
:root[data-theme="dark"] .action-DOWNGRADE_AND_HEDGE {
  background: rgba(239, 68, 68, 0.2);
  color: #fca5a5;
  border: 1px solid #ef4444;
}
:root[data-theme="dark"] .action-BLOCKED_BY_RUMOR_CIRCUIT_BREAKER {
  background: rgba(239, 68, 68, 0.25);
  color: #fca5a5;
  border: 1px solid #ef4444;
}

.sotp-narrative-box {
  font-size: 0.88rem;
  color: var(--text-secondary);
  background: var(--bg-subtle);
  padding: 12px 14px;
  border-radius: 8px;
  border-left: 4px solid var(--accent);
}

/* 数据库全量检索与交互工具栏 */
.filter-toolbar {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

@media (min-width: 768px) {
  .filter-toolbar {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }
}

.filter-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.filter-btn {
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  padding: 5px 12px;
  border-radius: 6px;
  font-size: 0.8rem;
  cursor: pointer;
  font-weight: 500;
  transition: all 0.15s ease;
}

.filter-btn:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.filter-btn.active {
  background: var(--accent);
  color: #ffffff;
  border-color: var(--accent);
}

.search-input {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  padding: 7px 12px;
  border-radius: 6px;
  font-size: 0.82rem;
  width: 100%;
  max-width: 320px;
  outline: none;
  font-family: var(--font-sans);
}

.search-input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-subtle);
}

/* 表格容器 */
.table-responsive {
  overflow-x: auto;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
}

.event-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.82rem;
  text-align: left;
}

.event-table th {
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-weight: 600;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-subtle);
  white-space: nowrap;
}

.event-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  vertical-align: top;
}

.event-table tr:hover td {
  background: var(--bg-subtle);
}

.event-title-cell {
  font-weight: 600;
  color: var(--text-primary);
  max-width: 380px;
}

.mono-cell {
  font-family: var(--font-mono);
  font-size: 0.75rem;
  white-space: nowrap;
}

.expand-btn {
  background: none;
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  border-radius: 4px;
  padding: 2px 6px;
  font-size: 0.72rem;
  cursor: pointer;
}
.expand-btn:hover {
  background: var(--bg-surface);
  color: var(--accent);
  border-color: var(--accent);
}

.detail-row {
  background: var(--bg-subtle);
}

.json-preview-box {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  padding: 12px;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 260px;
  overflow-y: auto;
}

/* 底部调度时序与日志 */
.cycle-card {
  margin-top: 8px;
}

.empty-state {
  text-align: center;
  padding: 32px 16px;
  color: var(--text-muted);
  font-size: 0.85rem;
}
</style>
</head>
"""
