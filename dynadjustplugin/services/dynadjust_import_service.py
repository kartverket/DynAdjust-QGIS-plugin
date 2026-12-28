"""Run DynAdjust commands, load network XML, and create QGIS layers."""

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from qgis.core import QgsProject, QgsVectorLayer

from dynadjustplugin.models.network import NetworkData
from dynadjustplugin.qgis.measurement_layer import MeasurementLayerFactory
from dynadjustplugin.qgis.point_cluster_layer import PointClusterLayerFactory
from dynadjustplugin.qgis.error_ellipse_layer import ErrorEllipseLayerFactory
from dynadjustplugin.qgis.height_error_layer import HeightErrorLayerFactory
from dynadjustplugin.models.adjustment_results import (
    AdjustmentResults,
    parse_adjustment_listing,
)
from dynadjustplugin.qgis.adjustment_result_layer import (
    AdjustmentResultLayerFactory,
)
from dynadjustplugin.models.error_ellipse import compute_error_ellipses
from dynadjustplugin.models.height_error import compute_height_errors

ELLIPSE_SCALE = 10000.0
HEIGHT_ERROR_SCALE = 10000.0
DEFAULT_CONFIDENCE_PERCENT = 95.0
from dynadjustplugin.qgis.station_layer import StationLayerFactory
from dynadjustplugin.qgis.measurement_xml_sync import (
    connect_measurement_xml_sync,
)
from dynadjustplugin.qgis.station_xml_sync import (
    ErrorHandler,
    connect_station_xml_sync,
)
from dynadjustplugin.services.dynadjust_xml_service import DynAdjustXmlService
from dynadjustplugin.services.a_priori_scaling import scale_network, scale_results


def add_stn_msr_layers(
    project_xml_file: str | Path,
    project: QgsProject,
    error_handler: ErrorHandler | None = None,
) -> tuple[list[QgsVectorLayer], int]:
    measurement_path, network = DynAdjustXmlService().load_project_network(
        project_xml_file
    )
    return _add_network_layers(
        measurement_path,
        network,
        project,
        error_handler,
    )


def read_confidence_interval(project_file: str | Path) -> float:
    """Return the project's ``conf-interval`` setting as a fraction (0.95)."""
    percent = DEFAULT_CONFIDENCE_PERCENT
    for line in Path(project_file).read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*conf-interval\s+(\S+)", line)
        if match is not None:
            try:
                percent = float(match.group(1))
            except ValueError as error:
                raise ValueError(
                    "Invalid conf-interval in project: {}".format(match.group(1))
                ) from error
            break
    confidence = percent / 100.0
    if not 0.0 < confidence < 1.0:
        raise ValueError(
            "conf-interval must be between 0 and 100 percent: {:g}".format(percent)
        )
    return confidence


DEFAULT_A_PRIORI_STDEV = 1.0
MEASUREMENTS_GROUP_NAME = "Measurements"
RESULTS_GROUP_NAME = "Results"


def read_a_priori_stdev(project_file: str | Path) -> float:
    """Return the project's ``a-priori-stdev`` scale factor for result layers."""
    project_path = Path(project_file)
    if not project_path.is_file():
        return DEFAULT_A_PRIORI_STDEV
    for line in project_path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*a-priori-stdev\s+(\S+)", line)
        if match is not None:
            try:
                value = float(match.group(1))
            except ValueError as error:
                raise ValueError(
                    "Invalid a-priori-stdev in project: {}".format(match.group(1))
                ) from error
            if not value > 0.0:
                raise ValueError(
                    "a-priori-stdev must be positive: {}".format(match.group(1))
                )
            return value
    return DEFAULT_A_PRIORI_STDEV


def add_adjustment_result_layers(
    project_file: str | Path,
    project: QgsProject,
) -> tuple[list[QgsVectorLayer], int]:
    project_path = Path(project_file).expanduser().resolve()
    confidence = read_confidence_interval(project_path)
    station_xml = project_path.parent / "{}.simult.adj.stn.xml".format(
        project_path.stem
    )
    measurement_xml = project_path.parent / "{}.simult.adj.msr.xml".format(
        project_path.stem
    )
    missing = [path for path in (station_xml, measurement_xml) if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "Adjustment results not found; run the adjustment first. "
            "Missing: {}".format(", ".join(path.name for path in missing))
        )

    network = scale_network(
        DynAdjustXmlService().load_adjustment_results(
            station_xml,
            measurement_xml,
        ),
        read_a_priori_stdev(project_path),
    )
    existing_station_layer = _find_station_layer(project, project_path.stem)
    result_layers, skipped = _add_network_layers(
        measurement_xml,
        network,
        project,
        None,
        layer_name="{} adjusted".format(project_path.stem),
        editable=False,
        ellipses_path=project_path.parent
        / "{}.ellipses.xml".format(project_path.stem),
        heights_path=project_path.parent
        / "{}.heights.xml".format(project_path.stem),
        group_name=project_path.stem,
        station_layer_override=existing_station_layer,
        confidence=confidence,
    )
    result_layers.extend(_add_results_xml_layers(project_path, project))
    return result_layers, skipped


def _add_results_xml_layers(
    project_path: Path,
    project: QgsProject,
) -> list[QgsVectorLayer]:
    """Add adjusted coordinates and measurements (outliers flagged) layers."""
    if (project_path.parent / "{}.simult.adj".format(project_path.stem)).is_file():
        write_adjustment_results(project_path)
    results_path = _results_xml_path(project_path)
    if not results_path.is_file():
        return []
    results = scale_results(
        AdjustmentResults.read(results_path), read_a_priori_stdev(project_path)
    )

    layers = [
        AdjustmentResultLayerFactory.create_coordinates(
            results, "Adjusted coordinates ({})".format(project_path.stem), project.crs()
        ),
        AdjustmentResultLayerFactory.create_measurements(
            results,
            "Adjusted measurements ({})".format(project_path.stem),
            project.crs(),
        ),
    ]
    root = project.layerTreeRoot()
    group = root.findGroup(project_path.stem)
    if group is None:
        group = root.insertGroup(0, project_path.stem)
    for layer in reversed(layers):
        _remove_layers_named(project, group, layer.name())
        project.addMapLayer(layer, False)
        _get_subgroup(group, RESULTS_GROUP_NAME).insertLayer(0, layer)
    return layers


def _results_xml_path(project_path: Path) -> Path:
    return project_path.parent / "{}.results.xml".format(project_path.stem)


def write_adjustment_results(project_file: str | Path) -> Path:
    """Parse the ``.simult.adj`` listing and store its results as XML.

    Writes ``<project>.results.xml`` with all adjusted results, including
    outlier flags.
    """
    project_path = Path(project_file).expanduser().resolve()
    listing = project_path.parent / "{}.simult.adj".format(project_path.stem)
    if not listing.is_file():
        raise FileNotFoundError("Adjustment listing not found: {}".format(listing))
    results = parse_adjustment_listing(listing)
    xml_path = _results_xml_path(project_path)
    results.write(xml_path)
    return xml_path


def refresh_adjustment_outlier_layers(
    project_file: str | Path,
    project: QgsProject,
) -> bool:
    """Refresh the loaded Outliers and Adjusted coordinates/measurements layers.

    Returns False when none of these layers is loaded in the project.
    """
    project_path = Path(project_file).expanduser().resolve()
    group = project.layerTreeRoot().findGroup(project_path.stem)
    if group is None:
        return False
    loaded = {
        node.layer().name()
        for node in group.findLayers()
        if node.layer() is not None
    }
    outliers_name = "Outliers ({})".format(project_path.stem)
    coordinates_name = "Adjusted coordinates ({})".format(project_path.stem)
    measurements_name = "Adjusted measurements ({})".format(project_path.stem)
    if not loaded & {outliers_name, coordinates_name, measurements_name}:
        return False

    factor = read_a_priori_stdev(project_path)
    if outliers_name in loaded:
        results = scale_results(
            AdjustmentResults.read(_results_xml_path(project_path)), factor
        )
        outliers = replace(
            results,
            measurements=tuple(
                item for item in results.measurements if item.outlier
            ),
        )
        _replace_adjustment_outlier_layer(project_path, project, outliers)
    if loaded & {coordinates_name, measurements_name}:
        results = scale_results(
            AdjustmentResults.read(_results_xml_path(project_path)), factor
        )
        if coordinates_name in loaded:
            _replace_results_layer(
                project,
                group,
                AdjustmentResultLayerFactory.create_coordinates(
                    results, coordinates_name, project.crs()
                ),
            )
        if measurements_name in loaded:
            _replace_results_layer(
                project,
                group,
                AdjustmentResultLayerFactory.create_measurements(
                    results, measurements_name, project.crs()
                ),
            )
    return True


def _replace_results_layer(project: QgsProject, group, layer: QgsVectorLayer) -> None:
    _remove_layers_named(project, group, layer.name())
    project.addMapLayer(layer, False)
    _get_subgroup(group, RESULTS_GROUP_NAME).insertLayer(0, layer)


def _replace_adjustment_outlier_layer(
    project_path: Path,
    project: QgsProject,
    outliers: AdjustmentResults,
) -> QgsVectorLayer:
    layer_name = "Outliers ({})".format(project_path.stem)
    layer = AdjustmentResultLayerFactory.create_measurements(
        outliers, layer_name, project.crs(), outlier_style=True
    )

    root = project.layerTreeRoot()
    group = root.findGroup(project_path.stem)
    if group is None:
        group = root.insertGroup(0, project_path.stem)
    _remove_layers_named(project, group, layer_name)
    project.addMapLayer(layer, False)
    _get_subgroup(group, RESULTS_GROUP_NAME).insertLayer(0, layer)
    return layer


def update_stations_from_adjustment(
    project_file: str | Path,
    project: QgsProject,
) -> bool:
    """Replace the Stations layer coordinates with the adjusted ones.

    Returns False when the project has no Stations layer to update.
    """
    project_path = Path(project_file).expanduser().resolve()
    station_layer = _find_station_layer(project, project_path.stem)
    if station_layer is None:
        return False

    station_xml = project_path.parent / "{}.simult.adj.stn.xml".format(
        project_path.stem
    )
    measurement_xml = project_path.parent / "{}.simult.adj.msr.xml".format(
        project_path.stem
    )
    missing = [path for path in (station_xml, measurement_xml) if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "Adjustment results not found; run the adjustment first. "
            "Missing: {}".format(", ".join(path.name for path in missing))
        )
    network = scale_network(
        DynAdjustXmlService().load_adjustment_results(
            station_xml,
            measurement_xml,
        ),
        read_a_priori_stdev(project_path),
    )
    StationLayerFactory.update_coordinates(station_layer, network.stations)
    _refresh_error_layers(project, project_path, network)
    return True


def _refresh_error_layers(
    project: QgsProject,
    project_path: Path,
    network: NetworkData,
) -> None:
    """Rebuild existing error ellipse and height error layers from the results."""
    group = project.layerTreeRoot().findGroup(project_path.stem)
    if group is None or not network.point_clusters:
        return

    existing = {}
    for node in group.findLayers():
        layer = node.layer()
        if layer is None:
            continue
        for prefix in ("Error ellipses", "Height errors"):
            if layer.name().startswith(prefix):
                existing.setdefault(prefix, []).append(layer)
    if not existing:
        return

    stations_by_name = {station.name: station for station in network.stations}
    layer_name = "{} adjusted".format(project_path.stem)
    crs = project.crs()
    for prefix, layers in existing.items():
        match = re.search(r"([\d.]+)%", layers[0].name())
        confidence = (
            float(match.group(1)) / 100.0
            if match
            else DEFAULT_CONFIDENCE_PERCENT / 100.0
        )
        if prefix == "Error ellipses":
            result_set = compute_error_ellipses(
                network.point_clusters, stations_by_name, confidence
            )
            new_layer = (
                ErrorEllipseLayerFactory.create(
                    result_set,
                    "Error ellipses {:g}% x{:g} ({})".format(
                        confidence * 100, ELLIPSE_SCALE, layer_name
                    ),
                    crs,
                    ELLIPSE_SCALE,
                )
                if result_set.ellipses
                else None
            )
            if result_set.ellipses:
                result_set.write(project_path.parent / "{}.ellipses.xml".format(project_path.stem))
        else:
            result_set = compute_height_errors(
                network.point_clusters, stations_by_name, confidence
            )
            new_layer = (
                HeightErrorLayerFactory.create(
                    result_set,
                    "Height errors {:g}% x{:g} ({})".format(
                        confidence * 100, HEIGHT_ERROR_SCALE, layer_name
                    ),
                    crs,
                    HEIGHT_ERROR_SCALE,
                )
                if result_set.errors
                else None
            )
            if result_set.errors:
                result_set.write(project_path.parent / "{}.heights.xml".format(project_path.stem))

        old_node = group.findLayer(layers[0].id())
        parent = old_node.parent() if old_node is not None else group
        position = next(
            (
                index
                for index, child in enumerate(parent.children())
                if getattr(child, "layerId", lambda: None)() == layers[0].id()
            ),
            0,
        )
        for old in layers:
            project.removeMapLayer(old.id())
        if new_layer is not None:
            project.addMapLayer(new_layer, False)
            parent.insertLayer(position, new_layer)


def run_dynadjust_import(
    station_file: str | Path,
    measurement_file: str | Path,
    reference_frame: str,
    network_name: str,
    geoid_file: str | Path | None = None,
) -> Path:
    station_path = Path(station_file).resolve()
    measurement_path = Path(measurement_file).resolve()
    if station_path.suffix.lower() != ".stn":
        raise ValueError("The station input must be a .stn file.")
    if measurement_path.suffix.lower() != ".msr":
        raise ValueError("The measurement input must be a .msr file.")
    if not station_path.is_file():
        raise FileNotFoundError("Station file not found: {}".format(station_path))
    if not measurement_path.is_file():
        raise FileNotFoundError(
            "Measurement file not found: {}".format(measurement_path)
        )
    if not reference_frame.strip():
        raise ValueError("A reference frame must be selected.")
    network_name = network_name.strip()
    if not network_name:
        raise ValueError("A network name must be entered.")
    if network_name in {".", ".."} or any(
        character in network_name for character in '\\/:*?"<>|'
    ):
        raise ValueError(
            "The network name must be usable as a file name: {}".format(network_name)
        )
    geoid_path = Path(geoid_file).resolve() if geoid_file else None
    if geoid_path is not None and not geoid_path.is_file():
        raise FileNotFoundError("Geoid file not found: {}".format(geoid_path))

    executable = _find_dynadjust_import_executable()

    output_directory = (station_path.parent / network_name).resolve()
    output_directory.mkdir(parents=True, exist_ok=True)
    arguments = [
        executable,
        "--quiet",
        "--export-xml-files",
        "--single-xml-file",
        "--output-folder",
        str(output_directory),
        "-n",
        network_name,
        str(station_path),
        str(measurement_path),
        "-r",
        reference_frame.strip(),
    ]
    # import's -g expects a DNA geoid file, not an NTv2 .gsb; the .gsb is
    # recorded as the project's ntv2-file instead.
    _run_dynadjust_command(
        arguments,
        executable,
        output_directory,
        "import",
    )

    exported_project = output_directory / "{}.dnaproj".format(network_name)
    if not exported_project.is_file():
        raise FileNotFoundError(
            "DynAdjust did not create the expected project file: {}".format(
                exported_project
            )
        )
    exported_xml = output_directory / "{}.xml".format(network_name)
    if not exported_xml.is_file():
        raise FileNotFoundError(
            "DynAdjust did not create the expected DynaML XML file: {}".format(
                exported_xml
            )
        )
    if geoid_path is not None and geoid_path.parent != output_directory:
        # Keep the grid next to the project, wherever it was picked from.
        local_geoid = output_directory / geoid_path.name
        shutil.copy2(geoid_path, local_geoid)
        geoid_path = local_geoid
    _prepare_imported_project(exported_project, exported_xml, geoid_path)
    return exported_project


_ADJUSTMENT_OUTPUT_SETTINGS = (
    "output-adj-msr",
    "export-xml-stn-file",
    "export-xml-msr-file",
)


def _prepare_imported_project(
    project_file: Path,
    xml_file: Path,
    geoid_file: Path | None = None,
) -> None:
    """Point the project at the exported XML and enable adjustment outputs.

    Output settings are only switched on when they already exist in the file.
    A supplied geoid file is recorded as the project's ``ntv2-file``.
    """
    _set_all_measurements_included(xml_file)
    lines = project_file.read_text(encoding="utf-8").splitlines(keepends=True)
    updated: list[str] = []
    replaced_xml = False
    replaced_geoid = False
    for line in lines:
        if geoid_file is not None and re.match(r"^\s*ntv2-file\s", line):
            if not replaced_geoid:
                newline = "\r\n" if line.endswith("\r\n") else "\n"
                updated.append(
                    "{:<35}{}{}".format("ntv2-file", geoid_file, newline)
                )
                replaced_geoid = True
            continue
        if geoid_file is not None and re.match(r"^\s*geo-file(\s|$)", line):
            # A bare geo-file name is resolved against the input folder on
            # re-import and fails with "The file does not exist".
            continue
        xml_match = re.match(r"^(\s*stn-msr-file\s+)\S.*?(\r?\n?)$", line)
        if xml_match is not None:
            if not replaced_xml:
                updated.append(
                    "{}{}{}".format(
                        xml_match.group(1), xml_file.name, xml_match.group(2)
                    )
                )
                replaced_xml = True
            continue

        setting_match = re.match(r"^(\s*)(\S+)(\s+)(\S+)(.*?)(\r?\n?)$", line)
        if (
            setting_match is not None
            and setting_match.group(2) in _ADJUSTMENT_OUTPUT_SETTINGS
        ):
            on_value = "1" if setting_match.group(4) in {"0", "1"} else "yes"
            line = "{}{}{}{}{}".format(
                setting_match.group(1),
                setting_match.group(2),
                setting_match.group(3),
                on_value,
                setting_match.group(6),
            )
        updated.append(line)
    if geoid_file is not None and not replaced_geoid:
        if updated and not updated[-1].endswith("\n"):
            updated[-1] += "\n"
        updated.append("{:<35}{}\n".format("ntv2-file", geoid_file))
    project_file.write_text("".join(updated), encoding="utf-8")


def _set_all_measurements_included(xml_file: Path) -> None:
    tree = ET.parse(
        xml_file,
        parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)),
    )
    for measurement in tree.getroot().findall(".//DnaMeasurement"):
        ignore = measurement.find("Ignore")
        if ignore is None:
            ignore = ET.Element("Ignore")
            type_element = measurement.find("Type")
            if type_element is None:
                measurement.insert(0, ignore)
            else:
                index = list(measurement).index(type_element) + 1
                measurement.insert(index, ignore)
        ignore.text = (
            "*" if (ignore.text or "").strip().lower() in ("*", "true", "1") else ""
        )
    tree.write(xml_file, encoding="utf-8", xml_declaration=True)


def commit_layer_edits(project_file: str | Path, project: QgsProject) -> int:
    """Commit pending edits in the project's layers so the XML is up to date.

    Committing triggers the station and measurement XML sync, which is what the
    adjustment reads. Editing stays enabled. Returns the number of layers
    committed.
    """
    project_path = Path(project_file).expanduser().resolve()
    # The layers' group is named after the XML file, which may differ from the
    # project file name.
    xml_input = _project_xml_input(project_path)
    group_names = [project_path.stem]
    if xml_input is not None and xml_input.stem not in group_names:
        group_names.append(xml_input.stem)
    groups = [
        group
        for group in (project.layerTreeRoot().findGroup(name) for name in group_names)
        if group is not None
    ]

    committed = 0
    for group in groups:
        for node in group.findLayers():
            layer = node.layer()
            if layer is None or not layer.isEditable() or not layer.isModified():
                continue
            if not layer.commitChanges(False):
                raise RuntimeError(
                    "Unable to save edits in layer {!r}: {}".format(
                        layer.name(), "; ".join(layer.commitErrors())
                    )
                )
            committed += 1
    return committed


def run_dynadjust_adjustment(project_file: str | Path) -> Path:
    project_path = Path(project_file).expanduser().resolve()
    if project_path.suffix.lower() != ".dnaproj":
        raise ValueError("The adjustment input must be a .dnaproj file.")
    if not project_path.is_file():
        raise FileNotFoundError(
            "DynAdjust project file not found: {}".format(project_path)
        )

    geoid_file = _read_project_geoid_file(project_path)
    if _project_xml_input(project_path) is not None:
        # adjust reads the binary files, so rebuild them from the (edited) XML.
        import_executable = _find_dynadjust_import_executable()
        _run_dynadjust_command(
            [import_executable, "-p", str(project_path), "--quiet"],
            import_executable,
            project_path.parent,
            "import",
        )
    if geoid_file is not None:
        geoid_executable = _find_dynadjust_geoid_executable()
        _run_dynadjust_command(
            [
                geoid_executable,
                project_path.stem,
                "--quiet",
                "-g",
                str(geoid_file),
            ],
            geoid_executable,
            project_path.parent,
            "geoid",
        )

    executable = _find_dynadjust_adjust_executable()
    # adjust ignores command line options when given a project file and
    # rewrites that file, so run it on a copy with the options the plugin needs.
    run_project = project_path.with_name(
        "{}.adjust-run.dnaproj".format(project_path.stem)
    )
    run_project.write_text(
        _with_adjust_output_settings(project_path.read_text(encoding="utf-8-sig")),
        encoding="utf-8",
    )
    try:
        _run_dynadjust_command(
            [
                executable,
                "-p",
                str(run_project),
                "--quiet",
            ],
            executable,
            project_path.parent,
            "adjustment",
        )
    finally:
        run_project.unlink(missing_ok=True)
    if not (
        project_path.parent / "{}.simult.adj.msr.xml".format(project_path.stem)
    ).is_file():
        # adjust does not read export-xml-msr-file from a project file, only
        # from the command line, so repeat the adjustment with the option.
        _run_dynadjust_command(
            [
                executable,
                project_path.stem,
                "--quiet",
                "--output-adj-msr",
                "--export-xml-stn-file",
                "--export-xml-msr-file",
            ],
            executable,
            project_path.parent,
            "adjustment",
        )
    return project_path


_ADJUST_OUTPUT_SETTINGS = (
    "output-adj-msr",
    "export-xml-stn-file",
    "export-xml-msr-file",
)


def _with_adjust_output_settings(text: str) -> str:
    """Enable the adjustment listing and XML exports in project file text."""
    lines = text.splitlines(keepends=True)
    missing = list(_ADJUST_OUTPUT_SETTINGS)
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)(\S+)(\s+)(\S.*?)?(\r?\n?)$", line)
        if match is None or match.group(2) not in missing:
            continue
        missing.remove(match.group(2))
        lines[index] = "{}{}{}yes{}".format(
            match.group(1), match.group(2), match.group(3), match.group(5)
        )
    if missing:
        position = next(
            (i + 1 for i, line in enumerate(lines) if line.startswith("#output")),
            len(lines),
        )
        if lines and not lines[position - 1].endswith("\n"):
            lines[position - 1] += "\n"
        lines[position:position] = ["{} yes\n".format(key) for key in missing]
    return "".join(lines)


def _project_xml_input(project_file: Path) -> Path | None:
    """The project's ``stn-msr-file`` when it names an existing XML file."""
    for line in project_file.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*stn-msr-file\s+(\S.*?)\s*$", line)
        if match is None:
            continue
        xml_path = Path(match.group(1))
        if not xml_path.is_absolute():
            xml_path = project_file.parent / xml_path
        if xml_path.suffix.lower() == ".xml" and xml_path.is_file():
            return xml_path.resolve()
    return None


def _read_project_geoid_file(project_file: Path) -> Path | None:
    """The project's ``ntv2-file`` when it names an existing .gsb file."""
    for line in project_file.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*ntv2-file\s+(\S.*?)\s*$", line)
        if match is None:
            continue
        geoid_path = Path(match.group(1))
        if not geoid_path.is_absolute():
            geoid_path = project_file.parent / geoid_path
        if geoid_path.suffix.lower() == ".gsb" and geoid_path.is_file():
            return geoid_path.resolve()
    return None


def _find_dynadjust_geoid_executable() -> str:
    executable_name = "geoid.exe" if os.name == "nt" else "geoid"
    return _find_dynadjust_executable(
        executable_name,
        "DYNADJUST_GEOID_EXE",
    )


def _find_dynadjust_import_executable() -> str:
    executable_name = "import.exe" if os.name == "nt" else "import"
    return _find_dynadjust_executable(
        executable_name,
        "DYNADJUST_IMPORT_EXE",
    )


def _find_dynadjust_adjust_executable() -> str:
    executable_name = "adjust.exe" if os.name == "nt" else "adjust"
    return _find_dynadjust_executable(
        executable_name,
        "DYNADJUST_ADJUST_EXE",
    )


def _find_dynadjust_executable(
    executable_name: str,
    executable_path_variable: str,
) -> str:
    configured_executable = os.environ.get(executable_path_variable)
    if configured_executable:
        executable_path = Path(configured_executable).expanduser().resolve()
        if not executable_path.is_file():
            raise FileNotFoundError(
                "{} does not point to a file: {}".format(
                    executable_path_variable,
                    executable_path,
                )
            )
        return str(executable_path)

    configured_directory = os.environ.get("DYNADJUST_BIN")
    if configured_directory:
        executable_path = (
            Path(configured_directory).expanduser() / executable_name
        ).resolve()
        if not executable_path.is_file():
            raise FileNotFoundError(
                "DynAdjust's {} executable was not found in DYNADJUST_BIN: "
                "{}".format(executable_name, executable_path.parent)
            )
        return str(executable_path)

    bundled_directory = Path(__file__).resolve().parents[1] / "dynadjust"
    bundled_candidates = (
        bundled_directory / executable_name,
        bundled_directory / "bin" / executable_name,
    )
    for executable_path in bundled_candidates:
        if executable_path.is_file():
            return str(executable_path.resolve())

    if bundled_directory.is_dir():
        bundled_matches = sorted(
            candidate
            for candidate in bundled_directory.rglob(executable_name)
            if candidate.is_file()
        )
        if bundled_matches:
            return str(bundled_matches[0].resolve())

    executable = shutil.which(executable_name)
    if executable is None:
        message = (
            "DynAdjust's {} executable was not found. Checked the bundled "
            "folder {!s}, {}, DYNADJUST_BIN, and PATH."
        ).format(executable_name, bundled_directory, executable_path_variable)
        raise FileNotFoundError(message)
    return executable


def _run_dynadjust_command(
    arguments: list[str],
    executable: str,
    working_directory: Path,
    command_name: str,
) -> None:
    environment = os.environ.copy()
    executable_directory = str(Path(executable).resolve().parent)
    environment["PATH"] = os.pathsep.join(
        path
        for path in (executable_directory, environment.get("PATH", ""))
        if path
    )
    result = subprocess.run(
        arguments,
        cwd=str(working_directory),
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        details = "\n".join(
            output.strip()
            for output in (result.stdout, result.stderr)
            if output and output.strip()
        )
        windows_status_code = result.returncode & 0xFFFFFFFF
        if os.name == "nt" and windows_status_code == 0xC0000135:
            message = (
                "DynAdjust {} could not start because Windows could not "
                "find a required DLL (0xC0000135)."
            ).format(command_name)
        else:
            message = "DynAdjust {} failed with exit code {}.".format(
                command_name,
                result.returncode,
            )
        if details:
            message += "\n" + details
        raise RuntimeError(message)


def _add_network_layers(
    measurement_path: Path,
    network: NetworkData,
    project: QgsProject,
    error_handler: ErrorHandler | None,
    layer_name: str | None = None,
    editable: bool = True,
    ellipses_path: Path | None = None,
    heights_path: Path | None = None,
    group_name: str | None = None,
    station_layer_override: QgsVectorLayer | None = None,
    confidence: float = DEFAULT_CONFIDENCE_PERCENT / 100.0,
) -> tuple[list[QgsVectorLayer], int]:
    crs = project.crs()
    if not crs.isValid():
        raise ValueError("The current QGIS project has no valid CRS.")

    layer_name = layer_name or measurement_path.stem
    stations_by_name = {station.name: station for station in network.stations}
    station_layer = station_layer_override
    if network.stations:
        if station_layer is None:
            station_layer = StationLayerFactory.create(
                network.stations,
                "Stations ({})".format(layer_name),
                crs,
            )
        else:
            StationLayerFactory.update_coordinates(station_layer, network.stations)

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
            layer_name,
        )

    layers = []
    if station_layer is not None:
        layers.append(station_layer)
    layers.extend(measurement_layers)
    if network.point_clusters:
        cluster_layer = PointClusterLayerFactory.create(
            network.point_clusters,
            stations_by_name,
            "Point clusters ({})".format(layer_name),
            crs,
        )
        if cluster_layer.featureCount():
            layers.append(cluster_layer)
        ellipse_set = compute_error_ellipses(
            network.point_clusters, stations_by_name, confidence
        )
        if ellipse_set.ellipses:
            if ellipses_path is not None:
                ellipse_set.write(ellipses_path)
            layers.append(
                ErrorEllipseLayerFactory.create(
                    ellipse_set,
                    "Error ellipses {:g}% x{:g} ({})".format(
                        confidence * 100, ELLIPSE_SCALE, layer_name
                    ),
                    crs,
                    ELLIPSE_SCALE,
                )
            )
        height_set = compute_height_errors(
            network.point_clusters, stations_by_name, confidence
        )
        if height_set.errors:
            if heights_path is not None:
                height_set.write(heights_path)
            layers.append(
                HeightErrorLayerFactory.create(
                    height_set,
                    "Height errors {:g}% x{:g} ({})".format(
                        confidence * 100, HEIGHT_ERROR_SCALE, layer_name
                    ),
                    crs,
                    HEIGHT_ERROR_SCALE,
                )
            )
    if not layers:
        raise ValueError(
            "The station and measurement XML contains no usable station "
            "coordinates or measurements."
        )

    if station_layer is not None and editable:
        for measurement_layer in measurement_layers:
            connect_measurement_xml_sync(
                measurement_layer,
                measurement_path,
                error_handler,
            )
        connect_station_xml_sync(
            station_layer,
            measurement_path,
            measurement_layers,
            error_handler,
        )

    root = project.layerTreeRoot()
    name = group_name or measurement_path.stem
    group = root.findGroup(name)
    if group is None:
        group = root.insertGroup(0, name)
    for layer in layers:
        if project.mapLayer(layer.id()) is None:
            _remove_layers_named(project, group, layer.name())
    group_layer_ids = {node.layerId() for node in group.findLayers()}
    measurement_layer_ids = {layer.id() for layer in measurement_layers}
    subgroup_names = {
        layer.id(): MEASUREMENTS_GROUP_NAME for layer in measurement_layers
    }
    for layer in layers:
        if layer is not station_layer and layer.id() not in measurement_layer_ids:
            subgroup_names[layer.id()] = RESULTS_GROUP_NAME
    insert_positions = {}
    for layer in layers:
        if editable and not layer.startEditing():
            raise RuntimeError(
                "Unable to enable editing for layer {!r}.".format(layer.name())
            )
        if project.mapLayer(layer.id()) is None:
            project.addMapLayer(layer, False)
        if layer.id() not in group_layer_ids:
            subgroup_name = subgroup_names.get(layer.id())
            target = (
                _get_subgroup(group, subgroup_name)
                if subgroup_name is not None
                else group
            )
            if editable:
                target.addLayer(layer)
            else:
                # Result layers are placed in front of the existing layers.
                position = insert_positions.get(subgroup_name, 0)
                target.insertLayer(position, layer)
                insert_positions[subgroup_name] = position + 1
            group_layer_ids.add(layer.id())

    return layers, network.skipped_measurements


def _get_subgroup(group, name: str):
    subgroup = group.findGroup(name)
    if subgroup is None or subgroup.parent() is not group:
        subgroup = group.addGroup(name)
    return subgroup


def _remove_layers_named(project: QgsProject, group, name: str) -> None:
    """Remove layers in the group with this name so a new one replaces them."""
    for node in group.findLayers():
        existing = node.layer()
        if existing is not None and existing.name() == name:
            project.removeMapLayer(existing.id())


def _find_station_layer(
    project: QgsProject,
    network_name: str,
) -> QgsVectorLayer | None:
    group = project.layerTreeRoot().findGroup(network_name)
    if group is None:
        return None

    expected_name = "Stations ({})".format(network_name)
    for node in group.findLayers():
        layer = node.layer()
        if layer is not None and layer.name() == expected_name:
            return layer
    return None
