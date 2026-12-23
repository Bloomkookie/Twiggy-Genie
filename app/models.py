from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict
Diet = Literal["veg","jain","eggetarian","nonveg"]
City = Literal["Bengaluru","Mumbai","Delhi","Hyderabad","Chennai","Pune"]
ALIASES = {"peanuts":"peanut","tree nuts":"tree_nut","tree nut":"tree_nut","nuts":"tree_nut","milk":"dairy","eggs":"egg","prawns":"shellfish","shrimp":"shellfish","wheat":"gluten","soybeans":"soy","cashew":"tree_nut","cashews":"tree_nut","almond":"tree_nut","almonds":"tree_nut","walnut":"tree_nut","walnuts":"tree_nut","pistachio":"tree_nut","pistachios":"tree_nut","groundnut":"peanut","groundnuts":"peanut","milk products":"dairy","sesame seed":"sesame"}
def normalize_allergens(items):
    normalized=set()
    for a in items:
        a=a.strip().lower()
        if a=="nuts": normalized.update(("peanut","tree_nut"))
        elif a: normalized.add(ALIASES.get(a,a.replace(" ","_")))
    return sorted(normalized)
class Profile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: City
    budget: int = Field(default=500,ge=1,le=100000)
    address: str = Field(default="",max_length=300)
    lat: float | None = Field(default=None,ge=-90,le=90)
    lng: float | None = Field(default=None,ge=-180,le=180)
    @field_validator("allergens")
    @classmethod
    def normalize(cls,v): return normalize_allergens(v)
    @model_validator(mode="after")
    def paired_coordinates(self):
        if (self.lat is None)!=(self.lng is None):raise ValueError("Provide both latitude and longitude, or neither")
        return self
class Signup(Profile):
    address: str=Field(min_length=3,max_length=300)
    email: str=Field(min_length=5,max_length=254)
    password: str=Field(min_length=8,max_length=128)
class Login(BaseModel):
    email: str
    password: str=Field(max_length=128)
class Dish(BaseModel):
    id:str; restaurant_id:str; name:str; veg_type:Literal["veg","egg","nonveg"]
    jain_friendly:bool; spice_level:int=Field(ge=0,le=5); allergens:list[str]
    price:int; prep_minutes:int; rating:float
class DishResult(Dish):
    eta_minutes:int
class Restaurant(BaseModel):
    id:str; name:str; city:City; cuisine:str; lat:float; lng:float
    rating:float; open_hours:str; is_open:bool; price_band:int
class RestaurantResult(Restaurant):
    matching_dishes:list[DishResult]
class SearchResult(BaseModel):
    restaurants:list[RestaurantResult]
    total_matches:int
class MenuResult(BaseModel):
    restaurant:Restaurant
    dishes:list[DishResult]
class CartLine(DishResult):
    quantity:int
    line_total:int
    restaurant_name:str
class Cart(BaseModel):
    items:list[CartLine]
    total:int
    budget:int
    eta_minutes:int
    version:int
    over_budget:bool
class Preview(BaseModel):
    cart:Cart
    confirmation_id:str
    expires_at:int
    requires_extra_confirmation:bool
class Order(BaseModel):
    order_id:str
    status:str
    items:list[CartLine]
    total:int
    address:str
    placed_at:float
    eta_minutes:int
class Placement(BaseModel):
    order:Order|None=None
    confirmation_id:str|None=None
    requires_extra_confirmation:bool=False
    message:str

class CartPolicy(BaseModel):
    """Additional constraints supplied by the user for the current cart."""
    allergens: list[str]=Field(default_factory=list,max_length=30)
    diet: Diet|None=None
    max_total: int|None=Field(default=None,ge=1,le=100000)
    max_eta: int|None=Field(default=None,ge=1,le=180)
    @field_validator("allergens")
    @classmethod
    def normalize(cls,v):return normalize_allergens(v)

class UsualItem(BaseModel):
    dish:DishResult
    restaurant_name:str
    times_ordered:int

class OrderHistory(BaseModel):
    orders:list[Order]
