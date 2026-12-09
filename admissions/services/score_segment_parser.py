import re
import subprocess

from django.db import transaction

from admissions.models import ExamTrack, ScoreSegment, SourceDocument
from admissions.services.document_utils import document_storage_path


def parse_score_segment_document(document_id, force=False):
    document = SourceDocument.objects.get(id=document_id)
    existing = document.metadata.get("score_segment_parse", {})
    if existing.get("status") == "success" and not force:
        return {"parsed": 0, "created": 0, "updated": 0, "skipped": True}
    year = _extract_document_year(document.title)
    rows = extract_score_segment_rows(document)
    if not rows:
        raise ValueError(f"一分一段 PDF 未解析到有效分段数据：{document.title}")
    created = 0
    updated = 0
    with transaction.atomic():
        for row in rows:
            _, was_created = ScoreSegment.objects.update_or_create(
                year=year,
                province="贵州",
                track=row["track"],
                score=row["score"],
                defaults={
                    "segment_count": row["segment_count"],
                    "cumulative_count": row["cumulative_count"],
                    "cumulative_ratio": row["cumulative_ratio"],
                    "source_document": document,
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
        _mark_parsed(document, len(rows), rows[0]["track"] if rows else "", year)
    return {"parsed": len(rows), "created": created, "updated": updated}


def extract_score_segment_rows(document):
    path = document_storage_path(document)
    if not path or not path.exists():
        raise FileNotFoundError("本地一分一段 PDF 不存在")
    text = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True, timeout=60)
    track = ExamTrack.HISTORY if "历史" in document.title else ExamTrack.PHYSICS
    rows = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if not line.startswith("分数"):
            continue
        if index + 3 >= len(lines):
            continue
        scores = line.split()[1:]
        segment_counts = _number_tokens(lines[index + 1])
        cumulative_counts = _number_tokens(lines[index + 2])
        ratios = _ratio_tokens(lines[index + 3])
        for score_text, segment_count, cumulative_count, ratio in zip(scores, segment_counts, cumulative_counts, ratios):
            rows.append(
                {
                    "track": track,
                    "score": int(re.search(r"\d+", score_text).group()),
                    "segment_count": segment_count,
                    "cumulative_count": cumulative_count,
                    "cumulative_ratio": ratio,
                }
            )
    return rows


def _extract_document_year(title):
    match = re.search(r"(20\d{2})", title or "")
    return int(match.group(1)) if match else 2026


def _number_tokens(line):
    return [int(token) for token in re.findall(r"\d+", line)]


def _ratio_tokens(line):
    return [float(token) for token in re.findall(r"\d+(?:\.\d+)?", line)]


def _mark_parsed(document, parsed_rows, track, year=2026):
    metadata = dict(document.metadata)
    metadata["score_segment_parse"] = {
        "status": "success",
        "parser": "pdftotext_layout_v1",
        "year": year,
        "track": track,
        "parsed_rows": parsed_rows,
    }
    document.metadata = metadata
    document.status = SourceDocument.Status.PARSED
    document.save(update_fields=["metadata", "status", "updated_at"])
