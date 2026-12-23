from __future__ import annotations

from datetime import date, timedelta

from . import config, rx

ALLOWED = {"search": "auto", "add_to_cart": "auto", "place_order": "confirm", "escalate": "auto", "cancel": "auto"}
BLOCKED = {
    "refund": "Refunds are not something this assistant can do. A store manager handles them.",
    "discount": "I cannot change prices or add discounts. Prices come only from the catalogue.",
    "approve_rx": "I cannot approve or certify a prescription. Only an optometrist can.",
    "tamper": "I cannot edit stock, prices or order status.",
}


def action_tier(action):
    if action in BLOCKED:
        return "blocked"
    return ALLOWED.get(action, "blocked")


def verify(catalog, slip, sku, quoted_total, promised, today: date):
    checks = []

    def check(name, passed, detail):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    if sku not in catalog.raw_frames.index:
        check("Item exists", False, f"{sku} is not in the catalogue")
        return False, checks
    row = catalog.raw_frames.loc[sku]
    lens_key = slip.lens or ("single_vision" if (slip.rx_od or slip.rx_os) else "frame_only")
    powers = []
    for eye in (slip.rx_od, slip.rx_os):
        if eye.get("sph") is not None:
            powers += [abs(eye["sph"]), abs(eye["sph"] + (eye.get("cyl") or 0))]
    power = max(powers, default=0)
    high_index = lens_key != "frame_only" and power >= config.HIGH_INDEX["from_power"]
    extra = config.LENSES[lens_key]["price"] + (config.HIGH_INDEX["price"] if high_index else 0)
    lens_days = config.LENSES[lens_key]["days"] + (config.HIGH_INDEX["days"] if high_index else 0)
    total = float(row["price"]) + extra

    check("Price matches catalogue", abs(total - quoted_total) < 0.01, f"Rs {int(row['price'])} frame + Rs {extra} lenses = Rs {int(total)}")
    if slip.price_max:
        check("Within budget", total <= slip.price_max, f"Rs {int(total)} against a limit of Rs {slip.price_max}")
    if slip.price_min:
        check("Above minimum price", total >= slip.price_min, f"Rs {int(total)} against a minimum of Rs {slip.price_min}")
    if slip.category:
        check("Type requested", str(row["category"]).lower() == slip.category, str(row["category"]))
    for name in ("colour", "shape", "material", "rim", "brand", "feature"):
        value = str(row[name]).lower()
        wanted, avoided = slip.want.get(name) or [], slip.avoid.get(name) or []
        if wanted:
            check(f"{name.title()} requested", any(term in value for term in wanted), value or "unknown")
        if avoided:
            check(f"{name.title()} excluded", not any(term in value for term in avoided), value or "unknown")
    window = slip.fit_window(config.FIT_TOLERANCE_MM)
    if window:
        check("Fits your face", window[0] <= float(row["width"]) <= window[1], f"{row['width']:g} mm frame, fit window {window[0]:g}-{window[1]:g} mm")

    cities = set()
    if sku in catalog.raw_stock.index:
        holding = catalog.raw_stock.loc[[sku]]
        cities = {catalog.store_city.get(store) for store in holding["store_id"]} - {None}
    stores = sum(1 for store in catalog.raw_stock.loc[[sku]]["store_id"]) if cities else 0
    check("In stock", bool(cities), f"{stores} stores hold it")
    if slip.need_by and cities:
        distances = [catalog.distance(slip.city, city) for city in cities] if slip.city else []
        closest = min((km for km in distances if km is not None), default=None)
        if slip.city in cities:
            days = config.SAME_CITY_DAYS
        elif closest is not None and closest <= config.NEARBY_KM:
            days = config.NEARBY_DAYS
        else:
            days = config.OTHER_CITY_DAYS
        arrives = today + timedelta(days=days + lens_days)
        check("Arrives in time", arrives <= date.fromisoformat(slip.need_by) and arrives == promised, f"arrives {arrives.isoformat()}, needed by {slip.need_by}")
    if slip.rx_od or slip.rx_os:
        problems = rx.problems_for(slip)
        check("Prescription is complete and valid", not problems, "; ".join(problems) or "values are in range")
        check("Lens suits the power", lens_key != "frame_only" or power == 0, config.LENSES[lens_key]["label"] + (", 1.67 high-index" if high_index else ""))
    return all(item["passed"] for item in checks), checks
