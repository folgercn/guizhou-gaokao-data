import json
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from django.conf import settings

from admissions.models import College, CollegeMajorMetric, Source
from admissions.services.chsi_profile_detail import _school_items
from admissions.services.collector import fetch_url_document


API_URL = "https://gaokao.chsi.com.cn/zyk/pub/appraisalinfo/{school_id}"


@dataclass(frozen=True)
class MajorMetricRow:
    metric_type: str
    major_name: str
    score: Decimal
    vote_count: int
    spec_id: str
    has_info: bool


def collect_chsi_major_metrics(limit=None, force=False, delay=0.2, progress=None):
    source = _source()
    items = _school_items()
    if limit:
        items = items[:limit]
    total = len(items)
    collected = skipped = no_data = failed = metric_count = 0
    started = time.monotonic()
    for index, (school_id, school_name) in enumerate(items, start=1):
        college = College.objects.filter(name=school_name).order_by("-code").first()
        if not college:
            failed += 1
        elif college.major_metrics.exists() and not force:
            skipped += 1
        else:
            try:
                url = API_URL.format(school_id=school_id)
                document, _ = fetch_url_document(source, url, title=f"阳光高考专业评价 {school_name}", metadata={"school_id": school_id, "school_name": school_name})
                payload = json.loads((Path(settings.DATA_DIR) / document.storage_path).read_text(encoding="utf-8"))
                rows = parse_major_metric_rows(payload)
                if rows:
                    saved = save_major_metric_rows(college, rows, document, url, force=force)
                    collected += 1
                    metric_count += saved
                else:
                    no_data += 1
            except Exception:
                failed += 1
            if delay:
                time.sleep(delay)
        if progress and (index == 1 or index % 50 == 0 or index == total):
            elapsed = max(time.monotonic() - started, 0.001)
            speed = index / elapsed
            eta = (total - index) / speed if speed else 0
            progress(index, total, collected, skipped, no_data, failed, metric_count, speed, eta)
    return {"total": total, "collected": collected, "skipped": skipped, "no_data": no_data, "failed": failed, "metrics": metric_count}


def parse_major_metric_rows(payload):
    if not payload.get("flag"):
        return []
    msg = payload.get("msg") or {}
    rows = []
    rows.extend(_rows_for_metric(CollegeMajorMetric.MetricType.SATISFACTION, msg.get("specappraisalinfo") or []))
    rows.extend(_rows_for_metric(CollegeMajorMetric.MetricType.RECOMMEND_COUNT, msg.get("zytjcountinfo") or []))
    rows.extend(_rows_for_metric(CollegeMajorMetric.MetricType.RECOMMEND_SCORE, msg.get("zytjzsinfo") or []))
    return rows


def save_major_metric_rows(college, rows, document, source_url, force=False):
    if force:
        CollegeMajorMetric.objects.filter(college=college).delete()
    saved = 0
    for row in rows:
        CollegeMajorMetric.objects.update_or_create(
            college=college,
            metric_type=row.metric_type,
            major_name=row.major_name,
            spec_id=row.spec_id,
            defaults={
                "score": row.score,
                "vote_count": row.vote_count,
                "has_info": row.has_info,
                "source_url": source_url,
                "source_document": document,
            },
        )
        saved += 1
    return saved


def _rows_for_metric(metric_type, items):
    rows = []
    for item in items:
        major_name = str(item.get("zymc") or "").strip()
        if not major_name:
            continue
        rows.append(
            MajorMetricRow(
                metric_type=metric_type,
                major_name=major_name,
                score=Decimal(str(item.get("avgRank") or "0")).quantize(Decimal("0.1")),
                vote_count=int(item.get("count") or 0),
                spec_id=str(item.get("specId") or ""),
                has_info=bool(item.get("hasInfo")),
            )
        )
    return rows


def _source():
    source, _ = Source.objects.update_or_create(
        url="https://gaokao.chsi.com.cn/zyk/pub/appraisalinfo/",
        defaults={
            "title": "阳光高考院校专业评价接口",
            "source_type": Source.SourceType.COLLEGE_PROFILE,
            "publisher": "阳光高考",
            "parser_key": "chsi_major_metrics",
            "interval_hours": 24 * 30,
            "request_timeout_seconds": 30,
            "retry_times": 3,
            "concurrent_requests": 1,
            "download_delay_seconds": 0.20,
            "enabled": True,
            "notes": "采集院校页专业满意度、专业推荐人数、专业推荐指数。",
        },
    )
    return source
