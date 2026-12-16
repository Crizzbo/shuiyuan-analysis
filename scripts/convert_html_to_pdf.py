"""HTML 研报与深度档案批量转 PDF 工具 (使用 Edge Headless Print to PDF)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.env_discovery import get_edge_executable

EDGE_EXE = get_edge_executable() or "msedge.exe"
RENDER_TIMEOUT_SECONDS = 60  # 从启动浏览器到 PDF 写完整的总时限
POLL_SECONDS = 0.2


def is_complete_pdf(content: bytes) -> bool:
    """有文件头、有结尾标记、体积合理才算写完整；打印到一半的文件没有结尾标记。"""
    return len(content) > 1000 and content.startswith(b"%PDF-") and content.rstrip().endswith(b"%%EOF")


def _publish(scratch: Path, target: Path) -> bool:
    """本次输出已写完整就替换正式文件；还没写完或仍被浏览器占用时返回 False。"""
    try:
        if not is_complete_pdf(scratch.read_bytes()):
            return False
        scratch.replace(target)
    except (FileNotFoundError, PermissionError):
        return False
    return True


def convert_html_to_pdf(html_path: Path, pdf_path: Path, browser_path: Optional[str] = None) -> bool:
    """用无头浏览器把网页打印成 PDF，写完整后才替换正式文件；失败时保留上一份成品。

    浏览器的启动进程可能立刻返回成功，由另一个进程继续打印，所以以文件写完整为准，不以进程退出为准。
    """
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + RENDER_TIMEOUT_SECONDS
    with TemporaryDirectory(dir=pdf_path.parent, ignore_cleanup_errors=True) as tmp:
        scratch = Path(tmp) / pdf_path.name
        cmd = [
            browser_path or EDGE_EXE,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--run-all-compositor-stages-before-draw",
            "--no-pdf-header-footer",
            f"--print-to-pdf={scratch.resolve()}",
            str(html_path.resolve()),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=RENDER_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode != 0:
            return False
        while not _publish(scratch, pdf_path):
            if time.monotonic() >= deadline:
                return False
            time.sleep(POLL_SECONDS)
    return True


def batch_convert_directory(src_dir: Path, dst_dir: Path, max_workers: int = 4) -> int:
    """批量将目录下所有 HTML 文件转为同名 PDF。"""
    html_files = list(src_dir.rglob("*.html"))
    if not html_files:
        return 0

    print(f"[批量转换] 正在批量转换 {len(html_files)} 个 HTML 研报为 PDF: {src_dir.name} -> {dst_dir.name}")
    success_count = 0

    def task(html_f: Path):
        rel = html_f.relative_to(src_dir)
        pdf_f = dst_dir / rel.with_suffix(".pdf")
        ok = convert_html_to_pdf(html_f, pdf_f)
        return ok, html_f.name

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for ok, name in executor.map(task, html_files):
            if ok:
                success_count += 1
            else:
                print(f"  [失败] 转换失败: {name}")

    print(f"[完成] 转换完成: {success_count}/{len(html_files)} 份 PDF 成功生成！")
    return success_count


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python convert_html_to_pdf.py <src_html_dir> <dst_pdf_dir>")
        sys.exit(1)
    batch_convert_directory(Path(sys.argv[1]), Path(sys.argv[2]))
