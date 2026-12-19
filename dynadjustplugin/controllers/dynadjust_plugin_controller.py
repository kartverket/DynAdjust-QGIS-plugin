"""Coordinate plugin use cases for the Qt views."""

from pathlib import Path
from typing import Callable

from qgis.core import QgsProject, QgsVectorLayer

from dynadjustplugin.models import DnaProject
from dynadjustplugin.services.dnaproj_conversion_service import (
    DnaProjectConversionService,
)
from dynadjustplugin.services.dynadjust_import_service import (
    add_adjustment_result_layers,
    add_stn_msr_layers,
    commit_layer_edits,
    refresh_adjustment_outlier_layers,
    run_dynadjust_adjustment,
    run_dynadjust_import,
    update_stations_from_adjustment,
    write_adjustment_results,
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

    def add_adjustment_result_layers(
        self,
        project_file: str | Path,
    ) -> tuple[list[QgsVectorLayer], int]:
        return add_adjustment_result_layers(project_file, self._project)

    def run_station_measurement_import(
        self,
        station_file: str | Path,
        measurement_file: str | Path,
        reference_frame: str,
        network_name: str,
        geoid_file: str | Path | None = None,
    ) -> Path:
        return run_dynadjust_import(
            station_file,
            measurement_file,
            reference_frame,
            network_name,
            geoid_file,
        )

    def commit_layer_edits(self, project_file: str | Path) -> int:
        return commit_layer_edits(project_file, self._project)

    def run_dynadjust_adjustment(self, project_file: str | Path) -> Path:
        return run_dynadjust_adjustment(project_file)

    def write_adjustment_results(self, project_file: str | Path) -> Path:
        return write_adjustment_results(project_file)

    def refresh_adjustment_outlier_layers(
        self, project_file: str | Path
    ) -> bool:
        return refresh_adjustment_outlier_layers(project_file, self._project)

    def update_stations_from_adjustment(self, project_file: str | Path) -> bool:
        return update_stations_from_adjustment(project_file, self._project)

    def load_project_settings(self, xml_file: str | Path) -> DnaProject:
        return self._settings_service.load(xml_file)

    def save_project_settings(
        self,
        project: DnaProject,
        xml_file: str | Path,
        values: dict[int, str | bool],
    ) -> None:
        self._settings_service.save(project, xml_file, values)
        xml_path = Path(xml_file)
        # The XML records the .dnaproj it was converted from; fall back to
        # the "<name>.project.xml" naming convention.
        candidates = []
        if project.source:
            candidates.append(xml_path.with_name(Path(project.source).name))
        if xml_path.name.lower().endswith(".project.xml"):
            candidates.append(
                xml_path.with_name(xml_path.name[: -len(".project.xml")] + ".dnaproj")
            )
        dnaproj = next((path for path in candidates if path.is_file()), None)
        if dnaproj is not None:
            try:
                DnaProjectConversionService().apply_xml_settings(dnaproj, xml_path)
            except (OSError, ValueError) as error:
                raise ProjectSettingsSaveError(
                    "Unable to update {}: {}".format(dnaproj, error)
                ) from error


__all__ = [
    "DynAdjustPluginController",
    "InvalidProjectSettingsError",
    "ProjectSettingsLoadError",
    "ProjectSettingsSaveError",
]
