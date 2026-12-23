from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

LIST_FIELDS = ("colour", "shape", "material", "rim", "brand", "feature")


def _lists():
    return {name: [] for name in LIST_FIELDS}


@dataclass
class Slip:
    category: Optional[str] = None
    gender: Optional[str] = None
    want: dict = field(default_factory=_lists)
    avoid: dict = field(default_factory=_lists)
    price_max: Optional[int] = None
    price_min: Optional[int] = None
    city: Optional[str] = None
    pincode: Optional[str] = None
    need_by: Optional[str] = None
    lens: Optional[str] = None
    rx_od: dict = field(default_factory=dict)
    rx_os: dict = field(default_factory=dict)
    pd: Optional[float] = None
    face_width: Optional[float] = None
    fit_min: Optional[float] = None
    fit_max: Optional[float] = None
    size: Optional[str] = None
    shopper_id: Optional[str] = None
    sort: Optional[str] = None

    def to_dict(self):
        return asdict(self)

    def has_request(self):
        return any(
            [self.category, self.gender, self.price_max, self.price_min, self.lens, self.size, self.sort,
             self.city, self.need_by, self.rx_od, self.rx_os, self.face_width]
        ) or any(self.want.values()) or any(self.avoid.values())

    def max_power(self):
        powers = [0.0]
        for eye in (self.rx_od, self.rx_os):
            sph = eye.get("sph")
            if sph is None:
                continue
            powers.append(abs(sph))
            powers.append(abs(sph + (eye.get("cyl") or 0.0)))
        return max(powers)

    def fit_window(self, tolerance):
        if self.fit_min is not None and self.fit_max is not None:
            return self.fit_min, self.fit_max
        if self.face_width:
            return self.face_width - tolerance, self.face_width + tolerance
        return None

    def lens_key(self):
        if self.lens:
            return self.lens
        if self.rx_od or self.rx_os:
            return "single_vision"
        return "frame_only"
