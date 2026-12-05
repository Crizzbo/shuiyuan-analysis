"""预测入账契约与复盘口径（单一事实来源）。

预测账本只接受两类事实，均在这里定义：
1. 评级：固定五档（强烈买入 / 买入 / 持有 / 减持 / 卖出），账本只存档位代码；
   历史上各流水线写入的二十多种自由评级用语，由 normalize_rating 统一折算，折算不了的拒绝入账。
2. 买入价：必须引用一份已归档的行情文件（项目内相对路径），且文件中该标的的有效报价与买入价一致。
   不允许用研报卡片里的文字价、模型输入价或默认值代填。

复盘口径：旧记录不改动（账本只追加），统计成绩时逐条核对“买入价能否对上当日归档收盘价”，
对不上的不计入成绩并给出原因，避免用错误买入价算出虚高的超额收益。
"""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from statistics import fmean, median
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 一、五档评级
# ---------------------------------------------------------------------------

RATING_TIERS: Tuple[Tuple[str, str], ...] = (
    ("STRONG_BUY", "强烈买入"),
    ("BUY", "买入"),
    ("HOLD", "持有"),
    ("REDUCE", "减持"),
    ("SELL", "卖出"),
)
RATING_CODES = frozenset(code for code, _ in RATING_TIERS)
RATING_LABELS_ZH: Dict[str, str] = dict(RATING_TIERS)

# 历史写入过的整串评级（各流水线自定的状态码与中文档位名）
_EXACT_ALIASES: Dict[str, str] = {
    **{code: code for code in RATING_CODES},
    **{zh: code for code, zh in RATING_TIERS},
    "GOLDEN_STRIKE_ZONE": "BUY",          # 价格落入安全买入区
    "NEUTRAL_HOLD": "HOLD",
    "PREMIUM_OVERVALUED": "REDUCE",       # 估值溢价，建议减持
}
# 研报卡片惯用“中文描述 (英文评级)”，按括号内英文评级折算；顺序即优先级
_TERM_ALIASES: Tuple[Tuple[str, str], ...] = (
    ("strong buy", "STRONG_BUY"),
    ("top pick", "STRONG_BUY"),
    ("speculative buy", "BUY"),
    ("outperform", "BUY"),
    ("overweight", "BUY"),
    ("accumulate", "BUY"),
    ("buy", "BUY"),
    ("underperform", "REDUCE"),
    ("underweight", "REDUCE"),
    ("reduce", "REDUCE"),
    ("neutral", "HOLD"),
    ("hold", "HOLD"),
    ("market perform", "HOLD"),
    ("sell", "SELL"),
)
_PAREN = re.compile(r"[（(]([^）)]+)[）)]\s*$")


def normalize_rating(raw: Any) -> Optional[str]:
    """把任意历史评级用语折算为五档代码；无法确定档位时返回 None。"""
    text = str(raw or "").strip()
    if text in _EXACT_ALIASES:
        return _EXACT_ALIASES[text]
    match = _PAREN.search(text)
    if not match:
        return None
    term = match.group(1).lower()
    for needle, code in _TERM_ALIASES:
        if needle in term:
            return code
    return None


def require_rating(raw: Any) -> str:
    """入账边界使用：折算失败即拒绝，不猜测档位。"""
    code = normalize_rating(raw)
    if code is None:
        raise ValueError(f"评级“{raw}”无法对应到五档评级（强烈买入/买入/持有/减持/卖出）")
    return code


# ---------------------------------------------------------------------------
# 二、买入价出处
# ---------------------------------------------------------------------------

PRICE_MATCH_TOLERANCE = 1e-6  # 买入价必须与归档报价一致（仅容许浮点误差）


def resolve_evidence_path(root: Path, source: str) -> Path:
    """把账本中的行情出处解析为项目内文件；拒绝绝对路径、URI 和越界路径。"""
    text = str(source or "").strip()
    if not text or "://" in text or text.startswith(("\\\\", "/")) or Path(text).is_absolute():
        raise ValueError(f"行情出处必须是项目内相对路径：{source!r}")
    root = Path(root).resolve()
    path = (root / text).resolve()
    if root not in path.parents:
        raise ValueError(f"行情出处越出项目目录：{source!r}")
    return path


MARKET_CLOSE_SCHEMA = "market_close.v1"


def archived_price(payload: Any, ticker: str) -> Optional[float]:
    """归档行情文件中该标的的有效价格。两种归档：逐只报价（quotes，须标记有效）与全名录收盘汇总（closes）。"""
    if not isinstance(payload, dict):
        return None
    if payload.get("schema") == MARKET_CLOSE_SCHEMA:
        row = (payload.get("closes") or {}).get(ticker)
        return row.get("close") if isinstance(row, dict) else None
    quote = (payload.get("quotes") or {}).get(ticker)
    if not isinstance(quote, dict) or quote.get("is_valid") is not True:
        return None
    return quote.get("current_price")


def verify_baseline_evidence(root: Path, source: str, ticker: str, baseline_price: float) -> None:
    """核对买入价确实取自该归档行情文件中的有效报价；不一致或缺失即抛出 ValueError。"""
    if not (isinstance(baseline_price, (int, float)) and math.isfinite(baseline_price) and baseline_price > 0):
        raise ValueError(f"{ticker} 买入价无效：{baseline_price!r}")
    path = resolve_evidence_path(root, source)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{ticker} 行情出处无法读取：{source}（{exc}）") from exc
    price = archived_price(payload, ticker)
    if price is None:
        raise ValueError(f"{ticker} 行情出处中没有该标的的有效报价：{source}")
    if not isinstance(price, (int, float)) or abs(float(price) - baseline_price) > PRICE_MATCH_TOLERANCE * max(1.0, abs(float(price))):
        raise ValueError(f"{ticker} 买入价 {baseline_price} 与归档报价 {price} 不一致：{source}")


# ---------------------------------------------------------------------------
# 三、复盘口径
# ---------------------------------------------------------------------------

BASELINE_REVIEW_TOLERANCE = 0.03  # 旧记录买入价与当日归档收盘价偏差在 3% 内才视为可信

REVIEW_VERIFIED = "VERIFIED"
REVIEW_UNVERIFIED_FILING = "UNVERIFIED_FILING"  # 到期对账写入复盘记录的数据质量标记
REVIEW_PREMATURE = "PREMATURE_SETTLEMENT"
REVIEW_LISTED_EXCLUSION = "LISTED_EXCLUSION"  # config/ledger_review_exclusions.json 列明的记录（如代码错配）
# 到期对账写入复盘记录时注明所用规则的字段名。能追溯买入价出处的预测只由到期对账结案：
# 复盘记录里没有这个字段的，是被旧的一日对账提前结掉的，不计成绩，到期时照常重新对账。
SETTLEMENT_RULE_FIELD = "settlement_rule"
REVIEW_EXCLUSION_REASONS: Dict[str, str] = {
    "TEST_RECORD": "测试写入的记录",
    REVIEW_PREMATURE: "未到对账期限就被旧的一日对账提前结案",
    "NO_REFERENCE": "预测当日没有归档收盘价可对照",
    "BASELINE_MISMATCH": "买入价与当日归档收盘价偏差超过 3%",
    REVIEW_UNVERIFIED_FILING: "估值所用财报未经官方来源核实",
    REVIEW_LISTED_EXCLUSION: "排除清单列明的记录（如代码错配）",
}

ReferenceClose = Callable[[str, str, str], Optional[float]]  # (代码, 市场, 预测日期) -> 当日或之前最近收盘价


@dataclass(frozen=True)
class ReviewRow:
    """一条已复盘预测（只取统计需要的字段）。"""

    prediction_id: str
    ticker: str
    market: str
    prediction_date: str
    baseline_price: float
    rating: str
    realized_return_pct: float
    excess_alpha_pct: float
    corridor_hit: bool
    data_quality: Optional[str] = None  # 复盘记录里的数据质量标记，如 REVIEW_UNVERIFIED_FILING
    baseline_source: str = ""  # 买入价行情出处；有出处的预测只由到期对账结案
    settlement_rule: Optional[str] = None  # 到期对账写入的规则版本；旧对账写入的复盘记录没有


def baseline_matches_reference(baseline_price: float, reference_close: Optional[float]) -> bool:
    """买入价与预测当日归档收盘价的偏差是否在可信范围内（复盘入账与统计共用此口径）。"""
    return bool(reference_close and reference_close > 0
                and abs(baseline_price / reference_close - 1.0) <= BASELINE_REVIEW_TOLERANCE)


def classify_review(row: ReviewRow, reference_close: ReferenceClose) -> str:
    """返回 VERIFIED 或排除原因代码。"""
    if "TEST" in row.prediction_id.upper():
        return "TEST_RECORD"
    if row.baseline_source and not row.settlement_rule:
        return REVIEW_PREMATURE
    if row.data_quality in (REVIEW_UNVERIFIED_FILING, REVIEW_LISTED_EXCLUSION):
        return row.data_quality
    ref = reference_close(row.ticker, row.market, row.prediction_date)
    if not ref or ref <= 0:
        return "NO_REFERENCE"
    if not baseline_matches_reference(row.baseline_price, ref):
        return "BASELINE_MISMATCH"
    return REVIEW_VERIFIED


def build_review_scorecard(rows: Iterable[ReviewRow], reference_close: ReferenceClose) -> Dict[str, Any]:
    """只用买入价可信的复盘记录计算成绩，并列出被排除的记录数与原因。"""
    rows = list(rows)
    verified: List[ReviewRow] = []
    excluded: Dict[str, int] = {code: 0 for code in REVIEW_EXCLUSION_REASONS}
    for row in rows:
        status = classify_review(row, reference_close)
        if status == REVIEW_VERIFIED:
            verified.append(row)
        else:
            excluded[status] += 1

    def pct(n: int) -> Optional[float]:
        return round(n / len(verified) * 100.0, 1) if verified else None

    excess = [r.excess_alpha_pct for r in verified]
    by_rating: Dict[str, int] = {}
    for r in verified:
        label = RATING_LABELS_ZH.get(normalize_rating(r.rating) or "", "未定档")
        by_rating[label] = by_rating.get(label, 0) + 1
    return {
        "total_reviews": len(rows),
        "verified_reviews": len(verified),
        "excluded": [
            {"reason": code, "reason_zh": REVIEW_EXCLUSION_REASONS[code], "count": n}
            for code, n in excluded.items() if n
        ],
        "win_rate_pct": pct(sum(1 for r in verified if r.realized_return_pct > 0)),
        "excess_alpha_mean_pct": round(fmean(excess), 2) if excess else None,
        "excess_alpha_median_pct": round(median(excess), 2) if excess else None,
        "corridor_hit_rate_pct": pct(sum(1 for r in verified if r.corridor_hit)),
        "verified_by_rating": by_rating,
        "baseline_tolerance_pct": BASELINE_REVIEW_TOLERANCE * 100,
    }
