"""Coordinate XML reading, QGIS layer creation, and edit synchronization."""

from pathlib import Path

from qgis.core import QgsProject, QgsVectorLayer

from dynadjustplugin.qgis.measurement_layer import MeasurementLayerFactory
from dynadjustplugin.qgis.station_layer import StationLayerFactory
from dynadjustplugin.qgis.station_xml_sync import (
    ErrorHandler,
    connect_station_xml_sync,
)
from dynadjustplugin.services.dynadjust_xml_service import DynAdjustXmlService


def add_stn_msr_layers(
    project_xml_file: str | Path,
    project: QgsProject,
    error_handler: ErrorHandler | None = None,
) -> tuple[list[QgsVectorLayer], int]:
    measurement_path, network = DynAdjustXmlService().load_project_network(
        project_xml_file
    )
    crs = project.crs()
    if not crs.isValid():
        raise ValueError("The current QGIS project has no valid CRS.")

    stations_by_name = {station.name: station for station in network.stations}
    station_layer = None
    if network.stations:
        station_layer = StationLayerFactory.create(
            network.stations,
            "Stations ({})".format(measurement_path.stem),
            crs,
        )

    measurement_layers = []
    if network.measurements:
        if station_layer is None:
            raise ValueError(
                "Measurements cannot be imported without station coordinates."
            )
        measurement_layers = MeasurementLayerFactory.create_all(
            network,
            stations_by_name,
            station_layer,
            crs,
            measurement_path.stem,
        )

    layers = []
    if station_layer is not None:
        layers.append(station_layer)
    layers.extend(measurement_layers)
    if not layers:
        raise ValueError(
            "The station and measurement XML contains no usable station "
            "coordinates or measurements."
        )

    if station_layer is not None:
        connect_station_xml_sync(
            station_layer,
            measurement_path,
            measurement_layers,
            error_handler,
        )

    for layer in layers:
        if not layer.startEditing():
            raise RuntimeError(
                "Unable to enable editing for layer {!r}.".format(layer.name())
            )
        project.addMapLayer(layer)

    return layers, network.skipped_measurements
