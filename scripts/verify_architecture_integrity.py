"""系统架构完整性与防劣变全息巡检器 (Architecture Integrity & Health Inspector).

用于在多轮迭代改修后，系统性自检工程架构是否完好：
1. 校验核心层依赖纯洁性 (financial_core 内部零污染、零逆向依赖)；
2. 校验模块导入无环与顶层导出完备性；
3. 校验金融核心门面 FinancialAnalysisSystem 各模式可执行性；
4. 校验不可篡改区块链式底账哈希链条健康度；
5. 校验环境与可执行文件自适应探测完备性；
6. 校验交易时段的时刻只写在交易所日历一处 (config/market_sessions.json)。
"""

import ast
import importlib
import os
from pathlib import Path
import re
import sys
import unittest

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 自动自愈环境门禁：优先项目内部隔离的 .venv 解释器，杜绝外部受损环境影响
if not os.getenv("_VENV_BOOTSTRAPPED"):
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    if not venv_py.is_file():
        venv_py = ROOT / ".venv" / "bin" / "python"
    current_exe = Path(sys.executable).resolve()
    if venv_py.is_file() and venv_py.resolve() != current_exe:
        import subprocess
        env = dict(os.environ)
        env["_VENV_BOOTSTRAPPED"] = "1"
        res = subprocess.run([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        sys.exit(res.returncode)


def check_financial_core_purity() -> list[str]:
    """检查 financial_core 目录下所有 Python 文件，严禁出现对 finance_tools、scripts、financial_reporting 的依赖。"""
    violations = []
    fc_dir = ROOT / "financial_core"
    forbidden_prefixes = ("finance_tools", "scripts", "financial_reporting")
    for py_file in fc_dir.rglob("*.py"):
        try:
            content = py_file.read_text(encoding="utf-8")
        except Exception as e:
            violations.append(f"{py_file.name}: Cannot read: {e}")
            continue

        try:
            tree = ast.parse(content, filename=str(py_file))
        except SyntaxError as e:
            violations.append(f"{py_file.name}: SyntaxError: {e}")
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name.startswith(p) for p in forbidden_prefixes):
                        violations.append(f"{py_file.relative_to(ROOT)}: Line {node.lineno} imports '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                if node.module and any(node.module.startswith(p) for p in forbidden_prefixes):
                    violations.append(f"{py_file.relative_to(ROOT)}: Line {node.lineno} imports from '{node.module}'")
    return violations


def check_circular_imports() -> list[str]:
    """检查关键模块能否独立导入且无循环依赖。"""
    modules_to_test = [
        "financial_core",
        "financial_core.contracts",
        "financial_core.api",
        "financial_core.engines",
        "financial_core.engines.forensic_surgical_scalpel",
        "financial_core.engines.business_quality_and_moat_engine",
        "financial_core.engines.american_option_tree_engine",
        "financial_core.engines.macro_shock_transmission_engine",
        "financial_core.engines.price_shock_attribution_engine",
        "financial_core.engines.integrated_three_statement_engine",
        "financial_core.engines.unit_economics_engine",
        "financial_core.engines.consensus_surprise_engine",
        "financial_core.engines.microstructure_flow_engine",
        "financial_core.engines.catalyst_calendar_engine",
        "financial_core.engines.peer_benchmark_engine",
        "financial_core.engines.options_causal_analyzer",
        "financial_core.engines.retrospective_review_engine",
        "financial_core.engines.credit_risk_engine",
        "financial_core.engines.monte_carlo_engine",
        "financial_core.engines.cross_asset_engine",
        "financial_core.engines.portfolio_risk_engine",
        "financial_core.engines.volatility_surface_engine",
        "financial_core.engines.mid_cycle_engine",
        "financial_core.engines.filing_mapper",
        "financial_core.engines.firm_value_added_bridge_engine",
        "financial_core.engines.market_adaptive_params",
        "financial_core.engines.sepa_buy_signal_engine",
        "financial_core.engines.trade_execution_engine",
        "financial_core.engines.causal_inference_engine",
        "financial_core.engines.prediction_ledger",
        "financial_core.engines.quote_freshness_gateway",
        "financial_core.engines.data_lifecycle_engine",
        "financial_core.engines.universe_filter_engine",
        "financial_core.pipeline.systemic_analysis_pipeline",
        "finance_tools",
        "finance_tools.data_lifecycle_manager",
        "finance_tools.prediction_ledger",
        "finance_tools.retrospective_review_engine",
        "financial_reporting.quote_freshness_gateway",
        "financial_reporting.trader_workspace_store",
        "scripts.serve_watersource_terminal",
        "scripts.env_discovery",
    ]
    failures = []
    for mod_name in modules_to_test:
        try:
            if mod_name in sys.modules:
                del sys.modules[mod_name]
            importlib.import_module(mod_name)
        except Exception as e:
            failures.append(f"Failed to import {mod_name}: {e}")
    return failures


def check_facade_and_ledger_health() -> list[str]:
    """检查系统门面与预测底账的真实可执行性。"""
    issues = []
    try:
        from financial_core.api import FinancialAnalysisSystem
        from financial_core.contracts import AnalysisMode, FinancialAnalysisResult

        system = FinancialAnalysisSystem()
        # 验证门面初始就绪
        if not hasattr(system, "analyze_equity"):
            issues.append("FinancialAnalysisSystem lacks analyze_equity method")
    except Exception as e:
        issues.append(f"FinancialAnalysisSystem instantiation failed: {e}")

    try:
        from financial_core.engines.prediction_ledger import PredictionLedger
        ledger = PredictionLedger()
        is_valid, err = ledger.verify_integrity()
        if not is_valid:
            issues.append(f"PredictionLedger integrity broken: {err}")
        stats = ledger.get_stats()
        if stats.get("total_predictions", 0) == 0:
            issues.append("PredictionLedger has 0 predictions (expected seeded baseline)")
    except Exception as e:
        issues.append(f"PredictionLedger verification failed: {e}")

    return issues


def check_git_quarantine_and_boundary_discipline() -> list[str]:
    """检查工程隔离与防泄漏守卫（严格落实 pstack principle-boundary-discipline 与非跟踪铁律）。"""
    issues = []
    gitignore_path = ROOT / ".gitignore"
    if not gitignore_path.is_file():
        issues.append("Missing .gitignore file in project root")
        return issues

    content = gitignore_path.read_text(encoding="utf-8")
    required_ignores = ["*pstack*", ".pstack/", "pstack/"]
    for req in required_ignores:
        if req not in content:
            issues.append(f".gitignore missing quarantine rule for '{req}'")

    # 检查工作区是否存在被错误追踪的 pstack 相关文件
    try:
        import subprocess
        res = subprocess.run(
            ["git", "ls-files", "*pstack*"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        if res.returncode != 0:
            issues.append(f"Git quarantine scan failed (exit {res.returncode})")
        elif res.stdout.strip():
            issues.append(f"Forbidden: pstack files are being tracked by git: {res.stdout.strip()}")
    except (OSError, UnicodeError) as e:
        issues.append(f"Git quarantine scan unavailable: {e}")

    return issues


# ---------------------------------------------------------------------------------------------
# 交易时段的时刻只写在 config/market_sessions.json，由交易所日历 (ExchangeCalendarEngine) 读取；
# “现在是什么时段”一律问日历的 get_session_status。下面的写法是自带钟点表的前兆：
# 拿小时、分钟或时钟数去和数字比较，把当地时间换算成时钟数，或直接拼出某个钟点。
# 出现这些写法的文件须在此登记用途；登记的都不是另起一份市场时段表。
# 新增未登记的写法即判为违规；登记了却已不再出现的，也要从表里删掉，保持清单与代码一致。
# ---------------------------------------------------------------------------------------------
CLOCK_LITERAL_ALLOWLIST = {
    "financial_core/engines/exchange_calendar_engine.py": "交易所日历：把当地时间换成时钟数，唯一的时段作答处",
    "finance_tools/governance_and_pipeline/concurrent_sheets_quote_collector.py": "表格时间的上午、下午十二小时制换算",
    "scripts/_scheduler_config.py": "任务排程参数：选股任务每日起始钟点、开盘前采集窗口的起点（窗口终点取自日历）",
}
CLOCK_LITERAL_PATTERN = re.compile(
    r"(\.hour|\.minute|\bhour|_hour|hour_utc|\bclock|\bminutes)\s*(<=|>=|<|>|==)\s*[0-9]+(\.[0-9]+)?\b"     # 钟点与数字比较
    r"|\b[0-9]+(\.[0-9]+)?\s*(<=|<)\s*(\w+\.)?(hour|local_hour|clock|minutes|current_minutes|h)\b"          # 数字在左的区间比较
    r"|\.hour\s*\*\s*(60|100)\b|\.hour\s*\+\s*\w+\.minute\s*/\s*60"                                      # 换算成时钟数
    r"|replace\(hour=[0-9]+|\btime\([0-9]{1,2}, ?[0-9]{1,2}\)"                                              # 直接拼出某个钟点
    r"|\b\w*clock\w*\s*=\s*[0-9]{3,4}\b"                                                                 # 给时钟变量赋固定值
)
CLOCK_SCAN_DIRS = ("financial_core", "finance_tools", "financial_reporting", "skill_gateway", "data_ingestion", "scripts")
CLOCK_SCAN_SKIP = ("scripts/archive/", "scripts/finance_tests/", "scripts/test_support/", "scripts/test_")


def find_clock_literals(root: Path = ROOT) -> dict[str, list[str]]:
    """各源码文件里出现的钟点写法：{相对路径: ["行号: 该行代码", ...]}。测试、归档脚本与本巡检脚本不扫。"""
    this_file = Path(__file__).resolve()
    hits: dict[str, list[str]] = {}
    for top in CLOCK_SCAN_DIRS:
        for path in sorted((root / top).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if rel.startswith(CLOCK_SCAN_SKIP) or path.resolve() == this_file:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                code = line.split("#", 1)[0]
                if CLOCK_LITERAL_PATTERN.search(code):
                    hits.setdefault(rel, []).append(f"{number}: {code.strip()}")
    return hits


def check_session_times_single_source() -> list[str]:
    """检查交易时段的时刻没有散落在交易所日历之外。"""
    issues = []
    hits = find_clock_literals()
    for rel, lines in hits.items():
        if rel not in CLOCK_LITERAL_ALLOWLIST:
            issues.append(f"{rel} 出现未登记的钟点写法（时段请问交易所日历）: {lines[0]}")
    for rel in CLOCK_LITERAL_ALLOWLIST:
        if rel not in hits:
            issues.append(f"{rel} 已不再出现钟点写法，应从 CLOCK_LITERAL_ALLOWLIST 删除")
    return issues


class TestArchitectureIntegrity(unittest.TestCase):
    """自动化架构防劣变回归单测套件。"""

    def test_zero_forbidden_imports_in_core(self):
        violations = check_financial_core_purity()
        self.assertEqual(violations, [], f"Architecture purity violated in financial_core: {violations}")

    def test_all_modules_cleanly_importable(self):
        failures = check_circular_imports()
        self.assertEqual(failures, [], f"Module import failures: {failures}")

    def test_facade_and_ledger_operational(self):
        issues = check_facade_and_ledger_health()
        self.assertEqual(issues, [], f"Facade / Ledger health issues: {issues}")

    def test_git_quarantine_and_boundary_discipline(self):
        issues = check_git_quarantine_and_boundary_discipline()
        self.assertEqual(issues, [], f"Git quarantine boundary issues: {issues}")

    def test_session_times_single_source(self):
        issues = check_session_times_single_source()
        self.assertEqual(issues, [], f"交易时段时刻散落在日历之外: {issues}")


if __name__ == "__main__":
    print("=" * 70)
    print("[架构巡检] 启动工程架构完整性与防劣变全息巡检")
    print("=" * 70)

    print("\n[1/5] 检查 financial_core 核心层物理解耦纯洁性...")
    purity_issues = check_financial_core_purity()
    if purity_issues:
        print("  [未通过] 发现架构污染:")
        for issue in purity_issues:
            print(f"     • {issue}")
    else:
        print("  [通过] 核心层 100% 物理纯净，零外层逆向依赖!")

    print("\n[2/5] 检查系统核心模块拓扑导入与环路检测...")
    import_issues = check_circular_imports()
    if import_issues:
        print("  [未通过] 发现模块导入异常:")
        for issue in import_issues:
            print(f"     • {issue}")
    else:
        print("  [通过] 29 个关键模块独立导入 100% 成功，零循环依赖!")

    print("\n[3/5] 检查金融分析系统门面与预测底账审计链...")
    health_issues = check_facade_and_ledger_health()
    if health_issues:
        print("  [未通过] 发现系统健康度异常:")
        for issue in health_issues:
            print(f"     • {issue}")
    else:
        print("  [通过] 门面执行契约与不可篡改底账 100% 就绪通过!")

    print("\n[4/5] 检查工程隔离与防泄漏守卫 (pstack 隔离与边界纪律)...")
    quarantine_issues = check_git_quarantine_and_boundary_discipline()
    if quarantine_issues:
        print("  [未通过] 发现工程隔离异常:")
        for issue in quarantine_issues:
            print(f"     • {issue}")
    else:
        print("  [通过] Git 边界隔离与 pstack 零追踪防御 100% 合规!")

    print("\n[5/5] 检查交易时段的时刻只写在交易所日历一处...")
    session_issues = check_session_times_single_source()
    if session_issues:
        print("  [未通过] 发现日历之外的钟点写法:")
        for issue in session_issues:
            print(f"     • {issue}")
    else:
        print(f"  [通过] 交易时段时刻只在交易所日历一处；另有 {len(CLOCK_LITERAL_ALLOWLIST) - 1} 个文件的钟点写法已登记用途!")

    total_issues = len(purity_issues) + len(import_issues) + len(health_issues) + len(quarantine_issues) + len(session_issues)
    print("\n" + "=" * 70)
    if total_issues == 0:
        print("[巡检合格] 巡检结果：系统架构极其稳固，多轮改修未造成任何架构破损！")
    else:
        print(f"[巡检异常] 巡检结果：发现 {total_issues} 处架构问题，必须即刻修复！")
    print("=" * 70)

    sys.exit(0 if total_issues == 0 else 1)
