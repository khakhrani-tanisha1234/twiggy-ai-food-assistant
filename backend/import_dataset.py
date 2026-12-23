
import json
from pathlib import Path

from sqlalchemy.orm import Session
from database import engine
from models import Restaurant, Dish


# Dataset paths relative to the project root
DATASET_DIR = Path("dataset")

RESTAURANTS_FILE = DATASET_DIR / "restaurants.json"
DISHES_FILE = DATASET_DIR / "dishes.json"


def load_json(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(f"{file_path} must contain a JSON list.")

    return data


def import_dataset():

    restaurants_data = load_json(RESTAURANTS_FILE)
    dishes_data = load_json(DISHES_FILE)

    print("Restaurants found:", len(restaurants_data))
    print("Dishes found:", len(dishes_data))

    with Session(engine) as session:

        # Avoid accidentally importing duplicate data
        existing_restaurants = session.query(Restaurant).count()
        existing_dishes = session.query(Dish).count()

        if existing_restaurants > 0 or existing_dishes > 0:
            raise RuntimeError(
                "Database already contains data. "
                "Import stopped to avoid duplicates."
            )

        # Validate restaurant references before insertion
        restaurant_ids = {
            restaurant["id"] for restaurant in restaurants_data
        }

        invalid_dishes = [
            dish for dish in dishes_data
            if dish["restaurant_id"] not in restaurant_ids
        ]

        if invalid_dishes:
            raise ValueError(
                f"Found {len(invalid_dishes)} dishes "
                "with invalid restaurant references."
            )

        # Insert restaurants
        restaurants = [
            Restaurant(**restaurant)
            for restaurant in restaurants_data
        ]

        session.add_all(restaurants)
        session.flush()

        print("Restaurants inserted successfully.")

        # Insert dishes
        dishes = [
            Dish(**dish)
            for dish in dishes_data
        ]

        session.add_all(dishes)

        # Commit both imports together
        session.commit()

        print("Dishes inserted successfully.")

        # Verify database counts
        restaurant_count = session.query(Restaurant).count()
        dish_count = session.query(Dish).count()

        print("\nDATABASE IMPORT SUMMARY")
        print("-----------------------")
        print("Restaurants:", restaurant_count)
        print("Dishes:", dish_count)

        if restaurant_count == 120 and dish_count == 3000:
            print("Dataset imported successfully!")
        else:
            print("Warning: Imported counts differ from expected counts.")


if __name__ == "__main__":
    try:
        import_dataset()
    except Exception as error:
        print("Dataset import failed:", error)
        raise
