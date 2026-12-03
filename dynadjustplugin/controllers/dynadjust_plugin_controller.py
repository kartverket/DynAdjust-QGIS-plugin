"""Coordinate plugin use cases for the Qt views."""

from pathlib import Path
from typing import Callable

from qgis.core import QgsProject, QgsVectorLayer

from dynadjustplugin.models import DnaProject
from dynadjustplugin.services.dnaproj_conversion_service import (
    DnaProjectConversionService,
)
from dynadjustplugin.services.dynadjust_import_service import (
    add_stn_msr_layers,
    add_stn_msr_layers_from_xml,
    run_dynadjust_import,
)
from dynadjustplugin.services.project_settings_service import (
    InvalidProjectSettingsError,
    ProjectSettingsLoadError,
    ProjectSettingsSaveError,
    ProjectSettingsService,
)


class DynAdjustPluginController:
    def __init__(
        self,
        project: QgsProject | None = None,
        error_handler: Callable[[str, str], None] | None = None,
    ):
        self._project = project if project is not None else QgsProject.instance()
        self._error_handler = error_handler
        self._project_conversion_service = DnaProjectConversionService()
        self._settings_service = ProjectSettingsService()

    def convert_project_file(self, project_file: str | Path) -> Path:
        return self._project_conversion_service.convert(project_file)

    def add_station_measurement_layers(
        self,
        project_xml_file: str | Path,
    ) -> tuple[list[QgsVectorLayer], int]:
        return add_stn_msr_layers(
            project_xml_file,
            self._project,
            self._error_handler,
        )

    def run_station_measurement_import(
        self,
        station_file: str | Path,
        measurement_file: str | Path,
        reference_frame: str,
    ) -> Path:
        return run_dynadjust_import(
            station_file,
            measurement_file,
            reference_frame,
        )

    def add_station_measurement_layers_from_xml(
        self,
        measurement_xml_file: str | Path,
    ) -> tuple[list[QgsVectorLayer], int]:
        return add_stn_msr_layers_from_xml(
            measurement_xml_file,
            self._project,
            self._error_handler,
        )

    def load_project_settings(self, xml_file: str | Path) -> DnaProject:
        return self._settings_service.load(xml_file)

    def save_project_settings(
        self,
        project: DnaProject,
        xml_file: str | Path,
        values: dict[int, str | bool],
    ) -> None:
        self._settings_service.save(project, xml_file, values)


__all__ = [
    "DynAdjustPluginController",
    "InvalidProjectSettingsError",
    "ProjectSettingsLoadError",
    "ProjectSettingsSaveError",
]
