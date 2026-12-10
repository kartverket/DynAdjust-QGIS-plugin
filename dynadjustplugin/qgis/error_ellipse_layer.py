from qgis.core import (
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsPointXY,
    QgsSingleSymbolRenderer,
)

from dynadjustplugin.models.error_ellipse import (
    ErrorEllipse,
    ErrorEllipseSet,
    ellipse_outline,
)
from dynadjustplugin.qgis.layer_factory import (
    create_double_field,
    create_memory_layer,
    create_string_field,
)


class ErrorEllipseLayerFactory:
    @staticmethod
    def create(ellipse_set: ErrorEllipseSet, name: str, crs, scale: float):
        features = []
        for record in ellipse_set.ellipses:
            ring = ellipse_outline(
                record.latitude,
                record.longitude,
                ErrorEllipse(
                    record.semi_major, record.semi_minor, record.azimuth_deg
                ),
                scale,
            )
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPolygonXY(
                    [[QgsPointXY(lon, lat) for lon, lat in ring]]
                )
            )
            feature.setAttributes(
                [
                    record.station,
                    record.semi_major,
                    record.semi_minor,
                    record.azimuth_deg,
                    ellipse_set.k,
                    scale,
                ]
            )
            features.append(feature)

        layer = create_memory_layer(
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
        layer.setRenderer(
            QgsSingleSymbolRenderer(
                QgsFillSymbol.createSimple(
                    {"style": "no", "outline_color": "red", "outline_width": "0.4"}
                )
            )
        )
        return layer
