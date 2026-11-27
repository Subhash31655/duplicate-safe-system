def suggest_repair(diagnostic):

    field_name = diagnostic["field_name"]
    values = diagnostic["conflicting_values"]

    if not values:
        return None

    # Suggest the most frequently occurring value
    frequency = {}

    for value in values:
        frequency[value] = frequency.get(value, 0) + 1

    highest_count = max(frequency.values())

    candidates = [
        value for value, count in frequency.items()
        if count == highest_count
    ]

    # If there is a tie, request manual review
    if len(candidates) > 1:
        return {
            "field_name": field_name,
            "recommended_value": None,
            "repair_action": "manual_review",
            "status": "pending"
        }

    return {
        "field_name": field_name,
        "recommended_value": candidates[0],
        "repair_action": "use_most_frequent_value",
        "status": "proposed"
    }