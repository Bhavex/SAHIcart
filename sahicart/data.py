from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from . import config

FRAME_COLUMNS = ["sku", "name", "brand", "category", "shape", "rim", "material", "colour", "size", "gender",
                 "width", "lens", "bridge", "temple", "weight", "price", "image", "popularity"]
SHOPPER_COLUMNS = ["shopper_id", "face_width", "fit_min", "fit_max", "pd", "od_sph", "od_cyl", "od_axis",
                   "os_sph", "os_cyl", "os_axis", "add", "home_store", "gender"]


@dataclass
class Tables:
    frames: pd.DataFrame
    stock: pd.DataFrame
    stores: pd.DataFrame
    shoppers: pd.DataFrame
    source: str
    history: Optional[pd.DataFrame] = None


class Catalog:
    def __init__(self, tables: Tables):
        self.source = tables.source
        frames = tables.frames.copy()
        for column in FRAME_COLUMNS:
            if column not in frames:
                frames[column] = None
        frames["sku"] = frames["sku"].astype(str)
        for column in ("width", "lens", "bridge", "temple", "weight", "price", "popularity"):
            frames[column] = pd.to_numeric(frames[column], errors="coerce")
        frames = frames.dropna(subset=["price"]).drop_duplicates("sku")
        for column in ("name", "brand", "category", "shape", "rim", "material", "colour", "gender", "size", "image"):
            frames[column] = frames[column].fillna("").astype(str)
        for column in ("category", "shape", "rim", "material", "colour", "gender"):
            frames[column] = frames[column].str.lower().str.replace("_", " ").str.replace("-", " ").str.strip()
        top = frames["popularity"].fillna(0).max() or 1
        frames["popularity"] = frames["popularity"].fillna(0) / top

        stores = tables.stores.copy()
        stores["store_id"] = stores["store_id"].astype(str)
        stores["city"] = stores["city"].astype(str).str.lower().str.strip()
        stock = tables.stock.copy()
        stock["sku"] = stock["sku"].astype(str)
        stock["store_id"] = stock["store_id"].astype(str)
        stock["qty"] = pd.to_numeric(stock["qty"], errors="coerce").fillna(0)

        lowered = frames["name"].str.lower()
        frames["feature"] = [" ".join(label for label, pattern in (("polarized", ("polarized", "polarised")), ("clip on", ("clip on", "clip-on")))
                                      if any(word in name for word in pattern)) for name in lowered]
        self.raw_frames = frames.set_index("sku", drop=False)
        self.raw_stock = stock[stock["qty"] > 0].set_index("sku").sort_index()
        self.store_city = dict(zip(stores["store_id"], stores["city"]))
        self.city_position = {}
        if "lat" in stores and "lon" in stores:
            located = stores.dropna(subset=["lat", "lon"]).groupby("city")[["lat", "lon"]].median()
            self.city_position = {city: (row.lat, row.lon) for city, row in located.iterrows()}
        self._nearby = {}
        self.pincode_city = {}
        if "pincode" in stores:
            for pincode, city in zip(stores["pincode"].astype(str), stores["city"]):
                self.pincode_city.setdefault(pincode[:3], city)
        self.frames = frames.to_dict("records")
        self.by_sku = {frame["sku"]: frame for frame in self.frames}
        joined = stock[stock["qty"] > 0].merge(stores[["store_id", "city"]], on="store_id", how="inner")
        self.cities_for_sku = {sku: set(group) for sku, group in joined.groupby("sku")["city"]}
        counts = stores["city"].value_counts()
        self.cities = [city for city in counts.index if city and city != "nan"]
        self.brands = sorted({frame["brand"].lower() for frame in self.frames if frame["brand"]})
        self.shapes = sorted({frame["shape"] for frame in self.frames if frame["shape"]})
        self.genders = sorted({frame["gender"] for frame in self.frames if frame["gender"]})

        shoppers = tables.shoppers.copy()
        for column in SHOPPER_COLUMNS:
            if column not in shoppers:
                shoppers[column] = None
        shoppers["shopper_id"] = shoppers["shopper_id"].astype(str)
        self.shoppers = shoppers[SHOPPER_COLUMNS].set_index("shopper_id", drop=False)
        history = tables.history if tables.history is not None else pd.DataFrame(columns=["shopper_id", "sku", "event", "reason"])
        history = history.copy()
        for column in ("shopper_id", "sku", "event", "reason"):
            if column not in history:
                history[column] = ""
            history[column] = history[column].fillna("").astype(str)
        self.history = history.set_index("shopper_id").sort_index()
        widths = frames["width"].dropna()
        self.width_bands = tuple(widths.quantile([0.33, 0.66])) if len(widths) else (130, 138)

    def distance(self, first, second):
        if first not in self.city_position or second not in self.city_position:
            return None
        (lat1, lon1), (lat2, lon2) = self.city_position[first], self.city_position[second]
        x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
        return 6371 * math.hypot(x, math.radians(lat2 - lat1))

    def nearby(self, city):
        if city not in self._nearby:
            found = set()
            for other in self.city_position:
                km = self.distance(city, other)
                if km is not None and km <= config.NEARBY_KM:
                    found.add(other)
            self._nearby[city] = found
        return self._nearby[city]

    def nearest(self, city, options):
        ranked = [(km, other) for other in options if (km := self.distance(city, other)) is not None]
        if not ranked:
            return None
        km, name = min(ranked)
        return name, km

    def shopper(self, shopper_id):
        if str(shopper_id) not in self.shoppers.index:
            return None
        row = self.shoppers.loc[str(shopper_id)]
        record = {key: (None if pd.isna(value) else value) for key, value in row.items()}
        record["home_city"] = self.store_city.get(str(record.get("home_store")))
        return record

    def describe(self):
        return {"source": self.source, "frames": len(self.frames), "stores": len(self.store_city),
                "stock_rows": int(len(self.raw_stock)), "shoppers": int(len(self.shoppers))}


def demo_tables(seed=7, frame_count=1500):
    rng = random.Random(seed)
    shapes = ["rectangle", "square", "round", "aviator", "cat eye", "wayfarer", "geometric", "oval"]
    colours = ["black", "blue", "brown", "gold", "silver", "grey", "green", "transparent", "tortoise", "pink"]
    materials = ["metal", "acetate", "tr90", "titanium"]
    brands = ["Northline", "Kiran", "Aster", "Monsoon", "Verve"]
    cities = ["bengaluru", "mumbai", "delhi", "pune", "hyderabad", "chennai", "chandigarh", "kolkata"]
    frames = []
    for number in range(frame_count):
        category = "sunglasses" if rng.random() < 0.3 else "eyeglasses"
        width = rng.randint(122, 148)
        shape, colour = rng.choice(shapes), rng.choice(colours)
        brand = rng.choice(brands)
        frames.append({
            "sku": f"D{number:05d}", "name": f"{brand} {colour.title()} {shape.title()}", "brand": brand,
            "category": category, "shape": shape, "rim": rng.choice(["full"] * 6 + ["half"] * 2 + ["rimless"]),
            "material": rng.choice(materials), "colour": colour, "size": "",
            "gender": rng.choice(["men", "women", "unisex", "unisex"]), "width": width,
            "lens": rng.randint(46, 58), "bridge": rng.randint(14, 22), "temple": rng.randint(135, 150),
            "weight": rng.randint(12, 38), "price": rng.randrange(699, 6000, 100), "image": "",
            "popularity": rng.random() ** 3,
        })
    places = {"bengaluru": (12.97, 77.59), "mumbai": (19.08, 72.88), "delhi": (28.61, 77.21), "pune": (18.52, 73.86),
              "hyderabad": (17.39, 78.49), "chennai": (13.08, 80.27), "chandigarh": (30.73, 76.78), "kolkata": (22.57, 88.36)}
    stores = [{"store_id": f"S{index:03d}", "city": cities[index % len(cities)], "lat": places[cities[index % len(cities)]][0],
               "lon": places[cities[index % len(cities)]][1]} for index in range(64)]
    stock = []
    for frame in frames:
        for store in rng.sample(stores, rng.choice([0, 1, 3, 5, 8, 12])):
            stock.append({"store_id": store["store_id"], "sku": frame["sku"], "qty": rng.randint(1, 6)})
    shoppers = []
    for number in range(200):
        face = rng.randint(126, 144)
        sph = rng.choice([0, -0.5, -1.25, -2.0, -2.75, -4.5, 1.5])
        shoppers.append({
            "shopper_id": f"C{number:04d}", "face_width": face, "fit_min": face - 6, "fit_max": face + 6,
            "pd": rng.randint(58, 68), "od_sph": sph, "od_cyl": 0, "od_axis": None, "os_sph": sph,
            "os_cyl": 0, "os_axis": None, "home_store": rng.choice(stores)["store_id"],
            "gender": rng.choice(["men", "women"]),
        })
    history = []
    for index, shopper in enumerate(shoppers[:60]):
        bought, returned = rng.sample(frames, 2)
        history.append({"shopper_id": shopper["shopper_id"], "sku": bought["sku"], "event": "order", "reason": ""})
        if index % 2 == 0:
            history.append({"shopper_id": shopper["shopper_id"], "sku": returned["sku"], "event": "return",
                            "reason": rng.choice(["too_tight", "too_loose", "colour_mismatch"])})
    return Tables(pd.DataFrame(frames), pd.DataFrame(stock), pd.DataFrame(stores), pd.DataFrame(shoppers),
                  "synthetic demo data (generated, not Lenskart's)", pd.DataFrame(history))
