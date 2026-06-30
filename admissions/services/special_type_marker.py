import re
from collections import Counter

from admissions.models import AdmissionUnitMajor


def mark_special_plan_majors(year=2026, dry_run=True, limit=None):
    queryset = AdmissionUnitMajor.objects.filter(unit__batch__year=year).order_by("id")
    if limit:
        queryset = queryset[:limit]
    total = changed = 0
    by_type = Counter()
    examples = []
    for row in queryset:
        total += 1
        special_type = classify_special_type(row.major_name, row.unit.batch.batch_name)
        by_type[special_type or "none"] += 1
        if row.special_type == special_type:
            continue
        changed += 1
        examples.append({"id": row.id, "major_name": row.major_name, "from": row.special_type, "to": special_type})
        if not dry_run:
            row.special_type = special_type
            row.save(update_fields=["special_type", "updated_at"])
    return {"total": total, "changed": changed, "by_type": dict(by_type.most_common()), "examples": examples[:30]}


def classify_special_type(major_name, batch_name=""):
    text = str(major_name or "")
    batch = str(batch_name or "")
    if "预科" in text:
        return AdmissionUnitMajor.SpecialType.PREPARATORY
    if re.search(r"(试验班|实验班|拔尖|卓越)", text):
        return AdmissionUnitMajor.SpecialType.EXPERIMENTAL_CLASS
    if "艺术" in batch or re.search(r"(音乐|绘画|动画|美术|艺术设计|视觉传达设计|环境设计|产品设计|服装与服饰设计|数字媒体艺术|舞蹈|表演|戏剧|编导|播音)", text):
        return AdmissionUnitMajor.SpecialType.ART
    if re.search(r"(军官|指挥|公安|警务|侦查|治安|边防|作战|军事|舰艇|潜艇|火箭军|国防)", text):
        return AdmissionUnitMajor.SpecialType.MILITARY_POLICE
    return ""
