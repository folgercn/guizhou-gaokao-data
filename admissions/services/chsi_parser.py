import math
import re
from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.utils.html import strip_tags


@dataclass(frozen=True)
class CharterSchool:
    school_id: str
    name: str
    province: str
    authority: str
    tags: list[str]
    has_info: bool


def parse_total_pages(html):
    match = re.search(r"<Page\s+:total='(\d+)'.*?page-size=\"(\d+)\"", html, re.S)
    if not match:
        return 1
    return math.ceil(int(match.group(1)) / int(match.group(2)))


def parse_year(html):
    soup = BeautifulSoup(html, "html.parser")
    year_node = soup.select_one(".hidden-year")
    if year_node:
        return int(year_node.get_text(strip=True))
    title_match = re.search(r"(20\d{2})", soup.get_text(" ", strip=True))
    return int(title_match.group(1)) if title_match else 2026


def parse_school_cards(html):
    soup = BeautifulSoup(html, "html.parser")
    schools = []
    for item in soup.select(".sch-list-container .sch-item"):
        school_id = _school_id(item)
        name_node = item.select_one(".name")
        if not school_id or not name_node:
            continue
        dept = item.select_one(".sch-department")
        province, authority = _parse_department(dept.get_text(" ", strip=True) if dept else "")
        schools.append(
            CharterSchool(
                school_id=school_id,
                name=_clean(name_node.get_text(" ", strip=True)),
                province=province,
                authority=authority,
                tags=[_clean(tag.get_text(" ", strip=True)) for tag in item.select(".sch-level-tag")],
                has_info="no-info" not in item.get("class", []),
            )
        )
    return schools


def parse_latest_charter_link(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    link = soup.select_one("a.zszc-zc-title")
    if not link:
        link = soup.find("a", href=lambda href: href and "listVerifedZszc--infoId" in href)
    if not link or not link.get("href"):
        raise ValueError("未找到招生章程原文链接")
    return _clean(link.get_text(" ", strip=True)), urljoin(base_url, link["href"])


def _school_id(item):
    click = item.get("@click", "") or item.get("v-on:click", "")
    match = re.search(r"'([^']+)'", click)
    return match.group(1) if match else ""


def _parse_department(text):
    plain = _clean(strip_tags(text)).replace(" ", "")
    province = plain.split("|", 1)[0] if "|" in plain else plain[:20]
    authority = plain.split("主管部门：", 1)[1] if "主管部门：" in plain else ""
    return province, authority


def _clean(text):
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    return re.sub(r"\s+", " ", text).strip()
