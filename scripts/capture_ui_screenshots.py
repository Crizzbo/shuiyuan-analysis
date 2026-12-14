# -*- coding: utf-8 -*-
"""给终端六个页面整页截图，用来检查排版（开发辅助，不参与任何计算）。

用法（先启动服务：python scripts/serve_watersource_terminal.py --manual-only）：
    python scripts/capture_ui_screenshots.py --out reports/ui_shots --width 1440 [--dark]
    python scripts/capture_ui_screenshots.py --chromium /path/to/chrome   # 用指定的浏览器

需要 Python 的 playwright 包。没有装 Playwright 自带浏览器时，可用 --chromium 指向本机 Chrome 或 Edge。
每页输出一张整页截图，并打印页面高度、是否出现横向滚动条、控制台报错，便于对比改动前后。
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

TABS = ["总览", "事件情报", "采集中心", "计算分析", "系统日志", "合规审计", "估值参数"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="终端页面整页截图")
    parser.add_argument("--url", default="http://127.0.0.1:8765/")
    parser.add_argument("--out", default="reports/ui_shots")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--dark", action="store_true", help="切到深色模式再截图")
    parser.add_argument("--chromium", default=None, help="浏览器可执行文件路径（不填则用 Playwright 自带的）")
    args = parser.parse_args(argv)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("没有安装 playwright：pip install playwright", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        launch = {"args": ["--no-sandbox"]}
        if args.chromium:
            launch["executable_path"] = args.chromium
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": args.width, "height": 900})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url, wait_until="networkidle")
        if args.dark:
            page.get_by_label("切换界面主题").click()
        for i, tab in enumerate(TABS, 1):
            page.get_by_role("navigation", name="主导航").get_by_text(tab, exact=True).click()
            time.sleep(3)
            path = out / f"{i}_{tab}_{args.width}{'_dark' if args.dark else ''}.png"
            page.screenshot(path=str(path), full_page=True)
            height = page.evaluate("document.documentElement.scrollHeight")
            overflow = page.evaluate("document.documentElement.scrollWidth") > args.width
            print(f"{tab}: 高 {height} 像素{'，出现横向滚动条' if overflow else ''} → {path}")
        if args.dark:
            page.get_by_label("切换界面主题").click()  # 主题存在浏览器里，截完切回来
        browser.close()
    if errors:
        print("控制台报错：")
        for line in errors[:40]:
            print("  " + line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
