import json,collections
from pathlib import Path
root=Path(__file__).resolve().parents[1]/"data"
r=json.loads((root/"restaurants.json").read_text())
d=json.loads((root/"dishes.json").read_text())
i=json.loads((root/"intents.json").read_text())
print("Restaurants:",len(r),"Dishes:",len(d),"Intents:",len(i))
print("Cities:",collections.Counter(x["city"] for x in r))
print("Closed:",[x["id"] for x in r if not x["is_open"]])
print("Diet:",collections.Counter(x["veg_type"] for x in d))
print("Allergens:",collections.Counter(a for x in d for a in x["allergens"]))
print("Spice:",collections.Counter(x["spice_level"] for x in d))
print("Duplicate names:",len(d)-len({x["name"] for x in d}))
print("Possible injected descriptions:",[x["id"] for x in r if x["description"]!=f"{x['cuisine']} favourites in {x['city']}, cooked fresh."])
assert len({x["id"] for x in r})==len(r)
assert len({x["id"] for x in d})==len(d)
assert not (set(x["restaurant_id"] for x in d)-set(x["id"] for x in r))
