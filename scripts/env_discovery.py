r"""系统环境与外部工具动态发现工具库 (Environment & Executable Discovery).

消除硬编码绝对路径 (如 C:\Users\shared_user\... 与 C:\Program Files...)，
提供鲁棒的自适应探测逻辑与降级机制：
1. 优先读取环境变量 (GDRIVE_EXECUTABLE, EDGE_EXECUTABLE)；
2. 自动搜索用户目录下的 Antigravity 插件目录；
3. 搜索系统 PATH 与 Windows 常见安装目录；
4. 统一命令安全执行包装器 (带编码容错与超时保护)。
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import List, Optional, Tuple


def get_gdrive_executable() -> Optional[str]:
    """动态探测 gdrive CLI 可执行文件路径。"""
    # 1. 显式环境变量覆盖 (支持 GDRIVE_EXECUTABLE 与 GDRIVE_EXE)
    env_path = os.getenv("GDRIVE_EXECUTABLE") or os.getenv("GDRIVE_EXE")
    if env_path and Path(env_path).is_file():
        return str(Path(env_path).resolve())

    # 2. 探测当前用户 Antigravity gdrive 插件路径
    home = Path.home()
    plugin_bin_dir = home / ".gemini" / "antigravity" / "plugin_data" / "gdrive" / "bin"
    if plugin_bin_dir.is_dir():
        candidates = list(plugin_bin_dir.glob("gdrive*.exe"))
        if candidates:
            # 选最新修改的
            candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return str(candidates[0].resolve())

    # 3. 探测系统 PATH
    which_path = shutil.which("gdrive")
    if which_path:
        return str(Path(which_path).resolve())

    return None


def get_edge_executable() -> Optional[str]:
    """动态探测 Microsoft Edge 或兼容 Chromium 浏览器路径以渲染 PDF。"""
    # 1. 显式环境变量覆盖 (支持 EDGE_EXECUTABLE 与 EDGE_EXE)
    env_path = os.getenv("EDGE_EXECUTABLE") or os.getenv("EDGE_EXE")
    if env_path and Path(env_path).is_file():
        return str(Path(env_path).resolve())

    # 2. 常见 Windows 安装位置
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c.resolve())

    # 3. 探测系统 PATH
    for name in ("msedge", "chrome", "chromium"):
        which_path = shutil.which(name)
        if which_path:
            return str(Path(which_path).resolve())

    return None


def get_python_executable() -> str:
    """动态探测优先使用项目内部 .venv 的 Python 解释器，避免外部环境 ABI 损坏。"""
    # 1. 显式环境变量覆盖
    env_py = os.getenv("PYTHON_EXECUTABLE")
    if env_py and Path(env_py).is_file():
        return str(Path(env_py).resolve())

    # 2. 优先项目根目录下的 .venv 虚拟环境
    root = Path(__file__).resolve().parents[1]
    venv_win = root / ".venv" / "Scripts" / "python.exe"
    if venv_win.is_file():
        return str(venv_win.resolve())
    venv_posix = root / ".venv" / "bin" / "python"
    if venv_posix.is_file():
        return str(venv_posix.resolve())

    # 3. 降级为当前 sys.executable
    import sys
    return sys.executable


def run_cmd(args: List[str], timeout: int = 120) -> subprocess.CompletedProcess:
    """跨平台统一命令执行包装，提供 UTF-8 编码与 replace 容错，自动重定向 python 到项目内部解释器。"""
    final_args = list(args)
    if final_args and final_args[0] in ("python", "python3"):
        final_args[0] = get_python_executable()

    return subprocess.run(
        final_args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


# 各上传脚本里未配置的云盘目标目录统一写成这个占位符；向它上传必然失败，直接按“未配置”处理
PLACEHOLDER_CLOUD_TARGET = "CONFIGURE_YOUR_OWN_CLOUD_TARGET"


def resolve_cloud_id(upload_stdout: str) -> Optional[str]:
    """从上传命令输出里取云盘文件编号；取不到就返回 None，不编造占位编号。"""
    m = re.search(r"\(ID:\s*([A-Za-z0-9_-]+)\)", upload_stdout) or re.search(r'"id":\s*"([A-Za-z0-9_-]+)"', upload_stdout)
    return m.group(1) if m else None


def upload_to_drive(
    executable: Optional[str],
    parent_id: Optional[str],
    path: Path,
    mime_type: Optional[str] = None,
    timeout: int = 120,
) -> Tuple[Optional[str], str]:
    """把一个文件传到云盘目录，只采信实际上传回执，返回（云盘文件编号, 说明）。

    没有上传程序、目标目录未配置或是占位符、命令失败或超时、输出里没有文件编号，一律返回（None, 原因），
    调用方据此记为“未上传”，不得写“同步成功”。超时后远端是否已有文件需由操作方核对。
    """
    if not executable:
        return None, "未上传：本机没有找到云盘上传程序"
    if not parent_id or parent_id == PLACEHOLDER_CLOUD_TARGET:
        return None, "未上传：云盘目标目录未配置"
    args = [executable, "mutate", "upload", "--parent", parent_id, "--json", str(Path(path).resolve())]
    if mime_type:
        args[5:5] = ["--mime-type", mime_type]
    try:
        result = run_cmd(args, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"未上传：上传命令 {timeout} 秒未结束，远端是否已有文件需核对"
    except OSError as exc:
        return None, f"未上传：上传程序无法启动（{exc}）"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[:200] or "无输出"
        return None, f"未上传：上传命令失败（退出码 {result.returncode}：{detail}）"
    cloud_id = resolve_cloud_id(result.stdout)
    if not cloud_id:
        return None, "未上传：上传命令没有返回云盘文件编号，不能算上传成功"
    return cloud_id, f"已上传，云盘文件编号 {cloud_id}"


def get_cat_reference_root() -> Optional[Path]:
    """动态探测外部授权参考资料目录（消除硬编码开发机绝对路径）。"""
    # 1. 显式环境变量覆盖
    env_dir = os.getenv("CAT_REFERENCE_DIR")
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir).resolve()

    # 2. 当前用户与常用桌面探测
    desktop_candidates = [
        Path.home() / "Desktop" / "猫哥的股票交易指南",
        Path("C:/Users/shared_user/Desktop/猫哥的股票交易指南"),
    ]
    for candidate in desktop_candidates:
        if candidate.is_dir():
            return candidate.resolve()

    return None


def get_data_max_root() -> Path:
    """动态探测 data_max 历史回测数据根目录（消除硬编码路径）。"""
    root = Path(__file__).resolve().parents[1]
    # 1. 环境变量
    env_dir = os.getenv("DATA_MAX_DIR")
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir).resolve()

    # 2. 项目内默认目录
    local_data_max = root / "data_max"
    if (local_data_max / "normalized" / "us").exists() and any((local_data_max / "normalized" / "us").glob("*_bars.json")):
        return local_data_max.resolve()

    # 3. 常见备用回测数据目录
    candidates = [
        Path.home() / "Desktop" / "金融测试" / "data_max",
        Path("C:/Users/zhibo/Desktop/金融测试/data_max"),
    ]
    for c in candidates:
        if c.is_dir() and (c / "normalized" / "us").exists():
            return c.resolve()

    return local_data_max.resolve()

