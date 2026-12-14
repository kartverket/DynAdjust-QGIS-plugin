import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from qgis.core import NULL, Qgis, QgsMessageLog, QgsVectorLayer

from dynadjustplugin.qgis.station_xml_sync import (
    _parse_xml,
    _write_xml_atomically,
)

ErrorHandler = Callable[[str, str], None]

# layer fields whose XML element differs from the field name
_FIELD_KEYS = {"from_stn": "first", "to_stn": "second"}
# elements that are created when a measurement lacks them
_CREATABLE_ELEMENTS = {
    "first": "First",
    "second": "Second",
    "third": "Third",
    "type": "Type",
}


def connect_measurement_xml_sync(
    layer: QgsVectorLayer,
    xml_path: Path,
    error_handler: ErrorHandler | None = None,
) -> None:
    """Write committed attribute edits and deletions of a layer to the XML."""
    ordinals: dict[int, tuple[tuple[str, str, str], int]] = {}

    def rebuild_ordinals() -> None:
        ordinals.clear()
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

    def measurements_by_ordinal(tree: ET.ElementTree) -> dict:
        occurrences = {}
        found = {}
        for measurement in tree.findall(".//DnaMeasurement"):
            key = _measurement_key(
                measurement.findtext("Type"),
                measurement.findtext("First"),
                measurement.findtext("Second"),
            )
            ordinal = occurrences.get(key, 0)
            occurrences[key] = ordinal + 1
            found[(key, ordinal)] = measurement
        return found

    def update_xml(_layer_id, changed_values):
        try:
            tree = _parse_xml(xml_path)
            found = measurements_by_ordinal(tree)
            problems = []
            modified = False
            for feature_id, values in changed_values.items():
                measurement = found.get(ordinals.get(feature_id))
                if measurement is None:
                    problems.append(
                        "A measurement was not found in the XML file."
                    )
                    continue
                for field_index, value in values.items():
                    field_name = layer.fields().at(field_index).name()
                    try:
                        _set_field(measurement, field_name, value)
                        modified = True
                    except ValueError as error:
                        problems.append(str(error))
            if modified:
                _write_xml_atomically(tree, xml_path)
            if problems:
                raise ValueError("; ".join(sorted(set(problems))))
        except (ET.ParseError, OSError, ValueError) as error:
            report_error("Unable to update measurement XML", error)
        finally:
            rebuild_ordinals()

    def remove_from_xml(_layer_id, feature_ids):
        try:
            tree = _parse_xml(xml_path)
            found = measurements_by_ordinal(tree)
            parents = {
                child: parent for parent in tree.iter() for child in parent
            }
            removed = False
            for feature_id in feature_ids:
                measurement = found.get(ordinals.get(feature_id))
                if measurement is not None:
                    parents[measurement].remove(measurement)
                    removed = True
            if removed:
                _write_xml_atomically(tree, xml_path)
        except (ET.ParseError, OSError, ValueError) as error:
            report_error("Unable to remove measurements from XML", error)
        finally:
            rebuild_ordinals()

    rebuild_ordinals()
    layer.committedAttributeValuesChanges.connect(update_xml)
    layer.committedFeaturesRemoved.connect(remove_from_xml)


def _measurement_key(type_code, from_station, to_station) -> tuple[str, str, str]:
    return (
        (type_code or "").strip().upper(),
        (from_station or "").strip(),
        (to_station or "").strip(),
    )


def _text(value) -> str:
    if value is None or value == NULL:
        return ""
    return str(value).strip()


def _ignore_text(value) -> str:
    return "true" if _text(value).lower() in ("true", "1") else "false"


def _set_ignore(measurement: ET.Element, text: str) -> None:
    ignore = measurement.find("Ignore")
    if ignore is None:
        ignore = ET.Element("Ignore")
        children = list(measurement)
        type_element = measurement.find("Type")
        index = children.index(type_element) + 1 if type_element is not None else 0
        measurement.insert(index, ignore)
    ignore.text = text


def _field_targets(
    measurement: ET.Element,
) -> dict[str, list[tuple[ET.Element, str | None]]]:
    """Map each layer field name to the XML text/attributes it was built from.

    Mirrors the flattening used when the layer is created.
    """
    targets: dict[str, list[tuple[ET.Element, str | None]]] = {}

    def collect(element: ET.Element, path: tuple[str, ...]) -> None:
        element_path = path + (element.tag.rsplit("}", 1)[-1].lower(),)
        for attribute_name in element.attrib:
            attribute_path = element_path + (attribute_name.rsplit("}", 1)[-1].lower(),)
            targets.setdefault("_".join(attribute_path), []).append(
                (element, attribute_name)
            )
        children = list(element)
        if (element.text or "").strip() or not children:
            targets.setdefault("_".join(element_path), []).append((element, None))
        for child in children:
            collect(child, element_path)

    for child in measurement:
        collect(child, ())
    return targets


def _set_field(measurement: ET.Element, field_name: str, value) -> None:
    if field_name == "ignore":
        _set_ignore(measurement, _ignore_text(value))
        return

    text = _text(value)
    key = _FIELD_KEYS.get(field_name, field_name)
    targets = _field_targets(measurement).get(key)
    if not targets:
        if key in _CREATABLE_ELEMENTS:
            if text:
                ET.SubElement(measurement, _CREATABLE_ELEMENTS[key]).text = text
            return
        if text:
            raise ValueError(
                "Field {!r} has no matching XML element.".format(field_name)
            )
        return

    if len(targets) == 1:
        texts = [text]
    else:
        texts = [part.strip() for part in text.split(";")]
        if len(texts) != len(targets):
            raise ValueError(
                "Field {!r} must contain {} values separated by '; '.".format(
                    field_name, len(targets)
                )
            )
    for (element, attribute_name), item in zip(targets, texts):
        if attribute_name is None:
            element.text = item
        else:
            element.set(attribute_name, item)
