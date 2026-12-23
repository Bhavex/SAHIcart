from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

WIDER = re.compile(r"tight|small|narrow")
NARROWER = re.compile(r"loose|big|wide|large")


class ContextGraph:
    def __init__(self):
        self.edges = {}

    def set(self, subject, relation, value, source, turn=0):
        self.edges[(subject, relation)] = {"subject": subject, "relation": relation, "value": value,
                                           "source": source, "turn": turn}

    def drop(self, subject, relation):
        self.edges.pop((subject, relation), None)

    def view(self):
        return sorted(self.edges.values(), key=lambda edge: (edge["subject"], edge["turn"], edge["relation"]))


def history_insights(catalog, shopper_id, face_width=None):
    result = {"returned": set(), "fit_shift": 0, "liked": set(), "notes": []}
    if shopper_id not in catalog.history.index:
        return result
    rows = catalog.history.loc[[shopper_id]]
    brands, shift = Counter(), 0
    for sku, event, reason in zip(rows["sku"], rows["event"], rows["reason"]):
        frame = catalog.by_sku.get(sku)
        event, reason = event.lower(), reason.lower()
        if "return" in event:
            result["returned"].add(sku)
            direction = 1 if WIDER.search(reason) else -1 if NARROWER.search(reason) else 0
            if not direction and "size" in reason and frame and face_width and frame["width"] == frame["width"]:
                direction = 1 if frame["width"] < face_width else -1
            shift += direction
            name = frame["name"] if frame else sku
            result["notes"].append(("returned", f"{name} ({reason.replace('_', ' ') or 'no reason given'})"))
        elif "order" in event or "purchase" in event:
            if frame:
                brands[frame["brand"]] += 1
                result["notes"].append(("bought", frame["name"]))
    result["fit_shift"] = 2 if shift > 0 else -2 if shift < 0 else 0
    result["liked"] = {brand for brand, _ in brands.most_common(2) if brand}
    result["notes"] = result["notes"][-4:]
    return result


class Store:
    def __init__(self, folder):
        self.folder = Path(folder) if folder else None

    def _path(self, shopper_id):
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(shopper_id))[:80]
        return self.folder / f"{safe}.json"

    def load(self, shopper_id):
        if not self.folder:
            return {}
        try:
            return json.loads(self._path(shopper_id).read_text())
        except (OSError, ValueError):
            return {}

    def save(self, shopper_id, data):
        if not self.folder:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        data["updated"] = time.strftime("%Y-%m-%d %H:%M")
        self._path(shopper_id).write_text(json.dumps(data, indent=1))

    def forget(self, shopper_id):
        if self.folder:
            try:
                self._path(shopper_id).unlink()
            except OSError:
                pass
