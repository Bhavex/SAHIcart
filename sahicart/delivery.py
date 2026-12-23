from __future__ import annotations

from datetime import date, timedelta

from . import config


def travel_days(catalog, sku, city):
    cities = catalog.cities_for_sku.get(sku)
    if not cities:
        return None
    if city and city in cities:
        return config.SAME_CITY_DAYS
    if city and not catalog.nearby(city).isdisjoint(cities):
        return config.NEARBY_DAYS
    return config.OTHER_CITY_DAYS


def eta(catalog, sku, city, lens_days, today: date):
    days = travel_days(catalog, sku, city)
    if days is None:
        return None
    arrives = today + timedelta(days=days + lens_days)
    if not city:
        return arrives, "in stock; tell me your city for a firmer date"
    cities = catalog.cities_for_sku[sku]
    if city in cities:
        return arrives, f"in stock in {city.title()}"
    source = catalog.nearest(city, cities)
    if source:
        name, km = source
        return arrives, f"ships from {name.title()}, about {max(10, round(km / 10) * 10)} km away"
    return arrives, "ships from a store in another city"
