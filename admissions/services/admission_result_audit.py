from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from django.db.models import Count

from admissions.models import AdmissionResult, ExamTrack, ScoreSegment, Source, SourceDocument
from admissions.services.college_integrity import invalid_college_name_reason

SPREADSHEET_NS = {
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

EXCEL_BATCH_MAP = {
    "本科C段": "本科提前批C段",
    "本科提前批C段": "本科提前批C段",
    "本科批": "本科批",
    "本科第1次征集": "本科批征集志愿",
    "本科批征集志愿": "本科批征集志愿",
    "本科第2次征集": "本科批第2次征集志愿",
    "本科批第2次征集志愿": "本科批第2次征集志愿",
    "专科批": "高职(专科)批",
    "高职专科批": "高职(专科)批",
    "高职(专科)批": "高职(专科)批",
    "高职（专科）批": "高职(专科)批",
    "专科第1次征集": "高职(专科)批征集志愿",
    "高职专科批征集志愿": "高职(专科)批征集志愿",
    "高职(专科)批征集志愿": "高职(专科)批征集志愿",
    "高职（专科）批征集志愿": "高职(专科)批征集志愿",
    "专科第2次征集": "高职(专科)批第2次征集志愿",
    "高职专科批第2次征集志愿": "高职(专科)批第2次征集志愿",
    "高职(专科)批第2次征集志愿": "高职(专科)批第2次征集志愿",
    "高职（专科）批第2次征集志愿": "高职(专科)批第2次征集志愿",
}


@dataclass
class AuditIssue:
    category: str
    detail: str


@dataclass
class AdmissionResultAuditReport:
    year: int
    document_checks: list[dict] = field(default_factory=list)
    field_issues: list[AuditIssue] = field(default_factory=list)
    monotonicity_issues: list[AuditIssue] = field(default_factory=list)
    segment_issues: list[AuditIssue] = field(default_factory=list)
    segment_merged_top_count: int = 0
    segment_checked_count: int = 0
    excel_reconciliation: dict = field(default_factory=dict)

    @property
    def has_blocking_errors(self):
        if not self.document_checks or any(not doc["ok"] for doc in self.document_checks):
            return True
        if self.field_issues or self.segment_issues:
            return True
        recon = self.excel_reconciliation
        return bool(
            recon.get("value_mismatches")
            or recon.get("only_in_excel")
            or recon.get("count_mismatches")
        )


def audit_admission_results(year, excel_path=None):
    """Run 4 verification checks on AdmissionResult rows for a given year."""
    report = AdmissionResultAuditReport(year=year)
    report.document_checks = _check_document_counts(year)
    report.field_issues = _check_field_integrity(year)
    report.monotonicity_issues = _check_score_rank_monotonicity(year)
    checked, merged_top, seg_issues = _check_score_segments(year)
    report.segment_checked_count = checked
    report.segment_merged_top_count = merged_top
    report.segment_issues = seg_issues
    if excel_path:
        report.excel_reconciliation = reconcile_with_excel(year, Path(excel_path))
    return report


def _check_document_counts(year):
    docs = SourceDocument.objects.filter(
        source__source_type=Source.SourceType.ADMISSION_RESULT,
        title__contains=f"{year}年",
    ).order_by("id")
    db_counts = dict(
        AdmissionResult.objects.filter(year=year)
        .values("source_document_id")
        .annotate(cnt=Count("id"))
        .values_list("source_document_id", "cnt")
    )
    checks = []
    for doc in docs:
        meta = doc.metadata.get("admission_result_parse", {})
        parsed_rows = meta.get("parsed_rows", 0)
        skipped_rows = meta.get("skipped_rows", 0)
        skipped_examples = meta.get("skipped_examples", [])
        max_seq = meta.get("max_seq", 0)
        missing_seqs = meta.get("missing_seqs", [])
        db_count = db_counts.get(doc.id, 0)
        ok = (
            meta.get("status") == "success"
            and parsed_rows > 0
            and parsed_rows == max_seq
            and (db_count + skipped_rows) == parsed_rows
            and not missing_seqs
        )
        checks.append(
            {
                "document_id": doc.id,
                "title": doc.title,
                "parser": meta.get("parser", ""),
                "parsed_rows": parsed_rows,
                "skipped_rows": skipped_rows,
                "skipped_examples": skipped_examples,
                "max_seq": max_seq,
                "db_count": db_count,
                "missing_count": len(missing_seqs),
                "ok": ok,
            }
        )
    return checks


def _check_field_integrity(year):
    issues = []
    qs = AdmissionResult.objects.filter(year=year).select_related("batch", "college", "unit", "unit_major")
    for row in qs.iterator(chunk_size=2000):
        college_name = row.college.name if row.college_id else ""
        major_name = row.unit_major.major_name if row.unit_major_id else ""
        bad_reason = invalid_college_name_reason(college_name)
        if bad_reason:
            issues.append(AuditIssue("invalid_college", f"id={row.id} {college_name}: {bad_reason}"))
        if not major_name:
            issues.append(AuditIssue("empty_major", f"id={row.id} {college_name} major_name为空"))
        elif "备注：" in major_name or re.search(r"第\d+页", major_name):
            issues.append(AuditIssue("noise_major", f"id={row.id} {college_name} {major_name}"))

        if row.admitted_count is not None and row.admitted_count > 0:
            if row.min_score is None or row.min_rank is None:
                issues.append(
                    AuditIssue(
                        "missing_score_or_rank",
                        f"id={row.id} {row.batch.batch_name} {college_name} {major_name} admitted={row.admitted_count}",
                    )
                )
        elif row.admitted_count == 0 and (row.min_score is not None or row.min_rank is not None):
            issues.append(
                AuditIssue(
                    "zero_admitted_has_score",
                    f"id={row.id} {row.batch.batch_name} {college_name} {major_name} score={row.min_score} rank={row.min_rank}",
                )
            )
    return issues


def _check_score_rank_monotonicity(year):
    issues = []
    qs = (
        AdmissionResult.objects.filter(year=year, min_score__isnull=False, min_rank__isnull=False)
        .select_related("batch", "college", "unit_major")
        .order_by("batch__track", "batch__batch_name", "-min_score", "min_rank", "id")
    )
    grouped_bounds = defaultdict(list)
    for row in qs.iterator(chunk_size=2000):
        grouped_bounds[(row.batch.track, row.batch.batch_name, row.min_score)].append((row.min_rank, row.id, row.college.name))

    by_batch = defaultdict(list)
    for (track, batch_name, score), entries in grouped_bounds.items():
        ranks = [item[0] for item in entries]
        by_batch[(track, batch_name)].append((score, min(ranks), max(ranks), entries[0]))

    for (track, batch_name), items in by_batch.items():
        items.sort(key=lambda x: -x[0])
        prev_score, prev_min_r, prev_max_r, _ = items[0]
        for score, min_r, max_r, sample in items[1:]:
            if max_r < prev_min_r:
                issues.append(
                    AuditIssue(
                        "rank_inversion",
                        f"{track} {batch_name}: {prev_score}分位次[{prev_min_r},{prev_max_r}] 却差于低分 {score}分位次[{min_r},{max_r}] (样例 id={sample[1]} {sample[2]})",
                    )
                )
            prev_score, prev_min_r, prev_max_r = score, min_r, max_r
    return issues


def _check_score_segments(year):
    segments = ScoreSegment.objects.filter(year=year).order_by("track", "-score")
    if not segments.exists():
        return 0, 0, []

    bounds_by_track = defaultdict(dict)
    top_score_by_track = {}
    for seg in segments:
        top_score_by_track.setdefault(seg.track, seg.score)
    by_track = defaultdict(list)
    for seg in segments:
        by_track[seg.track].append(seg)

    for track, segs in by_track.items():
        segs.sort(key=lambda s: -s.score)
        prev_cum = 0
        for seg in segs:
            low = prev_cum + 1
            high = seg.cumulative_count
            bounds_by_track[track][seg.score] = (low, high)
            prev_cum = seg.cumulative_count

    checked = 0
    merged_top = 0
    issues = []
    qs = (
        AdmissionResult.objects.filter(year=year, min_score__isnull=False, min_rank__isnull=False)
        .select_related("batch", "college", "unit_major")
    )
    for row in qs.iterator(chunk_size=2000):
        track = row.batch.track
        track_bounds = bounds_by_track.get(track)
        if not track_bounds:
            continue
        checked += 1
        top_score = top_score_by_track[track]
        if row.min_score > top_score:
            top_high = track_bounds[top_score][1]
            if row.min_rank <= top_high:
                merged_top += 1
            else:
                issues.append(
                    AuditIssue(
                        "rank_above_top_segment",
                        f"id={row.id} {track} {row.batch.batch_name} {row.college.name} {row.unit_major.major_name} score={row.min_score} rank={row.min_rank} > top_high={top_high}",
                    )
                )
            continue
        seg_range = track_bounds.get(row.min_score)
        if not seg_range:
            issues.append(
                AuditIssue(
                    "score_missing_in_segment",
                    f"id={row.id} {track} {row.batch.batch_name} {row.college.name} score={row.min_score} rank={row.min_rank}",
                )
            )
            continue
        low, high = seg_range
        if not (low <= row.min_rank <= high):
            issues.append(
                AuditIssue(
                    "rank_out_of_segment",
                    f"id={row.id} {track} {row.batch.batch_name} {row.college.name} {row.unit_major.major_name} score={row.min_score} rank={row.min_rank} expected=[{low},{high}]",
                )
            )
    return checked, merged_top, issues


def reconcile_with_excel(year, excel_path):
    """Cross-check DB AdmissionResult rows against a local summary Excel workbook without overwriting duplicate keys."""
    excel_rows = _read_excel_rows(excel_path)
    excel_by_key = defaultdict(list)
    for item in excel_rows:
        key = _recon_key(item["track"], item["batch_name"], item["college_code"], item["major_code"], item["exam_type"])
        excel_by_key[key].append(item)
    excel_dups = sum(len(items) - 1 for items in excel_by_key.values() if len(items) > 1)

    db_rows = []
    db_by_key = defaultdict(list)
    qs = AdmissionResult.objects.filter(year=year).select_related("batch", "college", "unit", "unit_major")
    for row in qs.iterator(chunk_size=2000):
        exam_type = _extract_note_field(row.notes, "招考类型")
        item = {
            "id": row.id,
            "track": row.batch.track,
            "batch_name": _normalize_batch(row.batch.batch_name),
            "college_code": row.unit.group_code if row.unit_id else "",
            "college_name": row.college.name if row.college_id else "",
            "major_code": row.unit_major.major_code if row.unit_major_id else "",
            "major_name": row.unit_major.major_name if row.unit_major_id else "",
            "exam_type": exam_type,
            "admitted_count": row.admitted_count,
            "min_score": row.min_score,
            "min_rank": row.min_rank,
        }
        key = _recon_key(item["track"], item["batch_name"], item["college_code"], item["major_code"], exam_type)
        db_rows.append(item)
        db_by_key[key].append(item)
    db_dups = sum(len(items) - 1 for items in db_by_key.values() if len(items) > 1)

    exact_matches = 0
    name_diffs = []
    value_mismatches = []
    count_mismatches = []
    only_in_excel = []
    only_in_pdf = []

    def sort_key(entry):
        return (
            _compact(entry["major_name"]),
            entry["admitted_count"] if entry["admitted_count"] is not None else -1,
            entry["min_score"] if entry["min_score"] is not None else -1,
            entry["min_rank"] if entry["min_rank"] is not None else -1,
        )

    for key, ex_list in excel_by_key.items():
        db_list = db_by_key.get(key)
        if not db_list:
            only_in_excel.extend(ex_list)
            continue
        if len(ex_list) != len(db_list):
            count_mismatches.append({"key": key, "pdf_count": len(db_list), "excel_count": len(ex_list)})
        for ex, db in zip(sorted(ex_list, key=sort_key), sorted(db_list, key=sort_key)):
            if (
                db["admitted_count"] != ex["admitted_count"]
                or db["min_score"] != ex["min_score"]
                or db["min_rank"] != ex["min_rank"]
            ):
                value_mismatches.append({"key": key, "pdf": db, "excel": ex})
            elif _compact(db["college_name"]) != _compact(ex["college_name"]) or _compact(db["major_name"]) != _compact(ex["major_name"]):
                name_diffs.append({"key": key, "pdf": db, "excel": ex})
            else:
                exact_matches += 1

    for key, db_list in db_by_key.items():
        if key not in excel_by_key:
            only_in_pdf.extend(db_list)

    only_pdf_by_batch = defaultdict(int)
    for row in only_in_pdf:
        only_pdf_by_batch[(row["track"], row["batch_name"])] += 1

    return {
        "excel_total": len(excel_rows),
        "excel_unique_keys": len(excel_by_key),
        "excel_duplicate_keys": excel_dups,
        "db_row_total": len(db_rows),
        "db_total": len(db_by_key),
        "db_duplicate_keys": db_dups,
        "exact_matches": exact_matches,
        "name_diffs": name_diffs,
        "value_mismatches": value_mismatches,
        "count_mismatches": count_mismatches,
        "only_in_excel": only_in_excel,
        "only_in_pdf_count": len(only_in_pdf),
        "only_in_pdf_by_batch": dict(sorted(only_pdf_by_batch.items())),
    }


def _read_excel_rows(excel_path):
    rows = []
    with ZipFile(excel_path) as archive:
        shared_strings = _load_shared_strings(archive)
        sheet_targets = _resolve_sheet_targets(archive)
        for sheet_name, track in (("物理类", ExamTrack.PHYSICS), ("历史类", ExamTrack.HISTORY)):
            target = sheet_targets.get(sheet_name)
            if not target:
                continue
            parsed_sheet_rows = list(_iter_xlsx_sheet_rows(archive, target, shared_strings))
            if not parsed_sheet_rows:
                continue
            header = [str(cell).strip() for cell in parsed_sheet_rows[0]]
            col_idx = {name: idx for idx, name in enumerate(header)}
            for raw in parsed_sheet_rows[1:]:
                def val(col_name):
                    idx = col_idx.get(col_name)
                    return raw[idx].strip() if idx is not None and idx < len(raw) else ""

                batch_raw = val("批次")
                if not batch_raw:
                    continue
                rows.append(
                    {
                        "track": track,
                        "batch_name": _normalize_batch(batch_raw),
                        "college_code": val("院校代码").zfill(4) if val("院校代码").isdigit() else val("院校代码"),
                        "college_name": val("院校名称"),
                        "major_code": val("专业代码"),
                        "major_name": val("专业名称"),
                        "exam_type": val("招考类型"),
                        "admitted_count": _to_int_or_none(val("投档数")),
                        "min_score": _to_int_or_none(val("投档最低分")),
                        "min_rank": _to_int_or_none(val("投档最低位次")),
                    }
                )
    return rows


def _load_shared_strings(archive):
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.findall(".//s:t", SPREADSHEET_NS)) for si in root.findall("s:si", SPREADSHEET_NS)]


def _resolve_sheet_targets(archive):
    wb = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels}
    targets = {}
    for sheet in wb.findall(".//s:sheet", SPREADSHEET_NS):
        name = sheet.attrib["name"]
        rid = sheet.attrib[f"{REL_NS}id"]
        target = rel_map[rid].lstrip("/")
        targets[name] = target if target.startswith("xl/") else f"xl/{target}"
    return targets


def _iter_xlsx_sheet_rows(archive, target, shared_strings):
    with archive.open(target) as handle:
        for _, elem in ET.iterparse(handle, events=("end",)):
            if elem.tag != f"{MAIN_NS}row":
                continue
            row_vals = []
            for cell in elem:
                ref = cell.attrib.get("r", "")
                col_pos = _col_ref_to_index(ref)
                while len(row_vals) < col_pos:
                    row_vals.append("")
                cell_type = cell.attrib.get("t")
                if cell_type == "inlineStr":
                    text = "".join(t.text or "" for t in cell.findall(f".//{MAIN_NS}t"))
                else:
                    v_node = cell.find(f"{MAIN_NS}v")
                    if v_node is None or v_node.text is None:
                        text = ""
                    elif cell_type == "s":
                        text = shared_strings[int(v_node.text)]
                    else:
                        text = v_node.text
                if len(row_vals) == col_pos:
                    row_vals.append(text)
                else:
                    row_vals[col_pos] = text
            yield row_vals
            elem.clear()


def _col_ref_to_index(ref):
    letters = "".join(ch for ch in ref if ch.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return max(idx - 1, 0)


def _normalize_batch(name):
    cleaned = (name or "").strip().replace("（", "(").replace("）", ")")
    return EXCEL_BATCH_MAP.get(cleaned, cleaned)


def _extract_note_field(notes, label):
    prefix = f"{label}："
    for part in (notes or "").split("；"):
        if part.startswith(prefix):
            return part[len(prefix) :].strip()
    return ""


def _recon_key(track, batch_name, college_code, major_code, exam_type):
    return (track, batch_name, college_code, major_code, exam_type)


def _compact(text):
    return re.sub(r"\s+", "", text or "").replace("（", "(").replace("）", ")")


def _to_int_or_none(value):
    text = (value or "").strip()
    if not text:
        return None
    return int(float(text))
