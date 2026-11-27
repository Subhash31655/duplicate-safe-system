
import pandas as pd


def analyze_dataset_structure(file_path):

    df = pd.read_csv(file_path)

    columns_info = []

    for column in df.columns:

        series = df[column]
        # Detect invalid phone numbers
        invalid_phone_numbers = []

        column_name_lower = str(column).lower()

        if any(
            name in column_name_lower
            for name in ["phone", "mobile", "contact"]
        ):
            non_missing = series.dropna().astype(str).str.strip()

            invalid_phone_numbers = [
                value
                for value in non_missing
                if not (len(value) == 10 and value.isdigit())
            ]
        # Detect invalid email addresses dynamically
        invalid_emails = []

        if str(column).lower() == "email":
                email_pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"

                non_missing = series.dropna().astype(str).str.strip()

                invalid_emails = [
                    value
                    for value in non_missing
                    if not pd.Series([value]).str.match(email_pattern).iloc[0]
                ]
        missing_count = int(series.isna().sum())

        missing_percentage = (
            round((missing_count / len(df)) * 100, 2)
            if len(df) > 0 else 0
        )

        # Detect inconsistent numeric values
        data_type = str(series.dtype)
        inconsistent_values = []

        if data_type == "object" or data_type == "str":

            non_missing = series.dropna()

            numeric_values = pd.to_numeric(
                non_missing,
                errors="coerce"
            )

            # Some values are numeric, but others are not
            if (
                len(non_missing) > 0
                and numeric_values.notna().any()
                and numeric_values.isna().any()
            ):
                inconsistent_values = [
                    str(value)
                    for value in non_missing[
                        numeric_values.isna()
                    ].unique()
                ]

        columns_info.append({

            "column_name": str(column),

            "data_type": data_type,

            "total_values": int(series.count()),

            "missing_values": missing_count,

            "missing_percentage": missing_percentage,

            "unique_values": int(series.nunique()),

            "invalid_emails": invalid_emails,

            "invalid_phone_numbers": invalid_phone_numbers,

            "sample_values": [
                str(value)
                for value in series.dropna().head(3).tolist()
            ],

            "inconsistent_values": inconsistent_values,

            "data_type_status": (
                "inconsistent"
                if inconsistent_values
                else "consistent"
            )

        })

    return {
    "total_records": int(len(df)),
    "total_columns": int(len(df.columns)),
    "total_missing_values": int(df.isna().sum().sum()),
    "duplicate_records": int(df.duplicated().sum()),
    "columns": columns_info
}

def generate_quality_report(file_path):

    # Get dataset analysis
    analysis = analyze_dataset_structure(file_path)

    total_records = analysis["total_records"]
    total_columns = analysis["total_columns"]

    total_missing = analysis["total_missing_values"]
    total_duplicates = analysis["duplicate_records"]
    total_invalid_emails = sum(
    len(column.get("invalid_emails", []))
    for column in analysis["columns"]
)
    total_invalid_phone_numbers = sum(
    len(column.get("invalid_phone_numbers", []))
    for column in analysis["columns"]
)

    inconsistent_columns = [
        column
        for column in analysis["columns"]
        if column["data_type_status"] == "inconsistent"
    ]

    # Calculate total inconsistent values
    total_inconsistent = sum(
        len(column["inconsistent_values"])
        for column in inconsistent_columns
    )

    # Determine overall quality status
    if (
    total_missing == 0
    and total_inconsistent == 0
    and total_duplicates == 0
    and total_invalid_emails == 0
    and total_invalid_phone_numbers == 0

    ):
        quality_status = "good"
    else:
        quality_status = "needs_review"

    total_quality_issues = (
    total_missing
    + total_inconsistent
    + total_duplicates
    + total_invalid_emails
    + total_invalid_phone_numbers
)

    total_cells = total_records * total_columns

    quality_score = (
            round(max(0, 100 - (total_quality_issues / total_cells * 100)), 2)
            if total_cells > 0
            else 100
        )
    return {
    "total_records": total_records,
    "total_columns": total_columns,
    "total_missing_values": total_missing,
    "inconsistent_columns": len(inconsistent_columns),
    "total_inconsistent_values": total_inconsistent,
    "duplicate_records": total_duplicates,
    "total_invalid_emails": total_invalid_emails,
    "total_invalid_phone_numbers": total_invalid_phone_numbers,
    "total_quality_issues": total_quality_issues,
    "quality_score": quality_score,
    "quality_status": quality_status,
    "columns": analysis["columns"]
}