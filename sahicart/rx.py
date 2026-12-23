from __future__ import annotations

EYE_NAME = {"od": "right", "os": "left"}


def validate_eye(eye, values):
    problems = []
    name = EYE_NAME[eye]
    sph, cyl, axis = values.get("sph"), values.get("cyl"), values.get("axis")
    if sph is not None:
        if not -20 <= sph <= 20:
            problems.append(f"SPH {sph:g} for the {name} eye is outside -20 to +20.")
        elif abs(sph * 4 - round(sph * 4)) > 1e-6:
            problems.append(f"SPH {sph:g} for the {name} eye is not in 0.25 steps.")
    if cyl is not None:
        if not -6 <= cyl <= 6:
            problems.append(f"CYL {cyl:g} for the {name} eye is outside -6 to +6.")
        elif abs(cyl * 4 - round(cyl * 4)) > 1e-6:
            problems.append(f"CYL {cyl:g} for the {name} eye is not in 0.25 steps.")
    if axis is not None and (axis != int(axis) or not 0 < axis <= 180):
        problems.append(f"AXIS {axis:g} for the {name} eye must be a whole number from 1 to 180.")
    if cyl not in (None, 0) and axis is None:
        problems.append(f"The {name} eye has CYL {cyl:g} but no AXIS. What is the axis?")
    if axis is not None and cyl in (None, 0):
        problems.append(f"The {name} eye has an AXIS but no CYL. What is the cylinder?")
    if sph is None and (cyl is not None or axis is not None):
        problems.append(f"The {name} eye has no SPH. What is it? Say 0 if there is none.")
    return problems


def eyes_for(updated, eye, name):
    if eye in ("od", "os"):
        return [eye]
    if eye == "any" and name == "axis":
        need = [e for e in ("od", "os") if updated[e].get("cyl") and updated[e].get("axis") is None]
        return need or [e for e in ("od", "os") if updated[e].get("cyl")] or ["od", "os"]
    if eye == "any" and name == "cyl":
        need = [e for e in ("od", "os") if updated[e].get("axis") is not None and updated[e].get("cyl") is None]
        return need or ["od", "os"]
    return ["od", "os"]


def merge(slip, entries, allow_change):
    updated = {"od": dict(slip.rx_od), "os": dict(slip.rx_os)}
    conflicts, changes = [], []
    for eye, name, value in entries:
        for target in eyes_for(updated, eye, name):
            previous = updated[target].get(name)
            if previous is not None and previous != value:
                if not allow_change:
                    conflicts.append(
                        f"Earlier the {EYE_NAME[target]} {name.upper()} was {previous:g}, now {value:g}. Which is correct? Say \"actually {name} {value:g}\" to change it."
                    )
                    continue
                changes.append(f"{EYE_NAME[target]} {name.upper()} {previous:g} to {value:g}")
            updated[target][name] = value
    return updated["od"], updated["os"], conflicts, changes


def problems_for(slip):
    found = []
    for eye, values in (("od", slip.rx_od), ("os", slip.rx_os)):
        if values:
            found.extend(validate_eye(eye, values))
    return found


def advisories(slip):
    notes = []
    right, left = slip.rx_od.get("sph"), slip.rx_os.get("sph")
    if right is not None and left is not None and abs(right - left) >= 2:
        notes.append("Your two eyes differ by 2.00 or more. Please have an optometrist confirm this before lenses are cut.")
    if slip.max_power() >= 6:
        notes.append("This is a strong prescription. An optometrist check is advised.")
    return notes
