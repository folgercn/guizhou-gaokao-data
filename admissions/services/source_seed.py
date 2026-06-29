from admissions.models import Source

from .source_seed_data import OFFICIAL_SOURCE_SEEDS


def seed_sources():
    created = 0
    updated = 0
    for item in OFFICIAL_SOURCE_SEEDS:
        _, was_created = Source.objects.update_or_create(url=item.url, defaults=_defaults(item))
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "total": len(OFFICIAL_SOURCE_SEEDS)}


def _defaults(item):
    return {
        "title": item.title,
        "source_type": item.source_type,
        "publisher": item.publisher,
        "parser_key": item.parser_key,
        "interval_hours": item.interval_hours,
        "request_timeout_seconds": item.request_timeout_seconds,
        "retry_times": item.retry_times,
        "concurrent_requests": item.concurrent_requests,
        "download_delay_seconds": item.download_delay_seconds,
        "enabled": True,
        "notes": item.notes,
    }
