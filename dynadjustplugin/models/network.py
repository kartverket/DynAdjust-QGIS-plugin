from dataclasses import dataclass


@dataclass(frozen=True)
class StationRecord:
    name: str
    constraints: str
    coordinate_type: str
    coordinate_name: str
    x_axis: str
    y_axis: str
    height: str
    hemisphere_zone: str
    description: str
    point_x: float
    point_y: float


@dataclass(frozen=True)
class MeasurementRecord:
    type_code: str
    from_station: str
    to_station: str
    attributes: dict[str, str]


@dataclass(frozen=True)
class PointClusterRecord:
    station: str
    attributes: dict[str, str]


@dataclass(frozen=True)
class NetworkData:
    stations: tuple[StationRecord, ...]
    measurements: tuple[MeasurementRecord, ...]
    skipped_measurements: int = 0
    point_clusters: tuple[PointClusterRecord, ...] = ()
