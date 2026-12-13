"""使用首期目标清单、本地成果哈希与上传回执对账扩展资产池。"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]


def read_json(relative):
    path = Path(relative)
    resolved = (ROOT / path).resolve()
    if path.is_absolute() or ":" in str(relative) or "\\" in str(relative) or not resolved.is_relative_to(ROOT):
        raise ValueError("交付凭证必须指向项目内相对路径")
    return json.loads(resolved.read_text(encoding="utf-8"))


def verify_phase1():
    """首期必须逐目标对账。旧版仅含文件名的 Drive 清单不能用于放行。"""
    manifest = "data/universe/phase1_567_delivery_targets.json"
    if not (ROOT / manifest).is_file():
        raise ValueError("缺少冻结的首期 567 家目标与交付证据清单")
    targets = read_json(manifest)["targets"]
    identities = {(row["market"], row["ticker"]) for row in targets}
    if len(targets) != 567 or len(identities) != 567:
        raise ValueError("首期清单须包含 567 个唯一的市场与标的组合")
    validator = jsonschema.Draft7Validator(read_json("schemas/deep_dossier.schema.json"))
    cloud_ids = set()
    bad = []
    for row in targets:
        market, ticker = row["market"], row["ticker"]
        try:
            dossier = read_json(row["dossier_path"])
            receipt = read_json(row["receipt_path"])
            pdf = ROOT / "reports" / "dossiers_dist" / market / receipt["file_name"]
            overview = dossier["overview"]
            if (
                market not in ("US", "JP") or (overview["market"], overview["ticker"]) != (market, ticker)
                or (receipt["market"], receipt["ticker"]) != (market, ticker)
                or not validator.is_valid(dossier) or not dossier.get("evidence_manifest")
                or receipt.get("status") != "UPLOADED"
                or not re.fullmatch(r"[A-Za-z0-9_-]+", receipt.get("cloud_id") or "")
                or receipt["cloud_id"] in cloud_ids
                or not pdf.resolve().is_relative_to((ROOT / "reports" / "dossiers_dist" / market).resolve())
                or sha256(pdf.read_bytes()).hexdigest() != receipt.get("pdf_sha256")
                or sha256(json.dumps(dossier, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
                != receipt.get("input_sha256")
            ):
                bad.append(f"{market}:{ticker}")
            else:
                cloud_ids.add(receipt["cloud_id"])
        except (KeyError, OSError, TypeError, ValueError):
            bad.append(f"{market}:{ticker}")
    if bad:
        raise ValueError(f"首期 {len(bad)} 项证据或回执未通过，包括 {', '.join(bad[:8])}")
    return len(cloud_ids)


def main():
    phase1_count = verify_phase1()
    universe = read_json("data/universe/phase2_expansion_universe.json")
    targets = {row["ticker"] for category in universe.get("categories", {}).values()
               for row in category.get("assets", [])}
    receipt_dir = ROOT / "data" / "audits" / "unified_batch_receipts"
    receipts = {}
    for path in sorted(receipt_dir.glob("phase2_*-*.json")):
        row = read_json(path.relative_to(ROOT).as_posix())
        if (row.get("ticker") in targets and row.get("status") == "UPLOADED"
                and row.get("cloud_id") and row.get("pdf_size_bytes", 0) > 0
                and re.fullmatch(r"[0-9a-f]{64}", row.get("pdf_sha256") or "")):
            receipts[row["ticker"]] = row
    if not targets or targets != receipts.keys():
        raise ValueError(f"扩展尚未完成，已确认 {len(receipts)} / {len(targets)}")
    result = {"status": "COMPLETED", "phase1_verified": phase1_count, "assets": receipts}
    digest = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    output = receipt_dir / f"phase2_expansion_verified_{digest}.json"
    if not output.exists():
        with output.open("x", encoding="utf-8") as stream:
            json.dump({**result, "verified_at": datetime.now(timezone.utc).isoformat()}, stream, ensure_ascii=False, indent=2)
    print(f"扩展对账完成，证据回执 {output.relative_to(ROOT)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
