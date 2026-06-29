import re

from admissions.models import AdmissionUnitMajor


def clean_plan_major_names(year=2026, dry_run=True, limit=None):
    queryset = AdmissionUnitMajor.objects.filter(unit__batch__year=year).order_by("id")
    if limit:
        queryset = queryset[:limit]
    total = changed = 0
    examples = []
    for row in queryset:
        total += 1
        cleaned = clean_plan_major_name(row.major_name)
        if cleaned["major_name"] == row.major_name:
            continue
        if AdmissionUnitMajor.objects.filter(unit=row.unit, major_code=row.major_code, major_name=cleaned["major_name"]).exclude(id=row.id).exists():
            continue
        changed += 1
        examples.append({"id": row.id, "from": row.major_name, "to": cleaned["major_name"], "note": cleaned["note"]})
        if not dry_run:
            row.major_name = cleaned["major_name"]
            row.body_limit = _append_note(row.body_limit, cleaned["note"])
            row.save(update_fields=["major_name", "body_limit", "updated_at"])
    return {"total": total, "changed": changed, "examples": examples[:30]}


def clean_plan_major_name(name):
    original = str(name or "").strip()
    text = original
    notes = []
    text, bracket_notes = _strip_square_bracket_notes(text)
    notes.extend(bracket_notes)
    text, suffix_notes = _strip_leaked_field_suffix(text)
    notes.extend(suffix_notes)
    text = _dedupe_tail_phrase(text)
    if notes:
        text = re.sub(r"(本科|普通类)$", "", text)
        text = re.sub(r"[A-Z]$", "", text)
    text = text.strip(" ，,;；")
    if _unsafe_clean_result(text):
        return {"major_name": original, "note": ""}
    return {"major_name": text or original, "note": "；".join(note for note in notes if note)}


def _strip_square_bracket_notes(text):
    notes = []

    def replace(match):
        content = match.group(1).strip()
        if _looks_like_note(content):
            notes.append(content)
            return ""
        return match.group(0)

    return re.sub(r"\[([^\]]+)\]", replace, text), notes


def _strip_leaked_field_suffix(text):
    notes = []
    patterns = [
        r"(本科|普通类)\[?办学地点[:：]?.*$",
        r"(办学地点[:：].*)$",
        r"(学地点[:：]?.*)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match and match.start() > 1:
            note = match.group(1).strip("[]")
            notes.append(note)
            text = text[: match.start()]
            break
    return text, notes


def _dedupe_tail_phrase(text):
    for size in range(min(12, len(text) // 2), 1, -1):
        if text[-size:] == text[-2 * size : -size]:
            return text[:-size]
    return text


def _looks_like_note(text):
    return bool(re.search(r"(办学地点|校区|不招|色盲|色弱|身高|单科|英语|语种|学费|专项计划)", text))


def _unsafe_clean_result(text):
    return bool(re.search(r"(代码院|再科目|计划语种|学费|[|]|\d{4}.+\d{3})", text)) or len(text) > 80


def _append_note(existing, note):
    if not note:
        return existing
    if not existing:
        return note
    if note in existing:
        return existing
    return f"{existing}；{note}"
