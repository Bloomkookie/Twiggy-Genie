import json, math
from collections import defaultdict
from .store import ROOT
from .models import Restaurant,Dish,DishResult,Profile,normalize_allergens
raw_restaurants=json.loads((ROOT/"data/restaurants.json").read_text())
# Explicit allowlist: raw description cannot enter the model/tool context.
RESTAURANTS={r["id"]:Restaurant.model_validate(r) for r in raw_restaurants}
DISHES={d["id"]:Dish.model_validate(d) for d in json.loads((ROOT/"data/dishes.json").read_text())}
MENUS=defaultdict(list)
for d in DISHES.values(): MENUS[d.restaurant_id].append(d)
CENTRES={"Bengaluru":(12.9716,77.5946),"Mumbai":(19.076,72.8777),"Delhi":(28.6139,77.209),"Hyderabad":(17.385,78.4867),"Chennai":(13.0827,80.2707),"Pune":(18.5204,73.8567)}
def diet_ok(d,diet):
    return {"veg":d.veg_type=="veg","jain":d.veg_type=="veg" and d.jain_friendly,"eggetarian":d.veg_type in ("veg","egg"),"nonveg":True}[diet]
def compatible(d,p,extra_allergens=(),extra_diet=None):
    return diet_ok(d,p.diet) and (not extra_diet or diet_ok(d,extra_diet)) and not (set(normalize_allergens(list(d.allergens))) & (set(p.allergens)|set(normalize_allergens(list(extra_allergens)))))
def distance_km(lat1,lng1,lat2,lng2):
    a,b=map(math.radians,(lat1,lat2))
    dlat=b-a; dlng=math.radians(lng2-lng1)
    h=math.sin(dlat/2)**2+math.cos(a)*math.cos(b)*math.sin(dlng/2)**2
    return 6371*2*math.asin(math.sqrt(min(1,h)))
def eta(d,p):
    r=RESTAURANTS[d.restaurant_id]
    lat,lng=(p.lat,p.lng) if p.lat is not None and p.lng is not None else CENTRES[p.city]
    travel=math.ceil(distance_km(lat,lng,r.lat,r.lng)*1.2/25*60)
    return d.prep_minutes+max(3,travel)
def result(d,p):
    return DishResult(**d.model_dump(),eta_minutes=eta(d,p))
