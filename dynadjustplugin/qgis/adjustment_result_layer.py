from qgis.core import QgsFeature, QgsGeometry, QgsPointXY
from qgis.PyQt.QtGui import QColor

from dynadjustplugin.models.adjustment_results import AdjustmentResults
from dynadjustplugin.models.coordinate_format import packed_dms_to_decimal_degrees
from dynadjustplugin.qgis.layer_factory import (
    create_double_field,
    create_memory_layer,
    create_string_field,
    load_symbology,
)


class AdjustmentResultLayerFactory:
    @staticmethod
    def create_coordinates(results: AdjustmentResults, name: str, crs):
        features = []
        for record in results.coordinates:
            # The listing stores latitude/longitude as packed DD.MMSSsssss.
            latitude = float(packed_dms_to_decimal_degrees(str(record.latitude)))
            longitude = float(packed_dms_to_decimal_degrees(str(record.longitude)))
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPointXY(QgsPointXY(longitude, latitude))
            )
            feature.setAttributes(
                [
                    record.station,
                    record.constraint,
                    latitude,
                    longitude,
                    record.h_ortho,
                    record.h_ellipsoid,
                    record.sd_e,
                    record.sd_n,
                    record.sd_up,
                ]
            )
            features.append(feature)

        layer = create_memory_layer(
            "Point",
            name,
            crs,
            [
                create_string_field("station"),
                create_string_field("constraint"),
                create_double_field("latitude"),
                create_double_field("longitude"),
                create_double_field("h_ortho"),
                create_double_field("h_ellipsoid"),
                create_double_field("sd_e"),
                create_double_field("sd_n"),
                create_double_field("sd_up"),
            ],
            features,
        )
        load_symbology(layer, "adjusted_coordinates.qml")
        return layer

    @staticmethod
    def create_measurements(
        results: AdjustmentResults,
        name: str,
        crs,
        outlier_style: bool = False,
    ):
        # The listing stores latitude/longitude as packed DD.MMSSsssss.
        points = {
            record.station: QgsPointXY(
                float(packed_dms_to_decimal_degrees(str(record.longitude))),
                float(packed_dms_to_decimal_degrees(str(record.latitude))),
            )
            for record in results.coordinates
        }
        features = []
        for record in results.measurements:
            # An angle is drawn from its first station to the other two.
            targets = [record.station2]
            if record.station3:
                targets.append(record.station3)
            origin = points.get(record.station1)
            lines = [
                [origin, points[target]]
                for target in targets
                if origin is not None and target in points
            ]
            if not lines and record.type not in {"P", "Q", "R"}:
                continue
            feature = QgsFeature()
            if lines:
                feature.setGeometry(QgsGeometry.fromMultiPolylineXY(lines))
            feature.setAttributes(
                [
                    record.type,
                    record.station1,
                    record.station2,
                    record.station3,
                    record.component,
                    record.measured,
                    record.adjusted,
                    record.correction,
                    record.measured_sd,
                    record.adjusted_sd,
                    record.correction_sd,
                    record.n_stat,
                    record.pelzer_reliability,
                    "yes" if record.outlier else "no",
                ]
            )
            features.append(feature)

        layer = create_memory_layer(
            "MultiLineString",
            name,
            crs,
            [
                create_string_field("type"),
                create_string_field("station1"),
                create_string_field("station2"),
                create_string_field("station3"),
                create_string_field("component"),
                create_string_field("measured"),
                create_string_field("adjusted"),
                create_double_field("correction"),
                create_double_field("measured_sd"),
                create_double_field("adjusted_sd"),
                create_double_field("correction_sd"),
                create_double_field("n_stat"),
                create_double_field("pelzer_rel"),
                create_string_field("outlier"),
            ],
            features,
        )
        if outlier_style:
            load_symbology(layer, "measurements.qml")
            renderer = layer.renderer()
            for symbol in renderer.symbols():
                symbol.setColor(QColor(220, 0, 0))
                symbol.setWidth(0.8)
        else:
            load_symbology(layer, "adjusted_measurements.qml")
        return layer
