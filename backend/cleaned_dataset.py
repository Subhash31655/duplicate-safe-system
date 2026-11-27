
import pandas as pd


def generate_cleaned_dataset(
    file_path,
    duplicate_groups,
    approved_records
):
    # Read original dataset
    df = pd.read_csv(file_path)

    # Store duplicate row indexes
    duplicate_indexes = set()

    # Process each duplicate group
    for group, merged_record in zip(
        duplicate_groups,
        approved_records
    ):
        row_indices = group["row_indices"]

        # Keep the first record's row
        first_index = row_indices[0]

        # Prevent a record from being merged twice
        if first_index in duplicate_indexes:
            raise ValueError(
                f"Record index {first_index} is already part of another group"
            )

        overlapping_indexes = (
            set(row_indices) & duplicate_indexes
        )

        if overlapping_indexes:
            raise ValueError(
                f"Duplicate groups overlap at indexes: {overlapping_indexes}"
            )

        # Remove remaining duplicate rows
        duplicate_indexes.update(row_indices[1:])

        # Apply approved merged values
        for column, value in merged_record.items():
            df.at[first_index, column] = value

    # Remove duplicate rows
    cleaned_df = df.drop(
        index=list(duplicate_indexes)
    )

    return cleaned_df
