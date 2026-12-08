from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsEditorWidgetSetup,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
)

from dynadjustplugin.models.enums import CoordinateType, StationConstraint
from dynadjustplugin.models.network import StationRecord
from dynadjustplugin.qgis.layer_factory import (
    create_memory_layer,
    create_string_field,
    load_symbology,
)


class StationLayerFactory:
    @staticmethod
    def create(
        stations: tuple[StationRecord, ...],
        name: str,
        crs,
    ):
        fields = [
            create_string_field("name"),
            create_string_field("constraints"),
            create_string_field("type"),
            create_string_field("coord_name"),
            create_string_field("x_axis"),
            create_string_field("y_axis"),
            create_string_field("height"),
            create_string_field("hemisphere_zone"),
            create_string_field("description"),
        ]
        features = []
        for station in stations:
            feature = QgsFeature()
            feature.setGeometry(
                QgsGeometry.fromPointXY(QgsPointXY(station.point_x, station.point_y))
            )
            feature.setAttributes(
                [
                    station.name,
                    _station_constraint_value(station.constraints),
                    station.coordinate_type,
                    station.coordinate_name,
                    station.x_axis,
                    station.y_axis,
                    station.height,
                    station.hemisphere_zone,
                    station.description,
                ]
            )
            features.append(feature)

        layer = create_memory_layer("Point", name, crs, fields, features)
        load_symbology(layer, "station_points.qml")
        _set_station_constraint_labels(layer)
        _set_editor_widgets(layer)
        return layer


def _station_constraint_value(value: str) -> str:
    try:
        return StationConstraint(value.upper()).value
    except ValueError:
        return value


def _set_station_constraint_labels(layer) -> None:
    renderer = layer.renderer()
    if not isinstance(renderer, QgsCategorizedSymbolRenderer):
        raise RuntimeError("Station point style must use categorized symbology.")

    for index, category in enumerate(renderer.categories()):
        try:
            constraint = StationConstraint(category.value())
        except ValueError:
            continue
        if not renderer.updateCategoryLabel(index, constraint.description):
            raise RuntimeError(
                "Unable to set the label for station constraint {!r}.".format(
                    constraint.value
                )
            )


def _set_editor_widgets(layer) -> None:
    constraints_index = layer.fields().indexFromName("constraints")
    layer.setEditorWidgetSetup(
        constraints_index,
        QgsEditorWidgetSetup(
            "ValueMap",
            {
                "map": {
                    constraint.description: constraint.value
                    for constraint in StationConstraint
                }
            },
        ),
    )
    coordinate_type_index = layer.fields().indexFromName("type")
    layer.setEditorWidgetSetup(
        coordinate_type_index,
        QgsEditorWidgetSetup(
            "ValueMap",
            {
                "map": {
                    coordinate_type.description: coordinate_type.value
                    for coordinate_type in CoordinateType
                }
            },
        ),
    )
