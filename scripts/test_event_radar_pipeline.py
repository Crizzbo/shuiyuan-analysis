"""单元测试：事件雷达收集器、自发断网检测、进度管理与事件触发门禁 (Phase 1)."""

import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest

from financial_core.engines.event_radar_engine import (
    EventRadarEngine,
    EventSeverity,
    EventCategory,
    RawNewsItem,
    StructuredEventSummary,
    validate_event_schema,
)
from finance_tools.event_radar_collector import (
    NetworkHealthWatchdog,
    RadarProgressManager,
    RadarDatabaseManager,
    MockModelSummarizer,
    EventRadarCollector,
    parse_rss_atom_feed,
)
from scripts.run_event_radar_collector import EventRadarService
from scripts.confirm_event_verification import (
    confirm_event_verification,
    validate_evidence_path,
    compute_file_sha256,
)
from scripts.test_support.fixtures import project_temp


class TestNetworkHealthWatchdog(unittest.TestCase):
    """测试自发断网检测与自治恢复看门狗."""

    def test_watchdog_connectivity_live(self):
        """测试常规网络探针探测能力 (若本机环境离线则优雅返回 False)."""
        watchdog = NetworkHealthWatchdog(timeout_sec=1.0)
        is_online, node, lat = watchdog.check_connectivity()
        # 无论在线还是离线，探针必须返回布尔值和非空字符串，绝不抛出未捕获异常
        self.assertIsInstance(is_online, bool)
        self.assertIsInstance(node, str)
        self.assertIsInstance(lat, float)

    def test_watchdog_offline_simulation_and_backoff(self):
        """测试断网模拟时指数退避与重试机制."""
        # 设置必然失败的虚拟 IP 与端口 (RFC 5737 测试 IP)
        unreachable_probes = [{"host": "192.0.2.1", "port": 53, "provider": "Test_Unreachable"}]
        watchdog = NetworkHealthWatchdog(
            probe_endpoints=unreachable_probes,
            timeout_sec=0.1,
            max_offline_retries=3,
            backoff_intervals=[0.01, 0.02, 0.03],
        )

        status_logs = []

        def record_status(state: str, msg: str):
            status_logs.append((state, msg))

        # 模拟执行休眠，使用即时 dummy sleep
        def dummy_sleep(s: float):
            pass

        recovered = watchdog.wait_for_recovery(
            max_retries=3,
            sleep_func=dummy_sleep,
            on_status_change=record_status,
        )

        self.assertFalse(recovered)
        self.assertGreaterEqual(len(status_logs), 3)
        self.assertEqual(status_logs[-1][0], "RETRY_EXHAUSTED")


class TestRadarProgressManager(unittest.TestCase):
    """测试断点续传、SHA-256 唯一指纹排重与状态管理."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ckpt_path = Path(self.temp_dir.name) / "test_checkpoint.json"
        self.mgr = RadarProgressManager(checkpoint_path=str(self.ckpt_path))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_deduplication_and_watermark_save(self):
        """测试文章指纹排重与状态保存恢复."""
        hash_val = "abc123def456"
        self.assertFalse(self.mgr.is_hash_processed(hash_val))

        self.mgr.record_processed_hash(hash_val)
        self.assertTrue(self.mgr.is_hash_processed(hash_val))

        cycle_metrics = {
            "scanned": 10,
            "filtered_in": 3,
            "summarized": 3,
            "p0_p1_triggered": 1,
            "estimated_tokens": 330,
        }
        self.mgr.save_checkpoint("2026-11-07T08:00:00Z", cycle_metrics)
        self.assertTrue(self.ckpt_path.is_file())

        # 重建一个新实例，测试从落盘文件无损读取
        new_mgr = RadarProgressManager(checkpoint_path=str(self.ckpt_path))
        self.assertTrue(new_mgr.is_hash_processed(hash_val))
        self.assertEqual(new_mgr.state["last_successful_timestamp"], "2026-11-07T08:00:00Z")
        self.assertEqual(new_mgr.state["cumulative_metrics"]["total_scanned"], 10)
        self.assertEqual(new_mgr.state["cumulative_metrics"]["total_p0_p1_triggered"], 1)


class TestRadarDatabaseManager(unittest.TestCase):
    """测试事件雷达 SQLite 数据库持久化、结构化查询与统计."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_event_radar.sqlite3"
        self.db_mgr = RadarDatabaseManager(db_path=str(self.db_path))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_database_insert_and_query_events(self):
        """测试事件入库与按烈度等级筛选."""
        item = RawNewsItem(
            id="db_item_01",
            title="加州通过商业算力电网新规",
            content="加州公用事业委员会签署法案",
            source="California_Gazette",
            published_at="2026-11-07T08:00:00Z",
        )
        summary = StructuredEventSummary(
            event_id="EVT_CALIF_001",
            timestamp="2026-11-07T08:00:00Z",
            category="State_Policy_Regulatory",
            involved_entities=["加州能源委员会", "商业算力中心"],
            micro_physical_impact="加州对50MW以上商业算力中心加征电网负荷费",
            estimated_duration="长期法定",
            affected_business_segments=["云计算中心", "电力"],
            severity_level="P1",
            requires_deep_analysis=True,
            raw_title=item.title,
            source_name=item.source,
        )

        self.db_mgr.insert_event(summary, item, "2026-11-07T08:05:00Z")
        events = self.db_mgr.query_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_id"], "EVT_CALIF_001")
        self.assertEqual(events[0]["severity_level"], "P1")
        self.assertTrue(events[0]["requires_deep_analysis"])
        self.assertIn("加州能源委员会", events[0]["involved_entities"])
        self.assertEqual(events[0]["credibility_tier"], "Tier3_Mainstream_Wire")
        self.assertEqual(events[0]["credibility_score"], 0.8)
        self.assertEqual(events[0]["verification_status"], "Corroborated_Report")

        # 测试仅筛选重大 P0/P1 事件
        major_events = self.db_mgr.query_events(severity_filter=["P0", "P1"], only_requires_deep=True)
        self.assertEqual(len(major_events), 1)

        # 测试 P3 筛选无结果
        p3_events = self.db_mgr.query_events(severity_filter=["P3"])
        self.assertEqual(len(p3_events), 0)

    def test_database_cycle_insert_and_stats(self):
        """测试巡检轮次审计入库与全量统计指标."""
        cycle_report = {
            "timestamp": "2026-11-07T08:10:00Z",
            "market_session": "pre_market",
            "status": "SUCCESS",
            "active_probe_node": "Google_Public_DNS (8.8.8.8:53)",
            "probe_latency_ms": 1.5,
            "scanned_count": 20,
            "filtered_in_count": 5,
            "summarized_count": 5,
            "p0_p1_triggered_count": 2,
            "estimated_tokens_consumed": 550,
        }
        self.db_mgr.insert_cycle(cycle_report)
        cycles = self.db_mgr.query_cycles()
        self.assertEqual(len(cycles), 1)
        self.assertEqual(cycles[0]["market_session"], "pre_market")
        self.assertEqual(cycles[0]["scanned_count"], 20)

        stats = self.db_mgr.query_summary_statistics()
        self.assertEqual(stats["total_cycles_executed"], 1)
        self.assertEqual(stats["total_scanned_news"], 20)
        self.assertEqual(stats["total_summarized"], 5)
        self.assertEqual(stats["total_tokens_burned"], 550)

    def test_database_event_verification_and_upgrade(self):
        """测试信源核验确认、信源提级与传闻熔断解除闭环 (RadarDatabaseManager)."""
        item = RawNewsItem(
            id="rumor_999",
            title="据传某要害半导体生产基地遭遇突发断电",
            content="未经证实的社交媒体快讯称某厂区短暂停电。",
            source="X_Social_Rumor",
            published_at="2026-11-07T08:00:00Z",
        )
        summary = StructuredEventSummary(
            event_id="EVT_RUMOR_999",
            timestamp="2026-11-07T08:01:00Z",
            category="Energy_Grid_Blackout_Rationing",
            involved_entities=["某半导体基地"],
            micro_physical_impact="传闻局部停电，尚待官方核实",
            estimated_duration="未知",
            affected_business_segments=["晶圆代工"],
            severity_level="P0",
            requires_deep_analysis=False,  # 熔断中
            raw_title=item.title,
            source_name=item.source,
            credibility_tier="Tier4_Public_Flash_Social",
            credibility_score=0.45,
            verification_status="Unverified_Rumor",
            verification_note="社交媒体传闻未核实",
        )

        self.db_mgr.insert_event(summary, item, "2026-11-07T08:01:00Z")
        ev_before = self.db_mgr.get_event_by_id("EVT_RUMOR_999")
        self.assertIsNotNone(ev_before)
        self.assertEqual(ev_before["verification_status"], "Unverified_Rumor")
        self.assertFalse(ev_before["requires_deep_analysis"])

        # 执行信源提级与凭据核验
        success = self.db_mgr.confirm_event_verification(
            event_id="EVT_RUMOR_999",
            evidence_path="data_sources/official_filings/eia_official.pdf",
            evidence_sha256="abc123def456sha256",
            verified_at="2026-11-07T08:15:00Z",
            note="EIA官方电网通报确认停产4小时后恢复",
        )
        self.assertTrue(success)

        ev_after = self.db_mgr.get_event_by_id("EVT_RUMOR_999")
        self.assertEqual(ev_after["verification_status"], "Confirmed_Fact")
        self.assertEqual(ev_after["credibility_tier"], "Tier1_Official_Regulatory")
        self.assertEqual(ev_after["credibility_score"], 1.0)
        self.assertTrue(ev_after["requires_deep_analysis"])  # 熔断已解除
        self.assertEqual(ev_after["evidence_sha256"], "abc123def456sha256")
        self.assertEqual(ev_after["evidence_path"], "data_sources/official_filings/eia_official.pdf")

        # 测试重大事件清单查询
        crit_list = self.db_mgr.list_critical_events(limit=10)
        self.assertTrue(any(e["event_id"] == "EVT_RUMOR_999" for e in crit_list))


class TestEventRadarCollectorEndToEnd(unittest.TestCase):
    """测试收集器端到端调度、极低 Token 消耗与门禁触发."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ckpt_path = Path(self.temp_dir.name) / "test_ckpt.json"
        self.db_path = Path(self.temp_dir.name) / "test_event_radar.sqlite3"
        self.cfg_path = Path(self.temp_dir.name) / "test_config.json"

        # 写入简版配置
        cfg_data = {
            "network_watchdog": {
                "timeout_seconds": 0.5,
                "max_offline_retries": 1,
                "backoff_intervals_seconds": [0.01],
            },
            "progress_management": {
                "checkpoint_file": str(self.ckpt_path),
                "database_file": str(self.db_path),
                "max_hash_history_size": 100,
            },
            "scheduler": {
                "polling_intervals_minutes": {
                    "pre_market": 5,
                    "regular_market": 15,
                    "market_closed": 60,
                }
            },
        }
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg_data, f)

        # 构造常开在线看门狗
        class AlwaysOnlineWatchdog(NetworkHealthWatchdog):
            def check_connectivity(self):
                return True, "Mock_Online_Node", 1.2

        self.watchdog = AlwaysOnlineWatchdog()
        self.progress_mgr = RadarProgressManager(checkpoint_path=str(self.ckpt_path))
        self.db_mgr = RadarDatabaseManager(db_path=str(self.db_path))
        self.collector = EventRadarCollector(
            config_path=str(self.cfg_path),
            watchdog=self.watchdog,
            progress_manager=self.progress_mgr,
            database_manager=self.db_mgr,
            model_client=MockModelSummarizer(),
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_collector_cycle_with_filtering_and_idempotence(self):
        """测试收集周期：过滤掉噪音、总结重要事件、二次执行幂等 0 Token."""
        test_feed = [
            {
                "id": "1",
                "title": "今日收评：五大行业大涨揭秘",
                "content": "广告推广，点击查看详情。",
                "source": "Noise_Feed",
            },
            {
                "id": "2",
                "title": "加州通过法案要求算力中心电网基础设施负担专项费",
                "content": "加州立法机关正式签署通过算力中心电网监管法案。",
                "source": "California_Policy_Feed",
            },
            {
                "id": "3",
                "title": "某关键半导体材料工厂发生突发火灾爆炸停产",
                "content": "为全球主要晶圆厂供应关键化学品的生产车间停工检修。",
                "source": "Global_Disruption_Feed",
            },
            {
                "id": "4",
                "title": "某地足球联赛决赛落幕",
                "content": "现场观众气氛热烈，球员发表赛后感言。",
                "source": "Sports_Feed",
            },
        ]

        # 第一轮执行：扫描 4 篇，初筛命中 2 篇，模型摘要 2 篇，触发 P0/P1 2 篇
        result_1 = self.collector.run_collection_cycle(test_feed)
        self.assertEqual(result_1["status"], "SUCCESS")
        self.assertEqual(result_1["scanned_count"], 4)
        self.assertEqual(result_1["filtered_in_count"], 2)
        self.assertEqual(result_1["summarized_count"], 2)
        self.assertEqual(result_1["p0_p1_triggered_count"], 2)
        self.assertEqual(len(result_1["triggered_events"]), 2)
        self.assertEqual(result_1["estimated_tokens_consumed"], 220)

        # 第二轮执行：传入完全相同的资讯流 -> 必须全部被 SHA-256 拦截，0 摘要，0 Token！
        result_2 = self.collector.run_collection_cycle(test_feed)
        self.assertEqual(result_2["status"], "SUCCESS")
        self.assertEqual(result_2["scanned_count"], 4)
        self.assertEqual(result_2["filtered_in_count"], 0)
        self.assertEqual(result_2["summarized_count"], 0)
        self.assertEqual(result_2["p0_p1_triggered_count"], 0)
        self.assertEqual(result_2["estimated_tokens_consumed"], 0)

        # 验证 SQLite 数据库已落盘 2 条摘要事件与巡检记录
        db_events = self.collector.query_stored_events()
        self.assertEqual(len(db_events), 2)
        major_db_events = self.collector.query_stored_events(only_requires_deep=True)
        self.assertEqual(len(major_db_events), 2)
        db_cycles = self.collector.query_stored_cycles()
        self.assertGreaterEqual(len(db_cycles), 1)
        stats = self.collector.query_stored_statistics()
        self.assertEqual(stats["total_events_stored"], 2)
        self.assertEqual(stats["total_major_p0_p1"], 2)

    def test_collector_offline_graceful_hold(self):
        """测试在断网状态下收集器平滑挂起，不抛出任何异常崩溃."""
        class AlwaysOfflineWatchdog(NetworkHealthWatchdog):
            def check_connectivity(self):
                return False, "OFFLINE", -1.0

            def wait_for_recovery(self, max_retries=None, sleep_func=None, on_status_change=None):
                return False

        offline_collector = EventRadarCollector(
            config_path=str(self.cfg_path),
            watchdog=AlwaysOfflineWatchdog(),
            progress_manager=self.progress_mgr,
        )

        res = offline_collector.run_collection_cycle([{"title": "test", "content": "test"}])
        self.assertEqual(res["status"], "OFFLINE_HOLD")
        self.assertEqual(res["scanned_count"], 0)
        self.assertIn("网络处于断开状态", res["message"])


class TestEventRadarService(unittest.TestCase):
    """测试事件雷达 CLI 守护与调度中枢服务."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ckpt_path = Path(self.temp_dir.name) / "test_service_ckpt.json"
        self.db_path = Path(self.temp_dir.name) / "test_service_radar.sqlite3"
        self.cfg_path = Path(self.temp_dir.name) / "test_service_config.json"

        cfg_data = {
            "network_watchdog": {
                "timeout_seconds": 0.5,
                "max_offline_retries": 1,
                "backoff_intervals_seconds": [0.01],
            },
            "progress_management": {
                "checkpoint_file": str(self.ckpt_path),
                "database_file": str(self.db_path),
                "max_hash_history_size": 100,
            },
            "scheduler": {
                "polling_intervals_minutes": {
                    "pre_market": 5,
                    "regular_market": 15,
                    "market_closed": 60,
                }
            },
        }
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg_data, f)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_service_run_single_cycle_and_shutdown(self):
        """测试服务单次巡检调度与优雅停机信号."""
        class MockOnlineWatchdog(NetworkHealthWatchdog):
            def check_connectivity(self):
                return True, "Mock_Online_Test_Node", 1.0

        collector = EventRadarCollector(
            config_path=str(self.cfg_path),
            watchdog=MockOnlineWatchdog(),
            progress_manager=RadarProgressManager(checkpoint_path=str(self.ckpt_path)),
            database_manager=RadarDatabaseManager(db_path=str(self.db_path)),
            model_client=MockModelSummarizer(),
        )

        service = EventRadarService(
            config_path=str(self.cfg_path),
            auto_generate_reports=False,
            collector=collector,
        )

        test_feed = [
            {
                "id": "svc_test_01",
                "title": "某关键半导体材料工厂发生突发火灾爆炸停产",
                "content": "为全球主要晶圆厂供应关键化学品的生产车间停工检修。",
                "source": "Global_Disruption_Feed",
            }
        ]

        # 执行单轮次巡检
        cycle_result = service.run_single_cycle(raw_feed_items=test_feed)
        self.assertEqual(cycle_result["status"], "SUCCESS")
        self.assertEqual(cycle_result["scanned_count"], 1)
        self.assertEqual(cycle_result["p0_p1_triggered_count"], 1)

        # 验证状态打印输出
        captured_out = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = captured_out
            service.print_status()
        finally:
            sys.stdout = old_stdout

        output_text = captured_out.getvalue()
        self.assertIn("【突发事件雷达系统 · 运行状态与账本审计】", output_text)
        self.assertIn("已持久化事件总量", output_text)
        self.assertIn("P0/P1 重大事件总数", output_text)

        # 测试优雅停机信号触发
        self.assertTrue(service._is_running)
        service._handle_shutdown(signal.SIGINT, None)
        self.assertFalse(service._is_running)

    def test_service_print_critical_and_inspect(self):
        """测试服务重大事件清单与深度事件穿透打印."""
        class MockOnlineWatchdog(NetworkHealthWatchdog):
            def check_connectivity(self):
                return True, "Mock_Online_Test_Node", 1.0

        collector = EventRadarCollector(
            config_path=str(self.cfg_path),
            watchdog=MockOnlineWatchdog(),
            progress_manager=RadarProgressManager(checkpoint_path=str(self.ckpt_path)),
            database_manager=RadarDatabaseManager(db_path=str(self.db_path)),
            model_client=MockModelSummarizer(),
        )
        service = EventRadarService(
            config_path=str(self.cfg_path),
            auto_generate_reports=False,
            collector=collector,
        )

        test_feed = [
            {
                "id": "crit_test_01",
                "title": "美东港口ILA谈判破裂启动全线码头大罢工",
                "content": "集装箱装卸吞吐归零，跨大西洋航线滞港周转严重延误。",
                "source": "Port_Daily",
            }
        ]
        service.run_single_cycle(raw_feed_items=test_feed)

        # 测试打印重大事件
        captured_out = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = captured_out
            service.print_critical_events()
        finally:
            sys.stdout = old_stdout

        out_crit = captured_out.getvalue()
        self.assertIn("【突发事件雷达 · 今日重大事件清单", out_crit)
        self.assertIn("美东港口ILA谈判破裂", out_crit)

        # 提取落盘的事件 ID
        stored_evs = collector.query_stored_events()
        self.assertTrue(len(stored_evs) >= 1)
        ev_id = stored_evs[0]["event_id"]

        # 测试深度穿透查看
        captured_inspect = io.StringIO()
        try:
            sys.stdout = captured_inspect
            service.inspect_event(ev_id)
        finally:
            sys.stdout = old_stdout

        out_inspect = captured_inspect.getvalue()
        self.assertIn(f"【事件深度档案穿透】: {ev_id}", out_inspect)
        self.assertIn("微观物理事实", out_inspect)


class TestConfirmEventVerificationFlow(unittest.TestCase):
    """测试法定信源核验脚本、密码学指纹计算与安全路径防御."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_verif_radar.sqlite3"
        self.db_mgr = RadarDatabaseManager(db_path=str(self.db_path))

        # 在项目内测试目录中创建假拟官方证据文件
        self.evidence_dir = Path(self.temp_dir.name) / "official_filings"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.evidence_file = self.evidence_dir / "sec_form_8k_disruption.txt"
        self.evidence_file.write_text("Official Item 8.01 Disclosure: Plant fire under investigation.", encoding="utf-8")

        # 写入一条待核实快讯
        item = RawNewsItem(
            id="rumor_flow_01",
            title="传闻某化工厂爆炸停工",
            content="社交平台小道消息传闻停工。",
            source="X_Rumor_Feed",
            published_at="2026-11-07T09:00:00Z",
        )
        summary = StructuredEventSummary(
            event_id="EVT_RUMOR_FLOW_01",
            timestamp="2026-11-07T09:01:00Z",
            category="Physical_Plant_Disruption",
            involved_entities=["涉事化工厂"],
            micro_physical_impact="传闻厂区火灾停工",
            estimated_duration="未知",
            affected_business_segments=["特种树脂"],
            severity_level="P1",
            requires_deep_analysis=False,  # 传闻熔断中
            raw_title=item.title,
            source_name=item.source,
            credibility_tier="Tier4_Public_Flash_Social",
            credibility_score=0.45,
            verification_status="Unverified_Rumor",
            verification_note="小道消息未核实",
        )
        self.db_mgr.insert_event(summary, item, "2026-11-07T09:01:00Z")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_compute_file_sha256(self):
        """测试本地证据文件 SHA-256 计算精确度."""
        h1 = compute_file_sha256(self.evidence_file)
        self.assertIsInstance(h1, str)
        self.assertEqual(len(h1), 64)
        # 验证确定性
        h2 = compute_file_sha256(self.evidence_file)
        self.assertEqual(h1, h2)

    def test_validate_evidence_path_boundary_security(self):
        """测试证据文件路径边界校验：禁止越界到项目根目录外."""
        # 使用项目根目录外的临时文件测试拒绝越界
        outside_path = Path(tempfile.gettempdir()) / "outside_unauthorized.pdf"
        outside_path.write_text("dummy", encoding="utf-8")
        try:
            with self.assertRaises(PermissionError):
                validate_evidence_path(str(outside_path))
        finally:
            if outside_path.exists():
                outside_path.unlink()

        # 验证不存在的文件报错
        with self.assertRaises(FileNotFoundError):
            validate_evidence_path("non_existent_folder/missing_file.pdf")

    def test_confirm_event_verification_end_to_end(self):
        """测试法定信源核验闭环：状态提升、权威度提级、熔断解除与存证入库."""
        # 证据文件放在项目内的临时目录（.cache 下，测试结束自动清理），不得写入正式资料目录 data_sources/
        project_root = Path(__file__).resolve().parent.parent
        test_evidence_abs = project_temp(self, "test-radar-evidence-") / "test_official_evidence_sample.txt"
        test_evidence_rel = test_evidence_abs.relative_to(project_root)
        test_evidence_abs.write_text("Official Regulatory Gazette 2026: Confirmed item.", encoding="utf-8")

        try:
            success = confirm_event_verification(
                event_id="EVT_RUMOR_FLOW_01",
                evidence_path=str(test_evidence_rel),
                note="分析师核验官方监管公报确认属实",
                db_path=str(self.db_path),
                auto_refresh_reports=False,
            )
            self.assertTrue(success)

            # 验证数据库状态更新
            ev = self.db_mgr.get_event_by_id("EVT_RUMOR_FLOW_01")
            self.assertEqual(ev["verification_status"], "Confirmed_Fact")
            self.assertEqual(ev["credibility_tier"], "Tier1_Official_Regulatory")
            self.assertEqual(ev["credibility_score"], 1.0)
            self.assertTrue(ev["requires_deep_analysis"])  # 熔断已彻底解除
            self.assertEqual(ev["evidence_path"], str(test_evidence_rel).replace("\\", "/"))
            self.assertIsNotNone(ev["evidence_sha256"])
            self.assertEqual(len(ev["evidence_sha256"]), 64)
            self.assertIsNotNone(ev["verified_at"])
        finally:
            if test_evidence_abs.exists():
                test_evidence_abs.unlink()


if __name__ == "__main__":
    unittest.main()
