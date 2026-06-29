import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from admissions.models import Major, MajorCategory, Source, SourceDocument
from admissions.services.collector import fetch_url_document
from admissions.services.document_utils import document_storage_path


CATALOG_URL = "https://www.moe.gov.cn/srcsite/A08/moe_1034/s4930/202504/W020250422312780837078.pdf"


@dataclass(frozen=True)
class MajorCatalogRow:
    code: str
    name: str
    discipline: str
    category_code: str
    category: str
    notes: str = ""


def sync_undergraduate_major_catalog():
    source = _source()
    document, _ = fetch_url_document(source, source.url, title="教育部普通高等学校本科专业目录（2025年）")
    rows = parse_undergraduate_major_catalog_text(_pdf_text(document))
    result = save_major_catalog_rows(rows)
    document.status = SourceDocument.Status.PARSED
    metadata = dict(document.metadata)
    metadata["major_catalog_parse"] = {"status": "success", "rows": len(rows), "parser": "moe_undergraduate_2025_pdf_v1"}
    document.metadata = metadata
    document.save(update_fields=["status", "metadata", "updated_at"])
    return {**result, "parsed": len(rows), "document_id": document.id}


def parse_undergraduate_major_catalog_text(text):
    rows = []
    discipline = ""
    category_code = ""
    category = ""
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        discipline_match = re.match(r"^\d{2}\s+学科门类：(.+)$", line)
        if discipline_match:
            discipline = discipline_match.group(1).strip()
            category_code = ""
            category = ""
            continue
        category_match = re.match(r"^(\d{4})\s+(.+类)$", line)
        if category_match:
            category_code = category_match.group(1).strip()
            category = category_match.group(2).strip()
            continue
        major_match = re.match(r"^(\d{6}[A-Z]*)\s+(.+)$", line)
        if major_match and discipline and category:
            code, name_text = major_match.groups()
            name, notes = _split_notes(name_text)
            rows.append(MajorCatalogRow(code=code, name=name, discipline=discipline, category_code=category_code, category=category, notes=notes))
    return rows


def save_major_catalog_rows(rows):
    created = 0
    updated = 0
    category_rows = {}
    for row in rows:
        category_rows[(row.category_code, row.category)] = row.discipline
        _, was_created = Major.objects.update_or_create(
            code=row.code,
            defaults={
                "name": row.name,
                "education_level": Major.EducationLevel.UNDERGRADUATE,
                "discipline": row.discipline,
                "category": row.category,
                "notes": row.notes,
            },
        )
        created += int(was_created)
        updated += int(not was_created)
    categories = _save_major_categories(category_rows)
    return {"created": created, "updated": updated, "categories_created": categories["created"], "categories_updated": categories["updated"]}


def _save_major_categories(category_rows):
    created = updated = 0
    for (code, name), discipline in category_rows.items():
        if not code or not name:
            continue
        _, was_created = MajorCategory.objects.update_or_create(
            code=code,
            defaults={"name": name, "education_level": Major.EducationLevel.UNDERGRADUATE, "discipline": discipline},
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated}


def _source():
    source, _ = Source.objects.update_or_create(
        url=CATALOG_URL,
        defaults={
            "title": "教育部普通高等学校本科专业目录（2025年）",
            "source_type": Source.SourceType.MAJOR_CATALOG,
            "publisher": "教育部",
            "parser_key": "moe_undergraduate_major_catalog_2025",
            "interval_hours": 24 * 30,
            "request_timeout_seconds": 30,
            "retry_times": 3,
            "concurrent_requests": 1,
            "enabled": True,
            "notes": "普通本科国家专业目录基础库。",
        },
    )
    return source


def _pdf_text(document):
    pdf_path = document_storage_path(document)
    return subprocess.check_output(["pdftotext", "-layout", str(pdf_path), "-"], text=True, timeout=120)


def _split_notes(text):
    match = re.match(r"^(.+?)（注：(.+)）$", text)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return text.strip(), ""
