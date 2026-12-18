import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from qgis.core import (
    NULL,
    Qgis,
    QgsGeometry,
    QgsMessageLog,
    QgsPointXY,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QFileSystemWatcher, QTimer

from dynadjustplugin.models.coordinate_format import (
    decimal_degrees_to_packed_dms,
    packed_dms_to_decimal_degrees,
)

ErrorHandler = Callable[[str, str], None]

# layer field -> path of the XML element below DnaStation
_STATION_FIELD_PATHS = {
    "constraints": "Constraints",
    "type": "Type",
    "description": "Description",
    "coord_name": "StationCoord/Name",
    "x_axis": "StationCoord/XAxis",
    "y_axis": "StationCoord/YAxis",
    "height": "StationCoord/Height",
    "hemisphere_zone": "StationCoord/HemisphereZone",
}


def _attribute_text(value) -> str:
    if value is None or value == NULL:
        return ""
    return str(value).strip()


def _set_station_text(station: ET.Element, path: str, text: str) -> None:
    element = station.find(path)
    if element is None:
        if not text:
            return
        parent = station
        parts = path.split("/")
        for part in parts[:-1]:
            parent = parent.find(part)
            if parent is None:
                raise ValueError("Station XML has no <{}> element.".format(part))
        element = ET.SubElement(parent, parts[-1])
    element.text = text


def connect_station_xml_sync(
    layer: QgsVectorLayer,
    xml_path: Path,
    measurement_layers: list[QgsVectorLayer],
    error_handler: ErrorHandler | None = None,
) -> None:
    station_names_by_feature = {
        feature.id(): feature["name"] for feature in layer.getFeatures()
    }
    feature_ids_by_station = {
        station_name: feature_id
        for feature_id, station_name in station_names_by_feature.items()
    }
    x_axis_index = layer.fields().indexFromName("x_axis")
    y_axis_index = layer.fields().indexFromName("y_axis")
    sync_state = {"updating_attributes": False, "loading_xml": False}

    def report_error(title: str, error: Exception | str) -> None:
        message = str(error)
        if error_handler is not None:
            error_handler(title, message)
        else:
            QgsMessageLog.logMessage(
                "{}: {}".format(title, message),
                "DynAdjust",
                Qgis.Critical,
            )

    def update_xml(_layer_id, geometries):
        try:
            latest_tree = _parse_xml(xml_path)
            latest_stations = {
                _station_name(station): station
                for station in latest_tree.findall(".//DnaStation")
            }
            changed_station_names = set()
            for feature_id, geometry in geometries.items():
                station_name = station_names_by_feature.get(feature_id)
                station = latest_stations.get(station_name)
                if station_name is None or station is None:
                    raise ValueError(
                        "Could not match an edited station to its XML record."
                    )
                if geometry.isEmpty():
                    raise ValueError("A station was moved to an empty geometry.")

                point = geometry.asPoint()
                x_axis = repr(point.y())
                y_axis = repr(point.x())
                if (station.findtext("Type") or "").strip().casefold() == "llh":
                    x_axis = decimal_degrees_to_packed_dms(x_axis)
                    y_axis = decimal_degrees_to_packed_dms(y_axis)

                coordinates = station.find("StationCoord")
                if coordinates is None:
                    raise ValueError(
                        "Station {!r} has no StationCoord element.".format(
                            station_name
                        )
                    )
                x_axis_element = coordinates.find("XAxis")
                y_axis_element = coordinates.find("YAxis")
                if x_axis_element is None or y_axis_element is None:
                    raise ValueError(
                        "Station {!r} has incomplete XML coordinates.".format(
                            station_name
                        )
                    )
                x_axis_element.text = x_axis
                y_axis_element.text = y_axis
                changed_station_names.add(station_name)

            if not changed_station_names:
                return

            _write_xml_atomically(latest_tree, xml_path)
            _refresh_measurement_geometries(
                layer,
                measurement_layers,
                changed_station_names,
            )
        except (ET.ParseError, OSError, RuntimeError, ValueError) as error:
            report_error("Unable to update station XML", error)

    def update_attributes_xml(_layer_id, changed_values):
        changes = {}
        for feature_id, values in changed_values.items():
            station_name = station_names_by_feature.get(feature_id)
            field_values = {
                layer.fields().at(index).name(): _attribute_text(value)
                for index, value in values.items()
            }
            field_values = {
                name: text
                for name, text in field_values.items()
                if name in _STATION_FIELD_PATHS
            }
            if station_name is not None and field_values:
                changes[station_name] = field_values
        if not changes:
            return
        try:
            latest_tree = _parse_xml(xml_path)
            stations = {
                _station_name(station): station
                for station in latest_tree.findall(".//DnaStation")
            }
            for station_name, field_values in changes.items():
                station = stations.get(station_name)
                if station is None:
                    raise ValueError(
                        "Station {!r} was not found in the XML file.".format(
                            station_name
                        )
                    )
                for field_name, text in field_values.items():
                    if field_name not in {"x_axis", "y_axis"}:
                        _set_station_text(
                            station,
                            _STATION_FIELD_PATHS[field_name],
                            text,
                        )

                if "type" in field_values:
                    feature = layer.getFeature(feature_ids_by_station[station_name])
                    for axis in ("x_axis", "y_axis"):
                        field_values.setdefault(axis, _attribute_text(feature[axis]))

                coordinate_type = (
                    (station.findtext("Type") or "").strip().casefold()
                )
                for field_name in ("x_axis", "y_axis"):
                    text = field_values.get(field_name)
                    if text is None:
                        continue
                    if coordinate_type == "llh":
                        text = decimal_degrees_to_packed_dms(text)
                    _set_station_text(station, _STATION_FIELD_PATHS[field_name], text)
            _write_xml_atomically(latest_tree, xml_path)
        except (ET.ParseError, OSError, ValueError) as error:
            report_error("Unable to update station XML", error)

    def update_geometry_from_attributes(feature_id, field_index, _value):
        if (
            field_index not in (x_axis_index, y_axis_index)
            or sync_state["updating_attributes"]
            or sync_state["loading_xml"]
        ):
            return
        feature = layer.getFeature(feature_id)
        if not feature.isValid():
            return
        try:
            x_axis = float(feature["x_axis"])
            y_axis = float(feature["y_axis"])
        except (TypeError, ValueError) as error:
            report_error(
                "Invalid station coordinates",
                "Station {!r} has invalid coordinates: {}".format(
                    feature["name"], error
                ),
            )
            return

        geometry = QgsGeometry.fromPointXY(QgsPointXY(y_axis, x_axis))
        if feature.geometry().asPoint() == geometry.asPoint():
            return
        if not layer.changeGeometry(feature_id, geometry):
            report_error(
                "Unable to update station geometry",
                "The coordinate attributes changed, but the station geometry "
                "could not be updated.",
            )

    def update_measurements_for_geometry(feature_id, geometry):
        if sync_state["loading_xml"]:
            return
        station_name = station_names_by_feature.get(feature_id)
        if station_name is None:
            return
        try:
            point = geometry.asPoint()
            x_axis = repr(point.y())
            y_axis = repr(point.x())
            feature = layer.getFeature(feature_id)
            sync_state["updating_attributes"] = True
            try:
                if feature["x_axis"] != x_axis:
                    layer.changeAttributeValue(
                        feature_id,
                        x_axis_index,
                        x_axis,
                    )
                if feature["y_axis"] != y_axis:
                    layer.changeAttributeValue(
                        feature_id,
                        y_axis_index,
                        y_axis,
                    )
            finally:
                sync_state["updating_attributes"] = False
            _refresh_measurement_geometries(
                layer,
                measurement_layers,
                {station_name},
            )
        except RuntimeError as error:
            report_error("Unable to update measurement geometries", error)

    def reload_from_xml():
        if layer.isEditable() and layer.isModified():
            return

        try:
            updated_tree = _parse_xml(xml_path)
            updated_stations = {
                _station_name(station): station
                for station in updated_tree.findall(".//DnaStation")
            }
            geometry_updates = {}
            attribute_updates = {}
            for feature in layer.getFeatures():
                station_name = feature["name"]
                station = updated_stations.get(station_name)
                if station is None:
                    raise ValueError(
                        "Station {!r} is missing from the updated XML.".format(
                            station_name
                        )
                    )
                coordinates = station.find("StationCoord")
                if coordinates is None:
                    raise ValueError(
                        "Station {!r} has no StationCoord element.".format(
                            station_name
                        )
                    )
                x_axis = (coordinates.findtext("XAxis") or "").strip()
                y_axis = (coordinates.findtext("YAxis") or "").strip()
                if not x_axis or not y_axis:
                    raise ValueError(
                        "Station {!r} has incomplete coordinates.".format(station_name)
                    )
                try:
                    if (station.findtext("Type") or "").strip().casefold() == "llh":
                        x_axis = packed_dms_to_decimal_degrees(x_axis)
                        y_axis = packed_dms_to_decimal_degrees(y_axis)
                    x, y = float(x_axis), float(y_axis)
                except ValueError as error:
                    raise ValueError(
                        "Station {!r} has invalid coordinates.".format(station_name)
                    ) from error

                geometry = QgsGeometry.fromPointXY(QgsPointXY(y, x))
                if feature.geometry().asPoint() != geometry.asPoint():
                    geometry_updates[feature.id()] = geometry
                changed_attributes = {}
                if feature["x_axis"] != x_axis:
                    changed_attributes[x_axis_index] = x_axis
                if feature["y_axis"] != y_axis:
                    changed_attributes[y_axis_index] = y_axis
                if changed_attributes:
                    attribute_updates[feature.id()] = changed_attributes

            sync_state["loading_xml"] = True
            try:
                if layer.isEditable():
                    for feature_id, geometry in geometry_updates.items():
                        if not layer.changeGeometry(feature_id, geometry):
                            raise RuntimeError(
                                "Station geometries could not be refreshed from XML."
                            )
                    for feature_id, values in attribute_updates.items():
                        for field_index, value in values.items():
                            if not layer.changeAttributeValue(
                                feature_id,
                                field_index,
                                value,
                            ):
                                raise RuntimeError(
                                    "Station coordinate attributes could not "
                                    "be refreshed from XML."
                                )
                else:
                    provider = layer.dataProvider()
                    if geometry_updates and not provider.changeGeometryValues(
                        geometry_updates
                    ):
                        raise RuntimeError(
                            "Station geometries could not be refreshed from XML."
                        )
                    if attribute_updates and not provider.changeAttributeValues(
                        attribute_updates
                    ):
                        raise RuntimeError(
                            "Station coordinate attributes could not be "
                            "refreshed from XML."
                        )
            finally:
                sync_state["loading_xml"] = False

            layer.updateExtents()
            layer.triggerRepaint()
            _refresh_measurement_geometries(layer, measurement_layers)
        except (ET.ParseError, OSError, RuntimeError, ValueError) as error:
            report_error(
                "Unable to refresh coordinates from station XML",
                error,
            )
        finally:
            if str(xml_path) not in watcher.files() and xml_path.is_file():
                watcher.addPath(str(xml_path))

    def refresh_measurements_after_rollback():
        try:
            _refresh_measurement_geometries(layer, measurement_layers)
        except RuntimeError as error:
            report_error("Unable to refresh measurement geometries", error)

    watcher = QFileSystemWatcher(layer)
    watcher.addPath(str(xml_path))
    watcher.addPath(str(xml_path.parent))
    reload_timer = QTimer(watcher)
    reload_timer.setSingleShot(True)
    reload_timer.setInterval(150)
    reload_timer.timeout.connect(reload_from_xml)
    watcher.fileChanged.connect(lambda _path: reload_timer.start())
    watcher.directoryChanged.connect(lambda _path: reload_timer.start())

    layer.committedGeometriesChanges.connect(update_xml)
    layer.committedAttributeValuesChanges.connect(update_attributes_xml)
    layer.attributeValueChanged.connect(update_geometry_from_attributes)
    layer.geometryChanged.connect(update_measurements_for_geometry)
    layer.afterRollBack.connect(refresh_measurements_after_rollback)
    layer.editingStopped.connect(lambda: reload_timer.start())


def _refresh_measurement_geometries(
    station_layer: QgsVectorLayer,
    measurement_layers: list[QgsVectorLayer],
    changed_station_names: set[str] | None = None,
) -> None:
    station_positions = {
        feature["name"]: feature.geometry().asPoint()
        for feature in station_layer.getFeatures()
    }
    for measurement_layer in measurement_layers:
        geometry_updates = {}
        for feature in measurement_layer.getFeatures():
            from_station = feature["from_stn"]
            to_station = feature["to_stn"]
            if changed_station_names is not None and (
                from_station not in changed_station_names
                and to_station not in changed_station_names
            ):
                continue

            if measurement_layer.geometryType() == QgsWkbTypes.PointGeometry:
                point = station_positions[from_station]
                if feature.geometry().asPoint() == point:
                    continue
                geometry_updates[feature.id()] = QgsGeometry.fromPointXY(point)
                continue

            points = [
                station_positions[from_station],
                station_positions[to_station],
            ]
            if feature.geometry().asPolyline() == points:
                continue
            geometry_updates[feature.id()] = QgsGeometry.fromPolylineXY(points)

        if geometry_updates:
            if measurement_layer.isEditable():
                for feature_id, geometry in geometry_updates.items():
                    if not measurement_layer.changeGeometry(feature_id, geometry):
                        raise RuntimeError(
                            "Measurement line geometries could not be refreshed."
                        )
            elif not measurement_layer.dataProvider().changeGeometryValues(
                geometry_updates
            ):
                raise RuntimeError(
                    "Measurement line geometries could not be refreshed."
                )
            measurement_layer.updateExtents()
            measurement_layer.triggerRepaint()


def _parse_xml(xml_path: Path) -> ET.ElementTree:
    return ET.parse(
        xml_path,
        parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)),
    )


def _station_name(station: ET.Element) -> str:
    return (
        station.findtext("Name") or station.findtext("StationCoord/Name") or ""
    ).strip()


def _write_xml_atomically(xml_tree: ET.ElementTree, xml_path: Path) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(xml_path.parent),
            prefix=xml_path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            xml_tree.write(
                temporary_file,
                encoding="utf-8",
                xml_declaration=True,
            )
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(str(temporary_path), str(xml_path))
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
