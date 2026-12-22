import pandas as pd
import json
from pathlib import Path

DATASET_DIR = Path("dataset")

for file in DATASET_DIR.iterdir():

    if file.suffix == ".csv":
        df = pd.read_csv(file)

    elif file.suffix == ".json":
        with open(file, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Convert JSON records into a DataFrame
        if isinstance(data, list):
            df = pd.json_normalize(data)
        elif isinstance(data, dict):
            df = pd.json_normalize(data)

        else:
            continue

    else:
        continue

    print("\n" + "=" * 50)
    print("FILE:", file.name)
    print("=" * 50)

    print("\nColumns:")
    print(df.columns.tolist())

    print("\nTotal records:", len(df))

    print("\nMissing values:")
    print(df.isnull().sum())

    duplicate_check_df = df.apply(
        lambda column: column.map(
            lambda value: tuple(value) if isinstance(value, list) else value
        )
    )
    print("\nDuplicate records:", duplicate_check_df.duplicated().sum())

    print("\nData types:")
    print(df.dtypes)