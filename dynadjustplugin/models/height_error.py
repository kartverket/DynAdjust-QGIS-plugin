import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist

from dynadjustplugin.models.error_ellipse import _COVARIANCE_KEYS

# two-sided normal quantiles for a one-dimensional (height) error
HEIGHT_CONFIDENCE_K = {0.68: 1.0, 0.95: 1.96, 0.99: 2.5758}


def height_confidence_k(confidence: float) -> float:
    if confidence in HEIGHT_CONFIDENCE_K:
        return HEIGHT_CONFIDENCE_K[confidence]
    if not 0.0 < confidence < 1.0:
        raise ValueError("Confidence must be between 0 and 1.")
    return NormalDist().inv_cdf((1.0 + confidence) / 2.0)


def vertical_error(
    latitude_deg: float,
    longitude_deg: float,
    sigma_xx: float,
    sigma_xy: float,
    sigma_xz: float,
    sigma_yy: float,
    sigma_yz: float,
    sigma_zz: float,
    k: float = 1.0,
) -> float:
    """Height (up) error in metres from an ECEF covariance matrix (m^2)."""
    lat = math.radians(latitude_deg)
    lon = math.radians(longitude_deg)
    up = (
        math.cos(lat) * math.cos(lon),
        math.cos(lat) * math.sin(lon),
        math.sin(lat),
    )
    cov = (
        (sigma_xx, sigma_xy, sigma_xz),
        (sigma_xy, sigma_yy, sigma_yz),
        (sigma_xz, sigma_yz, sigma_zz),
    )
    variance = sum(up[i] * cov[i][j] * up[j] for i in range(3) for j in range(3))
    return k * math.sqrt(max(variance, 0.0))


@dataclass(frozen=True)
class HeightErrorRecord:
    station: str
    latitude: float
    longitude: float
    height_error: float

    def to_element(self) -> ET.Element:
        element = ET.Element("HeightError")
        for tag, value in (
            ("Station", self.station),
            ("Latitude", repr(self.latitude)),
            ("Longitude", repr(self.longitude)),
            ("Error", repr(self.height_error)),
        ):
            ET.SubElement(element, tag).text = value
        return element

    @classmethod
    def from_element(cls, element: ET.Element) -> "HeightErrorRecord":
        def text(tag: str) -> str:
            child = element.find(tag)
            if child is None or child.text is None:
                raise ValueError("HeightError is missing <{}>.".format(tag))
            return child.text.strip()

        return cls(
            text("Station"),
            float(text("Latitude")),
            float(text("Longitude")),
            float(text("Error")),
        )


@dataclass(frozen=True)
class HeightErrorSet:
    """Height errors for a network; errors are in metres at the given k."""

    confidence: float
    k: float
    errors: tuple[HeightErrorRecord, ...]

    def to_element(self) -> ET.Element:
        root = ET.Element(
            "HeightErrors",
            {"confidence": repr(self.confidence), "k": repr(self.k)},
        )
        for error in self.errors:
            root.append(error.to_element())
        return root

    @classmethod
    def from_element(cls, root: ET.Element) -> "HeightErrorSet":
        if root.tag != "HeightErrors":
            raise ValueError("Not a HeightErrors document.")
        return cls(
            float(root.get("confidence", "")),
            float(root.get("k", "")),
            tuple(
                HeightErrorRecord.from_element(element)
                for element in root.findall("HeightError")
            ),
        )

    def write(self, path: str | Path) -> None:
        root = self.to_element()
        ET.indent(root)
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    @classmethod
    def read(cls, path: str | Path) -> "HeightErrorSet":
        return cls.from_element(ET.parse(path).getroot())


def compute_height_errors(
    point_clusters,
    stations_by_name,
    confidence: float = 0.95,
) -> HeightErrorSet:
    """Height errors for point clusters whose station and covariance are known."""
    k = height_confidence_k(confidence)
    records = []
    for cluster in point_clusters:
        station = stations_by_name.get(cluster.station)
        if station is None:
            continue
        try:
            covariance = [float(cluster.attributes[key]) for key in _COVARIANCE_KEYS]
        except (KeyError, ValueError):
            continue
        records.append(
            HeightErrorRecord(
                cluster.station,
                station.point_y,
                station.point_x,
                vertical_error(station.point_y, station.point_x, *covariance, k=k),
            )
        )
    return HeightErrorSet(confidence, k, tuple(records))
