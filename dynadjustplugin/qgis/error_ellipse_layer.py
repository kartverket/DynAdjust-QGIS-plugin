from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

from dynadjustplugin.models.error_ellipse import (
    ellipse_outline,
    horizontal_ellipse,
)
from dynadjustplugin.models.network import PointClusterRecord, StationRecord
from dynadjustplugin.qgis.layer_factory import (
    create_double_field,
    create_memory_layer,
    create_string_field,
)

_COVARIANCE_KEYS = (
    "sigmaxx",
    "sigmaxy",
    "sigmaxz",
    "sigmayy",
    "sigmayz",
    "sigmazz",
)


class ErrorEllipseLayerFactory:
    @staticmethod
    def create(
        point_clusters: tuple[PointClusterRecord, ...],
        stations_by_name: dict[str, StationRecord],
        name: str,
        crs,
        k: float,
        scale: float,
    ):
        features = []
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
            ring = ellipse_outline(station.point_y, station.point_x, ellipse, scale)
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPolygonXY(
                    [[QgsPointXY(lon, lat) for lon, lat in ring]]
                )
            )
            feature.setAttributes(
                [
                    cluster.station,
                    ellipse.semi_major,
                    ellipse.semi_minor,
                    ellipse.azimuth_deg,
                    k,
                    scale,
                ]
            )
            features.append(feature)

        return create_memory_layer(
            "Polygon",
            name,
            crs,
            [
                create_string_field("name"),
                create_double_field("semi_major_m"),
                create_double_field("semi_minor_m"),
                create_double_field("azimuth_deg"),
                create_double_field("k"),
                create_double_field("scale"),
            ],
            features,
        )
