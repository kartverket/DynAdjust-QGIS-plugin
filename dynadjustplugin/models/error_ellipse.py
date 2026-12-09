import math
from dataclasses import dataclass

# sqrt of the chi-square quantile with 2 degrees of freedom
CONFIDENCE_K = {0.39: 1.0, 0.95: 2.4477, 0.99: 3.0349}

_EARTH_RADIUS_M = 6371000.0


@dataclass(frozen=True)
class ErrorEllipse:
    semi_major: float
    semi_minor: float
    azimuth_deg: float


def horizontal_ellipse(
    latitude_deg: float,
    longitude_deg: float,
    sigma_xx: float,
    sigma_xy: float,
    sigma_xz: float,
    sigma_yy: float,
    sigma_yz: float,
    sigma_zz: float,
    k: float = 1.0,
) -> ErrorEllipse:
    """Horizontal error ellipse from an ECEF covariance matrix (m^2)."""
    lat = math.radians(latitude_deg)
    lon = math.radians(longitude_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lon, cos_lon = math.sin(lon), math.cos(lon)
    east = (-sin_lon, cos_lon, 0.0)
    north = (-sin_lat * cos_lon, -sin_lat * sin_lon, cos_lat)
    cov = (
        (sigma_xx, sigma_xy, sigma_xz),
        (sigma_xy, sigma_yy, sigma_yz),
        (sigma_xz, sigma_yz, sigma_zz),
    )

    def quad(u, v):
        return sum(u[i] * cov[i][j] * v[j] for i in range(3) for j in range(3))

    s_ee, s_nn, s_en = quad(east, east), quad(north, north), quad(east, north)
    mean = (s_ee + s_nn) / 2.0
    radius = math.hypot((s_ee - s_nn) / 2.0, s_en)
    azimuth = math.degrees(0.5 * math.atan2(2.0 * s_en, s_nn - s_ee)) % 180.0
    return ErrorEllipse(
        k * math.sqrt(max(mean + radius, 0.0)),
        k * math.sqrt(max(mean - radius, 0.0)),
        azimuth,
    )


def ellipse_outline(
    latitude_deg: float,
    longitude_deg: float,
    ellipse: ErrorEllipse,
    scale: float = 1.0,
    segments: int = 72,
) -> list[tuple[float, float]]:
    """Closed ring of (longitude, latitude) degrees around the station."""
    theta = math.radians(ellipse.azimuth_deg)
    a = ellipse.semi_major * scale
    b = ellipse.semi_minor * scale
    cos_lat = max(math.cos(math.radians(latitude_deg)), 1e-9)
    ring = []
    for i in range(segments):
        t = 2.0 * math.pi * i / segments
        east = a * math.cos(t) * math.sin(theta) + b * math.sin(t) * math.cos(theta)
        north = a * math.cos(t) * math.cos(theta) - b * math.sin(t) * math.sin(theta)
        ring.append(
            (
                longitude_deg + math.degrees(east / (_EARTH_RADIUS_M * cos_lat)),
                latitude_deg + math.degrees(north / _EARTH_RADIUS_M),
            )
        )
    ring.append(ring[0])
    return ring
