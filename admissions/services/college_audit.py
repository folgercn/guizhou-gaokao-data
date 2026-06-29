import re
from collections import Counter
from collections import defaultdict

from django.db.models import Count

from admissions.models import College, CollegeVerificationEvidence, VerificationStatus
from admissions.services.college_integrity import invalid_college_reason


IGNORED_CONFLICT_FIELDS = {"code", "school_identifier"}


def audit_college_verification(limit=None):
    colleges = College.objects.order_by("name")
    if limit:
        colleges = colleges[:limit]
    processed = 0
    verified = 0
    needs_review = 0
    pending = 0
    rejected = 0
    for college in colleges:
        processed += 1
        if invalid_college_reason(college):
            college.verification_status = VerificationStatus.REJECTED
            rejected += 1
            college.save(update_fields=["verification_status"])
            continue
        conflicts = normalized_evidence_conflicts(college)
        source_count = (
            college.verification_evidence.values_list("source_kind", flat=True).distinct().count()
        )
        if conflicts:
            college.verification_status = VerificationStatus.NEEDS_REVIEW
            needs_review += 1
        elif source_count >= 2:
            college.verification_status = VerificationStatus.VERIFIED
            verified += 1
        else:
            college.verification_status = VerificationStatus.PENDING
            pending += 1
        college.save(update_fields=["verification_status"])
    return {"processed": processed, "verified": verified, "needs_review": needs_review, "pending": pending, "rejected": rejected}


def college_verification_issues(limit=50, priority=False):
    issues = []
    for college in College.objects.prefetch_related("verification_evidence").order_by("verification_status", "name"):
        if college.verification_status == VerificationStatus.REJECTED:
            continue
        conflicts = normalized_evidence_conflicts(college)
        if invalid_college_reason(college):
            continue
        source_kinds = sorted(set(college.verification_evidence.values_list("source_kind", flat=True)))
        plan_usage = _plan_usage_counts(college)
        if conflicts:
            issues.append(
                {
                    "college": college,
                    "status": VerificationStatus.NEEDS_REVIEW,
                    "reason": "字段冲突",
                    "details": _conflict_details(conflicts),
                    "source_count": len(source_kinds),
                    "plan_usage": _format_plan_usage(plan_usage),
                    "plan_usage_2026": plan_usage.get(2026, 0),
                    "name_candidates": college_name_candidates(college),
                    "name_flags": suspicious_college_name_reasons(college.name),
                }
            )
        elif len(source_kinds) < 2:
            issues.append(
                {
                    "college": college,
                    "status": VerificationStatus.PENDING,
                    "reason": "证据源不足",
                    "details": " / ".join(source_kinds) or "暂无核验证据",
                    "source_count": len(source_kinds),
                    "plan_usage": _format_plan_usage(plan_usage),
                    "plan_usage_2026": plan_usage.get(2026, 0),
                    "name_candidates": college_name_candidates(college),
                    "name_flags": suspicious_college_name_reasons(college.name),
                }
            )
    if priority:
        issues.sort(key=_college_issue_priority_key)
    if limit:
        return issues[:limit]
    return issues


def college_verification_issue_summary():
    by_reason = Counter()
    by_status = Counter()
    by_source_count = Counter()
    for item in college_verification_issues(limit=None):
        by_reason[item["reason"]] += 1
        by_status[item["status"]] += 1
        by_source_count[item["source_count"]] += 1
    return {
        "by_reason": dict(by_reason.most_common()),
        "by_status": dict(by_status.most_common()),
        "by_source_count": dict(sorted(by_source_count.items())),
    }


def college_conflict_ids():
    ids = []
    for college in College.objects.prefetch_related("verification_evidence").order_by("id"):
        if normalized_evidence_conflicts(college):
            ids.append(college.id)
    return ids


def college_name_candidates(college, limit=5):
    name = college.name.strip()
    if len(name) < 4:
        return []
    rows = (
        College.objects.exclude(id=college.id)
        .exclude(verification_status=VerificationStatus.REJECTED)
        .filter(name__contains=name)
        .order_by("verification_status", "name")[:limit]
    )
    return list(rows)


def suspicious_college_name_reasons(name):
    text = str(name or "").strip()
    reasons = []
    if re.search(r"[\u4e00-\u9fff][A-Za-z]$", text):
        reasons.append("末尾英文疑似OCR")
    if re.search(r"[\u4e00-\u9fff]\d+[A-Za-z]$", text):
        reasons.append("末尾数字英文疑似OCR")
    if re.search(r"[\u4e00-\u9fff][A-Za-z][\u4e00-\u9fff]", text):
        reasons.append("英文夹入中文")
    if re.search(r"\d+[A-Za-z][\u4e00-\u9fff]", text):
        reasons.append("数字英文夹入中文")
    if text.endswith(("招飞局", "招生办", "考试院")):
        reasons.append("机构名非院校")
    return reasons


def _conflict_details(conflicts):
    return "; ".join(f"{item['field']}: {' / '.join(item['values'])}" for item in conflicts)


def _plan_usage_counts(college):
    rows = college.admission_units.values("batch__year").annotate(total=Count("id")).order_by("batch__year")
    return {row["batch__year"]: row["total"] for row in rows}


def _format_plan_usage(plan_usage):
    return ", ".join(f"{year}: {total}" for year, total in sorted(plan_usage.items()))


def _college_issue_priority_key(item):
    return (
        -item["plan_usage_2026"],
        -len(item["name_candidates"]),
        item["source_count"],
        item["college"].name,
    )


def normalized_evidence_conflicts(college):
    values_by_field = defaultdict(set)
    raw_values_by_field = defaultdict(set)
    for item in college.verification_evidence.all():
        if not item.field_value or item.field_name in IGNORED_CONFLICT_FIELDS:
            continue
        normalized_value = normalize_evidence_value(item.field_name, item.field_value)
        if not normalized_value:
            continue
        values_by_field[item.field_name].add(normalized_value)
        raw_values_by_field[item.field_name].add(item.field_value)
    return [
        {"field": CollegeVerificationEvidence.FieldName(field).label, "values": sorted(raw_values_by_field[field])}
        for field, values in values_by_field.items()
        if len(values) > 1
    ]


def normalize_evidence_value(field_name, value):
    value = re.sub(r"\s+", "", value or "")
    if field_name == CollegeVerificationEvidence.FieldName.NAME:
        return value.replace("（", "(").replace("）", ")")
    if field_name == CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL:
        if value in {"未知", "暂无", "无"}:
            return ""
        return "专科" if value in {"高职(专科)", "高职专科", "专科"} else value
    if field_name == CollegeVerificationEvidence.FieldName.AUTHORITY:
        authority_aliases = {
            "国家民委": "国家民族事务委员会",
            "中央办公厅": "中共中央办公厅",
            "中华妇女联合会": "中华全国妇女联合会",
        }
        if "中国民用航空局" in value:
            return "中国民用航空局"
        if value in authority_aliases:
            return authority_aliases[value]
        value = value.replace("教育委员会", "教委")
        for suffix in ["教育厅", "教委", "教育局"]:
            if value.endswith(suffix):
                return value[: -len(suffix)]
    return value
