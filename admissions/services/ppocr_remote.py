import json
import shlex
import subprocess
from pathlib import Path

from django.conf import settings

from admissions.models import AdmissionPlanOcrRow, SourceDocument
from admissions.services.document_utils import document_storage_path
from admissions.services.ppocr_plan import compare_staged_ppocr_with_existing, fill_cross_page_college_context, issue_pages_for_small_sample, parse_ppocr_plan_rows, stage_ppocr_plan_rows


DEFAULT_REMOTE_HOST = "root@172.16.0.24"
DEFAULT_REMOTE_DIR = "/root/gaokao-ocr-test"
DEFAULT_REMOTE_VENV = "/root/gaokao-ocr-test/venv"


def run_ppocr_small_sample(
    document_id,
    pages=None,
    limit=10,
    run_remote=False,
    remote_host=DEFAULT_REMOTE_HOST,
    remote_dir=DEFAULT_REMOTE_DIR,
    remote_venv=DEFAULT_REMOTE_VENV,
    dpi=200,
    batch_size=5,
    force_ocr=False,
):
    document = SourceDocument.objects.get(id=document_id)
    selected_pages = _selected_pages(document, pages, limit)
    results = []
    for page_batch in _chunks(selected_pages, batch_size):
        rendered = []
        for page_no in page_batch:
            image_path = render_pdf_page(document, page_no, dpi=dpi)
            json_path = ocr_json_path(document, page_no)
            rendered.append((page_no, image_path, json_path))
        if run_remote:
            remote_targets = [(page_no, image_path, json_path) for page_no, image_path, json_path in rendered if force_ocr or not json_path.exists()]
            run_remote_ppocr_batch(remote_targets, remote_host=remote_host, remote_dir=remote_dir, remote_venv=remote_venv)
        batch_results = []
        for page_no, image_path, json_path in rendered:
            item = {
                "page_no": page_no,
                "image_path": str(image_path),
                "json_path": str(json_path),
                "ran_remote": run_remote,
                "staged": None,
                "diff": None,
            }
            if json_path.exists():
                payload = json.loads(json_path.read_text(encoding="utf-8"))
                rows = parse_ppocr_plan_rows(payload, page_no=page_no, year=2026, track="history")
                item["staged"] = stage_ppocr_plan_rows(document, rows)
            batch_results.append(item)
        context_pages = _context_pages_for_batch(selected_pages, page_batch)
        context_result = fill_cross_page_college_context(document, context_pages)
        for item in batch_results:
            if item["staged"]:
                item["context"] = context_result
                item["diff"] = compare_staged_ppocr_with_existing(document, page_no=item["page_no"])
        results.extend(batch_results)
    return {"document_id": document.id, "pages": selected_pages, "run_remote": run_remote, "results": results}


def render_pdf_page(document, page_no, dpi=200):
    pdf_path = document_storage_path(document)
    if not pdf_path or not pdf_path.exists():
        raise FileNotFoundError("本地 PDF 不存在")
    out_prefix = page_image_path(document, page_no).with_suffix("")
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        ["pdftoppm", "-singlefile", "-f", str(page_no), "-l", str(page_no), "-r", str(dpi), "-png", str(pdf_path), str(out_prefix)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=180,
    )
    return out_prefix.with_suffix(".png")


def run_remote_ppocr(image_path, json_path, remote_host=DEFAULT_REMOTE_HOST, remote_dir=DEFAULT_REMOTE_DIR, remote_venv=DEFAULT_REMOTE_VENV):
    run_remote_ppocr_batch([(0, image_path, json_path)], remote_host=remote_host, remote_dir=remote_dir, remote_venv=remote_venv)
    return json_path


def run_remote_ppocr_batch(page_files, remote_host=DEFAULT_REMOTE_HOST, remote_dir=DEFAULT_REMOTE_DIR, remote_venv=DEFAULT_REMOTE_VENV):
    if not page_files:
        return []
    for _page_no, _image_path, json_path in page_files:
        json_path.parent.mkdir(parents=True, exist_ok=True)
    remote_input_dir = f"{remote_dir}/input"
    remote_output_dir = f"{remote_dir}/output_ppocr"
    _run(["ssh", "-o", "BatchMode=yes", remote_host, f"mkdir -p {shlex.quote(remote_input_dir)} {shlex.quote(remote_output_dir)}"])
    _run(["scp", *[str(image_path) for _page_no, image_path, _json_path in page_files], f"{remote_host}:{remote_input_dir}/"])
    pairs = [
        (f"{remote_input_dir}/{image_path.name}", f"{remote_output_dir}/{json_path.name}")
        for _page_no, image_path, json_path in page_files
    ]
    script = _remote_ppocr_batch_script(pairs, remote_venv)
    _run(["ssh", "-o", "BatchMode=yes", remote_host, script], timeout=max(300, 90 * len(page_files)))
    _run(["scp", *[f"{remote_host}:{remote_output}" for _remote_input, remote_output in pairs], str(page_files[0][2].parent) + "/"])
    return [json_path for _page_no, _image_path, json_path in page_files]


def page_image_path(document, page_no):
    return Path(settings.DATA_DIR) / "ocr" / "ppocr" / str(document.id) / "pages" / f"page_{page_no:04d}.png"


def ocr_json_path(document, page_no):
    return Path(settings.DATA_DIR) / "ocr" / "ppocr" / str(document.id) / "json" / f"page_{page_no:04d}.json"


def _selected_pages(document, pages, limit):
    if pages:
        return list(dict.fromkeys(int(page) for page in pages))
    sample = issue_pages_for_small_sample(document, limit=limit)
    if sample:
        return [item["page_no"] for item in sample]
    staged_sample = staged_issue_pages_for_sample(document, limit=limit)
    if staged_sample:
        return [item["page_no"] for item in staged_sample]
    return list(range(1, min(limit, document.metadata.get("admission_plan_text", {}).get("pages") or limit) + 1))


def staged_issue_pages_for_sample(document, limit=10):
    rows = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version="ppocr_v5_bbox_v1")
    major_pages = set(rows.filter(row_type=AdmissionPlanOcrRow.RowType.MAJOR).values_list("page_no", flat=True))
    page_scores = {}
    for row in rows:
        if row.page_no not in major_pages:
            continue
        reason = _staged_issue_reason(row)
        if not reason:
            continue
        score = page_scores.setdefault(row.page_no, {"page_no": row.page_no, "issues": 0, "unknown": 0, "ocr_suspect": 0, "missing_college": 0, "manual_review": 0})
        score["issues"] += 1
        score[reason] += 1
    return sorted(page_scores.values(), key=lambda item: (-item["issues"], item["page_no"]))[:limit]


def _chunks(items, batch_size):
    size = max(int(batch_size or 1), 1)
    for index in range(0, len(items), size):
        yield items[index : index + size]


def _context_pages_for_batch(all_pages, page_batch):
    first = page_batch[0]
    earlier_pages = [page for page in all_pages if page < first]
    if earlier_pages:
        return [earlier_pages[-1], *page_batch]
    return page_batch


def _staged_issue_reason(row):
    if row.row_type == AdmissionPlanOcrRow.RowType.UNKNOWN:
        return "unknown"
    if row.review_status == AdmissionPlanOcrRow.ReviewStatus.OCR_SUSPECT:
        return "ocr_suspect"
    if row.review_status == AdmissionPlanOcrRow.ReviewStatus.MANUAL_REVIEW:
        return "manual_review"
    if row.row_type == AdmissionPlanOcrRow.RowType.MAJOR and not row.college_code:
        return "missing_college"
    return ""


def _remote_ppocr_batch_script(pairs, remote_venv):
    code = f"""
import json
import paddle
from pathlib import Path
from paddleocr import PaddleOCR
paddle.device.set_device("gpu:0")
ocr = PaddleOCR(
    lang="ch",
    ocr_version="PP-OCRv5",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
    text_recognition_batch_size=1,
    device="gpu:0",
)
for image_path, output_path in {pairs!r}:
    payload = []
    for item in ocr.predict(image_path):
        data = item.json if isinstance(item.json, dict) else item.json()
        payload.append(data)
    Path(output_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
"""
    return f"{shlex.quote(remote_venv + '/bin/python')} - <<'PY'\n{code}\nPY"


def _run(command, timeout=120):
    subprocess.check_call(command, timeout=timeout)
