import hashlib
from pathlib import Path

import trafilatura
from django.conf import settings
from twisted.internet.threads import deferToThread

from admissions.models import CharterCoverage, College, SourceDocument


class ChsiCharterPipeline:
    def open_spider(self, spider):
        self.source = spider.crawler.settings.get("DJANGO_SOURCE")

    def process_item(self, item, spider):
        return deferToThread(self._process_item_sync, item)

    def _process_item_sync(self, item):
        row = self._coverage_row(item)
        if not item.has_info:
            row.status = CharterCoverage.Status.NO_INFO
        elif item.error_message:
            row.status = CharterCoverage.Status.FAILED
            row.error_message = item.error_message
        elif item.html:
            row.source_document = self._save_document(item)
            row.status = CharterCoverage.Status.FETCHED
            row.error_message = ""
        row.charter_url = item.charter_url
        row.charter_title = item.charter_title
        row.save()
        return item

    def _coverage_row(self, item):
        detail_url = item.detail_url
        row, _ = CharterCoverage.objects.update_or_create(
            source=self.source,
            year=item.year,
            school_id=item.school_id,
            defaults={
                "school_name": item.school_name,
                "province": item.province,
                "authority": item.authority,
                "tags": item.tags,
                "list_page": item.list_page,
                "detail_url": detail_url,
            },
        )
        College.objects.update_or_create(name=item.school_name, code="", defaults={"province": item.province, "authority": item.authority})
        return row

    def _save_document(self, item):
        digest = hashlib.sha256(item.html).hexdigest()
        existing = SourceDocument.objects.filter(source=self.source, url=item.charter_url, sha256=digest).first()
        if existing:
            return existing
        path = Path("raw") / "charter" / f"chsi_{item.school_id}_{digest[:16]}.html"
        absolute_path = Path(settings.DATA_DIR) / path
        absolute_path.parent.mkdir(parents=True, exist_ok=True)
        absolute_path.write_bytes(item.html)
        return SourceDocument.objects.create(
            source=self.source,
            title=item.charter_title or f"{item.school_name}招生章程",
            url=item.charter_url,
            sha256=digest,
            content_type="text/html",
            storage_path=str(path),
            status=SourceDocument.Status.FETCHED,
            metadata=self._metadata(item, digest),
        )

    def _metadata(self, item, digest):
        text = trafilatura.extract(item.html, output_format="txt") or ""
        return {
            "school_id": item.school_id,
            "school_name": item.school_name,
            "status_code": item.status_code,
            "sha256": digest,
            "text_chars": len(text),
            "extractor": "trafilatura",
        }
