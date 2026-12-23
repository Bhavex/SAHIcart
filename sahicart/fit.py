from __future__ import annotations

import math

from . import config


def size_range(catalog, size):
    low, high = catalog.width_bands
    return {"small": (0, low), "medium": (low, high), "large": (high, 1000)}[size]


def decentration(frame, pd_mm):
    lens, bridge = frame.get("lens"), frame.get("bridge")
    if not pd_mm or not lens or not bridge or math.isnan(lens) or math.isnan(bridge):
        return None
    return abs((lens + bridge) - pd_mm) / 2


def lens_price(slip):
    key = slip.lens_key()
    total = config.LENSES[key]["price"]
    days = config.LENSES[key]["days"]
    high_index = key != "frame_only" and slip.max_power() >= config.HIGH_INDEX["from_power"]
    if high_index:
        total += config.HIGH_INDEX["price"]
        days += config.HIGH_INDEX["days"]
    return total, days, high_index
