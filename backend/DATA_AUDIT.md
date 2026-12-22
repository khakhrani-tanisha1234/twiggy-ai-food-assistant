# Twiggy Dataset Audit

## 1. Dataset Overview

| Dataset | Records |
|---|---:|
| Restaurants | 120 |
| Dishes | 3,000 |
| User Intents | 40 |

## 2. Restaurants

- Files: restaurants.csv, restaurants.json
- Total records: 120
- Missing values: None
- Duplicate rows: 0
- Important fields: id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band.

## 3. Dishes

- Files: dishes.csv, dishes.json
- Total records: 3,000
- Duplicate rows: 0
- Missing values in CSV: 875 in allergens.
- Missing values in JSON: None.
- Important fields: id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating.

## 4. User Intents

- File: intents.json
- Total records: 40
- Duplicate rows: 0
- Some optional expectation fields contain missing values.
- Important fields: id, text, profile details and expected agent behaviour.

## 5. Observations and Pending Checks

1. Verify that CSV and JSON restaurant IDs match.
2. Verify that CSV and JSON dish IDs and values match.
3. Investigate the 875 missing allergen values in the CSV.
4. Understand optional expectation fields in intents.json.
5. Preserve the original dataset without modifying source files.

## 6. Conclusion

The dataset contains 120 restaurants, 3,000 dishes and 40 sample user intents. No duplicate rows were detected. The dataset is ready for further validation and database schema design after the pending checks are completed.