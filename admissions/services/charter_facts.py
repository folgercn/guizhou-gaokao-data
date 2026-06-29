import hashlib
import re
import time
from pathlib import Path

from bs4 import BeautifulSoup
from django.conf import settings
from django.utils import timezone

from admissions.models import CharterCoverage, CharterFact, College


KEYWORDS = {
    CharterFact.FactType.ADJUSTMENT: ["专业调剂", "服从调剂", "不服从调剂", "调剂录取"],
    CharterFact.FactType.BODY_LIMIT: ["体检", "身体健康", "色盲", "色弱", "身高", "视力"],
    CharterFact.FactType.LANGUAGE_LIMIT: ["外语语种", "英语语种", "英语", "口试"],
    CharterFact.FactType.SINGLE_SUBJECT_LIMIT: ["单科", "数学成绩", "外语成绩", "英语成绩"],
    CharterFact.FactType.TUITION: ["学费", "收费标准", "住宿费"],
    CharterFact.FactType.CAMPUS: ["校区", "办学地点", "就读地点"],
    CharterFact.FactType.TRANSFER_MAJOR: ["转专业", "专业分流"],
    CharterFact.FactType.SINO_FOREIGN: ["中外合作", "合作办学", "联合培养", "高收费"],
    CharterFact.FactType.ADMISSION_RULE: ["录取规则", "分数优先", "专业级差", "投档成绩"],
}


def parse_all_charter_facts(limit=None, force=False, progress=None, progress_every=20):
    rows = CharterCoverage.objects.select_related("source_document").filter(status=CharterCoverage.Status.FETCHED, source_document__isnull=False)
    if not force:
        rows = rows.filter(fact_parsed_at__isnull=True)
    rows = rows.order_by("school_name")
    if limit:
        rows = rows[:limit]
    total = len(rows)
    created = 0
    updated = 0
    processed = 0
    started = time.monotonic()
    for charter in rows:
        result = parse_charter_facts(charter)
        processed += 1
        created += result["created"]
        updated += result["updated"]
        if progress and (processed == 1 or processed % progress_every == 0 or processed == total):
            elapsed = max(time.monotonic() - started, 0.001)
            speed = processed / elapsed
            remaining = max(total - processed, 0)
            eta_seconds = remaining / speed if speed else 0
            progress(processed, total, created, updated, speed, eta_seconds)
    return {"processed": processed, "total": total, "created": created, "updated": updated}


def parse_charter_facts(charter):
    text = charter_text(charter)
    if not text:
        _mark_parsed(charter)
        return {"created": 0, "updated": 0}
    college = _college_for_charter(charter)
    created = 0
    updated = 0
    for fact_type, keywords in KEYWORDS.items():
        for keyword in keywords:
            for snippet in snippets_for_keyword(text, keyword):
                _, was_created = CharterFact.objects.update_or_create(
                    source_document=charter.source_document,
                    fact_type=fact_type,
                    keyword=keyword,
                    snippet_hash=hashlib.sha256(snippet.encode("utf-8")).hexdigest(),
                    defaults={"charter": charter, "college": college, "snippet": snippet, "confidence": 0.70, "needs_review": True},
                )
                if was_created:
                    created += 1
                else:
                    updated += 1
    _mark_parsed(charter)
    return {"created": created, "updated": updated}


def snippets_for_keyword(text, keyword, window=90, max_hits=5):
    snippets = []
    for match in re.finditer(re.escape(keyword), text):
        start = max(match.start() - window, 0)
        end = min(match.end() + window, len(text))
        snippet = text[start:end].strip()
        if snippet not in snippets:
            snippets.append(snippet)
        if len(snippets) >= max_hits:
            break
    return snippets


def charter_text(charter):
    document = charter.source_document
    if not document or not document.storage_path:
        return ""
    path = Path(settings.DATA_DIR) / document.storage_path
    if not path.exists():
        return ""
    raw = path.read_bytes()
    if "html" in document.content_type.lower() or path.suffix.lower() in {".html", ".htm"}:
        soup = BeautifulSoup(raw, "html.parser")
        for node in soup(["script", "style"]):
            node.decompose()
        return _clean(soup.get_text(" ", strip=True))
    return _clean(raw.decode("utf-8", errors="replace"))


def _college_for_charter(charter):
    college = College.objects.filter(name=charter.school_name).order_by("-code").first()
    if college:
        return college
    return College.objects.create(name=charter.school_name, code="", province=charter.province, authority=charter.authority)


def _clean(text):
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _mark_parsed(charter):
    charter.fact_parsed_at = timezone.now()
    charter.save(update_fields=["fact_parsed_at", "updated_at"])
