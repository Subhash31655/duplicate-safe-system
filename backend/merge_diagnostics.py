def diagnose_duplicate_group(records):

    if len(records) < 2:
        return []

    # Exclude unique ID columns
    columns = [
        column for column in records[0].keys()
        if column.lower() != "id"
        and not column.lower().endswith("_id")
    ]

    diagnostics = []

    for column in columns:

        values = []

        for record in records:
            value = record.get(column)

            if value not in values:
                values.append(value)

        # Check for conflicting values
        if len(values) > 1:

            diagnostics.append({
                "field_name": column,
                "conflicting_values": values,
                "recommended_value": None,
                "repair_action": "review_required",
                "status": "pending"
            })

    return diagnostics