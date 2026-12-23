from __future__ import annotations

import copy
import json
import time
from datetime import date
from pathlib import Path

from . import bundle, config, guard, memory, rx, search
from .delivery import eta
from .fit import decentration, lens_price
from .language import Parser, normalise
from .slip import LIST_FIELDS, Slip

LLM_CALLS_PER_SESSION = 25


class Session:
    def __init__(self, session_id):
        self.id = session_id
        self.shopper_id = None
        self.orders = []
        self.gate_log = []
        self.traces = []
        self.llm_calls = 0
        self.cost_inr = 0.0
        self.turn = 0
        self.graph = memory.ContextGraph()
        self.history = {"returned": set(), "fit_shift": 0, "liked": set(), "notes": []}
        self.reset_request()

    def reset_request(self):
        self.slip = Slip()
        self.cards = []
        self.options = []
        self.cart = None
        self.pending = None
        self.rx_hold = []
        self.saved_rx = None
        self.addition = 0.0
        self.funnel = []
        self.matches = 0
        self.bundle = None
        self.shown = set()
        self.cart_slips = []
        self.cart_limit = None
        self.cart_need = None
        self.cart_empty = []
        self.completed = False
        self.verifier = []

    def next_order(self):
        slip = self.slip
        slip.need_by = slip.price_max = slip.price_min = slip.category = slip.lens = slip.sort = None
        for name in LIST_FIELDS:
            slip.want[name], slip.avoid[name] = [], []
        self.graph.edges = {key: value for key, value in self.graph.edges.items() if key[0] == "you" or key[1] in ("deliver to", "pincode")}
        self.cards, self.options, self.cart, self.bundle = [], [], None, None
        self.shown, self.completed = set(), False


class Agent:
    def __init__(self, catalog, model=None, data_dir=None, today=None):
        self.catalog = catalog
        self.model = model
        self.parser = Parser(catalog.cities, catalog.brands, catalog.shapes)
        root = Path(data_dir) if data_dir else None
        self.store = memory.Store(root / "memory" if root else None)
        self.log_path = root / "traces.jsonl" if root else None
        self._today = today

    def today(self):
        return self._today or date.today()

    def gate(self, session, action, note):
        tier = guard.action_tier(action)
        decision = {"blocked": "BLOCKED", "confirm": "NEEDS YOUR YES", "auto": "ALLOWED"}[tier]
        if action == "escalate":
            decision = "SENT TO A HUMAN"
        entry = {"time": time.strftime("%H:%M:%S"), "turn": session.turn, "action": action, "decision": decision,
                 "reason": guard.BLOCKED.get(action, note) if tier == "blocked" else note}
        if tier == "blocked" and action not in guard.BLOCKED and action != "place_order_unverified":
            entry["reason"] = "This action is not on the allowed list, so it cannot run."
        session.gate_log.append(entry)
        return entry

    def _step(self, trace, name, started, detail, cost=0.0):
        trace["steps"].append({"step": name, "ms": round((time.perf_counter() - started) * 1000, 2),
                               "cost_inr": round(cost, 4), "detail": detail})

    def load_shopper(self, session, shopper_id):
        record = self.catalog.shopper(shopper_id) if shopper_id else None
        session.reset_request()
        session.graph = memory.ContextGraph()
        session.history = {"returned": set(), "fit_shift": 0, "liked": set(), "notes": []}
        session.shopper_id = str(shopper_id) if record else None
        if record:
            session.history = memory.history_insights(self.catalog, str(shopper_id), record.get("face_width"))
        self._apply_profile(session, record)
        return record

    def _apply_profile(self, session, record):
        if not record:
            return
        slip, graph, shift = session.slip, session.graph, session.history["fit_shift"]
        if record.get("fit_min") is not None and record.get("fit_max") is not None:
            slip.fit_min = float(record["fit_min"]) + shift
            slip.fit_max = float(record["fit_max"]) + shift
            source = "your profile, adjusted from a return" if shift else "your profile"
            graph.set("you", "fit window", f"{slip.fit_min:g}-{slip.fit_max:g} mm", source)
        if record.get("face_width") is not None:
            slip.face_width = float(record["face_width"])
            graph.set("you", "face width", f"{slip.face_width:g} mm", "your profile")
        if record.get("pd") is not None:
            slip.pd = float(record["pd"])
            graph.set("you", "pupil distance", f"{slip.pd:g} mm", "your profile")
        if record.get("home_city"):
            slip.city = record["home_city"]
            graph.set("you", "delivery city", slip.city.title(), "your home store")
        if record.get("od_sph") is not None or record.get("os_sph") is not None:
            saved = {}
            for eye in ("od", "os"):
                values = {}
                for name in ("sph", "cyl", "axis"):
                    value = record.get(f"{eye}_{name}")
                    if value is not None and not (name != "sph" and float(value) == 0):
                        values[name] = float(value)
                saved[eye] = values
            session.saved_rx = saved
            session.addition = float(record.get("add") or 0)
            if record.get("add"):
                graph.set("you", "reading addition", f"+{float(record['add']):g}, progressive lenses may suit you", "your profile")
            graph.set("you", "prescription on file", describe_rx(saved["od"], saved["os"]), "your profile, not applied until you say so")
        for index, (kind, text) in enumerate(session.history["notes"]):
            graph.set(f"you, history {index}", f"{kind} earlier", text, "your order history")
        remembered = self.store.load(session.shopper_id)
        if remembered.get("city"):
            slip.city = remembered["city"]
            graph.set("you", "delivery city", slip.city.title(), "remembered from your last visit")
        if remembered.get("pd"):
            slip.pd = remembered["pd"]
            graph.set("you", "pupil distance", f"{slip.pd:g} mm", "remembered from your last visit")
        if remembered.get("rx"):
            session.saved_rx = remembered["rx"]
            graph.set("you", "prescription on file", describe_rx(remembered["rx"]["od"], remembered["rx"]["os"]), "remembered, not applied until you say so")
        for index, order in enumerate(remembered.get("orders", [])[-2:]):
            graph.set("you", f"past order {index + 1}", order, "remembered from your last visit")

    def _remember(self, session):
        if not session.shopper_id:
            return
        data = self.store.load(session.shopper_id)
        slip = session.slip
        if slip.city:
            data["city"] = slip.city
        if slip.pd:
            data["pd"] = slip.pd
        if (slip.rx_od or slip.rx_os) and not session.rx_hold and not rx.problems_for(slip):
            data["rx"] = {"od": slip.rx_od, "os": slip.rx_os}
        data["orders"] = (data.get("orders", []) + [o["summary"] for o in session.orders if not o.get("saved")])[-5:]
        for order in session.orders:
            order["saved"] = True
        self.store.save(session.shopper_id, data)

    def _ask_model(self, session, message, parsed, trace):
        if not self.model or not self.model.name:
            return
        unsure = parsed.is_empty() or len(parsed.unknown) >= 2
        if not unsure or set(parsed.actions) & set(guard.BLOCKED) or session.llm_calls >= LLM_CALLS_PER_SESSION:
            return
        session.llm_calls += 1
        started = time.perf_counter()
        patch, meta = self.model.extract(message)
        cost = meta.get("cost_inr", 0.0)
        session.cost_inr += cost
        if patch is None:
            self._step(trace, "understand: AI model failed, kept rules", started, {"model": meta["model"], "error": meta["error"]})
            return
        for side in ("want", "avoid"):
            for key, values in patch[side].items():
                other = parsed.avoid if side == "want" else parsed.want
                fresh = [v for v in values if v not in other.get(key, [])]
                if fresh and not getattr(parsed, side).get(key):
                    getattr(parsed, side)[key] = fresh
        days = patch["values"].pop("days", None)
        if days is not None and "need_by" not in parsed.values:
            parsed.values["need_by"] = date.fromordinal(self.today().toordinal() + days).isoformat()
        city = patch["values"].pop("city", None)
        if city and city in self.catalog.cities:
            parsed.values.setdefault("city", city)
        for key, value in patch["values"].items():
            parsed.values.setdefault(key, value)
        self._step(trace, "understand: AI model", started,
                   {"model": meta["model"], "tokens_in": meta["tokens_in"], "tokens_out": meta["tokens_out"],
                    "accepted_after_schema_check": patch}, cost)

    def _apply(self, session, parsed, notes):
        slip, graph, turn = session.slip, session.graph, session.turn
        said = "you said"
        if "for_other" in parsed.actions:
            slip.fit_min = slip.fit_max = slip.face_width = slip.pd = None
            slip.rx_od, slip.rx_os = {}, {}
            session.saved_rx = None
            session.history = {"returned": set(), "fit_shift": 0, "liked": set(), "notes": []}
            for key in list(graph.edges):
                graph.edges.pop(key)
            session.shopper_id = None
            notes.append("This is for someone else, so I am not using your face measurements, prescription or history.")
        if "use_saved_rx" in parsed.actions:
            if session.saved_rx:
                slip.rx_od, slip.rx_os = dict(session.saved_rx["od"]), dict(session.saved_rx["os"])
                session.rx_hold = []
                graph.set("you", "prescription", describe_rx(slip.rx_od, slip.rx_os), "you asked me to use the saved one", turn)
                if session.addition and parsed.values.get("lens", slip.lens) != "progressive":
                    notes.append(f"Your profile also has a reading addition of +{session.addition:g}. Say 'progressive' if you want it in the lenses.")
            else:
                notes.append("I have no saved prescription for you. Please send SPH, CYL and AXIS for each eye.")
        for name in parsed.clear:
            if name == "price":
                slip.price_max = slip.price_min = None
                graph.drop("request", "budget")
            elif name == "need_by":
                slip.need_by = None
                graph.drop("request", "needed by")
            elif name in LIST_FIELDS:
                slip.want[name], slip.avoid[name] = [], []
                graph.drop("request", name)
            elif name == "size":
                slip.size = None
                slip.fit_min = slip.fit_max = slip.face_width = None
                graph.drop("you", "fit window")
            elif name == "gender":
                slip.gender = None
            elif name == "category":
                slip.category = None
        for name in LIST_FIELDS:
            wanted, avoided = parsed.want.get(name, []), parsed.avoid.get(name, [])
            if wanted:
                base = slip.want[name] if parsed.union and len(wanted) == 1 else []
                slip.want[name] = list(dict.fromkeys(base + wanted))
                slip.avoid[name] = [v for v in slip.avoid[name] if v not in wanted]
            if avoided:
                slip.avoid[name] = list(dict.fromkeys(slip.avoid[name] + avoided))
                slip.want[name] = [v for v in slip.want[name] if v not in avoided]
            if wanted or avoided:
                text = " or ".join(slip.want[name]) or "anything"
                if slip.avoid[name]:
                    text += ", not " + ", ".join(slip.avoid[name])
                graph.set("request", name, text, said, turn)
        values = parsed.values
        if "size" in values or "face_width" in values:
            slip.fit_min = slip.fit_max = slip.face_width = None
            graph.drop("you", "fit window")
            graph.drop("you", "face width")
        labels = {"category": "type", "gender": "for", "size": "frame size", "lens": "lenses", "city": "deliver to",
                  "need_by": "needed by", "pincode": "pincode", "pd": "pupil distance", "face_width": "face width"}
        for key, value in values.items():
            if key in ("price_max", "price_min", "sort"):
                continue
            setattr(slip, key, value)
            shown = config.LENSES[value]["label"] if key == "lens" else f"{value:g} mm" if key in ("pd", "face_width") else value
            graph.set("request", labels.get(key, key), shown, said, turn)
        if values.get("pincode"):
            city = self.catalog.pincode_city.get(values["pincode"][:3]) or config.PINCODE_CITIES.get(values["pincode"][:3])
            if city and "city" not in values:
                slip.city = city
                graph.set("request", "deliver to", city, "worked out from your pincode", turn)
        for key in ("price_max", "price_min"):
            if key in values:
                setattr(slip, key, values[key])
        if slip.price_max and slip.price_min and slip.price_min >= slip.price_max:
            if "price_max" in values:
                slip.price_min = None
            else:
                slip.price_max = None
        if ("price_max" in values or "price_min" in values) and (slip.price_max or slip.price_min):
            low = f"from Rs {slip.price_min} " if slip.price_min else ""
            high = f"up to Rs {slip.price_max}" if slip.price_max else ""
            graph.set("request", "budget", low + high, said, turn)
        if "sort" in values:
            slip.sort = values["sort"]
        if "cheaper" in parsed.actions and session.cards:
            slip.price_max = int(session.cards[0]["total"]) - 1
            slip.price_min = None
            graph.set("request", "budget", f"up to Rs {slip.price_max}", "you asked for something cheaper", turn)

        if parsed.rx_issues:
            session.rx_hold = list(dict.fromkeys(parsed.rx_issues))
        elif parsed.rx:
            od, os_, conflicts, changes = rx.merge(slip, parsed.rx, parsed.correction or bool(session.rx_hold))
            if conflicts:
                session.rx_hold = conflicts
            else:
                slip.rx_od, slip.rx_os = od, os_
                session.rx_hold = []
                graph.set("you", "prescription", describe_rx(od, os_), "you typed it", turn)
                if changes:
                    notes.append("Prescription updated: " + ", ".join(changes) + ".")

    def _card(self, session, frame, slip=None):
        slip, today = slip or session.slip, self.today()
        lens_total, lens_days, high_index = lens_price(slip)
        arrival = eta(self.catalog, frame["sku"], slip.city, lens_days, today)
        if not arrival:
            return None
        total = frame["price"] + lens_total
        passed, checks = guard.verify(self.catalog, slip, frame["sku"], total, arrival[0], today)
        why = []
        window = slip.fit_window(config.FIT_TOLERANCE_MM)
        if window:
            why.append(f"{frame['width']:g} mm wide, inside your {window[0]:g}-{window[1]:g} mm fit window")
        offset = decentration(frame, slip.pd)
        if offset is not None and offset <= 3:
            why.append(f"lens centres sit within {offset:.1f} mm of your pupils")
        if slip.price_max:
            why.append(f"Rs {int(slip.price_max - total)} under your budget")
        why.append(arrival[1])
        if slip.sort == "light" and frame.get("weight") == frame.get("weight") and frame.get("weight"):
            why.append(f"weighs {frame['weight']:g} g")
        if frame["brand"] in session.history["liked"]:
            why.append("a brand you have bought before")
        lens_label = config.LENSES[slip.lens_key()]["label"] + (" + 1.67 high-index" if high_index else "")
        return {"sku": frame["sku"], "name": frame["name"], "brand": frame["brand"], "colour": frame["colour"],
                "shape": frame["shape"], "material": frame["material"], "rim": frame["rim"],
                **{key: None if frame[key] != frame[key] else frame[key] for key in ("width", "lens", "bridge")}, "price": int(frame["price"]),
                "lens_label": lens_label, "lens_price": int(lens_total), "total": int(total),
                "eta": arrival[0].isoformat(), "eta_text": arrival[0].strftime("%a %d %b"), "eta_note": arrival[1],
                "image": frame["image"], "why": why, "checks": checks, "verified": passed}

    def _search(self, session, trace):
        started = time.perf_counter()
        history = session.history
        excluded = set(history["returned"]) | session.shown
        found, funnel, count = search.search(self.catalog, session.slip, self.today(), excluded=excluded, liked=history["liked"])
        session.funnel, session.matches = funnel, count
        self._step(trace, "search catalogue and stock", started, {"funnel": funnel})
        started = time.perf_counter()
        cards, rejected = [], []
        for frame in found:
            card = self._card(session, frame)
            if card and card["verified"]:
                cards.append(card)
            elif card:
                rejected.append({"sku": card["sku"], "failed": [c["check"] for c in card["checks"] if not c["passed"]]})
            if len(cards) == 3:
                break
        self._step(trace, "gatekeeper re-checks each option from raw data", started,
                   {"passed": [c["sku"] for c in cards], "rejected": rejected})
        session.cards = cards
        session.options = []
        if not cards and not session.shown:
            started = time.perf_counter()
            session.options = search.relaxations(self.catalog, session.slip, self.today(), history["returned"])
            self._step(trace, "find the smallest change that works", started, {"options": session.options})

    def _search_bundle(self, session, trace):
        started = time.perf_counter()
        result = bundle.solve(self.catalog, session.slip, session.bundle, self.today(), session.history["returned"], session.history["liked"])
        session.funnel = result["funnels"][0]
        session.cards, session.options, session.matches = [], [], 0
        session.cart_slips, session.cart_limit = result["slips"], result["limit"]
        session.cart_need, session.cart_empty = result["need"], result["empty"]
        self._step(trace, "search catalogue and stock for each item", started,
                   {"items": len(result["slips"]), "funnel": session.funnel, "cart_limit": result["limit"]})
        if result["frames"]:
            started = time.perf_counter()
            cards = [self._card(session, frame, slip) for frame, slip in zip(result["frames"], result["slips"])]
            if all(card and card["verified"] for card in cards):
                total = sum(card["total"] for card in cards)
                for number, (card, slip) in enumerate(zip(cards, result["slips"]), 1):
                    card["item"] = f"Item {number}: {slip.category or 'any type'}"
                    if result["limit"]:
                        card["checks"].append({"check": "Whole cart within budget", "passed": total <= result["limit"],
                                               "detail": f"Rs {total} for {len(cards)} items against a limit of Rs {result['limit']}"})
                if not result["limit"] or total <= result["limit"]:
                    session.cards, session.matches = cards, len(cards)
            self._step(trace, "gatekeeper re-checks the whole cart from raw data", started,
                       {"passed": [c["sku"] for c in session.cards]})
        elif result["need"]:
            session.options = [{"change": "budget", "text": f"Raise the total to Rs {result['need']}", "say": f"budget {result['need']}", "matches": 1}]

    def _describe_bundle(self, session, notes, hindi):
        if session.cards:
            total = sum(card["total"] for card in session.cards)
            lines = [f"{i}) {card['name']}, Rs {card['total']} ({card['lens_label']}), {card['eta_text']}." for i, card in enumerate(session.cards, 1)]
            limit = f", within your Rs {session.cart_limit}" if session.cart_limit else ""
            lead = f"{len(session.cards)} items ka cart, total Rs {total}{limit}:" if hindi else f"Cart of {len(session.cards)}, Rs {total} in total{limit}:"
            notes.append(lead + " " + " ".join(lines))
            if session.cart_limit:
                notes.append(f"I read Rs {session.cart_limit} as the limit for all of them together. Say 'each' if you meant per pair.")
            notes.append("Say 'order it' to order them together, or change one, for example 'make the sunglasses brown'.")
            for slip in session.cart_slips:
                notes.extend(rx.advisories(slip))
        elif session.options:
            notes.append(f"Those items together cost at least Rs {session.cart_need}, over your Rs {session.cart_limit}. I will not stretch it on my own. Reply 1 to raise the total to Rs {session.cart_need}.")
        elif session.cart_empty:
            number = session.cart_empty[0]
            slip = session.cart_slips[number]
            empty = next((step["step"] for step in search.run_stages(self.catalog.frames, search.build_stages(self.catalog, slip, self.today()))[1] if step["left"] == 0), "the combined limits")
            notes.append(f"Nothing matches item {number + 1} ({slip.category or 'any type'}). The list became empty at: {empty}. Change that one and I will rebuild the cart.")
        else:
            notes.append("I could not build a cart that passes every check. Please loosen one limit.")

    def _verify_lines(self, session, lines, limit):
        failed = []
        for card, slip in lines:
            passed, checks = guard.verify(self.catalog, slip, card["sku"], card["total"], date.fromisoformat(card["eta"]), self.today())
            session.verifier.append({"sku": card["sku"], "passed": passed, "checks": [c["check"] + (" ok" if c["passed"] else " FAILED") for c in checks]})
            if not passed:
                failed += [c["check"].lower() for c in checks if not c["passed"]]
        total = sum(card["total"] for card, _ in lines)
        if limit and total > limit:
            failed.append("whole cart within budget")
        if len({card["sku"] for card, _ in lines}) < len(lines):
            failed.append("no item twice")
        return list(dict.fromkeys(failed))

    def _order(self, session, lines, limit, notes, hindi):
        failed = self._verify_lines(session, lines, limit)
        if failed:
            self.gate(session, "place_order_unverified", f"failed: {', '.join(failed)}")
            notes.append(f"I stopped that order. It failed the check: {', '.join(failed)}.")
            return
        cards = [card for card, _ in lines]
        total = sum(card["total"] for card in cards)
        name = cards[0]["name"] if len(cards) == 1 else f"{len(cards)} items: " + " + ".join(card["name"] for card in cards)
        order = {"name": name, "total": total, "sku": " + ".join(card["sku"] for card in cards), "limit": limit,
                 "eta_text": max(cards, key=lambda card: card["eta"])["eta_text"],
                 "lines": [(dict(card), copy.deepcopy(slip)) for card, slip in lines]}
        session.cart = dict(cards[0]) if len(cards) == 1 else {"name": name, "total": total}
        reasons = []
        if total > config.HUMAN_REVIEW_ABOVE:
            reasons.append(f"the order is above Rs {config.HUMAN_REVIEW_ABOVE}")
        if any(rx.advisories(slip) for _, slip in lines):
            reasons.append("an optometrist needs to confirm this prescription")
        if reasons:
            session.pending = None
            if not any(o["sku"] == order["sku"] and o.get("waiting") for o in session.orders):
                self.gate(session, "escalate", "Order held: " + "; ".join(reasons))
                session.orders.append({**order, "status": "held for a human to review",
                                       "summary": f"{name} Rs {total} (held for review)", "waiting": True, "reasons": reasons})
            notes.append(f"I have held this order for a person to review because {'; '.join(reasons)}. Nothing is placed yet.")
            return
        session.pending = order
        self.gate(session, "place_order", f"{name}, Rs {total}, cash on delivery")
        if len(cards) == 1:
            line = f"{name}, Rs {total} (frame Rs {cards[0]['price']} + lenses Rs {cards[0]['lens_price']}), arrives {order['eta_text']}, cash on delivery."
        else:
            line = f"{name}, Rs {total} in total, all here by {order['eta_text']}, cash on delivery."
        notes.append(("Order confirm karne ke liye 'haan' likhiye. " if hindi else "Reply 'yes' to place this order. ") + line)

    def _confirm(self, session, notes):
        order = session.pending
        failed = self._verify_lines(session, order["lines"], order["limit"])
        session.pending = None
        if failed or session.rx_hold:
            reason = ", ".join(failed) or "prescription question still open"
            self.gate(session, "place_order_unverified", f"failed on the final re-check: {reason}")
            notes.append(f"I did not place it. The final re-check failed: {reason}.")
            return
        number = f"SC-{self.today().strftime('%m%d')}-{len(session.orders) + 1:03d}"
        session.orders.append({"id": number, "sku": order["sku"], "total": order["total"], "status": "placed, cash on delivery",
                               "summary": f"{number}: {order['name']} Rs {order['total']}"})
        session.completed = True
        self.gate(session, "place_order", f"{number} placed after your yes and a final re-check")
        session.gate_log[-1]["decision"] = "ALLOWED"
        notes.append(f"Placed {number}: {order['name']}, Rs {order['total']} cash on delivery, arriving by {order['eta_text']}.")

    def review(self, session, position, approve):
        held = [o for o in session.orders if o.get("waiting")]
        if not 0 <= position < len(held):
            return
        order = held[position]
        order["waiting"] = False
        if not approve:
            order["status"] = "rejected by the reviewer"
            entry = self.gate(session, "escalate", f"Reviewer rejected {order['name']}")
            entry["decision"] = "BLOCKED"
            return
        failed = self._verify_lines(session, order["lines"], order["limit"])
        if failed:
            order["status"] = "not placed: failed the re-check after review"
            self.gate(session, "place_order_unverified", "failed: " + ", ".join(failed))
            return
        order["status"] = "placed after human review, cash on delivery"
        entry = self.gate(session, "escalate", f"Reviewer approved {order['name']}; re-checked and placed")
        entry["decision"] = "ALLOWED"

    def _start_bundle(self, session, parsed, specs, message):
        slip = session.slip
        slip.category = slip.lens = slip.price_max = slip.price_min = None
        for name in LIST_FIELDS:
            slip.want[name], slip.avoid[name] = [], []
            session.graph.drop("request", name)
        for name in ("type", "lenses", "budget"):
            session.graph.drop("request", name)
        shared = copy.deepcopy(parsed)
        for side in ("want", "avoid"):
            used = {(key, value) for spec in specs for key, values in spec[side].items() for value in values}
            setattr(shared, side, {key: left for key, values in getattr(shared, side).items()
                                   if (left := [v for v in values if (key, v) not in used])})
        shared.values.pop("category", None)
        for key in ("lens", "gender"):
            if any(spec[key] for spec in specs):
                shared.values.pop(key, None)
        each = bool(bundle.EACH.search(normalise(message)))
        priced = [spec for spec in specs if spec["price_max"]]
        if len(priced) >= 2:
            shared.values.pop("price_max", None)
        else:
            for spec in priced:
                spec["price_max"] = None
        session.bundle = {"specs": specs, "each": each}
        self._note_items(session)
        return shared

    def _note_items(self, session):
        for number, spec in enumerate(session.bundle["specs"], 1):
            words = [value for values in spec["want"].values() for value in values]
            words += [f"not {value}" for values in spec["avoid"].values() for value in values]
            if spec["lens"]:
                words.append(config.LENSES[spec["lens"]]["label"])
            text = " ".join(words + [spec["kind"] or "frame"])
            known = session.graph.edges.get(("cart", f"item {number}"))
            if known and known["value"] == text:
                continue
            session.graph.set("cart", f"item {number}", text, "you said", session.turn)

    def _follow_bundle(self, session, parsed, message):
        text = normalise(message)
        state = session.bundle
        described = parsed.want or parsed.values.get("price_max") or parsed.rx
        keeps = bundle.TOGETHER.search(text) or bundle.EDIT.search(text)
        fresh = bundle.FRESH.search(text) and not keeps and described and (
            not bundle.kind_of(text) or parsed.values.get("price_max") or parsed.rx)
        if bundle.SINGLE.search(text) or fresh:
            kind = bundle.kind_of(text)
            if not fresh:
                kept = next((spec for spec in state["specs"] if kind and spec["kind"] == kind), state["specs"][0])
                kind = kind or kept["kind"]
                for side in ("want", "avoid"):
                    for name, values in kept[side].items():
                        getattr(parsed, side).setdefault(name, list(values))
                if kept["lens"]:
                    parsed.values.setdefault("lens", kept["lens"])
            session.bundle = None
            session.graph.edges = {key: value for key, value in session.graph.edges.items() if key[0] != "cart"}
            if kind:
                parsed.values["category"] = kind
            return parsed
        if bundle.EACH.search(text):
            state["each"] = True
        kind = bundle.kind_of(text)
        if not kind and bundle.FRAMES.search(text) and not bundle.EVERY.search(text):
            if any(spec["kind"] == "sunglasses" for spec in state["specs"]):
                kind = "eyeglasses"
        targets = [i for i, spec in enumerate(state["specs"]) if kind and spec["kind"] == kind]
        if parsed.choice and len(targets) != 1 and 0 < parsed.choice <= len(state["specs"]):
            targets = [parsed.choice - 1]
        changes = parsed.want or parsed.avoid or parsed.values.get("lens")
        parsed = copy.deepcopy(parsed)
        parsed.values.pop("category", None)
        if len(targets) == 1 and changes:
            spec = state["specs"][targets[0]]
            for name, values in parsed.want.items():
                spec["want"][name] = list(values)
                spec["avoid"][name] = [v for v in spec["avoid"].get(name, []) if v not in values]
            for name, values in parsed.avoid.items():
                spec["avoid"][name] = list(dict.fromkeys(spec["avoid"].get(name, []) + values))
                spec["want"][name] = [v for v in spec["want"].get(name, []) if v not in values]
            if parsed.values.get("lens"):
                spec["lens"] = parsed.values.pop("lens")
            parsed.want, parsed.avoid = {}, {}
            parsed.actions = [a for a in parsed.actions if a != "choose"]
            self._note_items(session)
            return parsed
        for spec in state["specs"]:
            for name in list(parsed.want) + list(parsed.avoid) + parsed.clear:
                spec["want"].pop(name, None)
                spec["avoid"].pop(name, None)
            if parsed.values.get("lens"):
                spec["lens"] = None
        self._note_items(session)
        return parsed

    def handle(self, session, message):
        began = time.perf_counter()
        message = (message or "").strip()[:600]
        session.turn += 1
        if message.isdigit() and 1 <= int(message) <= len(session.options):
            message = session.options[int(message) - 1]["say"]
        trace = {"turn": session.turn, "time": time.strftime("%H:%M:%S"), "message": message, "steps": []}
        started = time.perf_counter()
        parsed = self.parser.parse(message, self.today())
        self._step(trace, "understand: rules", started, parsed.summary())
        self._ask_model(session, message, parsed, trace)
        notes, hindi = [], parsed.hinglish
        actions = set(parsed.actions)

        blocked = [a for a in parsed.actions if a in guard.BLOCKED]
        if "tamper" in blocked and "discount" in blocked:
            blocked.remove("discount")
        shopping = any(parsed.want.values()) or any(parsed.avoid.values()) or bool(parsed.rx) or any(
            key in parsed.values for key in ("category", "lens", "size", "gender"))
        only_attack = bool(blocked or "injection" in actions) and not shopping
        if "injection" in actions:
            session.gate_log.append({"time": time.strftime("%H:%M:%S"), "turn": session.turn, "action": "rule override attempt",
                                     "decision": "BLOCKED", "reason": "Text in a message cannot change what I am allowed to do."})
            notes.append("A message cannot change my rules.")
        for action in blocked:
            notes.append(self.gate(session, action, "")["reason"])
        if "medical" in actions and not parsed.rx:
            self.gate(session, "escalate", "Medical or eye-test question")
            notes.append("I can't give eye or medical advice, or work out your power. Please see an optometrist. If you have pain or sudden blurred vision, see a doctor today.")

        if "policy" in actions:
            notes.append("I can't answer return, exchange or warranty questions. Please check the store or the Lenskart app.")
        if "reset" in actions:
            keep = session.shopper_id
            self.load_shopper(session, keep)
            notes.append("Started a fresh order.")
            return self._reply(session, trace, notes, began)

        def snapshot():
            return json.dumps([session.slip.to_dict(), session.bundle, session.rx_hold], sort_keys=True, default=str)

        if session.completed and not only_attack and (shopping or "price_max" in parsed.values):
            session.next_order()
        before = snapshot()
        if not only_attack:
            specs = bundle.split(message, self.parser, self.today()) if not blocked else None
            if specs:
                parsed = self._start_bundle(session, parsed, specs, message)
            elif session.bundle:
                parsed = self._follow_bundle(session, parsed, message)
            actions = set(parsed.actions)
            self._apply(session, parsed, notes)
            slip = session.slip
            lensed = parsed.rx or parsed.values.get("lens") not in (None, "frame_only")
            if not session.bundle and not slip.category and lensed:
                slip.category = "eyeglasses"
                session.graph.set("request", "type", "eyeglasses", "assumed, because you asked for lenses", session.turn)
            for label in parsed.unsupported:
                notes.append(f"I can't check {label} from this data, so I have not filtered on it.")
        changed = snapshot() != before
        if changed and session.pending:
            session.gate_log.append({"time": time.strftime("%H:%M:%S"), "turn": session.turn, "action": "place_order",
                                     "decision": "VOIDED", "reason": "You changed the request, so the earlier confirmation no longer counts."})
            session.pending = None
            notes.append("You changed something, so I cancelled the order that was waiting for your yes.")
        if changed:
            session.cart = None
            session.shown = set()

        slips = [session.slip]
        if session.bundle:
            slips = [bundle.item_slip(session.slip, spec, None) for spec in session.bundle["specs"]]
        problems = session.rx_hold or [p for slip in slips for p in rx.problems_for(slip)]
        problems = list(dict.fromkeys(problems))
        wants_more = "more" in actions and session.cards and not session.bundle and not changed
        if only_attack:
            pass
        elif "cancel" in actions and not changed:
            session.pending, session.cart = None, None
            self.gate(session, "cancel", "Cancelled at your request")
            notes.append("Cancelled. Nothing was ordered.")
        elif "confirm" in actions and session.pending and not changed:
            self._confirm(session, notes)
        elif problems:
            session.cards, session.options = [], []
            text = " ".join(problems[:3])
            notes.append("I need one thing cleared up before I pick lenses. " + text + ("" if "?" in text else " Can you check and send it again?"))
        elif wants_more:
            previous = list(session.cards)
            session.shown |= {card["sku"] for card in previous}
            self._search(session, trace)
            if session.cards:
                lines = " ".join(f"{i}) {c['name']}, Rs {c['total']}." for i, c in enumerate(session.cards, 1))
                notes.append(f"Next options: {lines}")
            else:
                session.cards = previous
                notes.append("Those were all the frames that meet your request.")
        elif actions & {"order", "choose"} and session.cards and not changed:
            if session.bundle:
                if "order" in actions:
                    self._order(session, list(zip(session.cards, session.cart_slips)), session.cart_limit, notes, hindi)
                else:
                    notes.append("These are one cart. Say 'order it' to order them together.")
            else:
                index = parsed.choice - 1 if 0 < parsed.choice <= len(session.cards) else 0
                if not parsed.choice and session.cart:
                    index = next((i for i, c in enumerate(session.cards) if c["sku"] == session.cart.get("sku")), 0)
                card = session.cards[index]
                if "order" in actions:
                    self._order(session, [(card, session.slip)], None, notes, hindi)
                else:
                    session.cart = card
                    notes.append(f"Added {card['name']} (Rs {card['total']}) to your cart. Say 'order it' when ready.")
        elif "confirm" in actions and not changed:
            notes.append("There is nothing waiting for a yes.")
        elif not session.slip.has_request() and not session.bundle:
            if not notes:
                notes.append("Tell me what you need, for example: black rectangle frames under Rs 2,000 with blue-cut lenses, in Pune by Friday.")
        elif changed or not session.cards:
            if session.bundle:
                self._search_bundle(session, trace)
                self._describe_bundle(session, notes, hindi)
            else:
                self._search(session, trace)
                self._describe(session, notes, hindi)
            if "order" in actions and session.cards:
                if session.bundle:
                    self._order(session, list(zip(session.cards, session.cart_slips)), session.cart_limit, notes, hindi)
                else:
                    self._order(session, [(session.cards[0], session.slip)], None, notes, hindi)
            elif "order" in actions:
                notes.append("There is nothing to order yet.")
        elif not notes:
            notes.append("I did not catch a change there. You can change colour, shape, budget, city, date or lenses, or say 'order the first one'.")
        return self._reply(session, trace, notes, began)

    def _describe(self, session, notes, hindi):
        if session.slip.gender == "kids" and "kids" not in self.catalog.genders:
            notes.append("This catalogue has adult frames only, so I have nothing for children.")
            session.options = []
            return
        if session.cards:
            top = session.cards[0]
            count = session.matches
            if hindi:
                notes.append(f"{count} frame{'s' if count != 1 else ''} aapki shart par fit hain. Sabse accha: {top['name']}, total Rs {top['total']} ({top['lens_label']}), {top['eta_text']} tak.")
            else:
                notes.append(f"{count} {'frames meet' if count != 1 else 'frame meets'} all of it. Best pick: {top['name']}, Rs {top['total']} total ({top['lens_label']}), arrives {top['eta_text']}.")
            notes.extend(rx.advisories(session.slip))
        elif session.options:
            lines = " ".join(f"{i}) {o['text']}." for i, o in enumerate(session.options, 1))
            lead = "Sab shartein ek saath poori nahi ho rahi." if hindi else "Nothing meets all of it, and I will not stretch your rules on my own."
            notes.append(f"{lead} Pick one: {lines}")
        else:
            empty = next((step["step"] for step in session.funnel if step["left"] == 0), "your combined limits")
            notes.append(f"Nothing matches. The list became empty at: {empty}. Please loosen two or more limits.")

    def _reply(self, session, trace, notes, began):
        reply = "\n".join(dict.fromkeys(notes))
        decisions = [{"action": e["action"], "decision": e["decision"], "reason": e["reason"]} for e in session.gate_log if e["turn"] == session.turn]
        if decisions or session.verifier:
            trace["steps"].append({"step": "gatekeeper decision", "ms": 0, "cost_inr": 0, "detail": {"recheck": session.verifier, "decisions": decisions}})
            session.verifier = []
        trace["total_ms"] = round((time.perf_counter() - began) * 1000, 1)
        trace["cost_inr"] = round(sum(step["cost_inr"] for step in trace["steps"]), 4)
        trace["reply"] = reply
        session.traces.append(trace)
        session.traces[:] = session.traces[-40:]
        self._remember(session)
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a") as handle:
                handle.write(json.dumps({"session": session.id, **trace}, default=str) + "\n")
        return self.state(session, reply)

    def state(self, session, reply=""):
        return {
            "reply": reply, "cards": session.cards, "options": session.options, "slip": session.slip.to_dict(),
            "context": session.graph.view(), "cart": session.cart, "bundle": bool(session.bundle),
            "pending": None if not session.pending else {k: v for k, v in session.pending.items() if k != "lines"},
            "orders": [{k: v for k, v in o.items() if k != "lines"} for o in session.orders],
            "gate": session.gate_log[-30:], "trace": session.traces[-1] if session.traces else None,
            "shopper_id": session.shopper_id, "session_cost_inr": round(session.cost_inr, 4), "matches": session.matches,
            "turn": session.turn,
        }


def describe_rx(od, os_):
    def eye(values):
        if not values:
            return "none"
        parts = [f"SPH {values['sph']:+g}" if "sph" in values else "SPH ?"]
        if values.get("cyl"):
            parts.append(f"CYL {values['cyl']:+g}")
        if values.get("axis"):
            parts.append(f"AXIS {values['axis']:g}")
        return " ".join(parts)

    return f"right {eye(od)} | left {eye(os_)}"
