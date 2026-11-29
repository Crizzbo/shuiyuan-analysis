"""事件雷达命令行入口。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.events_and_verification.generate_radar_browser_checklist import PORTAL_ROUTING_MAP, generate_radar_browser_checklist


if __name__ == "__main__":
    generate_radar_browser_checklist()
