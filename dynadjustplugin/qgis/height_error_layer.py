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
# half width of the end caps relative to the half length of the line
_CAP_RATIO = 0.25


class HeightErrorLayerFactory:
    @staticmethod
    def create(error_set: HeightErrorSet, name: str, crs, scale: float):
        """Vertical lines through each station, +/- the scaled height error.

        Short horizontal caps mark the top and bottom of each line.
        """
        features = []
        for record in error_set.errors:
            half_length = math.degrees(
                record.height_error * scale / _EARTH_RADIUS_M
            )
            cap_half_width = (
                half_length * _CAP_RATIO
                / max(math.cos(math.radians(record.latitude)), 1e-9)
            )
            lon, lat = record.longitude, record.latitude
            bottom, top = lat - half_length, lat + half_length
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromMultiPolylineXY(
                    [
                        [QgsPointXY(lon, bottom), QgsPointXY(lon, top)],
                        [
                            QgsPointXY(lon - cap_half_width, top),
                            QgsPointXY(lon + cap_half_width, top),
                        ],
                        [
                            QgsPointXY(lon - cap_half_width, bottom),
                            QgsPointXY(lon + cap_half_width, bottom),
                        ],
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
