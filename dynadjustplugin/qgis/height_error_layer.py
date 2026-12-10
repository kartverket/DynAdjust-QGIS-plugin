from qgis.core import (
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsPointXY,
    QgsSingleSymbolRenderer,
)

from dynadjustplugin.models.error_ellipse import ErrorEllipse, ellipse_outline
from dynadjustplugin.models.height_error import HeightErrorSet
from dynadjustplugin.qgis.layer_factory import (
    create_double_field,
    create_memory_layer,
    create_string_field,
)


class HeightErrorLayerFactory:
    @staticmethod
    def create(error_set: HeightErrorSet, name: str, crs, scale: float):
        """Circles whose radius is the scaled height error of each station."""
        features = []
        for record in error_set.errors:
            ring = ellipse_outline(
                record.latitude,
                record.longitude,
                ErrorEllipse(record.height_error, record.height_error, 0.0),
                scale,
            )
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPolygonXY(
                    [[QgsPointXY(lon, lat) for lon, lat in ring]]
                )
            )
            feature.setAttributes(
                [record.station, record.height_error, error_set.k, scale]
            )
            features.append(feature)

        layer = create_memory_layer(
            "Polygon",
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
                QgsFillSymbol.createSimple(
                    {
                        "style": "no",
                        "outline_color": "green",
                        "outline_width": "0.4",
                    }
                )
            )
        )
        return layer
