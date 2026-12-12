import math
from collections.abc import Sequence

from foodflow.world import Zone

KM_PER_DEGREE = 111.195
MARKET_VAN_NESS = (37.7749, -122.4194)
Ring = tuple[tuple[float, float], ...]


def polygons_of(geometry: dict) -> tuple[Ring, ...]:
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    return tuple(tuple((lat, lon) for lon, lat in polygon[0]) for polygon in polygons)


def inside(lat: float, lon: float, ring: Ring) -> bool:
    odd = False
    for (lat1, lon1), (lat2, lon2) in zip(ring, ring[1:] + ring[:1]):
        if (lat1 > lat) != (lat2 > lat) and lon < lon1 + (lat - lat1) * (lon2 - lon1) / (lat2 - lat1):
            odd = not odd
    return odd


def zone_of(lat: float, lon: float, zones: Sequence[Zone]) -> int:
    return next((z.zone_id for z in zones if any(inside(lat, lon, ring) for ring in z.polygons)), 0)


def region_of(lat: float, lon: float) -> str:
    return ("north" if lat >= MARKET_VAN_NESS[0] else "south") + ("east" if lon >= MARKET_VAN_NESS[1] else "west")


def ring_area_centroid(ring: Ring) -> tuple[float, float, float]:
    lat0, lon0 = ring[0]
    scale = math.cos(math.radians(lat0))
    points = [((lon - lon0) * KM_PER_DEGREE * scale, (lat - lat0) * KM_PER_DEGREE) for lat, lon in ring]
    cross = [x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1])]
    twice_area = sum(cross)
    cx = sum((x1 + x2) * c for ((x1, _), (x2, _)), c in zip(zip(points, points[1:] + points[:1]), cross)) / (
        3 * twice_area
    )
    cy = sum((y1 + y2) * c for ((_, y1), (_, y2)), c in zip(zip(points, points[1:] + points[:1]), cross)) / (
        3 * twice_area
    )
    return abs(twice_area) / 2, lat0 + cy / KM_PER_DEGREE, lon0 + cx / (KM_PER_DEGREE * scale)
