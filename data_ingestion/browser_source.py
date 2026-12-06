"""归档本次浏览器实际下载的公开原文。"""
from datetime import date
import hashlib
import io
import json
import os
from pathlib import Path
import re
import zipfile
from .core import ROOT, encode, project_path, public_url

RECEIPT_FIELDS = {"id", "entity_id", "search_url", "page_url", "document_url", "format", "published_date", "publication_precision", "verification_notes"}
SEC_COMPANYFACTS_URL = re.compile(r"^https://data\.sec\.gov/api/xbrl/companyfacts/CIK(\d{10})\.json$")


def _source_hosts(*names):
    config = json.loads((ROOT / "data/ingestion-sources.json").read_text(encoding="utf-8"))
    return [host for name in names for host in config["sources"][name]["hosts"]]


def _check_receipt(receipt, hosts):
    """来源登记必须字段齐全、页面与文件链接在白名单域名内、发布日期只记已核对的日期。"""
    if not isinstance(receipt, dict) or set(receipt) != RECEIPT_FIELDS or not receipt["verification_notes"]:
        raise ValueError("浏览器来源登记字段或核对说明不完整")
    public_url(receipt["page_url"], hosts)
    public_url(receipt["document_url"], hosts)
    if receipt["publication_precision"] not in ("date", "unknown"):
        raise ValueError("本版发布时间只登记已核对日期或未知，不臆造精确时刻")
    if (receipt["publication_precision"] == "unknown") != (receipt["published_date"] is None):
        raise ValueError("发布日期与精度不一致")
    if receipt["published_date"] is not None:
        date.fromisoformat(receipt["published_date"])


def _read_download(download):
    """只读本次浏览器返回的那一个文件，不扫描所在目录。"""
    path = Path(download)
    if not path.is_file():
        raise ValueError("浏览器返回的下载文件不存在")
    raw = path.read_bytes()
    if len(raw) > 100 * 1024 * 1024:
        raise ValueError("原文超过 100 MiB")
    return raw


def _write_receipt(result, receipts_dir):
    target = project_path(receipts_dir)
    target.mkdir(parents=True, exist_ok=True)
    output = target / (hashlib.sha256(encode(result)).hexdigest() + ".json")
    output.write_bytes(encode(result) + b"\n")
    return output.relative_to(ROOT).as_posix()


def import_document(download, receipt, archive):
    """输入路径须由当次浏览器下载返回；来源身份依靠审核过的 receipt 记录。"""
    _check_receipt(receipt, _source_hosts("issuer_ir", "tdnet"))
    raw = _read_download(download)
    if receipt["format"] == "zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members = z.namelist()
        if not members:
            raise ValueError("ZIP 无原始文件")
    elif receipt["format"] == "pdf":
        if not raw.startswith(b"%PDF"):
            raise ValueError("下载不是 PDF")
        members = []
    else:
        raise ValueError("当前浏览器下载导入支持 PDF/ZIP")
    identity = hashlib.sha256(encode([receipt["id"], receipt["document_url"], hashlib.sha256(raw).hexdigest()])).hexdigest()
    artifact = archive.save("ai_browser", identity, raw, {
        "origin_url": receipt["document_url"], "source_kind": "primary", "dataset_kind": "financial",
        "published_at": None, "quality_status": "unreviewed",
        "raw_transport": "browser_download", "browser_receipt": receipt})
    result = {"schema_version": "1.0.0", "id": receipt["id"], "status": "archived",
              "artifact": artifact, "zip_members": members,
              "quality_notes": ["官方页面及文件链接由 AI 浏览器核对，原文已归档", "发布日期精度保留为日期；精确可得时刻未知，使用本项目观察时刻", "原始 XBRL/PDF 尚未转换为经财务口径审核的指标事实"]}
    return {"status": "archived", "source_path": artifact["source_path"], "sha256": artifact["sha256"],
            "receipt_path": _write_receipt(result, "data/browser-search/receipts"), "zip_member_count": len(members)}


def latest_filed(companyfacts):
    """SEC companyfacts 里所有科目条目的最晚提交日（YYYY-MM-DD），用来判断底账新旧。"""
    return max((str(item.get("filed") or "") for ns in (companyfacts.get("facts") or {}).values()
                for tag in ns.values() for unit in (tag.get("units") or {}).values() for item in unit), default="")


def import_sec_companyfacts(download, receipt, archive, filings_dir="data/official_filings/sec",
                            receipts_dir="data/browser-search/receipts"):
    """导入浏览器下载的 SEC 官方 companyfacts JSON，并更新估值读取的底账文件 CIK##########.json。

    - 只接受 data.sec.gov companyfacts 链接，内容里的 CIK 必须与链接一致；
    - 新底账的最晚提交日不得早于本地现有底账（不倒退）；
    - 原文按内容哈希只追加归档；被替换的旧底账先完整归档留存，再原子替换，可随时找回。
    """
    _check_receipt(receipt, _source_hosts("sec"))
    match = SEC_COMPANYFACTS_URL.match(receipt["document_url"])
    if receipt["format"] != "json" or not match:
        raise ValueError("SEC 底账只接受 data.sec.gov companyfacts JSON 链接")
    cik = match.group(1)
    raw = _read_download(download)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError("下载内容不是 JSON") from exc
    if not isinstance(data, dict) or str(data.get("cik", "")).zfill(10) != cik or not data.get("facts"):
        raise ValueError("下载内容与登记的 CIK 不符或缺少财务科目")
    new_latest = latest_filed(data)
    target = project_path(f"{filings_dir}/CIK{cik}.json")
    previous = None
    if target.is_file():
        old_raw = target.read_bytes()
        old_latest = latest_filed(json.loads(old_raw))
        if new_latest < old_latest:
            raise ValueError(f"下载的底账（最晚提交 {new_latest}）比本地（{old_latest}）旧，拒绝替换")
        previous = archive.save("superseded_sec_companyfacts", hashlib.sha256(old_raw).hexdigest(), old_raw, {
            "origin_url": receipt["document_url"], "source_kind": "primary", "dataset_kind": "financial",
            "published_at": None, "quality_status": "superseded", "latest_filed": old_latest,
            "replaced_by_receipt": receipt["id"]})
    identity = hashlib.sha256(encode([receipt["id"], receipt["document_url"], hashlib.sha256(raw).hexdigest()])).hexdigest()
    artifact = archive.save("ai_browser", identity, raw, {
        "origin_url": receipt["document_url"], "source_kind": "primary", "dataset_kind": "financial",
        "published_at": None, "quality_status": "unreviewed", "latest_filed": new_latest,
        "raw_transport": "browser_download", "browser_receipt": receipt})
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(target.name + ".importing")
    staging.write_bytes(raw)
    os.replace(staging, target)
    result = {"schema_version": "1.0.0", "id": receipt["id"], "status": "installed", "artifact": artifact,
              "installed_path": target.relative_to(ROOT).as_posix(), "latest_filed": new_latest,
              "superseded": previous,
              "quality_notes": ["SEC 官方 companyfacts 由 AI 浏览器下载，原文已归档", "被替换的旧底账已归档留存",
                                "三表平账与口径校验在估值读取时执行"]}
    return {"status": "installed", "cik": cik, "latest_filed": new_latest,
            "previous_latest_filed": (previous or {}).get("latest_filed"),
            "installed_path": result["installed_path"], "receipt_path": _write_receipt(result, receipts_dir)}
