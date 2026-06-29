import hashlib
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from admissions.models import CrawlRun, Source, SourceDocument


DEFAULT_TIMEOUT = 30


def collect_due_sources(limit=None):
    now = timezone.now()
    queryset = Source.objects.filter(enabled=True).order_by("next_check_at", "id")
    queryset = queryset.filter(next_check_at__isnull=True) | queryset.filter(next_check_at__lte=now)
    sources = queryset[:limit] if limit else queryset
    return [collect_source(source) for source in sources]


def collect_source(source):
    started_at = timezone.now()
    run = CrawlRun.objects.create(source=source, started_at=started_at)
    try:
        document, created = fetch_source_document(source)
        run.status = CrawlRun.Status.SUCCESS
        run.documents_found = 1
        run.documents_created = int(created)
        run.log_text = f"Saved {document.title} ({document.sha256})"
        source.last_status = "success"
        source.last_error = ""
    except Exception as exc:
        run.status = CrawlRun.Status.FAILED
        run.error_message = str(exc)
        source.last_status = "failed"
        source.last_error = str(exc)
    finally:
        finished_at = timezone.now()
        run.finished_at = finished_at
        run.save()
        source.last_checked_at = finished_at
        source.next_check_at = finished_at + timezone.timedelta(hours=source.interval_hours)
        source.save(update_fields=["last_checked_at", "next_check_at", "last_status", "last_error"])
    return run


@transaction.atomic
def fetch_source_document(source):
    response = requests.get(source.url, timeout=DEFAULT_TIMEOUT, headers={"User-Agent": "gaokao-admissions-bot/0.1"})
    response.raise_for_status()
    content = response.content
    digest = hashlib.sha256(content).hexdigest()
    existing = SourceDocument.objects.filter(source=source, sha256=digest).first()
    if existing:
        return existing, False

    fetched_at = timezone.now()
    relative_path = _build_storage_path(source, digest, response.headers.get("content-type", ""))
    absolute_path = Path(settings.DATA_DIR) / relative_path
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(content)

    document = SourceDocument.objects.create(
        source=source,
        title=_document_title(source, content, response.headers.get("content-type", "")),
        url=source.url,
        fetched_at=fetched_at,
        sha256=digest,
        content_type=response.headers.get("content-type", "")[:120],
        storage_path=str(relative_path),
        status=SourceDocument.Status.FETCHED,
        metadata={"status_code": response.status_code, "bytes": len(content)},
    )
    return document, True


def _build_storage_path(source, digest, content_type):
    parsed = urlparse(source.url)
    suffix = Path(parsed.path).suffix
    if not suffix:
        suffix = ".html" if "html" in content_type else ".bin"
    return Path("raw") / source.source_type / f"{source.id}_{digest[:16]}{suffix}"


def _document_title(source, content, content_type):
    if "html" not in content_type:
        return source.title
    text = content[:20000].decode("utf-8", errors="ignore")
    match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return source.title
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    return title or source.title
