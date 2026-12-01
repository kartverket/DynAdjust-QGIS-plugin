"""Import DynAdjust station and measurement XML into a QGIS project."""

import xml.etree.ElementTree as ET
from pathlib import Path

from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)


def _resolve_stn_msr_file(project_xml_file: str | Path) -> Path:
    project_xml_file = Path(project_xml_file)
    root = ET.parse(project_xml_file).getroot()
    values = [
        (setting.text or "").strip().strip("\"'")
        for setting in root.findall(".//Setting")
        if (setting.get("name") or "").lower() == "stn-msr-file"
    ]
    if not values or not values[0]:
        raise ValueError("The project XML has no stn-msr-file setting.")
    if len(set(values)) > 1:
        raise ValueError("The project XML has conflicting stn-msr-file settings.")

    stn_msr_file = Path(values[0])
    if not stn_msr_file.is_absolute():
        stn_msr_file = project_xml_file.parent / stn_msr_file
    if not stn_msr_file.is_file():
        raise FileNotFoundError(
            "Station and measurement XML file not found: {}".format(stn_msr_file)
        )
    return stn_msr_file


def add_stn_msr_layers(
    project_xml_file: str | Path, project: QgsProject
) -> tuple[list[QgsVectorLayer], int]:
    """Add station-point and measurement-line layers from a project setting."""
    stn_msr_file = _resolve_stn_msr_file(project_xml_file)
    root = ET.parse(stn_msr_file).getroot()
    crs = project.crs()
    if not crs.isValid():
        raise ValueError("The current QGIS project has no valid CRS.")

    station_coords = {}
    station_features = []
    for station in root.findall(".//StationCoord"):
        name = (station.findtext("Name") or "").strip()
        x_text = (station.findtext("XAxis") or "").strip()
        y_text = (station.findtext("YAxis") or "").strip()
        if not name or not x_text or not y_text:
            raise ValueError("A StationCoord element is missing its name or coordinates.")
        try:
            x, y = float(x_text), float(y_text)
        except ValueError as error:
            raise ValueError(
                "Station {!r} has invalid coordinates.".format(name)
            ) from error

        station_coords[name] = (x, y)
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        feature.setAttributes([name])
        station_features.append(feature)

    measurement_features = []
    skipped_measurements = 0
    for measurement in root.findall(".//DnaMeasurement"):
        from_station = (measurement.findtext("First") or "").strip()
        to_station = (measurement.findtext("Second") or "").strip()
        if (
            from_station not in station_coords
            or to_station not in station_coords
        ):
            skipped_measurements += 1
            continue

        feature = QgsFeature()
        feature.setGeometry(
            QgsGeometry.fromPolylineXY(
                [
                    QgsPointXY(*station_coords[from_station]),
                    QgsPointXY(*station_coords[to_station]),
                ]
            )
        )
        feature.setAttributes(
            [
                from_station,
                to_station,
                (measurement.findtext("Type") or "").strip(),
            ]
        )
        measurement_features.append(feature)

    layers = []
    if station_features:
        station_layer = _create_memory_layer(
            "Point",
            "Stations ({})".format(stn_msr_file.stem),
            crs,
            [QgsField("name", QVariant.String)],
            station_features,
        )
        layers.append(station_layer)

    if measurement_features:
        measurement_layer = _create_memory_layer(
            "LineString",
            "Measurements ({})".format(stn_msr_file.stem),
            crs,
            [
                QgsField("from_stn", QVariant.String),
                QgsField("to_stn", QVariant.String),
                QgsField("type", QVariant.String),
            ],
            measurement_features,
        )
        layers.append(measurement_layer)

    if not layers:
        raise ValueError(
            "The station and measurement XML contains no usable station "
            "coordinates or measurements."
        )

    for layer in layers:
        project.addMapLayer(layer)
    return layers, skipped_measurements


def _create_memory_layer(
    geometry_type: str,
    name: str,
    crs,
    fields: list[QgsField],
    features: list[QgsFeature],
) -> QgsVectorLayer:
    layer = QgsVectorLayer(geometry_type, name, "memory")
    if not layer.isValid():
        raise RuntimeError("Unable to create QGIS layer: {}".format(name))
    layer.setCrs(crs)

    provider = layer.dataProvider()
    provider.addAttributes(fields)
    layer.updateFields()
    success, _ = provider.addFeatures(features)
    if not success:
        raise RuntimeError("Unable to populate QGIS layer: {}".format(name))
    layer.updateExtents()
    return layer