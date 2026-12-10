import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from qgis.core import Qgis, QgsMessageLog, QgsVectorLayer

from dynadjustplugin.qgis.station_xml_sync import (
    _parse_xml,
    _write_xml_atomically,
)

ErrorHandler = Callable[[str, str], None]


def connect_measurement_ignore_sync(
    layer: QgsVectorLayer,
    xml_path: Path,
    error_handler: ErrorHandler | None = None,
) -> None:
    """Write committed changes of the ignore checkbox to the XML as true/false."""
    ignore_index = layer.fields().indexFromName("ignore")
    if ignore_index < 0:
        return

    ordinals = {}
    seen = {}
    for feature in sorted(layer.getFeatures(), key=lambda item: item.id()):
        key = _measurement_key(
            feature["type"], feature["from_stn"], feature["to_stn"]
        )
        ordinals[feature.id()] = (key, seen.get(key, 0))
        seen[key] = seen.get(key, 0) + 1

    def report_error(title: str, error: Exception | str) -> None:
        if error_handler is not None:
            error_handler(title, str(error))
        else:
            QgsMessageLog.logMessage(
                "{}: {}".format(title, error),
                "DynAdjust",
                Qgis.Critical,
            )

    def update_xml(_layer_id, changed_values):
        changes = {
            ordinals[feature_id]: _ignore_text(values[ignore_index])
            for feature_id, values in changed_values.items()
            if ignore_index in values and feature_id in ordinals
        }
        if not changes:
            return
        try:
            tree = _parse_xml(xml_path)
            occurrences = {}
            modified = False
            for measurement in tree.findall(".//DnaMeasurement"):
                key = _measurement_key(
                    measurement.findtext("Type"),
                    measurement.findtext("First"),
                    measurement.findtext("Second"),
                )
                ordinal = occurrences.get(key, 0)
                occurrences[key] = ordinal + 1
                text = changes.get((key, ordinal))
                if text is None:
                    continue
                _set_ignore(measurement, text)
                modified = True
            if modified:
                _write_xml_atomically(tree, xml_path)
        except (ET.ParseError, OSError, ValueError) as error:
            report_error("Unable to update measurement XML", error)

    layer.committedAttributeValuesChanges.connect(update_xml)


def _measurement_key(type_code, from_station, to_station) -> tuple[str, str, str]:
    return (
        (type_code or "").strip().upper(),
        (from_station or "").strip(),
        (to_station or "").strip(),
    )


def _ignore_text(value) -> str:
    return "true" if str(value).strip().lower() in ("true", "1") else "false"


def _set_ignore(measurement: ET.Element, text: str) -> None:
    ignore = measurement.find("Ignore")
    if ignore is None:
        ignore = ET.Element("Ignore")
        children = list(measurement)
        type_element = measurement.find("Type")
        index = children.index(type_element) + 1 if type_element is not None else 0
        measurement.insert(index, ignore)
    ignore.text = text
