import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

# sqrt of the chi-square quantile with 2 degrees of freedom
CONFIDENCE_K = {0.39: 1.0, 0.95: 2.4477, 0.99: 3.0349}

_EARTH_RADIUS_M = 6371000.0


def ellipse_confidence_k(confidence: float) -> float:
    if confidence in CONFIDENCE_K:
        return CONFIDENCE_K[confidence]
    if not 0.0 < confidence < 1.0:
        raise ValueError("Confidence must be between 0 and 1.")
    return math.sqrt(-2.0 * math.log(1.0 - confidence))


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


@dataclass(frozen=True)
class ErrorEllipseRecord:
    station: str
    latitude: float
    longitude: float
    semi_major: float
    semi_minor: float
    azimuth_deg: float

    def to_element(self) -> ET.Element:
        element = ET.Element("ErrorEllipse")
        for tag, value in (
            ("Station", self.station),
            ("Latitude", repr(self.latitude)),
            ("Longitude", repr(self.longitude)),
            ("SemiMajor", repr(self.semi_major)),
            ("SemiMinor", repr(self.semi_minor)),
            ("Azimuth", repr(self.azimuth_deg)),
        ):
            ET.SubElement(element, tag).text = value
        return element

    @classmethod
    def from_element(cls, element: ET.Element) -> "ErrorEllipseRecord":
        def text(tag: str) -> str:
            child = element.find(tag)
            if child is None or child.text is None:
                raise ValueError("ErrorEllipse is missing <{}>.".format(tag))
            return child.text.strip()

        return cls(
            text("Station"),
            float(text("Latitude")),
            float(text("Longitude")),
            float(text("SemiMajor")),
            float(text("SemiMinor")),
            float(text("Azimuth")),
        )


@dataclass(frozen=True)
class ErrorEllipseSet:
    """Error ellipses for a network; axes are in metres at the given k."""

    confidence: float
    k: float
    ellipses: tuple[ErrorEllipseRecord, ...]

    def to_element(self) -> ET.Element:
        root = ET.Element(
            "ErrorEllipses",
            {"confidence": repr(self.confidence), "k": repr(self.k)},
        )
        for ellipse in self.ellipses:
            root.append(ellipse.to_element())
        return root

    @classmethod
    def from_element(cls, root: ET.Element) -> "ErrorEllipseSet":
        if root.tag != "ErrorEllipses":
            raise ValueError("Not an ErrorEllipses document.")
        return cls(
            float(root.get("confidence", "")),
            float(root.get("k", "")),
            tuple(
                ErrorEllipseRecord.from_element(element)
                for element in root.findall("ErrorEllipse")
            ),
        )

    def write(self, path: str | Path) -> None:
        root = self.to_element()
        ET.indent(root)
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    @classmethod
    def read(cls, path: str | Path) -> "ErrorEllipseSet":
        return cls.from_element(ET.parse(path).getroot())


_COVARIANCE_KEYS = (
    "sigmaxx",
    "sigmaxy",
    "sigmaxz",
    "sigmayy",
    "sigmayz",
    "sigmazz",
)


def compute_error_ellipses(
    point_clusters,
    stations_by_name,
    confidence: float = 0.95,
) -> ErrorEllipseSet:
    """Ellipses for point clusters whose station and covariance are known."""
    k = ellipse_confidence_k(confidence)
    records = []
    for cluster in point_clusters:
        station = stations_by_name.get(cluster.station)
        if station is None:
            continue
        try:
            covariance = [float(cluster.attributes[key]) for key in _COVARIANCE_KEYS]
        except (KeyError, ValueError):
            continue
        ellipse = horizontal_ellipse(
            station.point_y, station.point_x, *covariance, k=k
        )
        records.append(
            ErrorEllipseRecord(
                cluster.station,
                station.point_y,
                station.point_x,
                ellipse.semi_major,
                ellipse.semi_minor,
                ellipse.azimuth_deg,
            )
        )
    return ErrorEllipseSet(confidence, k, tuple(records))
