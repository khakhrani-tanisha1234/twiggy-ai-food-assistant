import json

with open("dataset/restaurants.json", "r", encoding="utf-8") as f:
    restaurants = json.load(f)

with open("dataset/dishes.json", "r", encoding="utf-8") as f:
    dishes = json.load(f)

restaurant_ids = {r["id"] for r in restaurants}
dish_restaurant_ids = {d["restaurant_id"] for d in dishes}

invalid_ids = dish_restaurant_ids - restaurant_ids

print("Total restaurants:", len(restaurant_ids))
print("Total dishes:", len(dishes))
print("Unique restaurant IDs referenced by dishes:",
      len(dish_restaurant_ids))
print("Invalid restaurant references:", len(invalid_ids))

if invalid_ids:
    print("Invalid IDs:", invalid_ids)
else:
    print("All dishes reference valid restaurants!")