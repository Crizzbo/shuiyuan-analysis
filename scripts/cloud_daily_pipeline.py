"""云端无头每日行情与研报自动化调度流水线 (Cloud Headless Daily Pipeline).

贯彻 2026-10-12 投研深度与研报规范、2026-10-14 行情数据时效性与当日新鲜度强制核验硬约束、
2026-10-15 架构防劣变准则及流式分批上传机制:
1. 【环境自适应探测】：自动识别 Linux / Windows / macOS / GitHub Actions，动态适配无头 Chromium / Chrome / Edge 渲染引擎；
2. 【时效门禁刚性拦截】：严格通过 QuoteFreshnessGateway 校验时间戳与交易时段状态，严禁旧数据伪装现价；
3. 【契约 Schema 100% 封闭】：严格通过 schemas/daily_briefing.schema.json 校验；
4. 【多模态成果生产】：输出机构级暗色 HTML 看板、A4 矢量无截断纯净 PDF 及强类型 JSON 底账；
5. 【密码学存证链】：写入 PredictionLedger SHA-256 不可篡改时间链条；
6. 【云端流式同步与优雅降级】：支持 Google Drive 云端推送与 GitHub Actions 构件无缝兼容。
"""

import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from typing import Optional, List, Dict, Any, Tuple

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import jsonschema

from financial_reporting.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.prediction_contract import MARKET_CLOSE_SCHEMA, require_rating
from finance_tools.governance_and_pipeline.market_close_store import close_quotes
from financial_core.engines.prediction_ledger import PredictionLedger
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot
from data_ingestion.core import project_path
from finance_tools.governance_and_pipeline.data_readiness_tracker import is_excluded_quote
from scripts.env_discovery import get_gdrive_executable, get_edge_executable
from scripts.run_batch_dossier_pipeline import upload_report_pdf


def safe_rel_path(p: Path) -> str:
    """安全相对路径转换，跨驱动器或外部临时目录回退为绝对路径。"""
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p.resolve())


def find_headless_browser() -> Optional[str]:
    """跨平台自动探测无头渲染浏览器 (Linux Chromium/Chrome, Windows Edge, 自定义环境变量)."""
    # 1. 优先读取自定义环境变量
    env_browser = os.environ.get("BROWSER_HEADLESS_PATH")
    if env_browser and Path(env_browser).exists():
        return env_browser

    # 2. Linux / GitHub Actions 环境优先探测标准无头二进制
    candidates = [
        "chromium-browser",
        "chromium",
        "google-chrome",
        "google-chrome-stable",
        "microsoft-edge",
        "microsoft-edge-stable",
    ]
    for c in candidates:
        found = shutil.which(c)
        if found:
            return found

    # 3. Windows 环境回退探测 Edge
    edge = get_edge_executable()
    if edge and Path(edge).exists():
        return edge

    return None


def validate_briefing_schema(data: dict) -> None:
    """对大盘研报结构执行刚性 Schema 校验与日期合规性防穿越检查。"""
    schema_path = ROOT / "schemas/daily_briefing.schema.json"
    if not schema_path.exists():
        raise FileNotFoundError(f"未找到大盘研报 Schema 契约文件: {schema_path}")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=data, schema=schema)

    hdr = data.get("header", {})
    r_date = str(hdr.get("report_date", ""))
    if not re.fullmatch(r"^\d{4}-\d{2}-\d{2}$", r_date):
        raise jsonschema.ValidationError(f"非法报告日期格式: {r_date}，必须严格为 YYYY-MM-DD，严防路径片段穿越", validator="pattern")


def _pdf_digest(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    content = path.read_bytes()
    if len(content) <= 1000 or not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
        return None
    return sha256(content).hexdigest()


def _write_receipt(path: Path, payload: dict) -> None:
    """在同一磁盘替换，避免中断后重试读到半份收据。"""
    with TemporaryDirectory(dir=path.parent) as tmp:
        scratch = Path(tmp) / path.name
        scratch.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        scratch.replace(path)


def compile_html_to_pdf(html_path: Path, pdf_path: Path, browser_path: str) -> bool:
    """仅在渲染器本次输出完整 PDF 后替换正式产物。"""
    with TemporaryDirectory(dir=pdf_path.parent) as tmp:
        scratch = Path(tmp) / pdf_path.name
        cmd = [
            browser_path,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--run-all-compositor-stages-before-draw",
            f"--print-to-pdf={scratch.resolve()}",
            "--no-pdf-header-footer",
            str(html_path.resolve()),
        ]
        try:
            res = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        if res.returncode != 0 or _pdf_digest(scratch) is None:
            return False
        scratch.replace(pdf_path)
    return True


def _ready_pdf_digest(html_path: Path, pdf_path: Path, browser_path: Optional[str]) -> Optional[str]:
    """通过 HTML 和实际 PDF 的指纹复用同一份产物。"""
    stamp = pdf_path.with_name(f".{pdf_path.name}.render-receipt")
    html_sha256 = sha256(html_path.read_bytes()).hexdigest()
    digest = _pdf_digest(pdf_path)
    if digest and stamp.is_file():
        try:
            proof = json.loads(stamp.read_text(encoding="utf-8"))
        except ValueError:
            proof = None
        if proof == {"html_sha256": html_sha256, "pdf_sha256": digest}:
            return digest
    if browser_path is None or not compile_html_to_pdf(html_path, pdf_path, browser_path):
        return None
    digest = _pdf_digest(pdf_path)
    if digest:
        _write_receipt(stamp, {"html_sha256": html_sha256, "pdf_sha256": digest})
    return digest


def render_briefing_html(data: dict) -> str:
    """生成符合买方视觉 Token 规范的现代化交互式暗色大盘研报 HTML."""
    hdr = data["header"]
    macro = data["macro_and_liquidity"]
    sent = data["market_sentiment_and_options"]
    news = data["market_moving_news"]
    stocks = data["recommended_stocks"]
    mkt_color = "#3b82f6" if hdr["market"] == "US" else "#10b981"

    # 政策利率、日本利率与期权成交：有数据的才出卡片（日股研报才有日本利率字段）
    rate_cards = [(title, value) for title, value in (
        ("美国政策利率 (EFFR)", macro.get("effr_policy_rate")),
        ("日本央行隔夜拆借利率", macro.get("boj_call_rate")),
        ("日本 10Y 国债收益率", macro.get("jgb_10y_yield")),
        ("日本 2Y 国债收益率", macro.get("jgb_2y_yield")),
        ("期权成交", sent.get("options_market_dynamics") if hdr["market"] == "US" else None),
    ) if value]
    rate_row_html = "".join(
        f'''
                <div class="metric-card">
                    <div class="metric-title">{html.escape(title)}</div>
                    <div class="metric-val" style="font-size: 13px; font-weight: 600;">{html.escape(str(value))}</div>
                </div>''' for title, value in rate_cards)
    rate_row_html = f'<div class="grid-4" style="margin-top: 8px;">{rate_row_html}</div>' if rate_cards else ""

    news_html = ""
    for n in news:
        safe_hl = html.escape(str(n.get("headline", "")))
        safe_imp = html.escape(str(n.get("impact_analysis", "")))
        news_html += f"""
        <div style="background: rgba(255,255,255,0.03); border-left: 3px solid #f59e0b; padding: 12px 16px; border-radius: 4px; margin-bottom: 12px;">
            <div style="font-weight: 700; color: #f8fafc; font-size: 15px; margin-bottom: 4px;">{safe_hl}</div>
            <div style="color: #cbd5e1; font-size: 13.5px; line-height: 1.6;">{safe_imp}</div>
        </div>
        """

    stocks_html = ""
    for s in stocks:
        stocks_html += f"""
        <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 20px; margin-bottom: 24px; box-shadow: 0 4px 16px rgba(0,0,0,0.4);">
            <div style="display: flex; justify-content: space-between; align-items: baseline; border-bottom: 1px solid rgba(255,255,255,0.08); padding-bottom: 12px; margin-bottom: 14px;">
                <div>
                    <span style="font-size: 20px; font-weight: 800; color: #38bdf8; margin-right: 10px;">{s['ticker']}</span>
                    <span style="font-size: 16px; font-weight: 600; color: #f8fafc;">{s['company_name']}</span>
                </div>
                <div>
                    <span style="background: rgba(56, 189, 248, 0.15); color: #38bdf8; border: 1px solid #38bdf8; padding: 4px 10px; border-radius: 4px; font-size: 12px; font-weight: 700;">{s['rating']}</span>
                </div>
            </div>

            <div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; background: rgba(0,0,0,0.25); padding: 12px 16px; border-radius: 6px; margin-bottom: 14px;">
                <div><span style="color: #94a3b8; font-size: 12px;">实时行情/时段核验：</span><div style="color: #f8fafc; font-weight: 700; font-size: 14px; margin-top: 2px;">{s['current_price']}</div></div>
                <div><span style="color: #94a3b8; font-size: 12px;">黄金击球区买点门槛：</span><div style="color: #34d399; font-weight: 700; font-size: 14px; margin-top: 2px;">{s['margin_of_safety_trigger']}</div></div>
            </div>

            <div style="color: #cbd5e1; font-size: 13.5px; line-height: 1.6; margin-bottom: 16px;">
                <strong style="color: #e2e8f0;">业务基本盘透析：</strong>{s['business_intro']}
            </div>

            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 16px;">
                <div style="background: rgba(239, 68, 68, 0.08); border: 1px solid rgba(239, 68, 68, 0.3); border-radius: 6px; padding: 12px;">
                    <div style="color: #f87171; font-weight: 800; font-size: 13px; margin-bottom: 4px;">悲观情景底线 ({s['pessimistic_deduction']['downside_gap']})</div>
                    <div style="color: #f8fafc; font-weight: 700; font-size: 14px; margin-bottom: 6px;">隐含靶心: {s['pessimistic_deduction']['implied_price']}</div>
                    <div style="color: #cbd5e1; font-size: 12px; line-height: 1.5;">{s['pessimistic_deduction']['trigger_event']}</div>
                </div>
                <div style="background: rgba(59, 130, 246, 0.08); border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 6px; padding: 12px;">
                    <div style="color: #60a5fa; font-weight: 800; font-size: 13px; margin-bottom: 4px;">中性基准预期 ({s['neutral_deduction']['upside_gap']})</div>
                    <div style="color: #f8fafc; font-weight: 700; font-size: 14px; margin-bottom: 6px;">隐含靶心: {s['neutral_deduction']['implied_price']}</div>
                    <div style="color: #cbd5e1; font-size: 12px; line-height: 1.5;">{s['neutral_deduction']['trigger_event']}</div>
                </div>
                <div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.3); border-radius: 6px; padding: 12px;">
                    <div style="color: #34d399; font-weight: 800; font-size: 13px; margin-bottom: 4px;">乐观催化靶心 ({s['optimistic_deduction']['potential_gain']})</div>
                    <div style="color: #f8fafc; font-weight: 700; font-size: 14px; margin-bottom: 6px;">隐含靶心: {s['optimistic_deduction']['implied_price']}</div>
                    <div style="color: #cbd5e1; font-size: 12px; line-height: 1.5;">{s['optimistic_deduction']['trigger_event']}</div>
                </div>
            </div>

            {f'<div style="color: #fbbf24; font-size: 12.5px; line-height: 1.5; margin-bottom: 12px;">{s["market_risk_note"]}</div>' if s.get("market_risk_note") else ""}
            {f'<div style="color: #fbbf24; font-size: 12.5px; line-height: 1.5; margin-bottom: 12px;">{s["risk_flag_note"]}</div>' if s.get("risk_flag_note") else ""}
            {f'<div style="color: #fbbf24; font-size: 12.5px; line-height: 1.5; margin-bottom: 12px;">{s["industry_note"]}</div>' if s.get("industry_note") else ""}
            {f'<div style="color: #94a3b8; font-size: 12px; line-height: 1.5; margin-bottom: 12px;">{s["dossier_note"]}</div>' if s.get("dossier_note") else ""}
            <div style="background: rgba(56, 189, 248, 0.08); border-left: 3px solid #38bdf8; padding: 10px 14px; border-radius: 4px; color: #e0f2fe; font-size: 13px; font-weight: 600;">
                战术配置策略：{s['tactical_action']}
            </div>
        </div>
        """

    screening_html = render_screening_checkup_html(data.get("screening_checkup"))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{hdr['report_date']} {hdr['market_name_zh']} 每日行情与买方推荐</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
            background-color: #0b0f19;
            color: #f1f5f9;
            margin: 0;
            padding: 30px;
            line-height: 1.6;
        }}
        .container {{
            max-width: 1080px;
            margin: 0 auto;
        }}
        .header {{
            background: linear-gradient(135deg, rgba(15, 23, 42, 0.9) 0%, rgba(30, 41, 59, 0.8) 100%);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-top: 4px solid {mkt_color};
            border-radius: 8px;
            padding: 24px 30px;
            margin-bottom: 24px;
        }}
        .badge {{
            display: inline-block;
            background: {mkt_color};
            color: #ffffff;
            font-size: 12px;
            font-weight: 700;
            padding: 3px 10px;
            border-radius: 4px;
            margin-bottom: 8px;
        }}
        .grid-4 {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            margin-top: 16px;
        }}
        .metric-card {{
            background: rgba(0, 0, 0, 0.3);
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 6px;
            padding: 12px 14px;
        }}
        .metric-title {{
            color: #94a3b8;
            font-size: 12px;
            margin-bottom: 4px;
        }}
        .metric-val {{
            color: #f8fafc;
            font-size: 16px;
            font-weight: 800;
        }}
        .section-title {{
            font-size: 18px;
            font-weight: 800;
            color: #f8fafc;
            border-left: 4px solid {mkt_color};
            padding-left: 12px;
            margin: 28px 0 16px 0;
        }}
        .exec-summary {{
            background: rgba(30, 41, 59, 0.5);
            border: 1px solid rgba(56, 189, 248, 0.2);
            border-radius: 8px;
            padding: 20px;
            color: #e2e8f0;
            font-size: 14.5px;
            line-height: 1.8;
            white-space: pre-line;
            margin-bottom: 24px;
        }}
        @media print {{
            body {{
                background-color: #0b0f19 !important;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
                padding: 10px;
            }}
            .container {{
                max-width: 100% !important;
            }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <span class="badge">水源买方投研 · 云端每日自动化大盘总报</span>
            <h1 style="margin: 6px 0 10px 0; font-size: 26px; color: #ffffff;">{hdr['market_name_zh']} 全景总览与深度策略</h1>
            <div style="color: #94a3b8; font-size: 13px;">报告基准日：{hdr['report_date']} · 自动化无头调度流水线实时编译</div>

            <div class="grid-4">
                <div class="metric-card">
                    <div class="metric-title">10Y 基准国债收益率</div>
                    <div class="metric-val">{macro['us_10y_yield']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">2Y 基准国债收益率</div>
                    <div class="metric-val">{macro['us_2y_yield']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">10Y-2Y 期限利差</div>
                    <div class="metric-val">{macro['yield_spread_10_2']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">美元指数 (DXY) / USD-JPY</div>
                    <div class="metric-val">{macro['dxy_index']} / {macro['usd_jpy_rate']}</div>
                </div>
            </div>

            <div class="grid-4" style="margin-top: 8px;">
                <div class="metric-card">
                    <div class="metric-title">波动率恐慌指数 (VIX/VI)</div>
                    <div class="metric-val">{sent['vix_index']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">恐慌与贪婪温度计</div>
                    <div class="metric-val">{sent['fear_greed_gauge']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">期权沽购比 (Put/Call Ratio)</div>
                    <div class="metric-val">{sent['put_call_ratio']}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-title">主力资金净动向</div>
                    <div class="metric-val" style="font-size: 13px; font-weight: 600;">{sent['capital_flow_summary'][:25]}...</div>
                </div>
            </div>
            {rate_row_html}
        </div>

        <div class="section-title">AI 顶层宏观与多头策略总判</div>
        <div class="exec-summary">{data['ai_executive_summary']}</div>

        <div class="section-title">当日核心突发新闻与产业链冲击穿透</div>
        {news_html}

        <div class="section-title">重点标的独立富文本三态推演卡片</div>
        {stocks_html}
        {screening_html}

        <div style="text-align: center; color: #64748b; font-size: 12px; margin-top: 40px; padding-top: 20px; border-top: 1px solid rgba(255,255,255,0.06);">
            水源智能投研系统 · 密码学 SHA-256 账本存证与不可篡改时间链条保护 · 内部专用机密文档
        </div>
    </div>
</body>
</html>
"""


VERDICT_COLOR = {"BUY": "#34d399", "HOLD": "#fbbf24", "REDUCE": "#f87171", "RELATIVE": "#a78bfa",
                 "NO_VALUATION": "#94a3b8", "NEEDS_FILING": "#94a3b8"}


def render_screening_checkup_html(section: Optional[dict]) -> str:
    """日报“初筛入选·估值体检”一节：每只公司一行趋势、一行估值、一句结论；没有入选名单时不出这一节。"""
    if not section:
        return ""
    esc = lambda value: html.escape(str(value))  # noqa: E731
    rows = ""
    for item in section["items"]:
        color = VERDICT_COLOR.get(item["verdict_code"], "#94a3b8")
        flags = "".join(f'<div style="color: #fbbf24; font-size: 12.5px; margin-top: 4px;">需复核：{esc(f)}</div>' for f in item["review_flags"])
        rows += f"""
        <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(255,255,255,0.08); border-left: 3px solid {color}; border-radius: 6px; padding: 14px 16px; margin-bottom: 12px;">
            <div style="margin-bottom: 6px;">
                <span style="font-size: 16px; font-weight: 800; color: #38bdf8; margin-right: 8px;">{esc(item['ticker'])}</span>
                <span style="font-size: 14px; font-weight: 600; color: #f8fafc;">{esc(item['company_name'])}</span>
                <span style="margin-left: 8px; color: #94a3b8; font-size: 12px;">{esc(item['stage_zh'])}</span>
            </div>
            <div style="color: #cbd5e1; font-size: 13px; line-height: 1.6;"><strong style="color: #e2e8f0;">趋势：</strong>{esc(item['trend'])}</div>
            <div style="color: #cbd5e1; font-size: 13px; line-height: 1.6;"><strong style="color: #e2e8f0;">估值：</strong>{esc(item['valuation'])}</div>
            <div style="color: {color}; font-size: 13px; font-weight: 700; margin-top: 4px;">结论：{esc(item['verdict'])}</div>
            {flags}
        </div>"""
    pending = (f'<div style="color: #94a3b8; font-size: 12.5px; margin-top: 8px;">待补官方财报：{esc("、".join(section["needs_filing"]))}</div>'
               if section.get("needs_filing") else "")
    return f"""
        <div class="section-title">初筛入选 · 估值体检</div>
        <div class="exec-summary" style="font-size: 13.5px;">{esc(section['summary'])}</div>
        {rows}
        {pending}"""


def _read_price(text: str, market: str) -> float:
    """只接受场景字段开头带正确币种的数值。"""
    symbol = r"\$" if market == "US" else "[¥￥]"
    match = re.match(rf"^\s*{symbol}\s*(\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?(?![\d,.])", text)
    if not match:
        raise ValueError(f"缺少有效价格 ({market})")
    price = float(re.sub(r"[^0-9.]", "", match.group()))
    if not math.isfinite(price):
        raise ValueError("价格必须是有限数值")
    return price


def _verify_card(card: dict, market: str, now: str) -> float:
    """比对推荐卡原始时间、价格和来源归档，禁止代填时点或价格。"""
    ticker = card["ticker"]
    path = project_path(card.get("quote_source_path", ""))
    payload = json.loads(path.read_text(encoding="utf-8"))
    currency = "USD" if market == "US" else "JPY"
    if payload.get("schema") == MARKET_CLOSE_SCHEMA:
        # 全名录收盘汇总：市场以文件为准，有效性由采集时的交易日核对保证
        quote = dict(close_quotes(payload)).get(ticker) if payload.get("market") == market else None
        trusted = quote is not None
    else:
        quote = payload.get("quotes", {}).get(ticker)
        trusted = (isinstance(quote, dict) and quote.get("is_valid") is True
                   and payload.get("source") in ("google_finance_verified_quote", "verified_market_quote_ingestion")
                   and not is_excluded_quote(path, payload))
    if (not trusted or quote.get("ticker") != ticker or quote.get("currency") != currency
            or quote.get("market", market) != market):
        raise ValueError(f"{ticker} 缺少匹配的已归档行情")
    price = quote.get("current_price")
    ts = quote.get("timestamp_iso") or ""
    card_ts = re.search(r"\[([^\]]+)\]", card["current_price"])
    if not card_ts or price != _read_price(card["current_price"], market):
        raise ValueError(f"{ticker} 推荐卡与归档行情价格或时间不一致")
    # 展示时间可带时段标签，比较所代表的真实采样时点。
    card_timestamp = re.match(
        r"(\d{4}-\d{2}-\d{2}(?:T| )\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2}| (?:EDT|EST|JST|UTC)))",
        card_ts.group(1),
    )
    if not card_timestamp or QuoteFreshnessGateway.parse_iso_or_tz_timestamp(card_timestamp.group(1))[0] != QuoteFreshnessGateway.parse_iso_or_tz_timestamp(ts)[0]:
        raise ValueError(f"{ticker} 推荐卡与归档行情时间不一致")
    checked = QuoteFreshnessGateway.verify_quote(price, "$" if market == "US" else "¥", ts, market, now)
    if not checked.is_valid:
        raise ValueError(f"{ticker} 行情时效阻断: {checked.message}")
    card["current_price"] = checked.formatted_label
    return float(price)


def run_pipeline(market: str = "ALL", as_of_date: Optional[str] = None, render_pdf: bool = True, output_dir: Optional[Path] = None, dry_run: bool = False, *,
                 input_dir: Optional[Path] = None, current_time_iso: Optional[str] = None,
                 drive_folders: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """执行云端无头每日行情自动化流水线主流程。"""
    from scripts.daily_briefing_input import resolve_briefing_input_path

    now = current_time_iso or datetime.now(timezone.utc).isoformat()
    today_str = as_of_date or now[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", today_str):
        raise ValueError("报告基准日期必须为 YYYY-MM-DD")
    report_day = date.fromisoformat(today_str)
    if report_day > date.fromisoformat(now[:10]):
        raise ValueError("禁止使用未来报告基准日")

    ledger = None if dry_run else PredictionLedger()
    if ledger is not None:
        integrity = ledger.verify_integrity()
        if not integrity.is_valid:
            raise RuntimeError(f"账本完整性校验失败: {integrity.error}")

    out_dir = output_dir or (ROOT / "reports/daily_briefings" / today_str)
    input_dir = input_dir or (ROOT / "data/briefings" / today_str)

    start_time = time.time()
    markets_to_run = ["US", "JP"] if market == "ALL" else [market]
    if set(markets_to_run) - {"US", "JP"}:
        raise ValueError("日报市场必须为 US、JP 或 ALL")
    local_config = ROOT / "config" / "report_delivery.local.json"
    if drive_folders is None:
        drive_folders = json.loads(local_config.read_text(encoding="utf-8")).get("daily", {}) if local_config.is_file() else {}
    if any(not isinstance(folder, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", folder) for folder in drive_folders.values()):
        raise ValueError("Drive 日报目录 ID 格式不合法")
    browser_exe = find_headless_browser() if render_pdf and not dry_run else None
    gdrive_exe = get_gdrive_executable() if drive_folders and not dry_run else None

    receipt: Dict[str, Any] = {
        "execution_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_date": today_str,
        "markets": markets_to_run,
        "browser_engine": browser_exe or "DISABLED_OR_UNAVAILABLE",
        "gdrive_cli": gdrive_exe or "UNAVAILABLE",
        "artifacts_generated": [],
        "ledger_entries": [],
        "status": "SUCCESS"
    }

    prepared = []
    for mkt in markets_to_run:
        if report_day != ExchangeCalendarEngine.resolve_target_trading_day(mkt, datetime.fromisoformat(now.replace("Z", "+00:00"))):
            raise ValueError(f"{mkt} 报告日期与最新已完成交易日不一致")
        source = resolve_briefing_input_path(input_dir / f"{mkt}_briefing_input.json")
        if not source.is_file():
            raise ValueError(f"{mkt} 缺少当期日报输入 {source.name}")
        data = json.loads(source.read_text(encoding="utf-8"))
        validate_briefing_schema(data)
        if data["header"]["report_date"] != today_str or data["header"]["market"] != mkt:
            raise ValueError(f"{mkt} 日报输入市场或日期不一致")
        snapshots = []
        # 推荐卡、只入账不渲染的估值（tracked_valuations）与初筛入选估值（screening_valuations）同口径入账
        for s in data["recommended_stocks"] + data.get("tracked_valuations", []) + data.get("screening_valuations", []):
            base_price = _verify_card(s, mkt, now)
            snapshots.append(HistoricalPredictionSnapshot(
                prediction_id=f"PRED-{today_str.replace('-', '')}-{mkt}-{s['ticker']}",
                prediction_date=today_str, market=mkt, ticker=s["ticker"],
                company_name=s["company_name"], baseline_price=base_price, rating=require_rating(s["rating"]),
                safe_entry_trigger=_read_price(s["margin_of_safety_trigger"], mkt),
                pessimistic_floor=_read_price(s["pessimistic_deduction"]["implied_price"], mkt),
                pessimistic_event=s["pessimistic_deduction"]["trigger_event"],
                neutral_fair_value=_read_price(s["neutral_deduction"]["implied_price"], mkt),
                optimistic_target=_read_price(s["optimistic_deduction"]["implied_price"], mkt),
                optimistic_event=s["optimistic_deduction"]["trigger_event"],
                tactical_action=s["tactical_action"],
                baseline_source=s["quote_source_path"],
            ))
        prepared.append((mkt, data, snapshots))

    if ledger is not None:
        for _, _, snapshots in prepared:
            for snapshot in snapshots:
                rec_id = ledger.record_prediction(snapshot)
                receipt["ledger_entries"].append({
                    "ticker": snapshot.ticker, "record_id": rec_id,
                    "timestamp_utc": now,
                })
        integrity = ledger.verify_integrity()
        if not integrity.is_valid:
            raise RuntimeError(f"日报存证后账本校验失败: {integrity.error}")
        out_dir.mkdir(parents=True, exist_ok=True)

    for mkt, data, _ in prepared:
        # 工位 3: 产物落盘与多模态渲染
        print(f"  [3/5] 编译现代化交互 HTML 与矢量无截断 PDF...")
        prefix = f"{today_str}_{mkt}_每日大盘总行情与深度推荐"
        html_file = out_dir / f"{prefix}.html"
        json_file = out_dir / f"{prefix}.json"
        pdf_file = out_dir / f"{prefix}.pdf"

        html_content = render_briefing_html(data)
        if not dry_run:
            html_file.write_text(html_content, encoding="utf-8")
            json_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"    [文件就绪] HTML 交互看板就绪: {html_file.name} ({html_file.stat().st_size:,} 字节)")
            print(f"    [底账就绪] 结构化 JSON 底账就绪: {json_file.name}")
        else:
            print(f"    [提示] 试运行模式 (dry_run=True)，跳过本地文件落盘。")

        digest = _ready_pdf_digest(html_file, pdf_file, browser_exe) if render_pdf and not dry_run else None
        if digest:
            print(f"    [文件就绪] PDF 已核验: {pdf_file.name} ({pdf_file.stat().st_size:,} 字节)")
        elif render_pdf and not dry_run:
            receipt["status"] = "PARTIAL_SUCCESS"
            print("    [待完成] 缺少通过核验的 PDF，已保留 HTML 与 JSON。")

        # 工位 5: 云端流式同步或优雅交付
        print(f"  [5/5] 执行流式云端分发与交付...")
        cloud_status = "DRY_RUN_MOCK" if dry_run else "LOCAL_ARCHIVED_PENDING_REMOTE_SYNC"
        cloud_id = None
        parent_id = drive_folders.get(mkt)
        if parent_id and not dry_run:
            cloud_status = "UPLOAD_PENDING"
            if digest:
                remote_receipt = out_dir / f"{mkt}_drive_{parent_id}_{digest}.json"
                if remote_receipt.is_file():
                    proof = json.loads(remote_receipt.read_text(encoding="utf-8"))
                    cloud_id = proof.get("file_id")
                    if (proof.get("parent_id"), proof.get("pdf_sha256")) != (parent_id, digest) or not (
                        isinstance(cloud_id, str) and re.fullmatch(r"[A-Za-z0-9_-]+", cloud_id)
                    ):
                        raise ValueError(f"{mkt} 日报云端交付收据损坏，需核对已上传文件")
                elif gdrive_exe:
                    cloud_id = upload_report_pdf(gdrive_exe, parent_id, pdf_file)
                    if cloud_id:
                        _write_receipt(remote_receipt, {"file_id": cloud_id, "parent_id": parent_id, "pdf_sha256": digest})
                    else:
                        cloud_status = "UPLOAD_FAILED"
                if cloud_id:
                    cloud_status = "UPLOADED"
            if not cloud_id:
                receipt["status"] = "PARTIAL_SUCCESS"
        pdf_status = "VERIFIED" if digest else ("PENDING" if render_pdf and not dry_run else "SKIPPED")
        receipt["artifacts_generated"].append({
            "market": mkt,
            "html_path": safe_rel_path(html_file),
            "json_path": safe_rel_path(json_file),
            "pdf_path": safe_rel_path(pdf_file) if digest else None,
            "pdf_status": pdf_status,
            "cloud_delivery_status": cloud_status,
            "cloud_id": cloud_id,
        })
        print(f"    [交付状态] {mkt} PDF: {pdf_status}，云端: {cloud_status}")

    elapsed = round(time.time() - start_time, 2)
    receipt["duration_seconds"] = elapsed
    if not dry_run:
        # 美股与日股的交易日可能相同（同一目录），单市场运行时收据按市场分开，避免互相覆盖
        receipt_file = out_dir / ("pipeline_execution_receipt.json" if market == "ALL" else f"{market}_pipeline_execution_receipt.json")
        _write_receipt(receipt_file, receipt)
        print(f"\n======================================================================")
        print(f"[流水线结果] 状态 {receipt['status']}，耗时 {elapsed}s，交付收据已落盘")
        print(f"======================================================================\n")

    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="云端无头每日行情自动化调度流水线")
    parser.add_argument("--market", choices=["US", "JP", "ALL"], default="ALL", help="目标市场 (默认 ALL)")
    parser.add_argument("--as-of", dest="as_of", default=None, help="分析基准日期 (YYYY-MM-DD)")
    parser.add_argument("--input-dir", help="包含市场日报输入的项目内相对目录")
    parser.add_argument("--no-pdf", action="store_true", help="跳过无头 PDF 编译")
    parser.add_argument("--dry-run", action="store_true", help="试运行模式，不进行写入与上链")
    args = parser.parse_args()

    receipt = run_pipeline(
        market=args.market,
        as_of_date=args.as_of,
        render_pdf=not args.no_pdf,
        dry_run=args.dry_run,
        input_dir=project_path(args.input_dir) if args.input_dir else None,
    )
    return 0 if receipt["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
