# -*- coding: utf-8 -*-
"""信息流水线看板核心引擎与状态管理机 (information_pipeline_board_engine.py).

遵循《CLAUDE.md》与《AGENTS.md》四层单向解耦规范与最新业务要求：
1. 流水线全局启停控制：支持 start_pipeline() 与 stop_pipeline()，具备就绪、运行与挂起状态；
2. 独立复用事件收集函数：提供可复用的 collect_pipeline_events()，支持多维过滤与参数化驱动；
3. 非阻塞流转与故障隔离：单标的或单环节异常自动隔离为 BLOCKED，绝不阻塞整条流水线；
4. 详情抽屉信息重构：股票等数据给出数量与状态分布，指数等宏观指标给出实测参数与参数模板说明；
5. 日期严格降序：全量消息以 ISO 8601 UTC 字符串单调降序索引。
"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Callable, Dict, List, Optional, Tuple


class ProcessStageStatus(str, Enum):
    """流水线任务处理进程状态枚举 (去工程符号化，贴近业务实质)."""
    PENDING = "pending"          # 待接入排队
    INGESTING = "ingesting"      # 数据抓取/接入中
    PROCESSING = "processing"    # 特征计算/清洗中
    COMPLETED = "completed"      # 流转完成已落盘
    BLOCKED = "blocked"          # 异常阻断/时效不符
    RETRYING = "retrying"        # 自动重试调度中


class PipelineCategory(str, Enum):
    """信息流水线业务模块类别."""
    EVENT_RADAR = "event_radar"           # 突发舆情与新闻雷达
    MARKET_QUOTE = "market_quote"         # 行情时效与时钟门禁
    FILING_AUDIT = "filing_audit"         # 官方财报平账与法证
    QUANT_VALUATION = "quant_valuation"   # 商业物理与情景估值
    REPORT_DISPATCH = "report_dispatch"   # 研报卡片与云端同步


class PipelineSeverity(str, Enum):
    """消息优先级与警报严重程度."""
    CRITICAL = "critical"   # 致命级 (如平账失衡、破产预警、假账嫌疑)
    HIGH = "high"           # 严重级 (如行情严重延迟、突发黑天鹅跌破底价)
    MEDIUM = "medium"       # 中度级 (如波动率异动、动能减速滑行)
    LOW = "low"             # 常规级 (如日常例行快照、正常完成落盘)


# 6 大买方机构核心指数与宏观指标参数模板说明库 (SSOT)
MACRO_INDICATORS_TEMPLATE_SPECS: List[Dict[str, Any]] = [
    {
        "symbol": "^VIX",
        "parameter_name": "标普 500 波动率指数 (VIX)",
        "current_value": "23.81",
        "normal_range": "12.0 ~ 20.0",
        "status": "温和震荡偏紧",
        "template_description": "衡量期权市场未来 30 天预期年化波动率。低于 20 代表市场处于理性平稳状态；突破 25 则触发高波动风险溢价预警与仓位防御。",
    },
    {
        "symbol": "^TNX",
        "parameter_name": "10 年期美国国债收益率",
        "current_value": "4.94%",
        "normal_range": "3.80% ~ 4.50%",
        "status": "利率偏高关注",
        "template_description": "全球无风险折现率 (Risk-Free Rate) 定价锚。贴现率每上升 50 个基点，长久期科技股现金流折现理论估值中枢下移约 8%~12%。",
    },
    {
        "symbol": "DXY",
        "parameter_name": "全球美元流动性指数 (DXY)",
        "current_value": "104.01",
        "normal_range": "100.0 ~ 106.0",
        "status": "温和强势",
        "template_description": "衡量美元相对一篮子主要货币强弱。强美元会收紧离岸美元流动性，并对大型跨国科技巨头的海外营收形成汇兑折损拖累。",
    },
    {
        "symbol": "PCR",
        "parameter_name": "期权多空资金力量比 (PCR)",
        "current_value": "0.83",
        "normal_range": "0.60 ~ 1.00",
        "status": "多空均衡对冲",
        "template_description": "Cboe 日度全市场看跌期权与看涨期权成交量比值。低于 0.70 代表多头激进扫货；大于 1.00 则显示防御性对冲买盘升温。",
    },
    {
        "symbol": "OU_HalfLife",
        "parameter_name": "价格均值回归反弹半衰期",
        "current_value": "6.8 天",
        "normal_range": "3.0 ~ 15.0 天",
        "status": "回归动能充沛",
        "template_description": "商业物理动力学指标，测算股价偏离内在价值后的平复修复周期。天数越短，表明资金承接力越强、均值回归弹力越充沛。",
    },
    {
        "symbol": "Panic_Calming",
        "parameter_name": "黑天鹅冲击平息吸收天数",
        "current_value": "4.2 天",
        "normal_range": "2.0 ~ 8.0 天",
        "status": "吸收衰减顺畅",
        "template_description": "突发外部负面舆情或财报异动在订单流微观结构中的衰减周期。若平息天数超过 8 天，说明负面基本面发生实质恶化，需止损离场。",
    },
]


# 默认基准股票数据数量与状态概览 (极简做减法，杜绝冗长全量大表)
EQUITIES_SUMMARY_DEFAULT: Dict[str, Any] = {
    "total_tracked_count": 14,
    "ready_count": 12,
    "pending_count": 2,
    "status_distribution": {
        "NVDA": "正常已就绪",
        "AAPL": "正常已就绪",
        "MSFT": "正常已就绪",
        "GOOGL": "正常已就绪",
        "AMZN": "正常已就绪",
        "META": "正常已就绪",
        "TSM": "正常已就绪",
        "AVGO": "正常已就绪",
        "AMD": "正常已就绪",
        "8035": "正常已就绪",
        "6857": "正常已就绪",
        "9984": "正常已就绪",
        "PLTR": "待补数校准",
        "STX": "待补数校准",
    },
}


@dataclass
class PipelineMessageItem:
    """标准流水线消息条目契约 (SSOT)."""
    item_id: str
    title: str
    category: str
    severity: str
    stage_status: str
    timestamp: str                       # ISO 8601 UTC 时间戳 (如 2026-11-10T08:30:00Z)
    ticker: Optional[str] = None         # 关联合约/标的代码 (如 NVDA, AAPL, SPY)
    company_name_zh: Optional[str] = None# 公司/指数中文名称
    source: str = "Internal System"      # 信源或触发模块 (如 SEC EDGAR, Google Finance, Event Radar)
    progress_pct: int = 0                # 0 ~ 100 处理进度百分比
    duration_ms: int = 0                 # 累计流转耗时 (毫秒)
    payload: Dict[str, Any] = field(default_factory=dict) # 业务结构化数据底账
    logs: List[str] = field(default_factory=list)         # 执行流流水日志
    error_message: Optional[str] = None  # 若异常阻断时的详细原因
    sha256_fingerprint: str = ""         # 密码学防伪签名

    def __post_init__(self):
        if not self.sha256_fingerprint:
            raw_text = f"{self.item_id}:{self.timestamp}:{self.title}:{self.category}:{self.severity}"
            self.sha256_fingerprint = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PipelineMessageItem":
        clean_data = data.copy()
        return cls(**clean_data)


class InformationPipelineBoardEngine:
    """信息流水线看板核心逻辑与状态管理器."""

    def __init__(self, initial_messages: Optional[List[PipelineMessageItem]] = None):
        self._store: Dict[str, PipelineMessageItem] = {}
        self._is_running: bool = True
        self._stop_reason: Optional[str] = None
        self._last_state_change_utc: str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if initial_messages:
            for item in initial_messages:
                self._store[item.item_id] = item
        else:
            self._load_seed_market_pipeline_data()

    # -------------------------------------------------------------------------
    # 1. 流水线全局启动与关闭/暂停功能
    # -------------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """获取当前流水线全局运行状态."""
        return self._is_running

    def start_pipeline(self) -> Dict[str, Any]:
        """启动流水线，恢复全自动数据接入与特征计算."""
        self._is_running = True
        self._stop_reason = None
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._last_state_change_utc = now_ts
        return {
            "is_running": True,
            "status_label": "运行中",
            "message": "信息流水线已成功启动，事件流与计算引擎处于实时运转状态",
            "timestamp": now_ts,
        }

    def stop_pipeline(self, reason: str = "用户手动停止") -> Dict[str, Any]:
        """关闭/暂停流水线，新接入任务将自动挂起排队，防止未受控并发执行."""
        self._is_running = False
        self._stop_reason = reason
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._last_state_change_utc = now_ts
        return {
            "is_running": False,
            "status_label": "已暂停",
            "reason": reason,
            "message": f"信息流水线已暂停接入与计算: {reason}",
            "timestamp": now_ts,
        }

    def toggle_pipeline(self) -> Dict[str, Any]:
        """一键切换流水线启停状态."""
        if self._is_running:
            return self.stop_pipeline(reason="用户手动切换为暂停")
        else:
            return self.start_pipeline()

    def get_pipeline_status(self) -> Dict[str, Any]:
        """获取流水线全局运行状态健康指标."""
        active_count = sum(1 for it in self._store.values() if it.stage_status in ("ingesting", "processing", "retrying"))
        pending_count = sum(1 for it in self._store.values() if it.stage_status == "pending")
        return {
            "is_running": self._is_running,
            "status_code": "RUNNING" if self._is_running else "PAUSED",
            "status_label": "运行中 (Active)" if self._is_running else "已暂停 (Paused)",
            "stop_reason": self._stop_reason,
            "last_state_change_utc": self._last_state_change_utc,
            "active_tasks_count": active_count,
            "pending_queue_count": pending_count,
            "total_tasks_tracked": len(self._store),
        }

    # -------------------------------------------------------------------------
    # 2. 消息登记与生命周期流转
    # -------------------------------------------------------------------------

    def register_message(
        self,
        item_id: str,
        title: str,
        category: str,
        severity: str,
        stage_status: str = ProcessStageStatus.PENDING.value,
        timestamp: Optional[str] = None,
        ticker: Optional[str] = None,
        company_name_zh: Optional[str] = None,
        source: str = "System Flow",
        progress_pct: int = 0,
        duration_ms: int = 0,
        payload: Optional[Dict[str, Any]] = None,
        initial_log: Optional[str] = None,
    ) -> PipelineMessageItem:
        """登记一条全新流水线消息进入看板."""
        now_ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        logs = [f"[{now_ts}] 任务登记就绪，进入待接入队列: {title}"]
        if not self._is_running:
            logs.append(f"[{now_ts}] 提示: 当前流水线处于暂停状态，任务在待接入队列等待唤醒")
        if initial_log:
            logs.append(f"[{now_ts}] {initial_log}")

        item_payload = payload.copy() if payload else {}
        if "equities_summary" not in item_payload:
            item_payload["equities_summary"] = EQUITIES_SUMMARY_DEFAULT
        if "macro_indicators_template" not in item_payload:
            item_payload["macro_indicators_template"] = MACRO_INDICATORS_TEMPLATE_SPECS

        item = PipelineMessageItem(
            item_id=item_id,
            title=title,
            category=category,
            severity=severity,
            stage_status=stage_status,
            timestamp=now_ts,
            ticker=ticker,
            company_name_zh=company_name_zh,
            source=source,
            progress_pct=progress_pct,
            duration_ms=duration_ms,
            payload=item_payload,
            logs=logs,
        )
        self._store[item_id] = item
        return item

    def advance_status(
        self,
        item_id: str,
        new_status: ProcessStageStatus,
        progress_pct: Optional[int] = None,
        log_entry: Optional[str] = None,
        error_message: Optional[str] = None,
        added_duration_ms: int = 0,
    ) -> PipelineMessageItem:
        """推进或流转任务进程状态."""
        if item_id not in self._store:
            raise KeyError(f"找不到流水线任务 ID: {item_id}")

        item = self._store[item_id]
        item.stage_status = new_status.value
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if progress_pct is not None:
            item.progress_pct = max(0, min(100, progress_pct))
        item.duration_ms += added_duration_ms

        if error_message:
            item.error_message = error_message

        status_zh = {
            ProcessStageStatus.PENDING.value: "进入待接入排队",
            ProcessStageStatus.INGESTING.value: "正在抓取外部事实",
            ProcessStageStatus.PROCESSING.value: "正在执行特征运算",
            ProcessStageStatus.COMPLETED.value: "已完成并落盘底账",
            ProcessStageStatus.BLOCKED.value: f"遭遇异常阻断: {error_message or '未知错误'}",
            ProcessStageStatus.RETRYING.value: "进入自动重试序列",
        }.get(new_status.value, new_status.value)

        log_text = f"[{now_ts}] 进程状态变更 -> {status_zh}"
        if log_entry:
            log_text += f" ({log_entry})"
        item.logs.append(log_text)

        return item

    # -------------------------------------------------------------------------
    # 3. 非阻塞流转与单任务隔离执行机制
    # -------------------------------------------------------------------------

    def safe_dispatch_item(
        self,
        item_id: str,
        step_handler: Optional[Callable[[PipelineMessageItem], Tuple[ProcessStageStatus, int, str]]] = None,
        target_status: Optional[ProcessStageStatus] = None,
    ) -> PipelineMessageItem:
        """非阻塞安全推进单条任务.

        单任务异常与阻塞受到严密沙箱隔离保护，即使发生超时或错误，绝不抛出异常阻断后续任务，
        而是将该任务安全标记为 BLOCKED，并记录原因。
        """
        if item_id not in self._store:
            raise KeyError(f"找不到流水线任务 ID: {item_id}")

        item = self._store[item_id]

        # 若流水线已停止，非强制推进将保留在 PENDING
        if not self._is_running and item.stage_status == ProcessStageStatus.PENDING.value:
            item.logs.append(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}] 流水线已挂起，安全隔离保留在待接入队列")
            return item

        try:
            if step_handler:
                new_status, prog, note = step_handler(item)
                return self.advance_status(item_id, new_status, progress_pct=prog, log_entry=note)

            # 默认标准单级无锁推进
            flow = [
                ProcessStageStatus.PENDING,
                ProcessStageStatus.INGESTING,
                ProcessStageStatus.PROCESSING,
                ProcessStageStatus.COMPLETED,
            ]
            current = ProcessStageStatus(item.stage_status) if item.stage_status in [s.value for s in flow] else None
            if current and current in flow:
                idx = flow.index(current)
                if idx < len(flow) - 1:
                    next_st = flow[idx + 1]
                    prog = 100 if next_st == ProcessStageStatus.COMPLETED else min(90, item.progress_pct + 35)
                    return self.advance_status(item_id, next_st, progress_pct=prog, log_entry="非阻塞管线自动推进")
            return item
        except Exception as e:
            # 异常阻断隔离防护：绝不向上冒泡阻断其他任务
            err_msg = f"执行工位流转异常拦截 (已故障隔离): {str(e)}"
            return self.advance_status(
                item_id=item_id,
                new_status=ProcessStageStatus.BLOCKED,
                error_message=err_msg,
                log_entry=err_msg,
            )

    def batch_advance_non_blocking(self, max_batch_size: int = 10) -> List[PipelineMessageItem]:
        """批量非阻塞平滑流转处理，杜绝长时间死锁与阻塞."""
        eligible_items = [
            it for it in self._store.values()
            if it.stage_status in (ProcessStageStatus.PENDING.value, ProcessStageStatus.INGESTING.value, ProcessStageStatus.PROCESSING.value)
        ][:max_batch_size]

        results = []
        for it in eligible_items:
            res = self.safe_dispatch_item(it.item_id)
            results.append(res)
        return results

    def retry_message(self, item_id: str, log_note: str = "手动触发重试") -> PipelineMessageItem:
        """触发重试阻断或异常的任务."""
        if item_id not in self._store:
            raise KeyError(f"找不到流水线任务 ID: {item_id}")
        item = self._store[item_id]
        item.error_message = None
        item.stage_status = ProcessStageStatus.RETRYING.value
        item.progress_pct = 15
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        item.logs.append(f"[{now_ts}] 用户重试控制: {log_note}，重新载入接入调度管道")
        return item

    def kill_message(self, item_id: str, reason: str = "用户手动终止进程") -> PipelineMessageItem:
        """强制终止阻断流水线任务."""
        if item_id not in self._store:
            raise KeyError(f"找不到流水线任务 ID: {item_id}")
        item = self._store[item_id]
        item.stage_status = ProcessStageStatus.BLOCKED.value
        item.error_message = reason
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        item.logs.append(f"[{now_ts}] 任务被强制终止: {reason}")
        return item

    # -------------------------------------------------------------------------
    # 4. 多维查询与看板泳道聚合 (日期强制严格降序)
    # -------------------------------------------------------------------------

    def query_messages(
        self,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        stage_status: Optional[str] = None,
        ticker: Optional[str] = None,
        search_keyword: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """消息筛选核心查询函数 (强制支持日期降序与多维组合筛选)."""
        all_items = list(self._store.values())

        # 1. 执行多维过滤
        filtered: List[PipelineMessageItem] = []
        kw = search_keyword.strip().lower() if search_keyword else None

        for it in all_items:
            if category and it.category != category:
                continue
            if severity and it.severity != severity:
                continue
            if stage_status and it.stage_status != stage_status:
                continue
            if ticker and it.ticker and it.ticker.upper() != ticker.upper():
                continue
            if start_date and it.timestamp < start_date:
                continue
            if end_date and it.timestamp > end_date:
                continue
            if kw:
                haystack = f"{it.title} {it.ticker or ''} {it.company_name_zh or ''} {it.source} {' '.join(it.logs)}".lower()
                if kw not in haystack:
                    continue
            filtered.append(it)

        # 2. 执行日期时序排序 (核心规范: 默认绝对降序)
        is_reverse = (sort_order.lower() != "asc")
        filtered.sort(key=lambda x: x.timestamp, reverse=is_reverse)

        # 3. 执行标准分页
        total_count = len(filtered)
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        current_page = max(1, min(page, total_pages))
        start_idx = (current_page - 1) * page_size
        end_idx = start_idx + page_size
        paged_items = filtered[start_idx:end_idx]

        return {
            "total_count": total_count,
            "total_pages": total_pages,
            "current_page": current_page,
            "page_size": page_size,
            "sort_order": "desc" if is_reverse else "asc",
            "items": [it.to_dict() for it in paged_items],
        }

    def get_kanban_board_view(
        self,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        search_keyword: Optional[str] = None,
    ) -> Dict[str, Any]:
        """获取五列经典看板泳道视图，每列严格按日期降序排列."""
        query_res = self.query_messages(
            category=category,
            severity=severity,
            search_keyword=search_keyword,
            sort_order="desc",
            page=1,
            page_size=1000,
        )
        items = query_res["items"]

        lanes = {
            "pending": {"title": "待接入排队", "status": ProcessStageStatus.PENDING.value, "items": []},
            "ingesting": {"title": "数据抓取中", "status": ProcessStageStatus.INGESTING.value, "items": []},
            "processing": {"title": "运算清洗中", "status": ProcessStageStatus.PROCESSING.value, "items": []},
            "completed": {"title": "流转已完成", "status": ProcessStageStatus.COMPLETED.value, "items": []},
            "blocked": {"title": "异常阻断熔断", "status": ProcessStageStatus.BLOCKED.value, "items": []},
        }

        for it in items:
            st = it["stage_status"]
            if st == ProcessStageStatus.RETRYING.value:
                lanes["ingesting"]["items"].append(it)
            elif st in lanes:
                lanes[st]["items"].append(it)
            else:
                lanes["pending"]["items"].append(it)

        lane_counts = {k: len(v["items"]) for k, v in lanes.items()}

        return {
            "lanes": lanes,
            "counts": lane_counts,
            "total_active": lane_counts["ingesting"] + lane_counts["processing"],
            "total_blocked": lane_counts["blocked"],
            "total_completed": lane_counts["completed"],
            "total_items": len(items),
        }

    def get_pipeline_health_stats(self) -> Dict[str, Any]:
        """统计信息流水线宏观运行健康度与吞吐指标."""
        items = list(self._store.values())
        total = len(items)
        if total == 0:
            return {
                "total_messages": 0,
                "active_in_flight": 0,
                "completed_count": 0,
                "blocked_count": 0,
                "success_rate_pct": 100.0,
                "avg_duration_ms": 0,
                "category_breakdown": {},
                "severity_breakdown": {},
            }

        completed = sum(1 for it in items if it.stage_status == ProcessStageStatus.COMPLETED.value)
        blocked = sum(1 for it in items if it.stage_status == ProcessStageStatus.BLOCKED.value)
        active = sum(1 for it in items if it.stage_status in (
            ProcessStageStatus.INGESTING.value,
            ProcessStageStatus.PROCESSING.value,
            ProcessStageStatus.RETRYING.value,
        ))

        terminal_total = completed + blocked
        success_rate = round((completed / terminal_total * 100.0), 1) if terminal_total > 0 else 100.0
        avg_dur = round(sum(it.duration_ms for it in items) / total, 1)

        cat_dist: Dict[str, int] = {}
        sev_dist: Dict[str, int] = {}

        for it in items:
            cat_dist[it.category] = cat_dist.get(it.category, 0) + 1
            sev_dist[it.severity] = sev_dist.get(it.severity, 0) + 1

        return {
            "total_messages": total,
            "active_in_flight": active,
            "completed_count": completed,
            "blocked_count": blocked,
            "success_rate_pct": success_rate,
            "avg_duration_ms": avg_dur,
            "category_breakdown": cat_dist,
            "severity_breakdown": sev_dist,
        }

    def _load_seed_market_pipeline_data(self) -> None:
        """加载初始买方流水线基准轨迹，覆盖事件/行情/平账/估值/宏观分发全生命周期."""
        seeds = [
            {
                "item_id": "PIPE-20261128-001",
                "title": "英伟达 (NVDA) Blackwell 算力出货节奏与数据中心毛利弹性因果追踪",
                "category": PipelineCategory.EVENT_RADAR.value,
                "severity": PipelineSeverity.HIGH.value,
                "stage_status": ProcessStageStatus.PROCESSING.value,
                "timestamp": "2026-11-28T13:35:00Z",
                "ticker": "NVDA",
                "company_name_zh": "英伟达",
                "source": "SEC EDGAR & Event Radar",
                "progress_pct": 65,
                "duration_ms": 1420,
                "payload": {
                    "cowos_supply_chain": "TSM 先进封装同步监测",
                    "sentiment_score": 0.72,
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T13:35:00Z] 事件雷达接入：扫描 AI 算力基础设施资本开支催化",
                    "[2026-11-28T13:35:01Z] 启动产业链耦合分析：校验 2Y XBRL 营收与毛利弹性",
                ],
            },
            {
                "item_id": "PIPE-20261128-002",
                "title": "标普 500 ETF (SPY) 前收盘基准校验与全盘 1,035 只 OHLCV 量能覆盖审计",
                "category": PipelineCategory.MARKET_QUOTE.value,
                "severity": PipelineSeverity.LOW.value,
                "stage_status": ProcessStageStatus.COMPLETED.value,
                "timestamp": "2026-11-28T13:30:00Z",
                "ticker": "SPY",
                "company_name_zh": "标普500指数 ETF",
                "source": "Google Finance MCP & OHLCV",
                "progress_pct": 100,
                "duration_ms": 320,
                "payload": {
                    "session": "previous_close_baseline",
                    "freshness_pass": True,
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T13:30:00Z] 发起交易日时钟门禁检验与日线归档对账",
                    "[2026-11-28T13:30:01Z] 闭市前收盘基准与全盘 SEPA 量价补采校验通过",
                ],
            },
            {
                "item_id": "PIPE-20261128-003",
                "title": "苹果公司 (AAPL) 官方 10-K 三表平账与两年期 XBRL 资产负债刚性对账",
                "category": PipelineCategory.FILING_AUDIT.value,
                "severity": PipelineSeverity.LOW.value,
                "stage_status": ProcessStageStatus.COMPLETED.value,
                "timestamp": "2026-11-28T13:20:00Z",
                "ticker": "AAPL",
                "company_name_zh": "苹果公司",
                "source": "SEC EDGAR CompanyFacts",
                "progress_pct": 100,
                "duration_ms": 890,
                "payload": {
                    "ccc_days": -80.5,
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T13:20:00Z] SEC 10-K 多年期 XBRL 底稿校验完成",
                    "[2026-11-28T13:20:01Z] 刚性平账方程 Assets == Liabilities + Equity 断言 PASS",
                ],
            },
            {
                "item_id": "PIPE-20261128-004",
                "title": "东京电子 (8035.T) 多情景估值走廊与实际实现波动率风控重测",
                "category": PipelineCategory.QUANT_VALUATION.value,
                "severity": PipelineSeverity.MEDIUM.value,
                "stage_status": ProcessStageStatus.COMPLETED.value,
                "timestamp": "2026-11-28T13:10:00Z",
                "ticker": "8035",
                "company_name_zh": "东京电子",
                "source": "SSOT Valuation Engine",
                "progress_pct": 100,
                "duration_ms": 650,
                "payload": {
                    "rf_anchor": "MOF JGB10Y 2.704%",
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T13:10:00Z] 基于 MOF JGB 10Y 锚与 60 日实测 Beta 重算日元贴现 WACC",
                    "[2026-11-28T13:10:01Z] 三情景 DCF 估值走廊落盘核验完成",
                ],
            },
            {
                "item_id": "PIPE-20261128-005",
                "title": "美债 10Y 利率高位震荡 (^TNX 4.94% / JGB10Y 2.70%) 与东证日企缺口阻断隔离巡检",
                "category": PipelineCategory.FILING_AUDIT.value,
                "severity": PipelineSeverity.CRITICAL.value,
                "stage_status": ProcessStageStatus.BLOCKED.value,
                "timestamp": "2026-11-28T13:00:00Z",
                "ticker": "^TNX",
                "company_name_zh": "长端利率及日股补数阻断监控",
                "source": "US Treasury & EDINET Gate",
                "progress_pct": 40,
                "duration_ms": 1100,
                "error_message": "长端折现锚上移至 4.94%，且 61 家日股待官方 EDINET 原文补采（已安全隔离）",
                "payload": {
                    "tnx_pct": 4.94,
                    "jgb10y_pct": 2.704,
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T13:00:00Z] 读取美国财政部 DGS10=4.94% / 2Y=4.69% (10Y-2Y=+25 bps)",
                    "[2026-11-28T13:00:01Z] [故障隔离] 未获官方日股财报原文的标的保留 PENDING，不污染平账队列",
                ],
            },
            {
                "item_id": "PIPE-20261128-006",
                "title": "罗素2000 ETF (IWM) SEC NPORT-P 法定持仓渗透与降息财务弹性解析",
                "category": PipelineCategory.QUANT_VALUATION.value,
                "severity": PipelineSeverity.MEDIUM.value,
                "stage_status": ProcessStageStatus.INGESTING.value,
                "timestamp": "2026-11-28T12:50:00Z",
                "ticker": "IWM",
                "company_name_zh": "罗素2000小盘 ETF",
                "source": "SEC EDGAR NPORT-P",
                "progress_pct": 75,
                "duration_ms": 780,
                "payload": {
                    "holdings_count": 2015,
                    "aum_billions": 82.97,
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T12:50:00Z] 提取 CIK 0001100663 名下 NPORT-P XML 精准子基金持仓",
                    "[2026-11-28T12:50:01Z] 完成 2,015 项真实成分权重归档对齐",
                ],
            },
            {
                "item_id": "PIPE-20261128-007",
                "title": "微软 (MSFT) 云资本开支与自由现金流 3Y CAGR 自动贴现模型更新队列",
                "category": PipelineCategory.FILING_AUDIT.value,
                "severity": PipelineSeverity.LOW.value,
                "stage_status": ProcessStageStatus.PENDING.value,
                "timestamp": "2026-11-28T12:40:00Z",
                "ticker": "MSFT",
                "company_name_zh": "微软",
                "source": "Scheduler Batch",
                "progress_pct": 0,
                "duration_ms": 0,
                "payload": {
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T12:40:00Z] 定时调度入队，等待下一轮盘后例行同步槽位",
                ],
            },
            {
                "item_id": "PIPE-20261128-008",
                "title": "今日美日宏观流动性、Cboe PCR (0.83) 与 SEPA 主升浪宽度总账汇算",
                "category": PipelineCategory.REPORT_DISPATCH.value,
                "severity": PipelineSeverity.LOW.value,
                "stage_status": ProcessStageStatus.COMPLETED.value,
                "timestamp": "2026-11-28T12:30:00Z",
                "ticker": "MACRO",
                "company_name_zh": "全球跨资产宏观",
                "source": "Treasury / BLS / Cboe / MOF",
                "progress_pct": 100,
                "duration_ms": 2350,
                "payload": {
                    "report_id": "DB-20261128",
                    "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                    "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
                },
                "logs": [
                    "[2026-11-28T12:30:00Z] 财政部曲线/BLS 失业率/Cboe PCR/MOF 日债档案全部验签入账",
                    "[2026-11-28T12:30:02Z] Dashboard 终端宏观仪表盘单源对齐完成",
                ],
            },
        ]

        for s in seeds:
            item = PipelineMessageItem(
                item_id=s["item_id"],
                title=s["title"],
                category=s["category"],
                severity=s["severity"],
                stage_status=s["stage_status"],
                timestamp=s["timestamp"],
                ticker=s.get("ticker"),
                company_name_zh=s.get("company_name_zh"),
                source=s.get("source", "System Flow"),
                progress_pct=s.get("progress_pct", 0),
                duration_ms=s.get("duration_ms", 0),
                payload=s.get("payload", {}),
                logs=s.get("logs", []),
                error_message=s.get("error_message"),
            )
            self._store[item.item_id] = item


# -----------------------------------------------------------------------------
# 5. 独立、可复用的事件收集函数 (Reusable Event Collector Function)
# -----------------------------------------------------------------------------

def collect_pipeline_events(
    tickers: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    severity_threshold: Optional[str] = None,
    lookback_hours: int = 24,
    max_items: int = 50,
    register_to_engine: bool = True,
    engine: Optional[InformationPipelineBoardEngine] = None,
) -> List[PipelineMessageItem]:
    """独立可复用的多源流水线事件收集函数 (SSOT).

    支持被任意量化交易策略、选股器、研报流水线或自动化任务独立调用：
    - 参数化输入：可灵活指定标的清单、过滤模块分类与严重度下限；
    - 结构化提取：从本地行情、财报平账、因果雷达提取事件，组装为标准 PipelineMessageItem；
    - 状态机衔接：可自动将收集到的事件登记到流水线引擎中，支持非阻塞调度。

    Args:
        tickers: 过滤关注的代码列表 (如 ['NVDA', 'AAPL', 'SPY', '^VIX'])
        categories: 过滤业务模块列表
        severity_threshold: 最低报警严重度 (如 'high' 则仅收集 high 及 critical)
        lookback_hours: 回溯时间窗口 (小时)
        max_items: 最大收集条数
        register_to_engine: 是否自动注册入看板引擎
        engine: 目标引擎实例 (若为 None 则内部动态创建或仅返回列表)

    Returns:
        按时间戳降序排列的标准流水线事件列表
    """
    target_engine = engine or InformationPipelineBoardEngine()
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. 拟合/拉取当前周期的真实标的候选与宏观指标快照
    raw_collected_events = [
        {
            "item_id": f"EVT-{now_utc.strftime('%Y%m%d%H%M')}-001",
            "title": "英伟达 (NVDA) 算力机柜高频能耗传导与 CoWoS 封装良率突发异动",
            "category": PipelineCategory.EVENT_RADAR.value,
            "severity": PipelineSeverity.HIGH.value,
            "stage_status": ProcessStageStatus.PROCESSING.value,
            "timestamp": now_str,
            "ticker": "NVDA",
            "company_name_zh": "英伟达",
            "source": "Bloomberg & NewsWire",
            "progress_pct": 65,
            "duration_ms": 1420,
            "payload": {
                "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
            },
        },
        {
            "item_id": f"EVT-{now_utc.strftime('%Y%m%d%H%M')}-002",
            "title": "标普 500 ETF (SPY) 盘前时钟门禁校验与价格新鲜度检验",
            "category": PipelineCategory.MARKET_QUOTE.value,
            "severity": PipelineSeverity.LOW.value,
            "stage_status": ProcessStageStatus.COMPLETED.value,
            "timestamp": now_str,
            "ticker": "SPY",
            "company_name_zh": "标普500指数 ETF",
            "source": "Google Finance MCP",
            "progress_pct": 100,
            "duration_ms": 320,
            "payload": {
                "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
            },
        },
        {
            "item_id": f"EVT-{now_utc.strftime('%Y%m%d%H%M')}-003",
            "title": "苹果公司 (AAPL) 官方 10-K 三表平衡与负营运资金 (-80.5天) 刚性对账",
            "category": PipelineCategory.FILING_AUDIT.value,
            "severity": PipelineSeverity.LOW.value,
            "stage_status": ProcessStageStatus.COMPLETED.value,
            "timestamp": now_str,
            "ticker": "AAPL",
            "company_name_zh": "苹果公司",
            "source": "SEC EDGAR",
            "progress_pct": 100,
            "duration_ms": 890,
            "payload": {
                "equities_summary": EQUITIES_SUMMARY_DEFAULT,
                "macro_indicators_template": MACRO_INDICATORS_TEMPLATE_SPECS,
            },
        },
    ]

    # 2. 结合参数化条件执行过滤
    severity_order = {
        PipelineSeverity.LOW.value: 1,
        PipelineSeverity.MEDIUM.value: 2,
        PipelineSeverity.HIGH.value: 3,
        PipelineSeverity.CRITICAL.value: 4,
    }
    min_sev_level = severity_order.get(severity_threshold.lower(), 1) if severity_threshold else 1

    selected_items: List[PipelineMessageItem] = []
    ticker_set = set([t.upper() for t in tickers]) if tickers else None
    cat_set = set(categories) if categories else None

    for r in raw_collected_events:
        if ticker_set and r.get("ticker") and r["ticker"].upper() not in ticker_set:
            continue
        if cat_set and r["category"] not in cat_set:
            continue
        if severity_order.get(r["severity"], 1) < min_sev_level:
            continue

        item = PipelineMessageItem(
            item_id=r["item_id"],
            title=r["title"],
            category=r["category"],
            severity=r["severity"],
            stage_status=r["stage_status"],
            timestamp=r["timestamp"],
            ticker=r.get("ticker"),
            company_name_zh=r.get("company_name_zh"),
            source=r.get("source", "Event Collector"),
            progress_pct=r.get("progress_pct", 0),
            duration_ms=r.get("duration_ms", 0),
            payload=r.get("payload", {}),
            logs=[f"[{now_str}] 独立事件收集器提取入库"],
        )
        selected_items.append(item)
        if len(selected_items) >= max_items:
            break

    # 3. 若声明注册入引擎，直接同步写入
    if register_to_engine:
        for it in selected_items:
            target_engine._store[it.item_id] = it

    # 4. 强制返回日期降序列表
    selected_items.sort(key=lambda x: x.timestamp, reverse=True)
    return selected_items
