
import pandas as pd
from rapidfuzz import fuzz


def normalize_value(value):
    """Normalize values and handle missing data."""
    if pd.isna(value):
        return ""

    return str(value).strip().lower()


def get_column_type(column):
    """Identify the purpose of a column."""

    name = column.lower()

    if "email" in name:
        return "email"

    if any(word in name for word in ["phone", "mobile", "contact"]):
        return "phone"

    if "name" in name:
        return "name"

    if "address" in name:
        return "address"

    return "other"


def compare_records(record1, record2, compare_columns):
    """Compare two records using field-specific matching rules."""

    email_match = False
    phone_match = False
    name_similarity = 0

    total_score = 0
    total_weight = 0

    for column in compare_columns:

        value1 = normalize_value(record1[column])
        value2 = normalize_value(record2[column])

        if not value1 or not value2:
            continue

        column_type = get_column_type(column)

        if column_type == "email":
            weight = 3.0
            score = fuzz.ratio(value1, value2)

            if value1 == value2:
                email_match = True

        elif column_type == "phone":
            weight = 3.0
            score = fuzz.ratio(value1, value2)

            if value1 == value2:
                phone_match = True

        elif column_type == "name":
            weight = 2.5
            score = fuzz.ratio(value1, value2)
            name_similarity = max(name_similarity, score)

        elif column_type == "address":
            weight = 1.5
            score = fuzz.ratio(value1, value2)

        else:
            weight = 1.0
            score = fuzz.ratio(value1, value2)

        total_score += score * weight
        total_weight += weight

    if total_weight == 0:
        return 0

    similarity = total_score / total_weight

    # Require strong identity evidence.
    # Similar names alone are not enough.
    if not email_match and not phone_match:
        return 0

    # If both email and phone are present and both conflict,
    # do not group the records.
    email1 = normalize_value(
        next((record1[c] for c in compare_columns
              if get_column_type(c) == "email"), "")
    )
    email2 = normalize_value(
        next((record2[c] for c in compare_columns
              if get_column_type(c) == "email"), "")
    )

    phone1 = normalize_value(
        next((record1[c] for c in compare_columns
              if get_column_type(c) == "phone"), "")
    )
    phone2 = normalize_value(
        next((record2[c] for c in compare_columns
              if get_column_type(c) == "phone"), "")
    )

    if email1 and email2 and phone1 and phone2:
        if email1 != email2 and phone1 != phone2:
            return 0

    return round(similarity, 2)




def find_possible_match(record1, record2, compare_columns):
    """Identify similar records that need manual review."""

    name_columns = [
        c for c in compare_columns
        if get_column_type(c) == "name"
    ]

    if not name_columns:
        return None

    name_scores = []

    for column in name_columns:
        value1 = normalize_value(record1[column])
        value2 = normalize_value(record2[column])

        if value1 and value2:
            score = fuzz.token_set_ratio(value1, value2)
            name_scores.append(score)

    if not name_scores:
        return None

    name_score = max(name_scores)

    # Require stronger name similarity
    if name_score < 80:
        return None

    email_columns = [
        c for c in compare_columns
        if get_column_type(c) == "email"
    ]

    phone_columns = [
        c for c in compare_columns
        if get_column_type(c) == "phone"
    ]

    email_conflict = any(
        normalize_value(record1[c])
        and normalize_value(record2[c])
        and normalize_value(record1[c]) != normalize_value(record2[c])
        for c in email_columns
    )

    phone_conflict = any(
        normalize_value(record1[c])
        and normalize_value(record2[c])
        and normalize_value(record1[c]) != normalize_value(record2[c])
        for c in phone_columns
    )

    # At least one identity field must conflict
    if not email_conflict and not phone_conflict:
        return None

    if email_conflict and phone_conflict:
        reason = "Similar names but different email and phone"
    elif email_conflict:
        reason = "Similar names but different email"
    else:
        reason = "Similar names but different phone"

    return {
        "similarity_score": round(float(name_score), 2),
        "match_type": "possible_duplicate",
        "reason": reason
    }


def detect_duplicates(file_path, threshold=80):

    df = pd.read_csv(file_path)
    # Convert missing CSV values (NaN) to None for JSON compatibility
    df = df.astype(object).where(pd.notna(df), None)

    compare_columns = [
        column for column in df.columns
        if column.lower() != "id"
        and not column.lower().endswith("_id")
    ]

    if not compare_columns:
        raise ValueError("No columns available for comparison")

    groups = []
    possible_groups = []
    used_records = set()
    possible_pairs = set()

    # Step 1: Detect exact duplicate groups
    for i in range(len(df)):

        if i in used_records:
            continue

        group_records = [i]

        for j in range(i + 1, len(df)):

            if j in used_records:
                continue

            candidate = df.iloc[j].to_dict()

            scores = [
                compare_records(
                    df.iloc[index].to_dict(),
                    candidate,
                    compare_columns
                )
                for index in group_records
            ]

            if scores and all(score >= threshold for score in scores):
                group_records.append(j)
                used_records.add(j)

        if len(group_records) > 1:

            used_records.update(group_records)

            group_scores = []

            for x in range(len(group_records)):
                for y in range(x + 1, len(group_records)):

                    score = compare_records(
                        df.iloc[group_records[x]].to_dict(),
                        df.iloc[group_records[y]].to_dict(),
                        compare_columns
                    )

                    group_scores.append(score)

            average_similarity = (
                sum(group_scores) / len(group_scores)
                if group_scores else 0
            )

            records = df.iloc[group_records]

            groups.append({
                "group_number": len(groups) + 1,
                "duplicate_count": len(records),
                "similarity_score": round(average_similarity, 2),
                "row_indices": group_records,
                "records": records.to_dict(orient="records")
            })

    # Step 2: Find possible duplicates separately
    for i in range(len(df)):

        for j in range(i + 1, len(df)):

            # Skip records already in exact duplicate groups
            if i in used_records and j in used_records:
                continue

            record1 = df.iloc[i].to_dict()
            record2 = df.iloc[j].to_dict()

            result = find_possible_match(
                record1,
                record2,
                compare_columns
            )

            if result is not None:

                possible_pairs.add((i, j))

                possible_groups.append({
                    "group_number": len(possible_groups) + 1,
                    "record_indices": [i, j],
                    "similarity_score": result["similarity_score"],
                    "match_type": result["match_type"],
                    "reason": result["reason"],
                    "records": [record1, record2]
                })

    duplicate_records = sum(
        group["duplicate_count"] for group in groups
    )

    return {
        "total_records": len(df),
        "duplicate_records": duplicate_records,
        "duplicate_groups": len(groups),
        "groups": groups,
        "possible_duplicate_groups": len(possible_groups),
        "possible_groups": possible_groups
    }



def run_duplicate_detection(file_path, threshold=80):
    return detect_duplicates(file_path, threshold)
