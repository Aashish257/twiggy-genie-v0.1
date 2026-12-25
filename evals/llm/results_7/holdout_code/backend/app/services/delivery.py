"""Distance, travel time and delivery availability for one user."""

import math
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Profile, Restaurant

EARTH_RADIUS_KM = 6371


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (haversine) distance."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    half_lat, half_lng = (phi2 - phi1) / 2, math.radians(lng2 - lng1) / 2
    chord = math.sin(half_lat) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(half_lng) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, chord)))


def travel_minutes(distance: float, speed_kmh: float) -> int:
    return math.ceil(distance / speed_kmh * 60)


@dataclass(frozen=True)
class Delivery:
    distance_km: float | None
    travel_minutes: int | None  # None when the restaurant cannot deliver
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True)
class DeliveryPoint:
    city: str
    lat: float
    lng: float
    source: Literal["address", "city_center"]

    def delivery_from(self, restaurant: Restaurant) -> Delivery:
        settings = get_settings()
        distance = None
        if restaurant.city == self.city:
            distance = distance_km(restaurant.lat, restaurant.lng, self.lat, self.lng)
        reasons = []
        # is_open is authoritative. The opening hours are only information.
        if not restaurant.is_open:
            reasons.append("restaurant_closed")
        if distance is None or distance > settings.delivery_radius_km:
            reasons.append("outside_delivery_area")
        travel = None if reasons else travel_minutes(distance, settings.eta_speed_kmh)
        return Delivery(distance, travel, tuple(reasons))


def delivery_point(session: Session, profile: Profile) -> DeliveryPoint:
    """The user's coordinates or, without any, the average position of the city's restaurants."""
    if profile.lat is not None and profile.lng is not None:
        return DeliveryPoint(profile.city, profile.lat, profile.lng, "address")
    lat, lng = session.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
            Restaurant.city == profile.city
        )
    ).one()
    # With no restaurants in the city, nothing can be delivered wherever the point is.
    return DeliveryPoint(profile.city, lat or 0.0, lng or 0.0, "city_center")
