"""Results read from a DynAdjust ``*.simult.adj`` listing, serializable to XML."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, fields
from pathlib import Path

_MEASUREMENTS_TITLE = "Adjusted Measurements"
_COORDINATES_TITLE = "Adjusted Coordinates"
# numeric columns after the measured and adjusted values
_TRAILING_NUMBERS = 7


@dataclass(frozen=True)
class AdjustedCoordinate:
    station: str
    constraint: str
    latitude: float
    longitude: float
    h_ortho: float
    h_ellipsoid: float
    sd_e: float
    sd_n: float
    sd_up: float


@dataclass(frozen=True)
class AdjustedMeasurement:
    type: str
    station1: str
    station2: str
    station3: str
    component: str
    measured: str
    adjusted: str
    correction: float
    measured_sd: float
    adjusted_sd: float
    correction_sd: float
    n_stat: float
    pelzer_reliability: float
    outlier: bool


@dataclass(frozen=True)
class AdjustmentResults:
    coordinates: tuple[AdjustedCoordinate, ...]
    measurements: tuple[AdjustedMeasurement, ...]

    def to_element(self) -> ET.Element:
        root = ET.Element("AdjustmentResults")
        coordinates = ET.SubElement(root, "Coordinates")
        for coordinate in self.coordinates:
            ET.SubElement(coordinates, "Coordinate", _attributes(coordinate))
        measurements = ET.SubElement(root, "Measurements")
        for measurement in self.measurements:
            ET.SubElement(measurements, "Measurement", _attributes(measurement))
        return root

    @classmethod
    def from_element(cls, root: ET.Element) -> "AdjustmentResults":
        if root.tag != "AdjustmentResults":
            raise ValueError("Not an AdjustmentResults document.")
        return cls(
            tuple(
                _from_attributes(AdjustedCoordinate, element)
                for element in root.findall("./Coordinates/Coordinate")
            ),
            tuple(
                _from_attributes(AdjustedMeasurement, element)
                for element in root.findall("./Measurements/Measurement")
            ),
        )

    def write(self, path: str | Path) -> None:
        tree = ET.ElementTree(self.to_element())
        ET.indent(tree)
        tree.write(path, encoding="utf-8", xml_declaration=True)

    @classmethod
    def read(cls, path: str | Path) -> "AdjustmentResults":
        return cls.from_element(ET.parse(path).getroot())


def _attributes(record) -> dict[str, str]:
    return {
        field.name: str(value).lower()
        if isinstance(value := getattr(record, field.name), bool)
        else repr(value) if isinstance(value, float) else str(value)
        for field in fields(record)
    }


def _from_attributes(record_type, element: ET.Element):
    values = {}
    for field in fields(record_type):
        text = element.get(field.name)
        if text is None:
            raise ValueError(
                "{} is missing the {!r} attribute.".format(element.tag, field.name)
            )
        if field.type is float:
            values[field.name] = float(text)
        elif field.type is bool:
            values[field.name] = text == "true"
        else:
            values[field.name] = text
    return record_type(**values)


def parse_adjustment_listing(path: str | Path) -> AdjustmentResults:
    """Parse adjusted measurements, including P/Q/R point observations, and coordinates.

    Lines that do not match the expected layout are skipped.
    """
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    measurements = _parse_measurements(
        _section_lines(lines, _MEASUREMENTS_TITLE)
    )
    coordinates = tuple(
        record
        for record in (
            _parse_coordinate(line)
            for line in _section_lines(lines, _COORDINATES_TITLE)
        )
        if record is not None
    )
    return AdjustmentResults(coordinates, measurements)


def _parse_measurements(lines: list[str]) -> tuple[AdjustedMeasurement, ...]:
    measurements = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("D "):
            direction_set, consumed = _parse_direction_set(lines, index)
            if direction_set is not None:
                measurements.extend(direction_set)
                index += consumed
                continue
        measurement = _parse_measurement(line)
        if measurement is not None:
            measurements.append(measurement)
        index += 1
    return tuple(measurements)


def _section_lines(lines: list[str], title: str) -> list[str]:
    """Data rows below a section title, its header and the dashed rule."""
    try:
        start = lines.index(title)
    except ValueError:
        return []
    index = start + 1
    # title rule, blank, header, header rule
    dashes_seen = 0
    while index < len(lines) and dashes_seen < 2:
        if lines[index].startswith("---"):
            dashes_seen += 1
        index += 1
    rows = []
    while index < len(lines) and lines[index].strip():
        rows.append(lines[index])
        index += 1
    return rows


def _to_float(text: str) -> float:
    return float(text)


def _parse_measurement(line: str) -> AdjustedMeasurement | None:
    if len(line) < 63 or line[1] != " ":
        return None
    tokens = line[62:].split()
    outlier = bool(tokens) and tokens[-1] == "*"
    if outlier:
        tokens.pop()
    if tokens and tokens[0] == "*":
        tokens.pop(0)
    component = ""
    if tokens and tokens[0].isalpha():
        component = tokens.pop(0)
    value_count = len(tokens) - _TRAILING_NUMBERS
    if value_count < 2 or value_count % 2:
        return None
    half = value_count // 2
    try:
        numbers = [_to_float(token) for token in tokens[value_count:]]
    except ValueError:
        return None
    return AdjustedMeasurement(
        line[0],
        line[2:22].strip(),
        line[22:42].strip(),
        line[42:62].strip(),
        component,
        " ".join(tokens[:half]),
        " ".join(tokens[half:value_count]),
        numbers[0],
        numbers[1],
        numbers[2],
        numbers[3],
        numbers[4],
        numbers[5],
        outlier,
    )


def _parse_direction_set(
    lines: list[str], index: int
) -> tuple[tuple[AdjustedMeasurement, ...], int] | None:
    """Flatten a DynaML direction set into result XML measurement records."""
    header = lines[index]
    stations = (header[2:22].strip(), header[22:42].strip())
    try:
        observation_count = int(header[62:].strip())
    except ValueError:
        return None
    if not all(stations) or observation_count < 0:
        return None

    measurements: list[AdjustedMeasurement] = [
        AdjustedMeasurement(
            "D",
            stations[0],
            stations[1],
            "",
            "",
            "00 00 00.0000",
            "00 00 00.0000",
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            False,
        )
    ]
    consumed = 1
    while len(measurements) - 1 < observation_count and index + consumed < len(lines):
        line = lines[index + consumed]
        station = line[42:62].strip()
        measurement = _parse_measurement_values(
            line,
            "D",
            stations[0],
            station,
            "",
        )
        if not station or measurement is None:
            break
        measurements.append(measurement)
        consumed += 1
    if len(measurements) - 1 != observation_count:
        return None
    return tuple(measurements), consumed


def _parse_measurement_values(
    line: str,
    measurement_type: str,
    station1: str,
    station2: str,
    station3: str,
) -> AdjustedMeasurement | None:
    tokens = line[62:].split()
    outlier = bool(tokens) and tokens[-1] == "*"
    if outlier:
        tokens.pop()
    if tokens and tokens[0] == "*":
        tokens.pop(0)
    component = ""
    if tokens and tokens[0].isalpha():
        component = tokens.pop(0)
    value_count = len(tokens) - _TRAILING_NUMBERS
    if value_count < 2 or value_count % 2:
        return None
    half = value_count // 2
    try:
        numbers = [_to_float(token) for token in tokens[value_count:]]
    except ValueError:
        return None
    return AdjustedMeasurement(
        measurement_type,
        station1,
        station2,
        station3,
        component,
        " ".join(tokens[:half]),
        " ".join(tokens[half:value_count]),
        numbers[0],
        numbers[1],
        numbers[2],
        numbers[3],
        numbers[4],
        numbers[5],
        outlier,
    )


_COORDINATE_ROW = re.compile(r"^\S+\s+\S+\s+-?\d+\.\d+\s+-?\d+\.\d+\s")


def _parse_coordinate(line: str) -> AdjustedCoordinate | None:
    if _COORDINATE_ROW.match(line) is None:
        return None
    tokens = line.split()
    if len(tokens) < 12:
        return None
    try:
        values = [_to_float(token) for token in tokens[2:12]]
    except ValueError:
        return None
    return AdjustedCoordinate(
        tokens[0],
        tokens[1],
        values[0],
        values[1],
        values[2],
        values[3],
        values[7],
        values[8],
        values[9],
    )
