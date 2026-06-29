import hashlib
from dataclasses import dataclass
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.utils import timezone

from admissions.models import College, CollegeVerificationEvidence, Source, SourceDocument

MOE_LIST_URL = "https://hudong.moe.gov.cn/school/wcmdata/getDataIndex.jsp?listid=10000101&page={page}&keyword="
MOE_PAGE_URL = "https://hudong.moe.gov.cn/qggxmd/"


@dataclass(frozen=True)
class MoeCollege:
    name: str
    code: str
    authority: str
    city: str
    education_level: str
    notes: str


def collect_moe_college_evidence(pages=148, start_page=1, progress=None):
    source = _moe_source()
    seen = 0
    created = 0
    updated = 0
    for page in range(start_page, start_page + pages):
        html = _fetch_page(page)
        document, _ = _save_page_document(source, page, html)
        page_seen = page_created = page_updated = 0
        for item in parse_moe_college_rows(html):
            seen += 1
            page_seen += 1
            result = save_moe_college_evidence(item, document)
            created += result["created"]
            updated += result["updated"]
            page_created += result["created"]
            page_updated += result["updated"]
        if progress:
            progress(page, page_seen, page_created, page_updated, seen, created, updated)
    return {"seen": seen, "created": created, "updated": updated}


def parse_moe_college_rows(html):
    soup = BeautifulSoup(f"<table>{html}</table>", "html.parser")
    rows = []
    for tr in soup.select("tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(cells) < 7:
            continue
        rows.append(MoeCollege(name=cells[1], code=cells[2], authority=cells[3], city=cells[4], education_level=cells[5], notes=cells[6]))
    return rows


def save_moe_college_evidence(item, document):
    college = _college_for_item(item)
    college.city = item.city
    college.authority = item.authority
    college.education_level = item.education_level
    college.ownership = _ownership(item.notes)
    college.source_document = document
    college.save()
    created = 0
    updated = 0
    for field_name, value in _evidence_values(item):
        _, was_created = CollegeVerificationEvidence.objects.update_or_create(
            college=college,
            field_name=field_name,
            field_value=value,
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
            source_url=MOE_PAGE_URL,
            defaults={"source_title": "教育部全国高等学校名单", "source_document": document, "notes": item.notes},
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return {"created": created, "updated": updated}


def _evidence_values(item):
    values = [
        (CollegeVerificationEvidence.FieldName.NAME, item.name),
        (CollegeVerificationEvidence.FieldName.SCHOOL_IDENTIFIER, item.code),
        (CollegeVerificationEvidence.FieldName.CITY, item.city),
        (CollegeVerificationEvidence.FieldName.AUTHORITY, item.authority),
        (CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL, item.education_level),
        (CollegeVerificationEvidence.FieldName.OWNERSHIP, _ownership_label(_ownership(item.notes))),
    ]
    return [(field, value) for field, value in values if value]


def _college_for_item(item):
    college = College.objects.filter(name=item.name).order_by("-code").first()
    if college:
        return college
    return College(name=item.name, code=item.code)


def _ownership(notes):
    if "中外合作" in notes or "港澳" in notes:
        return College.Ownership.SINO_FOREIGN
    if "民办" in notes:
        return College.Ownership.PRIVATE
    return College.Ownership.PUBLIC


def _ownership_label(value):
    return dict(College.Ownership.choices).get(value, value)


def _fetch_page(page):
    response = requests.post(MOE_LIST_URL.format(page=page), timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    return response.text


def _save_page_document(source, page, html):
    content = html.encode("utf-8")
    digest = hashlib.sha256(content).hexdigest()
    url = MOE_LIST_URL.format(page=page)
    existing = SourceDocument.objects.filter(source=source, url=url, sha256=digest).first()
    if existing:
        return existing, False
    path = Path("raw") / "college_profile" / f"moe_college_{page}_{digest[:16]}.html"
    absolute_path = Path(settings.DATA_DIR) / path
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(content)
    return (
        SourceDocument.objects.create(
            source=source,
            title=f"教育部全国高等学校名单 第{page}页",
            url=url,
            fetched_at=timezone.now(),
            sha256=digest,
            content_type="text/html; charset=utf-8",
            storage_path=str(path),
            status=SourceDocument.Status.FETCHED,
            metadata={"page": page, "source": "moe_qggxmd"},
        ),
        True,
    )


def _moe_source():
    source, _ = Source.objects.get_or_create(
        parser_key="moe_college_list",
        defaults={
            "title": "教育部全国高等学校名单",
            "source_type": Source.SourceType.COLLEGE_PROFILE,
            "publisher": "教育部",
            "url": MOE_PAGE_URL,
            "interval_hours": 720,
            "request_timeout_seconds": 30,
            "retry_times": 3,
            "concurrent_requests": 1,
            "download_delay_seconds": 0.40,
        },
    )
    return source
