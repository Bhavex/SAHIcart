from __future__ import annotations

import zipfile
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import Tables

NEEDED = ("catalog", "store_stock", "stores", "shoppers", "events")
CITY_NAMES = {"new delhi": "delhi", "gurgaon": "gurugram", "bangalore": "bengaluru", "bombay": "mumbai",
              "calcutta": "kolkata", "mysore": "mysuru", "mangalore": "mangaluru"}
POPULARITY_WEIGHTS = {"try_on": 1, "add_to_cart": 3, "order": 10}


def locate(path: Path, unpack: Path):
    if not path.exists():
        raise SystemExit(f"No such file or folder: {path}")
    if path.is_file():
        with zipfile.ZipFile(path) as archive:
            wanted = [item for item in archive.infolist()
                      if Path(item.filename).stem in NEEDED and Path(item.filename).suffix in (".parquet", ".csv")]
            for item in wanted:
                target = unpack / Path(item.filename).name
                if not target.exists() or target.stat().st_size != item.file_size:
                    unpack.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(item))
        path = unpack
    found = {}
    for name in NEEDED:
        for suffix in (".parquet", ".csv"):
            matches = sorted(path.rglob(name + suffix))
            if matches:
                found[name] = matches[0]
                break
        if name not in found:
            raise SystemExit(f"The data is missing {name}.parquet or {name}.csv")
    return found


def read(path: Path, columns=None):
    if path.suffix == ".parquet":
        return pq.read_table(path, columns=columns).to_pandas()
    return pd.read_csv(path, usecols=columns)


def colour_family(value):
    text = str(value).lower().replace("gray", "grey")
    for word, family in (("demi", "tortoise"), ("havana", "tortoise"), ("crystal", "transparent"), ("clear", "transparent"),
                         ("navy", "blue"), ("maroon", "red"), ("violet", "purple"), ("lavender", "purple")):
        if word in text and family not in text:
            text += " " + family
    return text


def material_family(value):
    text = str(value).lower()
    if "non" in text and "metal" in text:
        return "plastic"
    if any(word in text for word in ("steel", "titanium", "aluminium")) and "metal" not in text:
        text += " metal"
    if text in ("tr90", "tr", "pc", "polycarbonate", "ultem", "g850"):
        text += " plastic"
    return text


def load_catalog(path):
    raw = read(path)
    return pd.DataFrame({
        "sku": raw["product_id"].astype(str),
        "name": raw["product_name"],
        "brand": raw["brand_name"].fillna("").str.replace(r"\s+online$", "", case=False, regex=True),
        "category": raw["classification"].str.lower().map({"eyeframe": "eyeglasses", "sunglasses": "sunglasses"}),
        "shape": raw["frame_shape"],
        "rim": raw["rim_type"],
        "material": raw["frame_material"].map(material_family),
        "colour": raw["frame_color"].map(colour_family),
        "size": raw["frame_size"],
        "gender": raw["product_gender"],
        "width": raw["frame_width_mm"],
        "lens": raw["lens_width_mm"],
        "bridge": raw["bridge_mm"],
        "temple": raw["temple_length_mm"],
        "weight": raw["weight_g"],
        "price": raw["price"],
        "image": raw["image_url"],
    })


def load_events(path):
    columns = ["ts", "shopper_id", "event_type", "product_id", "return_reason"]
    if path.suffix == ".parquet":
        table = pq.read_table(path, columns=columns)
    else:
        table = pa.Table.from_pandas(pd.read_csv(path, usecols=columns, parse_dates=["ts"]), preserve_index=False)
    latest = pc.max(table["ts"]).as_py()
    recent = table.filter(pc.greater_equal(table["ts"], pa.scalar(latest - timedelta(days=90), type=table["ts"].type)))
    counts = recent.group_by(["product_id", "event_type"]).aggregate([("event_type", "count")]).to_pandas()
    counts["score"] = counts["event_type"].map(POPULARITY_WEIGHTS).fillna(0) * counts["event_type_count"]
    popularity = counts.groupby("product_id")["score"].sum()
    bought = table.filter(pc.is_in(table["event_type"], value_set=pa.array(["order", "return"], type=table["event_type"].type))).to_pandas()
    history = pd.DataFrame({"shopper_id": bought["shopper_id"].astype(str), "sku": bought["product_id"].astype(str),
                            "event": bought["event_type"], "reason": bought["return_reason"].fillna("")})
    popularity.index = popularity.index.astype(str)
    return popularity, history


def load_shoppers(path):
    raw = read(path)
    shoppers = pd.DataFrame({
        "shopper_id": raw["shopper_id"].astype(str),
        "face_width": raw["face_width_mm"],
        "fit_min": raw["fit_frame_width_min_mm"],
        "fit_max": raw["fit_frame_width_max_mm"],
        "pd": raw["pd_mm"],
        "od_sph": raw["sph_right"], "od_cyl": raw["cyl_right"], "od_axis": raw["axis_right"],
        "os_sph": raw["sph_left"], "os_cyl": raw["cyl_left"], "os_axis": raw["axis_left"],
        "add": raw["add_power"],
        "home_store": raw["home_store"].astype(str),
        "gender": raw["gender"].str.lower().map({"male": "men", "female": "women"}),
    })
    powers = ["od_sph", "od_cyl", "os_sph", "os_cyl"]
    no_power = shoppers[powers].fillna(0).eq(0).all(axis=1)
    shoppers.loc[no_power, ["od_sph", "od_cyl", "od_axis", "os_sph", "os_cyl", "os_axis"]] = float("nan")
    return shoppers


def load_tables(path: Path, unpack: Path) -> Tables:
    files = locate(path, unpack)
    frames = load_catalog(files["catalog"])
    popularity, history = load_events(files["events"])
    frames["popularity"] = frames["sku"].map(popularity).fillna(0)
    stores_raw = read(files["stores"])
    if "status" in stores_raw:
        stores_raw = stores_raw[stores_raw["status"].fillna("Active").str.lower() == "active"]
    city = stores_raw["city"].fillna("").str.lower().str.strip()
    stores = pd.DataFrame({"store_id": stores_raw["store_code"].astype(str), "city": city.replace(CITY_NAMES)})
    if "lat" in stores_raw and "lon" in stores_raw:
        stores["lat"] = pd.to_numeric(stores_raw["lat"], errors="coerce").values
        stores["lon"] = pd.to_numeric(stores_raw["lon"], errors="coerce").values
    stock_raw = read(files["store_stock"])
    stock = pd.DataFrame({"store_id": stock_raw["store_code"].astype(str), "sku": stock_raw["product_id"].astype(str),
                          "qty": stock_raw["qty_on_hand"]})
    return Tables(frames, stock, stores, load_shoppers(files["shoppers"]),
                  "Lenskart Vision Hack data (real frames, made-up shoppers)", history)
