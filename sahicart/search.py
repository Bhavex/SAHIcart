from __future__ import annotations

from datetime import date, timedelta
from itertools import combinations

from . import config
from .delivery import travel_days
from .fit import decentration, lens_price, size_range


def contains_any(value, terms):
    return any(term in value for term in terms)


def build_stages(catalog, slip, today: date, excluded=()):
    lens_total, lens_days, _ = lens_price(slip)
    stages = []
    if excluded:
        stages.append(("returned", "leaving out returned or already shown items", lambda f: f["sku"] not in excluded))
    if slip.category:
        stages.append(("category", f"category is {slip.category}", lambda f: not f["category"] or slip.category.rstrip("es")[:5] in f["category"]))
    if slip.gender:
        stages.append(("gender", f"for {slip.gender}", lambda f: f["gender"] == slip.gender if slip.gender == "kids" else not f["gender"] or f["gender"] in (slip.gender, "unisex")))
    for name in ("shape", "colour", "material", "rim", "brand", "feature"):
        wanted, avoided = slip.want.get(name) or [], slip.avoid.get(name) or []
        if wanted:
            stages.append((name, f"{name} is {' or '.join(wanted)}", lambda f, n=name, w=wanted: contains_any(f[n].lower(), w)))
        if avoided:
            stages.append((f"not_{name}", f"{name} is not {', '.join(avoided)}", lambda f, n=name, a=avoided: not contains_any(f[n].lower(), a)))
    if slip.max_power() >= config.HIGH_INDEX["from_power"] and "rimless" not in (slip.want.get("rim") or []):
        stages.append(("strong_power", "no rimless frames at this power", lambda f: "rimless" not in f["rim"]))
    window = slip.fit_window(config.FIT_TOLERANCE_MM)
    if window:
        stages.append(("fit", f"frame width {window[0]:g}-{window[1]:g} mm fits your face", lambda f, w=window: w[0] <= f["width"] <= w[1]))
    elif slip.size:
        low, high = size_range(catalog, slip.size)
        stages.append(("size", f"{slip.size} frame width", lambda f: low <= f["width"] <= high))
    if slip.price_max:
        stages.append(("price_max", f"total up to Rs {slip.price_max}", lambda f: f["price"] + lens_total <= slip.price_max))
    if slip.price_min:
        stages.append(("price_min", f"total from Rs {slip.price_min}", lambda f: f["price"] + lens_total >= slip.price_min))
    stages.append(("stock", "in stock at a store", lambda f: bool(catalog.cities_for_sku.get(f["sku"]))))
    if slip.need_by:
        deadline = date.fromisoformat(slip.need_by)

        def on_time(frame):
            days = travel_days(catalog, frame["sku"], slip.city)
            return days is not None and today + timedelta(days=days + lens_days) <= deadline

        stages.append(("need_by", f"arrives by {slip.need_by}", on_time))
    return stages



def run_stages(frames, stages):
    funnel = [{"step": "whole catalogue", "left": len(frames)}]
    current = frames
    for _, label, keep in stages:
        current = [frame for frame in current if keep(frame)]
        funnel.append({"step": label, "left": len(current)})
    return current, funnel


def score(slip, frame, liked=()):
    lens_total, _, _ = lens_price(slip)
    total = frame["price"] + lens_total
    if slip.sort == "price":
        return (total, -frame["popularity"])
    if slip.sort == "light":
        weight = frame.get("weight")
        return (weight if weight == weight and weight else 10 ** 6, total)
    value = 0.0
    window = slip.fit_window(config.FIT_TOLERANCE_MM)
    if window:
        middle = (window[0] + window[1]) / 2
        value += abs(frame["width"] - middle) / 6
    offset = decentration(frame, slip.pd)
    if offset is not None:
        value += offset / (2 if slip.max_power() >= config.HIGH_INDEX["from_power"] else 6)
    value -= frame["popularity"]
    for name in ("colour", "shape"):
        wanted = slip.want.get(name)
        if wanted and frame[name] not in wanted:
            value += 0.6
    if slip.want.get("colour") and not any(term in frame["name"].lower() for term in slip.want["colour"]):
        value += 0.9
    if frame["brand"] in liked:
        value -= 0.3
    if not slip.category and frame["category"] == "sunglasses":
        value += 0.8
    value += total / (slip.price_max or 8000) * 0.3
    return (value, total)


def search(catalog, slip, today, limit=12, excluded=(), liked=()):
    stages = build_stages(catalog, slip, today, excluded)
    matches, funnel = run_stages(catalog.frames, stages)
    ranked = sorted(matches, key=lambda frame: score(slip, frame, liked))
    picked, seen = [], set()
    for frame in ranked:
        key = (frame["name"], frame["colour"])
        if key in seen:
            continue
        seen.add(key)
        picked.append(frame)
        if len(picked) >= limit:
            break
    return picked, funnel, len(matches)


CLEAR_WORDS = {"shape": "any shape", "colour": "any colour", "material": "any material", "rim": "any rim",
               "brand": "any brand", "feature": "any feature", "size": "any size", "gender": "any gender", "category": "any type",
               "price_min": "no budget", "not_shape": "any shape", "not_colour": "any colour",
               "not_material": "any material", "not_rim": "any rim", "not_brand": "any brand", "not_feature": "any feature"}


def relaxations(catalog, slip, today, excluded=()):
    stages = build_stages(catalog, slip, today, excluded)
    lens_total, lens_days, _ = lens_price(slip)
    fixed = {"stock", "strong_power", "fit", "returned"}
    passing = [{index for index, frame in enumerate(catalog.frames) if keep(frame)} for _, _, keep in stages]
    everything = set(range(len(catalog.frames)))

    def without(*skip):
        left = everything
        for index, allowed in enumerate(passing):
            if index not in skip:
                left = left & allowed
                if not left:
                    break
        return [catalog.frames[index] for index in sorted(left)]

    def arrives(frame):
        return today + timedelta(days=travel_days(catalog, frame["sku"], slip.city) + lens_days)

    def describe(skipped, pool):
        texts, says = [], []
        keys = [stages[index][0] for index in skipped]
        if "price_max" in keys:
            cheapest = int(min(frame["price"] for frame in pool) + lens_total)
            texts.append(f"raise the budget to Rs {cheapest}")
            says.append(f"budget {cheapest}")
            pool = [frame for frame in pool if frame["price"] + lens_total <= cheapest]
        if "need_by" in keys:
            earliest = min(arrives(frame) for frame in pool)
            texts.append(f"accept delivery on {earliest.strftime('%a %d %b')}")
            says.append(f"deliver by {earliest.day} {earliest.strftime('%b').lower()}")
            pool = [frame for frame in pool if arrives(frame) <= earliest]
        for index in skipped:
            key, label, _ = stages[index]
            if key in CLEAR_WORDS and key != "price_max":
                texts.append(f"drop the rule: {label}")
                says.append(CLEAR_WORDS[key])
        if len(says) != len(skipped):
            return None
        text = " and ".join(texts)
        change = "two" if len(skipped) > 1 else {"price_max": "budget", "need_by": "date"}.get(keys[0], keys[0])
        return {"change": change, "text": text[0].upper() + text[1:], "say": ", ".join(says), "matches": len(pool)}

    loose = [index for index, stage in enumerate(stages) if stage[0] not in fixed]
    options = []
    for size in (1, 2):
        for skipped in combinations(loose, size):
            pool = without(*skipped)
            option = describe(skipped, pool) if pool else None
            if option:
                options.append(option)
        if options:
            break
    options.sort(key=lambda o: (o["change"] not in ("budget", "date"), "drop" in o["text"].lower(), -o["matches"]))
    return options[:4]
