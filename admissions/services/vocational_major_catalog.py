import re
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from admissions.models import Major, MajorCategory, Source, SourceDocument
from admissions.services.collector import fetch_url_document
from admissions.services.document_utils import document_storage_path


CATALOG_URL = "http://www.moe.gov.cn/s78/A07/zcs_ztzl/2017_zt06/17zt06_bznr/zhijiao/202601/P020260105414713053015.docx"
PAGE_URL = "http://www.moe.gov.cn/s78/A07/zcs_ztzl/2017_zt06/17zt06_bznr/zhijiao/"
DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


@dataclass(frozen=True)
class VocationalMajorCatalogRow:
    code: str
    name: str
    education_level: str
    discipline: str
    category_code: str
    category: str


def sync_vocational_major_catalog():
    source = _source()
    document, _ = fetch_url_document(source, source.url, title="教育部职业教育专业目录（2021年，2025年12月更新）")
    rows = parse_vocational_major_catalog_docx(document_storage_path(document).read_bytes())
    result = save_vocational_major_catalog_rows(rows)
    document.status = SourceDocument.Status.PARSED
    metadata = dict(document.metadata)
    metadata["vocational_major_catalog_parse"] = {
        "status": "success",
        "rows": len(rows),
        "parser": "moe_vocational_catalog_docx_v1",
        "page_url": PAGE_URL,
    }
    document.metadata = metadata
    document.save(update_fields=["status", "metadata", "updated_at"])
    return {**result, "parsed": len(rows), "document_id": document.id}


def parse_vocational_major_catalog_docx(content):
    rows = []
    section = ""
    for block_type, block in _iter_docx_body_blocks(content):
        if block_type == "p":
            text = _node_text(block)
            if text in _SECTION_LEVELS:
                section = text
            continue
        if block_type == "tbl" and section in _SECTION_LEVELS:
            rows.extend(_parse_catalog_table(block, _SECTION_LEVELS[section]))
    return rows


def save_vocational_major_catalog_rows(rows):
    created = updated = 0
    category_rows = {}
    for row in rows:
        category_rows[(row.category_code, row.category, row.education_level)] = row.discipline
        _, was_created = Major.objects.update_or_create(
            code=row.code,
            defaults={
                "name": row.name,
                "education_level": row.education_level,
                "discipline": row.discipline,
                "category": row.category,
            },
        )
        created += int(was_created)
        updated += int(not was_created)
    categories = _save_vocational_major_categories(category_rows)
    return {"created": created, "updated": updated, "categories_created": categories["created"], "categories_updated": categories["updated"]}


def _save_vocational_major_categories(category_rows):
    created = updated = 0
    for (code, name, education_level), discipline in category_rows.items():
        if not code or not name:
            continue
        _, was_created = MajorCategory.objects.update_or_create(
            code=code,
            defaults={"name": name, "education_level": education_level, "discipline": discipline},
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated}


def _source():
    source, _ = Source.objects.update_or_create(
        url=CATALOG_URL,
        defaults={
            "title": "教育部职业教育专业目录（2021年，2025年12月更新）",
            "source_type": Source.SourceType.MAJOR_CATALOG,
            "publisher": "教育部",
            "parser_key": "moe_vocational_major_catalog_2025",
            "interval_hours": 24 * 30,
            "request_timeout_seconds": 60,
            "retry_times": 3,
            "concurrent_requests": 1,
            "enabled": True,
            "notes": f"职业教育国家专业目录基础库，目录页：{PAGE_URL}",
        },
    )
    return source


def _iter_docx_body_blocks(content):
    with ZipFile(BytesIO(content)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find("w:body", DOCX_NS)
    for child in list(body):
        name = child.tag.rsplit("}", 1)[-1]
        if name in {"p", "tbl"}:
            yield name, child


def _parse_catalog_table(table, education_level):
    rows = []
    discipline = ""
    category = ""
    for tr in table.findall("w:tr", DOCX_NS):
        cells = [_node_text(tc) for tc in tr.findall("w:tc", DOCX_NS)]
        cells = [cell for cell in cells if cell]
        if len(cells) == 1:
            text = cells[0]
            if re.match(r"^\d{2}.+大类$", text):
                discipline = _label_name(text)
                category = ""
            elif re.match(r"^\d{4}.+类$", text):
                category = text
            continue
        if len(cells) >= 3 and re.fullmatch(r"\d{6}[A-Z]?", cells[1]):
            rows.append(
                VocationalMajorCatalogRow(
                    code=cells[1],
                    name=cells[2],
                    education_level=education_level,
                    discipline=discipline,
                    category_code=_leading_code(category),
                    category=_label_name(category),
                )
            )
    return rows


def _node_text(node):
    return "".join(text.text or "" for text in node.findall(".//w:t", DOCX_NS)).strip()


def _leading_code(text):
    match = re.match(r"^(\d+)", text or "")
    return match.group(1) if match else ""


def _label_name(text):
    return re.sub(r"^\d+", "", text or "").strip()


_SECTION_LEVELS = {
    "中等职业教育专业": Major.EducationLevel.SECONDARY_VOCATIONAL,
    "高等职业教育专科专业": Major.EducationLevel.VOCATIONAL_COLLEGE,
    "高等职业教育本科专业": Major.EducationLevel.VOCATIONAL_UNDERGRADUATE,
}
