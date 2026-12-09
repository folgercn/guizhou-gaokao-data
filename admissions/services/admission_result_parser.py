from collections import defaultdict
from dataclasses import dataclass
import re
import subprocess

from django.db import transaction
from lxml import etree

from admissions.models import AdmissionBatch, AdmissionResult, AdmissionUnit, AdmissionUnitMajor, College, ExamTrack, SourceDocument
from admissions.services.college_integrity import invalid_college_name_reason
from admissions.services.document_utils import document_storage_path

XHTML_NS = {"x": "http://www.w3.org/1999/xhtml"}
HEADER_ALIASES = {
    "seq": ("序号",),
    "category": ("类别",),
    "college_code": ("院校代码",),
    "college_name": ("院校名称",),
    "major_code": ("专业代码",),
    "major_name": ("专业名称",),
    "exam_type": ("招考类型",),
    "plan_count": ("计划数",),
    "admitted_count": ("投档人数", "投档数", "录取人数"),
    "lowest_volunteer": ("录取最低志愿", "录取志愿"),
    "min_score": ("投档最低分", "录取最低分"),
    "min_rank": ("投档最低位次", "录取最低位次"),
}
HEADER_VOCAB = set("序号类别院校代码名称专业招考类型计划数投档人数最低分位次录取志愿")
FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")

RESULT_RE_4 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>[0-9A-Za-z]{2,6})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<count_b>\d+)\s+(?P<min_score>\d+)\s+(?P<min_rank>\d+)\s*$"
)
RESULT_RE_3 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>[0-9A-Za-z]{2,6})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<min_score>\d+)\s+(?P<min_rank>\d+)\s*$"
)
RESULT_RE_2 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>[0-9A-Za-z]{2,6})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<count_b>\d+)\s*$"
)
RESULT_RE_1 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>[0-9A-Za-z]{2,6})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s*$"
)


@dataclass
class ParsedAdmissionResult:
    batch_name: str
    track: str
    result_kind: str
    college_code: str
    college_name: str
    major_code: str
    major_name: str
    plan_count: int | None
    admitted_count: int | None
    min_score: int | None
    min_rank: int | None
    lowest_volunteer: int | str | None = None
    exam_type: str = ""
    year: int = 2025
    seq: int | None = None
    category: str = ""


def parse_admission_result_document(document_id, dry_run=False, force=False, progress=None):
    document = SourceDocument.objects.select_related("source").get(id=document_id)
    existing = document.metadata.get("admission_result_parse", {})
    if existing.get("status") == "success" and not dry_run and not force:
        return {"parsed": 0, "created": 0, "updated": 0, "skipped": True}
    rows, stats = extract_admission_result_rows_with_stats(document)
    if dry_run:
        return {"parsed": len(rows), "created": 0, "updated": 0, "rows": rows, "stats": stats}
    with transaction.atomic():
        if force:
            AdmissionResult.objects.filter(source_document=document).delete()
        result = save_admission_result_rows(rows, document, progress=progress)
        result["parsed"] = len(rows)
        result["stats"] = stats
        _mark_parsed(document, rows, stats, result)
    return result


def extract_admission_result_rows(document):
    rows, _ = extract_admission_result_rows_with_stats(document)
    return rows


def extract_admission_result_rows_with_stats(document):
    path = document_storage_path(document)
    if not path or not path.exists():
        raise FileNotFoundError("本地投档/录取 PDF 不存在")
    xml_bytes = subprocess.check_output(["pdftotext", "-bbox", str(path), "-"], timeout=300)
    context = _document_context(document.title)
    return parse_bbox_xml(xml_bytes, context)


def parse_bbox_xml(xml_bytes, context):
    """Parse pdftotext -bbox XHTML output into validated ParsedAdmissionResult rows."""
    root = etree.fromstring(xml_bytes)
    cols = None
    rows = []
    seen_seqs = []

    for page_no, page in enumerate(root.xpath(".//x:page", namespaces=XHTML_NS), start=1):
        words = _extract_page_words(page)
        if not words:
            continue
        page_cols, header_bottom = _find_header_columns(words)
        if page_cols and len(page_cols) >= 7:
            cols = page_cols
        elif cols is None:
            continue
        else:
            header_bottom = _continuation_header_bottom(words)

        page_height = float(page.attrib["height"])
        max_y = _page_body_max_y(words, page_height)
        body_words = [w for w in words if w["yMin"] > header_bottom + 0.5 and w["yMax"] <= max_y]
        if not body_words:
            continue

        bounds = _build_column_bounds(cols)
        seq_anchors = _find_seq_anchors(body_words, bounds)
        if not seq_anchors:
            continue

        row_ys = [anchor[1] for anchor in seq_anchors]
        by_col = defaultdict(list)
        for word in body_words:
            by_col[_column_for_word(word, bounds)].append(word)

        col_assigned = {}
        for cname, _, _, _ in bounds:
            col_words = by_col[cname]
            if cname in ("college_name", "major_name"):
                col_assigned[cname] = _assign_text_column_to_rows(col_words, row_ys, require_non_empty=True)
            elif cname in ("category", "exam_type"):
                col_assigned[cname] = _assign_text_column_to_rows(col_words, row_ys, require_non_empty=False)
            else:
                col_assigned[cname] = _assign_nearest_words(col_words, row_ys)

        for row_idx, (seq_val, _, _) in enumerate(seq_anchors):
            cell_map = {cname: _join_cell_words(col_assigned[cname][row_idx]) for cname, _, _, _ in bounds}
            parsed = _build_row_from_cells(cell_map, seq_val, context, page_no)
            rows.append(parsed)
            seen_seqs.append(seq_val)

    stats = _validate_parsed_rows(rows, seen_seqs)
    return rows, stats


def _extract_page_words(page):
    words = []
    for elem in page.xpath(".//x:word", namespaces=XHTML_NS):
        text = (elem.text or "").strip()
        if not text:
            continue
        x_min = float(elem.attrib["xMin"])
        x_max = float(elem.attrib["xMax"])
        y_min = float(elem.attrib["yMin"])
        y_max = float(elem.attrib["yMax"])
        words.append(
            {
                "text": text,
                "xMin": x_min,
                "xMax": x_max,
                "yMin": y_min,
                "yMax": y_max,
                "xCenter": (x_min + x_max) / 2.0,
                "yCenter": (y_min + y_max) / 2.0,
            }
        )
    return words


def _find_header_columns(words):
    seq_words = [w for w in words if w["text"] in ("序号", "序") and w["yMin"] < 180]
    if not seq_words:
        return None, 0.0
    hy_min = min(w["yMin"] for w in seq_words) - 22.0
    candidates = [
        w
        for w in words
        if hy_min <= w["yMin"] <= hy_min + 48.0
        and "贵州省" not in w["text"]
        and "首选科目" not in w["text"]
        and all(ch in HEADER_VOCAB for ch in w["text"])
    ]
    if not candidates:
        return None, 0.0
    candidates.sort(key=lambda w: w["xCenter"])

    groups = []
    for word in candidates:
        placed = False
        for group in groups:
            g_center = sum(item["xCenter"] for item in group) / len(group)
            same_row_split = any(
                abs(word["yMin"] - item["yMin"]) < 2.0
                and (abs(word["xMin"] - item["xMax"]) < 4.0 or abs(item["xMin"] - word["xMax"]) < 4.0)
                for item in group
            )
            if abs(word["xCenter"] - g_center) <= 8.0 or same_row_split:
                group.append(word)
                placed = True
                break
        if not placed:
            groups.append([word])

    cols = []
    matched_words = []
    for group in groups:
        ordered = sorted(group, key=lambda w: (round(w["yMin"], 1), w["xMin"]))
        label = "".join(w["text"] for w in ordered)
        x_center = (min(w["xMin"] for w in group) + max(w["xMax"] for w in group)) / 2.0
        for key, aliases in HEADER_ALIASES.items():
            if label in aliases:
                cols.append((key, x_center, min(w["xMin"] for w in group), max(w["xMax"] for w in group)))
                matched_words.extend(group)
                break
    cols.sort(key=lambda item: item[1])
    hy_max = max((w["yMax"] for w in matched_words), default=0.0)
    return cols, hy_max


def _continuation_header_bottom(words):
    """Filter optional repeated title lines at top of headerless continuation pages."""
    return max(
        (
            w["yMax"]
            for w in words
            if w["yMin"] < 80.0 and ("贵州省" in w["text"] or w["text"].startswith("（首选科目"))
        ),
        default=0.0,
    )


def _page_body_max_y(words, page_height):
    remark_y = min(
        (w["yMin"] for w in words if w["text"].startswith("备注") and w["xMin"] < 100.0),
        default=page_height + 10.0,
    )
    footer_y = page_height + 10.0
    for word in words:
        if word["yMin"] <= page_height - 60.0:
            continue
        norm = word["text"].translate(FULLWIDTH_DIGITS)
        if "页，共" in norm or (norm.startswith("第") and "页" in norm) or (norm == "第" and word["xMin"] > 150.0):
            footer_y = min(footer_y, word["yMin"] - 1.0)
    return min(remark_y, footer_y)


def _build_column_bounds(cols):
    bounds = []
    for index, (name, x_center, _, _) in enumerate(cols):
        left = 0.0 if index == 0 else (cols[index - 1][1] + x_center) / 2.0
        right = 9999.0 if index == len(cols) - 1 else (x_center + cols[index + 1][1]) / 2.0
        bounds.append([name, left, right, x_center])

    col_map = {col[0]: col for col in cols}
    for index in range(len(bounds) - 1):
        cur_name, next_name = bounds[index][0], bounds[index + 1][0]
        if cur_name in ("seq", "college_code", "major_code"):
            split = col_map[cur_name][3] + 5.0
            bounds[index][2] = min(bounds[index][2], split)
            bounds[index + 1][1] = bounds[index][2]
        if next_name in ("college_code", "major_code"):
            split = col_map[next_name][2] - 5.0
            bounds[index + 1][1] = max(bounds[index + 1][1], split)
            bounds[index][2] = bounds[index + 1][1]
        if cur_name == "major_name" and next_name == "exam_type":
            split = max(bounds[index][2], col_map[next_name][2] - 25.0)
            bounds[index][2] = split
            bounds[index + 1][1] = split
    return bounds


def _column_for_word(word, bounds):
    xc = word["xCenter"]
    for name, left, right, _ in bounds:
        if left <= xc < right:
            return name
    return bounds[-1][0]


def _find_seq_anchors(body_words, bounds):
    college_codes = [
        w for w in body_words if _column_for_word(w, bounds) == "college_code" and re.fullmatch(r"\d{4}", w["text"])
    ]
    anchors = []
    for word in body_words:
        if _column_for_word(word, bounds) != "seq" or not re.fullmatch(r"\d+", word["text"]):
            continue
        if any(abs(cc["yCenter"] - word["yCenter"]) < 3.0 for cc in college_codes):
            anchors.append((int(word["text"]), word["yCenter"], word))
    anchors.sort(key=lambda item: (item[1], item[0]))
    return anchors


def _assign_nearest_words(col_words, row_ys):
    buckets = [[] for _ in row_ys]
    for word in col_words:
        best_idx = min(range(len(row_ys)), key=lambda idx: abs(row_ys[idx] - word["yCenter"]))
        buckets[best_idx].append(word)
    return buckets


def _assign_text_column_to_rows(col_words, row_ys, require_non_empty=True):
    """Assign wrapped visual lines in a text column to row anchors via centroid-aligned DP."""
    if not col_words:
        return [[] for _ in row_ys]

    vlines = _group_visual_lines(col_words)
    n_lines = len(vlines)
    n_rows = len(row_ys)
    diffs = sorted(row_ys[k + 1] - row_ys[k] for k in range(n_rows - 1))
    step = diffs[0] if diffs else 13.0

    # For non-empty columns with at least 1 line per row, prefer 1-to-many centroid DP,
    # except when lines are tightly stacked or contain a genuine blank cell (detected via sparse DP fallback).
    if require_non_empty and n_lines >= n_rows:
        assigned = _centroid_dp_partition(vlines, row_ys, step)
        if assigned is not None:
            return assigned

    # Optional/sparse columns (or fewer lines than rows): allow 0..k lines per row or block-cluster first
    if not require_non_empty and n_lines == n_rows:
        # When every row has exactly 1 visual line (like exam_type), centroid DP is exact too
        assigned = _centroid_dp_partition(vlines, row_ys, step)
        if assigned is not None:
            return assigned

    return _assign_clustered_blocks(vlines, row_ys, step)


def _group_visual_lines(col_words):
    sorted_words = sorted(col_words, key=lambda w: (w["yCenter"], w["xMin"]))
    vlines = []
    for word in sorted_words:
        if vlines and abs(word["yCenter"] - vlines[-1][0]) <= 2.5:
            vlines[-1][1].append(word)
        else:
            vlines.append([word["yCenter"], [word]])
    return vlines


def _centroid_dp_partition(vlines, row_ys, step):
    n_lines = len(vlines)
    n_rows = len(row_ys)
    inf = 1e18
    dp = [[inf] * (n_rows + 1) for _ in range(n_lines + 1)]
    prev_k = [[-1] * (n_rows + 1) for _ in range(n_lines + 1)]
    dp[0][0] = 0.0
    max_lines_per_cell = 6

    for row_idx in range(1, n_rows + 1):
        row_y = row_ys[row_idx - 1]
        max_i = n_lines - (n_rows - row_idx)
        for i in range(row_idx, max_i + 1):
            best_cost = inf
            best_start = -1
            for start in range(max(row_idx - 1, i - max_lines_per_cell), i):
                prev_cost = dp[start][row_idx - 1]
                if prev_cost >= inf:
                    continue
                mid_y = (vlines[start][0] + vlines[i - 1][0]) / 2.0
                center_err = (mid_y - row_y) ** 2
                span_err = 0.0
                for t in range(start, i - 1):
                    gap = vlines[t + 1][0] - vlines[t][0]
                    if gap > step * 1.6:
                        span_err += (gap - step) ** 2 * 4.0
                cost = prev_cost + center_err + span_err
                if cost < best_cost:
                    best_cost = cost
                    best_start = start
            dp[i][row_idx] = best_cost
            prev_k[i][row_idx] = best_start

    if dp[n_lines][n_rows] >= inf:
        return None
    assigned = [[] for _ in range(n_rows)]
    cur_i = n_lines
    for row_idx in range(n_rows, 0, -1):
        start = prev_k[cur_i][row_idx]
        for t in range(start, cur_i):
            assigned[row_idx - 1].extend(vlines[t][1])
        cur_i = start
    return assigned


def _assign_clustered_blocks(vlines, row_ys, step):
    """Group tightly stacked wrapped lines into cell blocks before matching nearest row anchor."""
    blocks = []
    for yc, words in vlines:
        if blocks and (yc - blocks[-1]["last_yc"]) <= step * 0.95:
            # Keep together only if neither line lands directly on two distinct row anchors
            prev_near = any(abs(blocks[-1]["last_yc"] - ry) <= 2.2 for ry in row_ys)
            cur_near = any(abs(yc - ry) <= 2.2 for ry in row_ys)
            if not (prev_near and cur_near):
                blocks[-1]["lines"].append((yc, words))
                blocks[-1]["last_yc"] = yc
                continue
        blocks.append({"lines": [(yc, words)], "last_yc": yc})

    assigned = [[] for _ in row_ys]
    for block in blocks:
        mid_y = (block["lines"][0][0] + block["lines"][-1][0]) / 2.0
        best_idx = min(range(len(row_ys)), key=lambda idx: abs(row_ys[idx] - mid_y))
        for _, words in block["lines"]:
            assigned[best_idx].extend(words)
    return assigned


def _join_cell_words(words):
    if not words:
        return ""
    vlines = _group_visual_lines(words)
    parts = []
    for _, line_words in vlines:
        line_words.sort(key=lambda w: w["xMin"])
        prev = None
        for word in line_words:
            text = word["text"]
            if prev is not None and word["xMin"] - prev["xMax"] > 1.5:
                if prev["text"][-1].isascii() and text[0].isascii():
                    parts.append(" ")
            parts.append(text)
            prev = word
    return "".join(parts).strip()


def _parse_optional_int(value):
    cleaned = re.sub(r"\s+", "", value or "")
    if not cleaned:
        return None
    if re.fullmatch(r"\d+", cleaned):
        return int(cleaned)
    raise ValueError(f"非预期整数字段值: {value!r}")


def _build_row_from_cells(cells, seq_val, context, page_no):
    college_code = re.sub(r"\s+", "", cells.get("college_code", ""))
    college_name = cells.get("college_name", "").strip()
    major_code = re.sub(r"\s+", "", cells.get("major_code", ""))
    major_name = cells.get("major_name", "").strip()
    exam_type = cells.get("exam_type", "").strip()
    category = cells.get("category", "").strip()
    plan_count = _parse_optional_int(cells.get("plan_count"))
    admitted_count = _parse_optional_int(cells.get("admitted_count"))
    raw_volunteer = re.sub(r"\s+", "", cells.get("lowest_volunteer") or "")
    if not raw_volunteer:
        lowest_volunteer = None
    elif re.fullmatch(r"\d+", raw_volunteer):
        lowest_volunteer = int(raw_volunteer)
    else:
        lowest_volunteer = raw_volunteer
    min_score = _parse_optional_int(cells.get("min_score"))
    min_rank = _parse_optional_int(cells.get("min_rank"))

    if not re.fullmatch(r"\d{4}", college_code):
        raise ValueError(f"第 {page_no} 页序号 {seq_val} 院校代码异常: {college_code!r}")
    if not college_name:
        raise ValueError(f"第 {page_no} 页序号 {seq_val} 院校名称为空")
    if not re.fullmatch(r"[0-9A-Za-z]{2,6}", major_code):
        raise ValueError(f"第 {page_no} 页序号 {seq_val} 专业代码异常: {major_code!r}")
    if not major_name:
        raise ValueError(f"第 {page_no} 页序号 {seq_val} 专业名称为空")

    return ParsedAdmissionResult(
        batch_name=context["batch_name"],
        track=context["track"],
        result_kind=context["result_kind"],
        college_code=college_code,
        college_name=college_name,
        major_code=major_code,
        major_name=major_name,
        plan_count=plan_count,
        admitted_count=admitted_count,
        lowest_volunteer=lowest_volunteer,
        min_score=min_score,
        min_rank=min_rank,
        exam_type=exam_type,
        year=context["year"],
        seq=seq_val,
        category=category,
    )


def _validate_parsed_rows(rows, seen_seqs):
    if not rows:
        raise ValueError("投档/录取 PDF 未解析到任何有效数据行（可能为扫描件或表头识别失败）")
    max_seq = max(seen_seqs)
    seq_set = set(seen_seqs)
    missing_seqs = sorted(set(range(1, max_seq + 1)) - seq_set)
    duplicate_count = len(seen_seqs) - len(seq_set)
    if missing_seqs or duplicate_count or len(rows) != max_seq:
        raise ValueError(
            f"投档/录取 PDF 解析序号校验失败: 解析={len(rows)}, 最大序号={max_seq}, "
            f"缺号数={len(missing_seqs)} (样例={missing_seqs[:10]}), 重复数={duplicate_count}"
        )
    return {
        "max_seq": max_seq,
        "missing_seqs": [],
        "duplicate_count": 0,
    }


# Kept for backward compatibility with existing line-level unit tests
def parse_result_lines(lines, context):
    rows = []
    pending_fragments = []
    previous = None
    for raw_line in lines:
        line = raw_line.rstrip()
        match = _match_result_line(line)
        if match:
            data = match.groupdict()
            inline_major, inline_exam_type = _split_major_and_exam_type(data["major_name"])
            if pending_fragments and inline_major and previous:
                previous.major_name += "".join(pending_fragments)
                pending_fragments = []
            prefix = ""
            if pending_fragments and not inline_major:
                prefix = "".join(pending_fragments)
                pending_fragments = []
            row = _row_from_match(data, context, prefix + inline_major)
            row.exam_type = inline_exam_type
            rows.append(row)
            previous = row
            continue
        fragment = _candidate_fragment(line)
        if not fragment:
            continue
        if previous and _has_open_group(previous.major_name):
            previous.major_name += fragment
        else:
            pending_fragments.append(fragment)
    if pending_fragments and previous:
        previous.major_name += "".join(pending_fragments)
    return rows


def _get_or_create_college(name, college_cache):
    college = college_cache.get(name)
    if college is not None:
        return college
    college = College.objects.filter(name=name).order_by("-code", "id").first()
    if college is None:
        college, _ = College.objects.get_or_create(name=name)
    college_cache[name] = college
    return college


def save_admission_result_rows(rows, document, progress=None):
    created = 0
    updated = 0
    skipped = 0
    skipped_examples = []
    total = len(rows)
    college_cache = {}
    batch_cache = {}
    unit_cache = {}
    unit_major_cache = {}

    with transaction.atomic():
        existing_map = {
            (r.year, r.batch_id, r.college_id, r.unit_id, r.unit_major_id, r.notes): r
            for r in AdmissionResult.objects.filter(source_document=document)
        }
        for index, row in enumerate(rows, start=1):
            bad_reason = invalid_college_name_reason(row.college_name)
            if bad_reason:
                skipped += 1
                if len(skipped_examples) < 10:
                    skipped_examples.append(
                        {
                            "seq": row.seq,
                            "college_code": row.college_code,
                            "college_name": row.college_name,
                            "reason": bad_reason,
                        }
                    )
                if progress and (index == 1 or index % 1000 == 0 or index == total):
                    progress(index, total, created, updated)
                continue

            college = _get_or_create_college(row.college_name, college_cache)

            batch_key = (row.year, row.track, row.batch_name)
            batch = batch_cache.get(batch_key)
            if batch is None:
                batch, _ = AdmissionBatch.objects.get_or_create(
                    year=row.year,
                    province="贵州",
                    category="普通类",
                    track=row.track,
                    batch_name=row.batch_name,
                    defaults={"volunteer_unit_type": "院校/专业代码", "source_url": document.url},
                )
                batch_cache[batch_key] = batch

            unit_key = (batch.id, college.id, row.college_code)
            unit = unit_cache.get(unit_key)
            if unit is None:
                unit, _ = AdmissionUnit.objects.get_or_create(
                    batch=batch,
                    college=college,
                    group_code=row.college_code,
                    defaults={
                        "group_name": row.college_name,
                        "source_document": document,
                        "notes": "投档/录取结果中的4位院校代码，未覆盖院校国标代码。",
                    },
                )
                unit_cache[unit_key] = unit

            um_key = (unit.id, row.major_code, row.major_name)
            unit_major = unit_major_cache.get(um_key)
            if unit_major is None:
                unit_major, _ = AdmissionUnitMajor.objects.get_or_create(
                    unit=unit,
                    major_code=row.major_code,
                    major_name=row.major_name,
                    defaults={"source_document": document},
                )
                unit_major_cache[um_key] = unit_major

            notes = _result_notes(row)
            result_key = (row.year, batch.id, college.id, unit.id, unit_major.id, notes)
            admission_result = existing_map.get(result_key)
            defaults = {
                "min_score": row.min_score,
                "min_rank": row.min_rank,
                "plan_count": row.plan_count,
                "admitted_count": row.admitted_count,
                "notes": notes,
            }
            if admission_result:
                for field, value in defaults.items():
                    setattr(admission_result, field, value)
                admission_result.save(update_fields=[*defaults.keys(), "updated_at"])
                updated += 1
            else:
                created_obj = AdmissionResult.objects.create(
                    year=row.year,
                    batch=batch,
                    college=college,
                    unit=unit,
                    unit_major=unit_major,
                    source_document=document,
                    **defaults,
                )
                existing_map[result_key] = created_obj
                created += 1
            if progress and (index == 1 or index % 1000 == 0 or index == total):
                progress(index, total, created, updated)
    return {"created": created, "updated": updated, "skipped": skipped, "skipped_examples": skipped_examples}


def _row_from_match(data, context, major_name):
    count_a = int(data["count_a"])
    count_b = int(data["count_b"]) if data.get("count_b") else None
    result_kind = context["result_kind"]
    is_zero_admitted = result_kind == "投档" and count_b is None and not data.get("min_score")
    admitted_count = 0 if is_zero_admitted else count_a
    return ParsedAdmissionResult(
        year=context.get("year", 2025),
        batch_name=context["batch_name"],
        track=context["track"],
        result_kind=result_kind,
        college_code=data["college_code"],
        college_name=data["college_name"].strip(),
        major_code=data["major_code"],
        major_name=major_name,
        plan_count=count_a if result_kind == "投档" and (count_b is not None or is_zero_admitted) else None,
        admitted_count=count_b if result_kind == "投档" and count_b is not None else admitted_count,
        lowest_volunteer=count_b if result_kind == "录取" else None,
        min_score=int(data["min_score"]) if data.get("min_score") else None,
        min_rank=int(data["min_rank"]) if data.get("min_rank") else None,
    )


def _document_context(title):
    year_match = re.search(r"(20\d{2})", title or "")
    year = int(year_match.group(1)) if year_match else 2025
    track = ExamTrack.HISTORY if "历史" in title else ExamTrack.PHYSICS
    result_kind = "投档" if "投档" in title else "录取"
    batch_name = re.sub(r"^贵州省20\d{2}年高考", "", title)
    batch_name = re.sub(r"（首选科目[物理历史]+）$", "", batch_name)
    batch_name = batch_name.replace("投档情况", "").replace("录取情况", "")
    batch_name = batch_name.replace("普通类", "", 1) if batch_name.startswith("普通类") else batch_name
    return {"year": year, "track": track, "result_kind": result_kind, "batch_name": batch_name.strip()}


def _candidate_fragment(line):
    text = line.strip()
    if not text or _is_noise_line(text):
        return ""
    if _match_result_line(line):
        return ""
    return _clean_fragment(text)


def _clean_fragment(text):
    return re.sub(r"\s+", "", text)


def _split_major_and_exam_type(text):
    compact = _clean_fragment(text)
    for exam_type in (
        "一般统考生",
        "国家公费师范生(国家专项计划)",
        "国家公费师范生",
        "国家免费医学生",
        "优师专项",
        "国家专项计划",
        "地方专项计划",
        "民族班",
        "少数民族预科",
        "预科",
    ):
        if compact.endswith(exam_type):
            return compact[: -len(exam_type)], exam_type
    return compact, ""


def _is_noise_line(text):
    return (
        bool(re.match(r"^贵州省20\d{2}年", text))
        or text.startswith("（首选科目")
        or text.startswith("序号")
        or text.startswith("院校")
        or text.startswith("代码")
        or text.startswith("第")
        or "院校名称" in text
        or "专业名称" in text
        or "最低分" in text
        or "低位次" in text
    )


def _match_result_line(line):
    return RESULT_RE_4.match(line) or RESULT_RE_3.match(line) or RESULT_RE_2.match(line) or RESULT_RE_1.match(line)


def _result_notes(row):
    notes = [row.result_kind]
    if row.category:
        notes.append(f"类别：{row.category}")
    if row.exam_type:
        notes.append(f"招考类型：{row.exam_type}")
    if row.lowest_volunteer is not None:
        notes.append(f"录取最低志愿：{row.lowest_volunteer}")
    if row.seq is not None:
        notes.append(f"序号：{row.seq}")
    return "；".join(notes)


def _has_open_group(text):
    return text.count("(") > text.count(")") or text.count("（") > text.count("）")


def _mark_parsed(document, rows, stats, save_result=None):
    save_result = save_result or {}
    track = rows[0].track if rows else ""
    year = rows[0].year if rows else _document_context(document.title)["year"]
    metadata = dict(document.metadata)
    metadata["admission_result_parse"] = {
        "status": "success",
        "parser": "pdftotext_bbox_v2",
        "year": year,
        "track": track,
        "parsed_rows": len(rows),
        "skipped_rows": save_result.get("skipped", 0),
        "skipped_examples": save_result.get("skipped_examples", []),
        "max_seq": stats.get("max_seq", len(rows)),
        "missing_seqs": stats.get("missing_seqs", []),
    }
    document.metadata = metadata
    document.status = SourceDocument.Status.PARSED
    document.save(update_fields=["metadata", "status", "updated_at"])
