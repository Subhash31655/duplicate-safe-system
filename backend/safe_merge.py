
import pandas as pd


def safe_merge_records(records, diagnostics):

    # 1. Check whether records are available
    if not records:
        raise ValueError("No records available for merging")

    # 2. Start with the first record
    merged_record = records[0].copy()

    # 3. Check and apply approved diagnostic values
    for diagnostic in diagnostics:

        if diagnostic.status != "approved":
            raise ValueError(
                f"Manual review is required for field: {diagnostic.field_name}"
            )

        if diagnostic.recommended_value is None or str(
            diagnostic.recommended_value
        ).strip() == "":
            raise ValueError(
                f"Approved value is missing for field: {diagnostic.field_name}"
            )

        field = diagnostic.field_name

        if field not in merged_record:
            raise ValueError(
                f"Field not found in records: {field}"
            )

        approved_value = diagnostic.recommended_value

        # 4. Preserve the original field's data type
        original_value = merged_record[field]

        if pd.isna(original_value):
            original_value = next(
                (
                    record[field]
                    for record in records
                    if field in record and not pd.isna(record[field])
                ),
                None
            )

        try:
            if original_value is None:
                merged_record[field] = approved_value

            elif isinstance(original_value, bool):
                merged_record[field] = str(approved_value).strip().lower() in (
                    "true", "1", "yes"
                )

            elif isinstance(original_value, int):
                merged_record[field] = int(float(approved_value))

            elif isinstance(original_value, float):
                merged_record[field] = float(approved_value)

            else:
                merged_record[field] = str(approved_value)

        except (ValueError, TypeError):
            raise ValueError(
                f"Invalid approved value '{approved_value}' "
                f"for field '{field}'"
            )

    return merged_record
