import hashlib
from pathlib import Path

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from admissions.models import CrawlRun, Source, SourceDocument

from .document_utils import build_storage_path, document_title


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
    return fetch_url_document(source, source.url)


@transaction.atomic
def fetch_url_document(source, url, title=None, metadata=None):
    response = requests.get(url, timeout=source.request_timeout_seconds, headers={"User-Agent": "gaokao-admissions-bot/0.1"})
    response.raise_for_status()
    content = response.content
    digest = hashlib.sha256(content).hexdigest()
    existing = SourceDocument.objects.filter(source=source, url=url, sha256=digest).first()
    if existing:
        return existing, False

    fetched_at = timezone.now()
    relative_path = build_storage_path(source, url, digest, response.headers.get("content-type", ""))
    absolute_path = Path(settings.DATA_DIR) / relative_path
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(content)

    document = SourceDocument.objects.create(
        source=source,
        title=title or document_title(source, content, response.headers.get("content-type", "")),
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        content_type=response.headers.get("content-type", "")[:120],
        storage_path=str(relative_path),
        status=SourceDocument.Status.FETCHED,
        metadata={"status_code": response.status_code, "bytes": len(content), **(metadata or {})},
    )
    return document, True
