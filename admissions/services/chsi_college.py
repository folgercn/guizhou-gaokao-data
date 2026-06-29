import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.conf import settings
from django.utils.html import strip_tags

from admissions.models import College, CollegeVerificationEvidence, Source

from .collector import fetch_url_document

BASE_URL = "https://gaokao.chsi.com.cn"
LIST_URL = BASE_URL + "/sch/search--ss-on,option-qg,searchType-1,start-{start}.dhtml"


@dataclass(frozen=True)
class ChsiCollege:
    school_id: str
    name: str
    code: str
    province: str
    authority: str
    education_level: str
    tags: list[str]
    detail_url: str


def collect_chsi_college_evidence(pages=1, start_page=1, progress=None):
    source = Source.objects.get(parser_key="chsi_college_index")
    created = 0
    updated = 0
    seen = 0
    for page in range(start_page, start_page + pages):
        url = LIST_URL.format(start=(page - 1) * 20)
        document, _ = fetch_url_document(source, url, title=f"阳光高考院校库 第{page}页", metadata={"page": page})
        html = (Path(settings.DATA_DIR) / document.storage_path).read_text(encoding="utf-8", errors="replace")
        page_seen = 0
        page_created = 0
        page_updated = 0
        for item in parse_chsi_college_list(html, url):
            page_seen += 1
            seen += 1
            result = save_chsi_college_evidence(item, document)
            created += result["created"]
            updated += result["updated"]
            page_created += result["created"]
            page_updated += result["updated"]
        if progress:
            progress(page, page_seen, page_created, page_updated, seen, created, updated)
    return {"seen": seen, "created": created, "updated": updated}


def parse_chsi_college_list(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for card in soup.select(".sch-list-container .sch-item"):
        name_node = card.select_one(".name")
        school_id = _school_id(card)
        if not name_node or not school_id:
            continue
        dept = _clean(card.select_one(".sch-department").get_text(" ", strip=True) if card.select_one(".sch-department") else "")
        province, authority = _parse_department(dept)
        tags = [_clean(node.get_text(" ", strip=True)) for node in card.select(".sch-level-tag")]
        items.append(
            ChsiCollege(
                school_id=school_id,
                name=_clean(name_node.get_text(" ", strip=True)),
                code=_school_code(card),
                province=province,
                authority=authority,
                education_level=tags[0] if tags else "",
                tags=tags,
                detail_url=urljoin(base_url, f"/sch/schoolInfo--schId-{school_id}.dhtml"),
            )
        )
    return items


def save_chsi_college_evidence(item, document):
    college = _college_for_item(item)
    college.province = item.province
    college.authority = item.authority
    college.education_level = item.education_level
    college.is_double_first_class = _is_double_first_class(item.tags)
    college.source_document = document
    if item.code and not college.code:
        college.code = item.code
    college.save()
    created = 0
    updated = 0
    for field_name, value in _evidence_values(item):
        _, was_created = CollegeVerificationEvidence.objects.update_or_create(
            college=college,
            field_name=field_name,
            field_value=value,
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            source_url=item.detail_url,
            defaults={"source_title": "阳光高考院校库", "source_document": document, "notes": f"阳光高考学校ID：{item.school_id}"},
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return {"created": created, "updated": updated}


def _college_for_item(item):
    college = College.objects.filter(name=item.name).order_by("-code").first()
    if college:
        return college
    return College(name=item.name, code=item.code or "")


def _evidence_values(item):
    values = [
        (CollegeVerificationEvidence.FieldName.NAME, item.name),
        (CollegeVerificationEvidence.FieldName.CODE, item.code),
        (CollegeVerificationEvidence.FieldName.PROVINCE, item.province),
        (CollegeVerificationEvidence.FieldName.AUTHORITY, item.authority),
        (CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL, item.education_level),
        (CollegeVerificationEvidence.FieldName.IS_DOUBLE_FIRST_CLASS, "是" if _is_double_first_class(item.tags) else "否"),
    ]
    return [(field, value) for field, value in values if value]


def _school_id(card):
    click = card.get("@click", "") or card.get("v-on:click", "")
    match = re.search(r"schId-(\d+)", click)
    return match.group(1) if match else ""


def _school_code(card):
    image = card.select_one("img")
    src = image.get("src", "") if image else ""
    match = re.search(r"/(\d+)\.jpg", src)
    return match.group(1) if match else ""


def _parse_department(text):
    plain = _clean(strip_tags(text)).replace(" ", "")
    province = plain.split("|", 1)[0] if "|" in plain else plain[:20]
    authority = plain.split("主管部门：", 1)[1] if "主管部门：" in plain else ""
    return province, authority


def _is_double_first_class(tags):
    return any("双一流" in tag for tag in tags)


def _clean(text):
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    return re.sub(r"\s+", " ", text).strip()
