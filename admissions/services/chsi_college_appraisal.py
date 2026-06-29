import json
from pathlib import Path

from django.conf import settings

from admissions.models import College, CollegeRank, SourceDocument


RANKING_NAME = "阳光高考院校满意度"
YEAR = 2026


def sync_chsi_college_appraisals(limit=None):
    documents = SourceDocument.objects.filter(source__parser_key="chsi_major_metrics").order_by("id")
    if limit:
        documents = documents[:limit]
    created = updated = skipped = 0
    for document in documents:
        school_name = document.metadata.get("school_name")
        college = College.objects.filter(name=school_name).order_by("-code").first()
        if not college:
            skipped += 1
            continue
        rows = parse_college_appraisal_rows(_payload(document))
        if not rows:
            skipped += 1
            continue
        for row in rows:
            _, was_created = CollegeRank.objects.update_or_create(
                college=college,
                year=YEAR,
                ranking_name=RANKING_NAME,
                category=row["category"],
                defaults={
                    "rank_text": str(row["score"]),
                    "source_url": document.url,
                    "notes": f"投票人数：{row['count']}；阳光高考字段：schappraisalinfo",
                },
            )
            created += int(was_created)
            updated += int(not was_created)
    return {"created": created, "updated": updated, "skipped": skipped}


def parse_college_appraisal_rows(payload):
    if not payload.get("flag"):
        return []
    rows = []
    for item in (payload.get("msg") or {}).get("schappraisalinfo") or []:
        category = str(item.get("type") or "").strip()
        if not category:
            continue
        rows.append({"category": category, "score": item.get("avgRank") or 0, "count": int(item.get("count") or 0)})
    return rows


def _payload(document):
    return json.loads((Path(settings.DATA_DIR) / document.storage_path).read_text(encoding="utf-8"))
