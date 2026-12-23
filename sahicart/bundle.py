from __future__ import annotations

import copy
import itertools
import re

from . import search
from .fit import lens_price
from .language import normalise
from .slip import LIST_FIELDS

MAX_ITEMS = 3
SPLIT = re.compile(r"\s*(?:,|;|\+|&|\.(?!\d)|\band\b|\baur\b|\bplus\b|\balso\b|\bsaath (?:me|mein)\b)\s*")
KINDS = (
    ("sunglasses", r"\bsun ?glass(?:es)?\b|\bshades\b|\bgoggles\b|\bsunnies\b|\bdhoop ka chashma\b"),
    ("eyeglasses", r"\beye ?glass(?:es)?\b|\bspectacles\b|\bspecs\b|\bchash?m[ae]\b|\bglasses\b|\bainak\b"),
)
PAIRS = re.compile(r"\b(?:two|2|do|three|3|teen)\s+(?:different\s+)?(?:pairs?|frames?|glasses|specs|chashm[ae])\b")
ONE = re.compile(r"^(?:(?:i (?:want|need)|mujhe|and) )?(?:one|another|ek|dusra|doosra|the other)\b")
EACH = re.compile(r"\b(?:each|apiece|har ek|per pair|every pair)\b")
TOGETHER = re.compile(r"\b(?:both|dono|all|each|make|change|kar do|kardo)\b")
FRESH = re.compile(r"\b(?:frames?|pair|glasses|eyeglasses|sunglasses|specs|spectacles|chashm[ae]|shades)\b")
EDIT = re.compile(r"\b(?:instead|rather|badal\w*|switch|jagah|badle|change)\b")
EVERY = re.compile(r"\b(?:both|dono|all|each)\b")
FRAMES = re.compile(r"\bframes?\b")
SINGLE = re.compile(r"\b(?:just|only|sirf) (?:one|1|ek)\b|\bonly the (?:sun ?glasses|eye ?glasses|glasses)\b")


def kind_of(clause):
    for kind, pattern in KINDS:
        match = re.search(pattern, clause)
        if match:
            negated = re.search(r"\b(?:not|no|without)\s+(?:\w+\s+)?$", clause[:match.start()])
            if negated or re.match(r"\s*(?:nahi|nahin|mat)\b", clause[match.end():]):
                return None
            return kind
    return None


def spec_from(parsed, kind):
    return {"kind": kind, "want": parsed.want, "avoid": parsed.avoid, "lens": parsed.values.get("lens"),
            "gender": parsed.values.get("gender"), "price_max": parsed.values.get("price_max")}


def split(message, parser, today):
    text = normalise(message)
    items, ones = [], 0
    for clause in filter(None, SPLIT.split(text)):
        kind, starts = kind_of(clause), bool(ONE.search(clause))
        if PAIRS.search(clause) and not starts:
            continue
        parsed = parser.parse(clause, today)
        described = parsed.want or parsed.avoid or parsed.values.get("lens")
        if kind or (starts and described):
            items.append(spec_from(parsed, kind))
            ones += starts
    pairs = PAIRS.search(text)
    kinds = {item["kind"] for item in items if item["kind"]}
    if len(items) >= 2 and (len(kinds) >= 2 or pairs or ones >= 2):
        return items[:MAX_ITEMS]
    if pairs:
        count = 3 if pairs.group(0).split()[0] in ("three", "3", "teen") else 2
        blank = {"kind": None, "want": {}, "avoid": {}, "lens": None, "gender": None, "price_max": None}
        return [copy.deepcopy(blank) for _ in range(count)]
    return None


def item_slip(shared, spec, limit):
    slip = copy.deepcopy(shared)
    slip.category = spec["kind"] or shared.category
    for name in LIST_FIELDS:
        if spec["want"].get(name):
            slip.want[name] = list(spec["want"][name])
        if spec["avoid"].get(name):
            slip.avoid[name] = list(spec["avoid"][name])
            slip.want[name] = [v for v in slip.want[name] if v not in slip.avoid[name]]
    slip.lens = spec["lens"] or shared.lens
    slip.gender = spec["gender"] or shared.gender
    slip.price_max = spec["price_max"] or limit or shared.price_max
    return slip


def total_limit(shared, state):
    if state["each"] or any(spec["price_max"] for spec in state["specs"]):
        return None
    return shared.price_max


def solve(catalog, shared, state, today, excluded=(), liked=()):
    limit = total_limit(shared, state)
    slips = [item_slip(shared, spec, limit) for spec in state["specs"]]
    pools, funnels = [], []
    for slip in slips:
        found, funnel, _ = search.search(catalog, slip, today, limit=30, excluded=excluded, liked=liked)
        cheap = copy.deepcopy(slip)
        cheap.sort = "price"
        cheapest, _, _ = search.search(catalog, cheap, today, limit=len(slips) + 2, excluded=excluded)
        seen = {frame["sku"] for frame in found}
        pools.append(found + [frame for frame in cheapest if frame["sku"] not in seen])
        funnels.append(funnel)
    result = {"slips": slips, "funnels": funnels, "limit": limit, "frames": None, "need": None,
              "empty": [index for index, pool in enumerate(pools) if not pool]}
    if result["empty"]:
        floor = 0
        for slip, pool in zip(slips, pools):
            unpriced = copy.deepcopy(slip)
            unpriced.price_max, unpriced.sort = None, "price"
            found, _, _ = search.search(catalog, unpriced, today, limit=1, excluded=excluded)
            if not found:
                return result
            floor += found[0]["price"] + lens_price(slip)[0]
        if limit:
            result["need"], result["empty"] = int(floor), []
        return result
    costs = [[frame["price"] + lens_price(slip)[0] for frame in pool] for slip, pool in zip(slips, pools)]
    best, lowest = None, None
    for picks in itertools.product(*[range(len(pool)) for pool in pools]):
        frames = [pool[i] for pool, i in zip(pools, picks)]
        if len({frame["sku"] for frame in frames}) < len(frames):
            continue
        total = sum(cost[i] for cost, i in zip(costs, picks))
        lowest = total if lowest is None else min(lowest, total)
        if limit and total > limit:
            continue
        key = (sum(picks), total)
        if best is None or key < best[0]:
            best = (key, frames)
    if best:
        result["frames"] = best[1]
    else:
        result["need"] = None if lowest is None else int(lowest)
    return result
