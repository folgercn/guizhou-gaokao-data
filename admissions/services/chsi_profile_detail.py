import re
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.conf import settings

from admissions.models import College, CollegeVerificationEvidence, Source
from admissions.services.collector import fetch_url_document


BASE_URL = "https://gaokao.chsi.com.cn"
MAIN_URL = BASE_URL + "/sch/schoolInfoMain--schId-{school_id}.dhtml"


def collect_chsi_profile_details(limit=None, force=False, progress=None, delay=0.2):
    source = Source.objects.get(parser_key="chsi_college_index")
    items = _school_items()
    if limit:
        items = items[:limit]
    total = len(items)
    collected = 0
    skipped = 0
    failed = 0
    started = time.monotonic()
    for index, (school_id, school_name) in enumerate(items, start=1):
        college = College.objects.filter(name=school_name).order_by("-code").first()
        if college and college.intro and not force:
            skipped += 1
        else:
            try:
                main_url = MAIN_URL.format(school_id=school_id)
                main_document, _ = fetch_url_document(source, main_url, title=f"阳光高考院校主页 {school_name}", metadata={"school_id": school_id, "school_name": school_name})
                main_html = (Path(settings.DATA_DIR) / main_document.storage_path).read_text(encoding="utf-8", errors="replace")
                url = parse_intro_url(main_html, main_url)
                if not url:
                    failed += 1
                    continue
                document, _ = fetch_url_document(source, url, title=f"阳光高考院校简介 {school_name}", metadata={"school_id": school_id, "school_name": school_name})
                html = (Path(settings.DATA_DIR) / document.storage_path).read_text(encoding="utf-8", errors="replace")
                if not _page_matches_school(html, school_name):
                    failed += 1
                    continue
                profile = parse_chsi_profile_detail(html)
                if profile["intro"]:
                    college = college or College.objects.create(name=school_name)
                    college.intro = profile["intro"]
                    college.official_site = _merged_url(profile["official_site"], college.official_site, force)
                    college.admission_site = _merged_url(profile["admission_site"], college.admission_site, force)
                    college.source_document = document
                    college.save(update_fields=["intro", "official_site", "admission_site", "source_document", "updated_at"])
                    collected += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
            if delay:
                time.sleep(delay)
        if progress and (index == 1 or index % 50 == 0 or index == total):
            elapsed = max(time.monotonic() - started, 0.001)
            speed = index / elapsed
            eta = (total - index) / speed if speed else 0
            progress(index, total, collected, skipped, failed, speed, eta)
    return {"total": total, "collected": collected, "skipped": skipped, "failed": failed}


def parse_intro_url(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all("a", href=True):
        if _clean(node.get_text(" ", strip=True)) == "学校简介" and "schoolInfo--schId-" in node["href"]:
            return urljoin(base_url, node["href"])
    return ""


def parse_chsi_profile_detail(html):
    soup = BeautifulSoup(html, "html.parser")
    lines = [_clean(line) for line in soup.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    intro = _intro_from_lines(lines)
    return {
        "intro": intro if len(intro) >= 80 else "",
        "official_site": _value_after(lines, "官方网址："),
        "admission_site": _value_after(lines, "招生网址："),
    }


def _school_items():
    items = OrderedDict()
    rows = (
        CollegeVerificationEvidence.objects.filter(
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
        )
        .exclude(source_url="")
        .order_by("college__name")
        .values_list("source_url", "college__name")
    )
    for source_url, school_name in rows:
        school_id = _school_id_from_url(source_url)
        if school_id:
            items.setdefault(school_id, school_name)
    return list(items.items())


def _school_id_from_url(url):
    match = re.search(r"schId-(\d+)", url)
    return match.group(1) if match else ""


def _intro_from_lines(lines):
    skip_headings = {"学校简介", "学校领导"}
    end_markers = {"周边环境", "通讯地址", "联系电话", "联系办法", "院系设置", "专业介绍", "学籍查询"}
    intro_index = _index_of(lines, "院校简介")
    if intro_index is None:
        return ""

    for index, line in enumerate(lines[intro_index + 1 :], start=intro_index + 1):
        if line == "学校简介":
            content = _collect_intro_lines(lines[index + 1 :], skip_headings, end_markers)
            if len(content) >= 80:
                return content

    return _collect_intro_lines(lines[intro_index + 1 :], skip_headings, end_markers)


def _collect_intro_lines(lines, skip_headings, end_markers):
    content = []
    for line in lines:
        if line in end_markers:
            break
        if line.startswith("学校信息更新时间"):
            continue
        if line in skip_headings:
            if content:
                break
            continue
        content.append(line)
    return _clean("\n".join(content))


def _index_of(lines, target):
    for index, line in enumerate(lines):
        if line == target:
            return index
    return None


def _value_after(lines, label):
    for index, line in enumerate(lines):
        if line == label and index + 1 < len(lines):
            value = lines[index + 1]
            return _url_value(value)
        if line.startswith(label):
            value = line[len(label) :].strip()
            return _url_value(value)
    return ""


def _merged_url(new_value, current_value, force):
    if new_value:
        return new_value
    if force and not _is_url(current_value):
        return ""
    return current_value


def _url_value(value):
    if value == "-":
        return ""
    match = re.search(r"https?://[^\s<>\"']+|www\.[^\s<>\"']+", value)
    return match.group(0) if match else ""


def _is_url(value):
    return bool(value and re.match(r"^https?://|^www\.", value))


def _page_matches_school(html, school_name):
    title = BeautifulSoup(html, "html.parser").title
    if not title:
        return True
    return title.get_text(strip=True).startswith(school_name)


def _clean(text):
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()
