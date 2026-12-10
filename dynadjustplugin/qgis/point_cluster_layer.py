from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

from dynadjustplugin.models.network import PointClusterRecord, StationRecord
from dynadjustplugin.qgis.layer_factory import (
    create_memory_layer,
    create_string_field,
)


class PointClusterLayerFactory:
    @staticmethod
    def create(
        point_clusters: tuple[PointClusterRecord, ...],
        stations_by_name: dict[str, StationRecord],
        name: str,
        crs,
    ):
        located_clusters = [
            (stations_by_name[cluster.station], cluster)
            for cluster in point_clusters
            if cluster.station in stations_by_name
        ]
        attribute_names = ["name"]
        for _, cluster in located_clusters:
            for attribute_name in cluster.attributes:
                if attribute_name not in attribute_names:
                    attribute_names.append(attribute_name)

        features = []
        for station, cluster in located_clusters:
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPointXY(QgsPointXY(station.point_x, station.point_y))
            )
            attributes = dict(cluster.attributes)
            attributes["name"] = cluster.station
            feature.setAttributes(
                [attributes.get(attribute_name, "") for attribute_name in attribute_names]
            )
            features.append(feature)

        return create_memory_layer(
            "Point",
            name,
            crs,
            [create_string_field(attribute_name) for attribute_name in attribute_names],
            features,
        )
