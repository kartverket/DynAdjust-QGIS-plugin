from qgis.core import (
    QgsDefaultValue,
    QgsEditorWidgetSetup,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
)

from dynadjustplugin.models.enums import MeasurementType
from dynadjustplugin.models.network import NetworkData, StationRecord
from dynadjustplugin.qgis.layer_factory import (
    create_memory_layer,
    create_string_field,
    load_symbology,
)


class MeasurementLayerFactory:
    @staticmethod
    def create_all(
        network: NetworkData,
        stations_by_name: dict[str, StationRecord],
        station_layer,
        crs,
        source_name: str,
    ):
        groups = {}
        for measurement in network.measurements:
            group_name = _measurement_group(measurement.type_code)
            groups.setdefault(group_name, []).append(measurement)

        layers = []
        for group_name, measurements in sorted(groups.items()):
            display_name = _measurement_layer_display_name(group_name)
            attribute_names = ["from_stn", "to_stn", "type"]
            for measurement in measurements:
                for attribute_name in measurement.attributes:
                    if attribute_name not in attribute_names:
                        attribute_names.append(attribute_name)

            features = []
            is_point_layer = group_name == "PQR"
            for measurement in measurements:
                start = stations_by_name[measurement.from_station]
                feature = QgsFeature()
                if is_point_layer:
                    feature.setGeometry(
                        QgsGeometry.fromPointXY(
                            QgsPointXY(start.point_x, start.point_y)
                        )
                    )
                else:
                    end = stations_by_name[measurement.to_station]
                    feature.setGeometry(
                        QgsGeometry.fromPolylineXY(
                            [
                                QgsPointXY(start.point_x, start.point_y),
                                QgsPointXY(end.point_x, end.point_y),
                            ]
                        )
                    )
                attributes = dict(measurement.attributes)
                attributes.update(
                    {
                        "from_stn": measurement.from_station,
                        "to_stn": measurement.to_station,
                        "type": measurement.type_code,
                    }
                )
                feature.setAttributes(
                    [attributes.get(name, "") for name in attribute_names]
                )
                features.append(feature)

            layer = create_memory_layer(
                "Point" if is_point_layer else "LineString",
                "Measurements {} ({})".format(display_name, source_name),
                crs,
                [create_string_field(name) for name in attribute_names],
                features,
            )
            load_symbology(
                layer,
                "point_measurements.qml" if is_point_layer else "measurements.qml",
            )
            ignore_index = layer.fields().indexFromName("ignore")
            if ignore_index >= 0:
                layer.setDefaultValueDefinition(
                    ignore_index,
                    QgsDefaultValue("''"),
                )
                layer.setEditorWidgetSetup(
                    ignore_index,
                    QgsEditorWidgetSetup(
                        "ValueMap",
                        {
                            # Empty values may be stored as NULL, so both show as "no".
                            "map": [
                                {"no": ""},
                                {"no": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"},
                                {"yes": "*"},
                            ]
                        },
                    ),
                )
            _set_editor_widgets(layer, station_layer)
            layers.append(layer)
        return layers


def _measurement_group(type_code: str) -> str:
    try:
        measurement_type = MeasurementType(type_code)
    except ValueError:
        return type_code or "UNKNOWN"

    if measurement_type in {
        MeasurementType.GEODETIC_LATITUDE,
        MeasurementType.GEODETIC_LONGITUDE,
        MeasurementType.ELLIPSOID_HEIGHT,
    }:
        return "PQR"

    if measurement_type in {
        MeasurementType.HORIZONTAL_ANGLES,
        MeasurementType.VERTICAL_ANGLE,
        MeasurementType.ZENITH_DISTANCE,
        MeasurementType.DIRECTION_SET,
        MeasurementType.SLOPE_DISTANCE,
    }:
        return "AVSDZ"
    return measurement_type.value


def _measurement_layer_display_name(group_name: str) -> str:
    if group_name == "PQR":
        grouped_types = (
            MeasurementType.GEODETIC_LATITUDE,
            MeasurementType.GEODETIC_LONGITUDE,
            MeasurementType.ELLIPSOID_HEIGHT,
        )
        descriptions = ", ".join(
            measurement_type.description for measurement_type in grouped_types
        )
        return "P/Q/R - {}".format(descriptions)

    if group_name == "AVSDZ":
        grouped_types = (
            MeasurementType.HORIZONTAL_ANGLES,
            MeasurementType.VERTICAL_ANGLE,
            MeasurementType.DIRECTION_SET,
            MeasurementType.SLOPE_DISTANCE,
            MeasurementType.ZENITH_DISTANCE,
        )
        descriptions = ", ".join(
            measurement_type.description for measurement_type in grouped_types
        )
        return "A/V/S/D/Z - {}".format(descriptions)

    try:
        return MeasurementType(group_name).description
    except ValueError:
        return group_name.title()


def _set_editor_widgets(layer, station_layer) -> None:
    measurement_type_index = layer.fields().indexFromName("type")
    layer.setEditorWidgetSetup(
        measurement_type_index,
        QgsEditorWidgetSetup(
            "ValueMap",
            {
                "map": {
                    measurement_type.description: measurement_type.value
                    for measurement_type in MeasurementType
                }
            },
        ),
    )
    station_reference_config = {
        "Layer": station_layer.id(),
        "Key": "name",
        "Value": "name",
        "AllowMulti": False,
        "AllowNull": True,
        "OrderByValue": True,
        "FilterExpression": "",
        "UseCompleter": False,
    }
    for field_name in ("from_stn", "to_stn", "third"):
        field_index = layer.fields().indexFromName(field_name)
        if field_index >= 0:
            layer.setEditorWidgetSetup(
                field_index,
                QgsEditorWidgetSetup(
                    "ValueRelation",
                    station_reference_config,
                ),
            )
