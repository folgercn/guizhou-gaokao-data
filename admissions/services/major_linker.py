import re

from admissions.models import AdmissionUnitMajor, Major


def link_admission_majors_to_catalog(limit=None, force=False, progress=None):
    major_map = _major_name_map()
    queryset = AdmissionUnitMajor.objects.select_related("major", "unit__batch").filter(unit__batch__batch_name__contains="本科").order_by("id")
    if not force:
        queryset = queryset.filter(major__isnull=True)
    if limit:
        queryset = queryset[:limit]

    total = queryset.count() if hasattr(queryset, "count") else len(queryset)
    linked = skipped = 0
    for index, unit_major in enumerate(queryset, start=1):
        major = major_map.get(_normalize_major_name(unit_major.major_name))
        if not major:
            skipped += 1
        else:
            unit_major.major = major
            unit_major.save(update_fields=["major", "updated_at"])
            linked += 1
        if progress and (index == 1 or index % 1000 == 0 or index == total):
            progress(index, total, linked, skipped)
    return {"total": total, "linked": linked, "skipped": skipped}


def _major_name_map():
    items = {}
    for major in Major.objects.all().order_by("code"):
        items.setdefault(_normalize_major_name(major.name), major)
    return items


def _normalize_major_name(name):
    text = str(name or "").strip()
    text = re.sub(r"[（(〈<《].*$", "", text)
    text = re.sub(r"(专业|类)$", "", text) if len(text) > 4 else text
    return re.sub(r"\s+", "", text)
