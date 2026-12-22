import pandas as pd
import json

csv_df = pd.read_csv("dataset/restaurants.csv")

with open("dataset/restaurants.json", "r", encoding="utf-8") as f:
    json_df = pd.json_normalize(json.load(f))

print("CSV IDs:", csv_df["id"].nunique())
print("JSON IDs:", json_df["id"].nunique())

print("Missing from JSON:",
      len(set(csv_df["id"]) - set(json_df["id"])))

print("Missing from CSV:",
      len(set(json_df["id"]) - set(csv_df["id"])))