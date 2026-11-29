# -*- coding: utf-8 -*-
"""每日美日股大盘总研报 HTML 矢量模板渲染器."""

def render_briefing_html(d: dict) -> str:
    h = d["header"]
    m = d["macro_and_liquidity"]
    s = d["market_sentiment_and_options"]
    news = d["market_moving_news"]
    stocks = d["recommended_stocks"]
    is_us = (h["market"] == "US")

    accent_color = "#2b6cb0" if is_us else "#c53030"
    tag_bg = "#ebf8ff" if is_us else "#fff5f5"
    tag_border = "#bee3f8" if is_us else "#feb2b2"

    news_html = "".join([f"""
    <div style="background: #f7fafc; border-left: 3px solid {accent_color}; padding: 6px 10px; margin-bottom: 6px; border-radius: 2px;">
      <div style="font-weight: 700; color: #2d3748; font-size: 11.5px;">{item['headline']}</div>
      <div style="font-size: 11px; color: #4a5568; margin-top: 2px;"><strong>【盘面影响】</strong>{item['impact_analysis']}</div>
    </div>
    """ for item in news])

    cards_html = ""
    for st in stocks:
        pess = st["pessimistic_deduction"]
        base = st["neutral_deduction"]
        opt = st["optimistic_deduction"]
        cards_html += f"""
        <div style="background: #ffffff; border: 1.5px solid #cbd5e0; border-left: 5px solid #2f855a; border-radius: 6px; padding: 12px 14px; margin-bottom: 12px; page-break-inside: avoid; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;">
            <div>
              <span style="font-size: 15px; font-weight: 700; color: #1a202c;">{st['company_name']}</span>
              <span style="font-size: 12px; color: #718096; margin-left: 6px; font-weight: 600;">{h['market']}:{st['ticker']}</span>
            </div>
            <div style="display: flex; gap: 8px; align-items: center;">
              <span style="background: #2f855a; color: #ffffff; padding: 3px 10px; border-radius: 4px; font-weight: 700; font-size: 12px;">{st['rating']}</span>
              <span style="font-size: 13.5px; font-weight: 700; color: {accent_color};">市价基准: {st['current_price']}</span>
            </div>
          </div>

          <div style="background: #f7fafc; border: 1px solid #edf2f7; border-radius: 4px; padding: 7px 10px; margin-bottom: 8px; font-size: 11.5px; color: #4a5568; line-height: 1.45;">
            <strong style="color: {accent_color};">核心业务与护城河简述：</strong>{st['business_intro']}
          </div>

          <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; overflow: hidden; margin-bottom: 8px;">
            <table style="width: 100%; border-collapse: collapse; text-align: left;">
              <thead>
                <tr style="background: #f8fafc; border-bottom: 1px solid #e2e8f0;">
                  <th style="padding: 7px 10px; font-size: 11px; font-weight: 700; color: #276749; width: 22%; border-right: 1px solid #e2e8f0;">严苛安全买入线</th>
                  <th style="padding: 7px 10px; font-size: 11px; font-weight: 700; color: #9b2c2c; width: 26%; border-right: 1px solid #e2e8f0;">悲观紧缩防御底</th>
                  <th style="padding: 7px 10px; font-size: 11px; font-weight: 700; color: #2b6cb0; width: 26%; border-right: 1px solid #e2e8f0;">中性公允内在价值</th>
                  <th style="padding: 7px 10px; font-size: 11px; font-weight: 700; color: #234e52; width: 26%;">乐观降息弹性靶心</th>
                </tr>
              </thead>
              <tbody>
                <tr style="border-bottom: 1px dashed #e2e8f0; background: #ffffff;">
                  <td style="padding: 6px 10px; font-size: 16px; font-weight: 800; color: #2f855a; border-right: 1px solid #e2e8f0;">{st['margin_of_safety_trigger']}</td>
                  <td style="padding: 6px 10px; font-size: 15px; font-weight: 800; color: #c53030; border-right: 1px solid #e2e8f0;">{pess['implied_price']} <span style="font-size: 10.5px; font-weight: 600; color: #e53e3e;">({pess['downside_gap']})</span></td>
                  <td style="padding: 6px 10px; font-size: 15px; font-weight: 800; color: #2b6cb0; border-right: 1px solid #e2e8f0;">{base['implied_price']} <span style="font-size: 10.5px; font-weight: 600; color: #3182ce;">({base['upside_gap']})</span></td>
                  <td style="padding: 6px 10px; font-size: 15px; font-weight: 800; color: #2f855a;">{opt['implied_price']} <span style="font-size: 10.5px; font-weight: 600; color: #38a169;">({opt['potential_gain']})</span></td>
                </tr>
                <tr style="background: #fafafa; vertical-align: top;">
                  <td style="padding: 7px 10px; font-size: 10.5px; color: #4a5568; line-height: 1.45; border-right: 1px solid #e2e8f0;">
                    <strong style="color: #276749;">【触发机制】</strong><br>现价跌破防御底，进入历史高胜率击球区间。
                  </td>
                  <td style="padding: 7px 10px; font-size: 10.5px; color: #742a2a; line-height: 1.45; border-right: 1px solid #e2e8f0; background: #fffaf0;">
                    <strong style="color: #c53030;">【如果发生以下情况跌至此价】</strong><br>{pess['trigger_event']}
                  </td>
                  <td style="padding: 7px 10px; font-size: 10.5px; color: #2c5282; line-height: 1.45; border-right: 1px solid #e2e8f0;">
                    <strong style="color: #2b6cb0;">【常态基准预期对应状态】</strong><br>{base['trigger_event']}
                  </td>
                  <td style="padding: 7px 10px; font-size: 10.5px; color: #22543d; line-height: 1.45; background: #f0fff4;">
                    <strong style="color: #2f855a;">【如果发生以下利好推升至此价】</strong><br>{opt['trigger_event']}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div style="font-size: 11.5px; color: #2d3748; background: #edf2f7; border-radius: 4px; padding: 6px 10px;">
            <strong>机构战术建议与买点指引：</strong>{st['tactical_action']}
          </div>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{h['report_date']} {h['market_name_zh']} 每日大盘行情研报与深度推荐</title>
<style>
  @page {{
    size: A4;
    margin: 12mm 14mm 12mm 14mm;
  }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    color: #1a202c;
    background: #ffffff;
    line-height: 1.45;
    font-size: 11.5px;
    margin: 0;
    padding: 0;
  }}
  .header {{
    border-bottom: 2.5px solid {accent_color};
    padding-bottom: 8px;
    margin-bottom: 12px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
  }}
  .title-main {{
    font-size: 20px;
    font-weight: 800;
    color: #1a202c;
    letter-spacing: -0.3px;
  }}
  .title-sub {{
    font-size: 12px;
    color: {accent_color};
    font-weight: 600;
    margin-top: 3px;
  }}
  .badge {{
    background: {tag_bg};
    border: 1px solid {tag_border};
    color: {accent_color};
    padding: 3px 8px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
  }}
  .section {{
    margin-bottom: 12px;
  }}
  .section-title {{
    font-size: 13px;
    font-weight: 700;
    color: #2d3748;
    border-bottom: 1.5px solid #e2e8f0;
    padding-bottom: 4px;
    margin-bottom: 8px;
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  .grid-macro {{
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    gap: 6px;
    margin-bottom: 8px;
  }}
  .macro-card {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 4px;
    padding: 6px 8px;
    text-align: center;
  }}
  .macro-label {{
    font-size: 10px;
    color: #718096;
    margin-bottom: 2px;
  }}
  .macro-val {{
    font-size: 13px;
    font-weight: 700;
    color: #1a202c;
  }}
  .ai-summary-box {{
    background: #ebf8ff;
    border-left: 4px solid #3182ce;
    border-radius: 0 4px 4px 0;
    padding: 10px 12px;
    margin-bottom: 12px;
    font-size: 11.5px;
    color: #2b6cb0;
    line-height: 1.55;
  }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title-main">{h['market_name_zh']} 每日总行情与深度投资决策研报</div>
      <div class="title-sub">水源高级投研系统 · 买方机构决策级分析 · 官方底账穿透</div>
    </div>
    <div style="text-align: right;">
      <span class="badge">报告日期: {h['report_date']}</span>
      <div style="font-size: 10px; color: #a0aec0; margin-top: 4px;">合规 Schema: daily_briefing.schema.json</div>
    </div>
  </div>

  <!-- 宏观流动性 -->
  <div class="section">
    <div class="section-title">1. 宏观流动性与基准利率全景 (Macro Liquidity & Rates)</div>
    <div class="grid-macro">
      <div class="macro-card">
        <div class="macro-label">10Y 基准收益率</div>
        <div class="macro-val">{m['us_10y_yield']}</div>
      </div>
      <div class="macro-card">
        <div class="macro-label">2Y 政策敏感端</div>
        <div class="macro-val">{m['us_2y_yield']}</div>
      </div>
      <div class="macro-card">
        <div class="macro-label">利差 (10Y-2Y)</div>
        <div class="macro-val">{m['yield_spread_10_2']}</div>
      </div>
      <div class="macro-card">
        <div class="macro-label">美元指数 DXY</div>
        <div class="macro-val">{m['dxy_index']}</div>
      </div>
      <div class="macro-card">
        <div class="macro-label">美元兑日元 USD/JPY</div>
        <div class="macro-val">{m['usd_jpy_rate']}</div>
      </div>
      <div class="macro-card">
        <div class="macro-label">基准政策利率</div>
        <div class="macro-val">{m['effr_policy_rate']}</div>
      </div>
    </div>
  </div>

  <!-- 市场恐慌度与资金期权 -->
  <div class="section">
    <div class="section-title">2. 市场恐慌度、主力资金净流向与期权多空博弈 (Sentiment & Options Flow)</div>
    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 4px; padding: 8px 10px; margin-bottom: 6px;">
      <div style="display: flex; gap: 14px; margin-bottom: 6px;">
        <div><strong>恐慌指数 (VIX):</strong> <span style="color: #2b6cb0; font-weight: 700;">{s['vix_index']}</span></div>
        <div><strong>情绪温度计:</strong> <span style="color: #d69e2e; font-weight: 700;">{s['fear_greed_gauge']}</span></div>
        <div><strong>期权 Put/Call Ratio:</strong> <span style="color: #2f855a; font-weight: 700;">{s['put_call_ratio']}</span></div>
      </div>
      <div style="font-size: 11px; color: #4a5568; margin-bottom: 4px;"><strong>主力资金流向:</strong> {s['capital_flow_summary']}</div>
      <div style="font-size: 11px; color: #4a5568;"><strong>期权博弈态势:</strong> {s['options_market_dynamics']}</div>
    </div>
  </div>

  <!-- 核心突发要闻 -->
  <div class="section">
    <div class="section-title">3. 当日核心突发新闻与宏观事件透视 (Market-Moving News & Events)</div>
    {news_html}
  </div>

  <!-- AI 顶层研判 -->
  <div class="section">
    <div class="section-title">4. AI 顶层决策研判 (AI Strategic Investment Synthesis)</div>
    <div class="ai-summary-box">
      <strong>【买方宏观与多因子顶层决策】</strong><br>
      {d['ai_executive_summary'].replace(chr(10), '<br>')}
    </div>
  </div>

  <!-- 重点股票独立富文本卡片 (禁止机械重复大表) -->
  <div class="section">
    <div class="section-title">5. 今日重点推荐与三态估值推演卡片 (High-Conviction Stock Deep Cards)</div>
    <div style="font-size: 11px; color: #718096; margin-bottom: 8px;">
      严格遵循买方投研标准：严禁罗列无信息量的机械大表；每只标的穿透官方底账、悲观下行触发事件、中性公允及乐观弹性靶心。
    </div>
    {cards_html}
  </div>

  <div style="margin-top: 20px; border-top: 1px solid #e2e8f0; padding-top: 8px; text-align: center; color: #a0aec0; font-size: 10px;">
    水源系统自动化研报流水线 · 严格遵守数据治理契约 · 本地化离线证据引擎 · 仅供专业机构研判参考
  </div>
</body>
</html>
"""
