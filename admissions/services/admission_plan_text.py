import re
import subprocess
from pathlib import Path

from django.conf import settings

from admissions.models import Source, SourceDocument
from admissions.services.document_utils import document_storage_path


def extract_admission_plan_documents(source_id=None, limit=None, force=False):
    rows = SourceDocument.objects.filter(source__source_type=Source.SourceType.ADMISSION_PLAN).select_related("source").order_by("id")
    if source_id:
        rows = rows.filter(source_id=source_id)
    if not force:
        rows = [row for row in rows if row.metadata.get("admission_plan_text", {}).get("status") not in {"success", "low_quality"}]
    elif limit:
        rows = list(rows[:limit])
    else:
        rows = list(rows)
    if limit and not force:
        rows = rows[:limit]

    results = []
    for document in rows:
        results.append(extract_admission_plan_text(document, force=force))
    return {"processed": len(results), "results": results}


def extract_admission_plan_text(document, force=False):
    existing = document.metadata.get("admission_plan_text", {})
    if existing.get("status") in {"success", "low_quality"} and not force:
        return {"document_id": document.id, "status": "skipped", **existing}

    source_path = document_storage_path(document)
    if not source_path or not source_path.exists():
        return _save_metadata(document, {"status": "missing", "error": "本地 PDF 不存在"})

    text_path = _text_path(document)
    text_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["pdftotext", "-layout", str(source_path), str(text_path)], check=True, capture_output=True, text=True, timeout=300)
        text = text_path.read_text(encoding="utf-8", errors="replace")
        cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        status = "success" if cjk_chars >= 1000 else "low_quality"
        metadata = {
            "status": status,
            "text_path": str(text_path.relative_to(settings.DATA_DIR)),
            "text_chars": len(text),
            "cjk_chars": cjk_chars,
            "pages": pdf_pages(source_path),
            "extractor": "pdftotext -layout",
        }
        return _save_metadata(document, metadata)
    except Exception as exc:
        return _save_metadata(document, {"status": "failed", "error": str(exc), "text_path": str(text_path.relative_to(settings.DATA_DIR))})


def pdf_pages(path):
    try:
        result = subprocess.run(["pdfinfo", str(path)], check=True, capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    match = re.search(r"^Pages:\s+(\d+)", result.stdout, flags=re.MULTILINE)
    return int(match.group(1)) if match else None


def _save_metadata(document, plan_text_metadata):
    metadata = dict(document.metadata)
    metadata["admission_plan_text"] = plan_text_metadata
    document.metadata = metadata
    if plan_text_metadata["status"] == "success":
        document.status = SourceDocument.Status.PARSED
        document.error_message = ""
    elif plan_text_metadata["status"] in {"failed", "missing"}:
        document.error_message = plan_text_metadata.get("error", "")
    document.save(update_fields=["metadata", "status", "error_message", "updated_at"])
    return {"document_id": document.id, **plan_text_metadata}


def _text_path(document):
    stem = Path(document.storage_path).stem or f"document_{document.id}"
    return Path(settings.DATA_DIR) / "extracted" / "admission_plan" / f"{document.id}_{stem}.txt"
