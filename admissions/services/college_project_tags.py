import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup
from django.conf import settings
from django.db import transaction

from admissions.models import College, CollegeVerificationEvidence, Source
from admissions.services.collector import fetch_url_document


PROJECT_SOURCES = {
    "985": {
        "title": "教育部“985工程”学校名单",
        "url": "http://www.moe.gov.cn/srcsite/A22/s7065/200612/t20061206_128833.html",
        "parser_key": "moe_985_project_list",
        "heading": "“985工程”学校名单",
        "model_field": "is_985",
        "evidence_field": CollegeVerificationEvidence.FieldName.IS_985,
    },
    "211": {
        "title": "教育部“211工程”学校名单",
        "url": "http://www.moe.gov.cn/srcsite/A22/s7065/200512/t20051223_82762.html",
        "parser_key": "moe_211_project_list",
        "heading": "“211工程”学校名单",
        "model_field": "is_211",
        "evidence_field": CollegeVerificationEvidence.FieldName.IS_211,
    },
}

PROJECT_ALIASES = {
    "国防科学技术大学": ["国防科技大学"],
    "第二军医大学": ["海军军医大学"],
    "第四军医大学": ["空军军医大学"],
    "中国矿业大学": ["中国矿业大学", "中国矿业大学(北京)"],
    "中国地质大学": ["中国地质大学(武汉)", "中国地质大学(北京)"],
    "中国石油大学": ["中国石油大学(华东)", "中国石油大学(北京)"],
    "华北电力大学": ["华北电力大学", "华北电力大学(保定)"],
}


@dataclass(frozen=True)
class ProjectTagResult:
    project: str
    names: int
    matched: int
    unmatched: list[str]


def sync_college_project_tags(projects=None, reset=False):
    selected = projects or ["985", "211"]
    results = []
    for project in selected:
        config = PROJECT_SOURCES[project]
        source = _source_for_project(config)
        document, _ = fetch_url_document(source, source.url, title=config["title"], metadata={"project": project})
        names = parse_project_names(_document_bytes(document), config["heading"])
        results.append(save_project_tags(project, names, document, reset=reset))
    return results


def parse_project_names(content, heading):
    soup = BeautifulSoup(content, "html.parser")
    lines = [_clean(line) for line in soup.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    heading_indexes = [index for index, line in enumerate(lines) if line == heading]
    if not heading_indexes:
        return []
    names = []
    for line in lines[heading_indexes[-1] + 1 :]:
        if line.startswith("点击右上角") or line.startswith("发布日期") or line in {"下载", "收藏", "网站声明"}:
            break
        if _looks_like_school_name(line):
            names.append(line)
    return names


@transaction.atomic
def save_project_tags(project, names, document, reset=False):
    config = PROJECT_SOURCES[project]
    if reset:
        College.objects.filter(**{config["model_field"]: True}).update(**{config["model_field"]: False})

    matched = 0
    unmatched = []
    for source_name in names:
        colleges = _colleges_for_project_name(source_name)
        if not colleges:
            unmatched.append(source_name)
            continue
        matched += len(colleges)
        for college in colleges:
            setattr(college, config["model_field"], True)
            college.save(update_fields=[config["model_field"], "updated_at"])
            CollegeVerificationEvidence.objects.update_or_create(
                college=college,
                field_name=config["evidence_field"],
                field_value="是",
                source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
                source_url=document.url,
                defaults={"source_title": config["title"], "source_document": document, "notes": f"教育部{PROJECT_SOURCES[project]['heading']}"},
            )
    return ProjectTagResult(project=project, names=len(names), matched=matched, unmatched=unmatched)


def _source_for_project(config):
    source, _ = Source.objects.update_or_create(
        url=config["url"],
        defaults={
            "title": config["title"],
            "source_type": Source.SourceType.COLLEGE_PROFILE,
            "publisher": "教育部",
            "parser_key": config["parser_key"],
            "interval_hours": 24 * 30,
            "request_timeout_seconds": 30,
            "retry_times": 3,
            "concurrent_requests": 1,
            "download_delay_seconds": 0.40,
            "enabled": True,
            "notes": "用于核验院校 985/211 历史工程标识。",
        },
    )
    return source


def _document_bytes(document):
    return (Path(settings.DATA_DIR) / document.storage_path).read_bytes()


def _colleges_for_project_name(name):
    candidates = PROJECT_ALIASES.get(name, [name])
    colleges = list(College.objects.filter(name__in=candidates).order_by("name"))
    return colleges


def _looks_like_school_name(line):
    if len(line) < 3 or len(line) > 30:
        return False
    if re.search(r"[：:>|]|工程|名单|信息|日期|教育部|财政部|批准|内容概述", line):
        return False
    return bool(re.search(r"(大学|学院)$", line))


def _clean(text):
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    return re.sub(r"\s+", " ", text).strip()
