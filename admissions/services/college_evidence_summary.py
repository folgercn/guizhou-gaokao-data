from collections import defaultdict

from admissions.models import CollegeVerificationEvidence
from admissions.services.college_audit import normalize_evidence_value


def grouped_college_evidence(evidence_rows):
    groups = {}
    for item in evidence_rows:
        group = groups.setdefault(
            item.field_name,
            {
                "field_name": item.field_name,
                "field_label": item.get_field_name_display(),
                "values": defaultdict(list),
                "source_count": 0,
                "has_conflict": False,
            },
        )
        group["source_count"] += 1
        group["values"][item.field_value or "-"].append(item)

    result = []
    for group in groups.values():
        normalized_values = {
            normalize_evidence_value(group["field_name"], value)
            for value in group["values"]
            if value and value != "-"
        }
        normalized_values.discard("")
        group["has_conflict"] = len(normalized_values) > 1 and group["field_name"] not in {"code", "school_identifier"}
        group["values"] = [{"value": value, "items": items} for value, items in sorted(group["values"].items())]
        result.append(group)
    return sorted(result, key=lambda row: CollegeVerificationEvidence.FieldName(row["field_name"]).label)


def college_evidence_field_coverage(college):
    field_names = set(college.verification_evidence.values_list("field_name", flat=True))
    return [
        {
            "field_name": value,
            "field_label": label,
            "covered": value in field_names,
        }
        for value, label in CollegeVerificationEvidence.FieldName.choices
    ]
