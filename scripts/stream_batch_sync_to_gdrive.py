"""旧流式交付入口转交统一档案管线，按产物哈希和上传回执恢复。"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_batch_dossier_pipeline import main


if __name__ == "__main__":
    raise SystemExit(main())
