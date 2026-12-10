import math

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsLineSymbol,
    QgsPointXY,
    QgsSingleSymbolRenderer,
)

from dynadjustplugin.models.height_error import HeightErrorSet
from dynadjustplugin.qgis.layer_factory import (
    create_double_field,
    create_memory_layer,
    create_string_field,
)

_EARTH_RADIUS_M = 6371000.0


class HeightErrorLayerFactory:
    @staticmethod
    def create(error_set: HeightErrorSet, name: str, crs, scale: float):
        """Vertical lines through each station, +/- the scaled height error."""
        features = []
        for record in error_set.errors:
            half_length = math.degrees(
                record.height_error * scale / _EARTH_RADIUS_M
            )
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPolylineXY(
                    [
                        QgsPointXY(record.longitude, record.latitude - half_length),
                        QgsPointXY(record.longitude, record.latitude + half_length),
                    ]
                )
            )
            feature.setAttributes(
                [record.station, record.height_error, error_set.k, scale]
            )
            features.append(feature)

        layer = create_memory_layer(
            "LineString",
            name,
            crs,
            [
                create_string_field("name"),
                create_double_field("height_error_m"),
                create_double_field("k"),
                create_double_field("scale"),
            ],
            features,
        )
        layer.setRenderer(
            QgsSingleSymbolRenderer(
                QgsLineSymbol.createSimple(
                    {"line_color": "green", "line_width": "0.6", "capstyle": "flat"}
                )
            )
        )
        return layer
