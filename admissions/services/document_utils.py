import re
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings


def build_storage_path(source, url, digest, content_type):
    parsed = urlparse(url)
    suffix = Path(parsed.path).suffix
    if not suffix:
        suffix = ".html" if "html" in content_type else ".bin"
    return Path("raw") / source.source_type / f"{source.id}_{digest[:16]}{suffix}"


def document_title(source, content, content_type):
    if "html" not in content_type:
        return source.title
    text = content[:20000].decode("utf-8", errors="ignore")
    match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return source.title
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    return title or source.title


def document_preview(document, max_chars=300000):
    path = document_storage_path(document)
    if not path or not path.exists():
        return {"kind": "missing", "text": "", "path": str(path) if path else ""}
    file_size = path.stat().st_size
    content_type = document.content_type.lower()
    if "pdf" in content_type or path.suffix.lower() == ".pdf":
        preview = _pdf_preview(path, max_chars)
        preview["file_size"] = file_size
        return preview
    if "html" in content_type or path.suffix.lower() in {".html", ".htm"}:
        raw = path.read_bytes()
        raw_text = raw.decode("utf-8", errors="replace")
        return {
            "kind": "html",
            "text": _html_text(raw, max_chars),
            "raw": raw_text[:max_chars],
            "raw_truncated": len(raw_text) > max_chars,
            "file_size": file_size,
            "path": str(path),
        }
    raw = path.read_bytes()
    return {
        "kind": "text",
        "text": raw[:max_chars].decode("utf-8", errors="replace"),
        "text_truncated": len(raw) > max_chars,
        "file_size": file_size,
        "path": str(path),
    }


def document_storage_path(document):
    return _safe_storage_path(document.storage_path)


def _safe_storage_path(storage_path):
    if not storage_path:
        return None
    base = Path(settings.DATA_DIR).resolve()
    path = (base / storage_path).resolve()
    if base not in path.parents and path != base:
        return None
    return path


def _html_text(raw, max_chars):
    text = raw[: max_chars * 4].decode("utf-8", errors="ignore")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars]


def _pdf_preview(path, max_chars):
    extracted = _extracted_text_preview(path, max_chars)
    if extracted:
        return extracted
    try:
        from pypdf import PdfReader

        reader = PdfReader(path)
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:5])
        return {"kind": "pdf", "text": text[:max_chars], "pages": len(reader.pages), "path": str(path)}
    except Exception as exc:
        return {"kind": "pdf", "text": "", "error": str(exc), "path": str(path)}


def _extracted_text_preview(path, max_chars):
    try:
        from admissions.models import SourceDocument

        relative_path = path.relative_to(Path(settings.DATA_DIR).resolve())
        document = SourceDocument.objects.filter(storage_path=str(relative_path)).first()
    except Exception:
        return None
    if not document:
        return None
    text_path = document.metadata.get("admission_plan_text", {}).get("text_path")
    extracted_path = _safe_storage_path(text_path)
    if not extracted_path or not extracted_path.exists():
        return None
    text = extracted_path.read_text(encoding="utf-8", errors="replace")
    return {
        "kind": "pdf",
        "text": text[:max_chars],
        "text_truncated": len(text) > max_chars,
        "pages": document.metadata.get("admission_plan_text", {}).get("pages"),
        "path": str(path),
        "extracted_path": str(extracted_path),
    }
