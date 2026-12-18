"""Read station and measurement records from a DynAdjust XML file."""

import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from dynadjustplugin.models.network import (
    MeasurementRecord,
    NetworkData,
    PointClusterRecord,
    StationRecord,
)
from dynadjustplugin.models.coordinate_format import (
    packed_dms_to_decimal_degrees,
)


class DynAdjustXmlService:
    def load_project_network(
        self, project_xml_file: str | Path
    ) -> tuple[Path, NetworkData]:
        project_path = Path(project_xml_file)
        root = ET.parse(project_path).getroot()
        values = [
            (setting.text or "").strip().strip("\"'")
            for setting in root.findall(".//Setting")
            if (setting.get("name") or "").lower() == "stn-msr-file"
        ]
        if not values or not values[0]:
            raise ValueError("The project XML has no stn-msr-file setting.")
        raw_input_files = all(
            Path(value).suffix.lower() in {".stn", ".msr"} for value in values
        )
        if len(set(values)) > 1 and not raw_input_files:
            raise ValueError("The project XML has conflicting stn-msr-file settings.")

        if raw_input_files:
            source_file = root.get("source") or ""
            if Path(source_file).suffix.lower() != ".dnaproj":
                raise ValueError(
                    "The project XML references raw station/measurement files "
                    "but does not identify its source .dnaproj file."
                )
            measurement_path = project_path.parent / "{}.xml".format(
                Path(source_file).stem
            )
        else:
            measurement_path = Path(values[0])
            if not measurement_path.is_absolute():
                measurement_path = project_path.parent / measurement_path
        if not measurement_path.is_file():
            raise FileNotFoundError(
                "Station and measurement XML file not found: {}".format(
                    measurement_path
                )
            )

        return self.load_measurement_network(measurement_path)

    def load_measurement_network(
        self, measurement_xml_file: str | Path
    ) -> tuple[Path, NetworkData]:
        measurement_path = Path(measurement_xml_file)
        tree = ET.parse(
            measurement_path,
            parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)),
        )
        return measurement_path, self._parse_network(tree.getroot())

    def load_adjustment_results(
        self,
        station_xml_file: str | Path,
        measurement_xml_file: str | Path,
    ) -> NetworkData:
        """Combine adjusted station and measurement XML files into one network."""
        root = ET.parse(Path(station_xml_file)).getroot()
        measurement_root = ET.parse(Path(measurement_xml_file)).getroot()
        point_clusters = self._parse_point_clusters(measurement_root)
        cluster_measurements = sum(
            1
            for measurement in measurement_root.findall(".//DnaMeasurement")
            if (measurement.findtext("Type") or "").strip().upper() == "Y"
        )
        root.extend(list(measurement_root))
        network = self._parse_network(root)
        return replace(
            network,
            skipped_measurements=max(
                network.skipped_measurements - cluster_measurements, 0
            ),
            point_clusters=point_clusters,
        )

    @staticmethod
    def _parse_point_clusters(root: ET.Element) -> tuple[PointClusterRecord, ...]:
        """Read estimated coordinates and uncertainties from type Y clusters."""
        clusters = []
        for measurement in root.findall(".//DnaMeasurement"):
            if (measurement.findtext("Type") or "").strip().upper() != "Y":
                continue
            station = ""
            for child in measurement:
                if child.tag == "First":
                    station = (child.text or "").strip()
                elif child.tag == "Clusterpoint" and station:
                    attributes = {
                        element.tag.lower(): (element.text or "").strip()
                        for element in child
                        if len(element) == 0
                    }
                    clusters.append(PointClusterRecord(station, attributes))
        return tuple(clusters)

    @staticmethod
    def _parse_network(root: ET.Element) -> NetworkData:
        stations = []
        station_points = {}
        for station in root.findall(".//DnaStation"):
            coordinates = station.find("StationCoord")
            if coordinates is None:
                raise ValueError("A DnaStation element has no StationCoord.")

            coordinate_name = (coordinates.findtext("Name") or "").strip()
            name = (station.findtext("Name") or coordinate_name).strip()
            coordinate_type = (station.findtext("Type") or "").strip()
            x_axis = (coordinates.findtext("XAxis") or "").strip()
            y_axis = (coordinates.findtext("YAxis") or "").strip()
            if not name or not x_axis or not y_axis:
                raise ValueError(
                    "A StationCoord element is missing its name or coordinates."
                )
            try:
                if coordinate_type.casefold() == "llh":
                    x_axis = packed_dms_to_decimal_degrees(x_axis)
                    y_axis = packed_dms_to_decimal_degrees(y_axis)
                point_x, point_y = float(y_axis), float(x_axis)
            except ValueError as error:
                raise ValueError(
                    "Station {!r} has invalid coordinates.".format(name)
                ) from error

            record = StationRecord(
                name=name,
                constraints=(station.findtext("Constraints") or "").strip(),
                coordinate_type=coordinate_type,
                coordinate_name=coordinate_name,
                x_axis=x_axis,
                y_axis=y_axis,
                height=(coordinates.findtext("Height") or "").strip(),
                hemisphere_zone=(coordinates.findtext("HemisphereZone") or "").strip(),
                description=(station.findtext("Description") or "").strip(),
                point_x=point_x,
                point_y=point_y,
            )
            stations.append(record)
            station_points[name] = (point_x, point_y)

        measurements = []
        skipped_measurements = 0
        for measurement in root.findall(".//DnaMeasurement"):
            type_code = (measurement.findtext("Type") or "").strip().upper()
            from_station = (measurement.findtext("First") or "").strip()
            to_station = (measurement.findtext("Second") or "").strip()
            is_point_observation = type_code in {"P", "Q", "R"}
            if from_station not in station_points or (
                not is_point_observation and to_station not in station_points
            ):
                skipped_measurements += 1
                continue

            attributes = _flatten_measurement_attributes(measurement)
            attributes.pop("first", None)
            attributes.pop("second", None)
            attributes["ignore"] = (
                "*"
                if (measurement.findtext("Ignore") or "").strip().lower()
                in ("*", "true", "1")
                else ""
            )
            measurements.append(
                MeasurementRecord(
                    type_code=type_code,
                    from_station=from_station,
                    to_station=to_station,
                    attributes=attributes,
                )
            )

        return NetworkData(
            stations=tuple(stations),
            measurements=tuple(measurements),
            skipped_measurements=skipped_measurements,
        )


def _flatten_measurement_attributes(measurement: ET.Element) -> dict[str, str]:
    values = {}

    def collect(element: ET.Element, path: tuple[str, ...]) -> None:
        element_name = element.tag.rsplit("}", 1)[-1].lower()
        element_path = path + (element_name,)
        field_name = "_".join(element_path)
        for attribute_name, value in element.attrib.items():
            attribute_path = element_path + (attribute_name.rsplit("}", 1)[-1].lower(),)
            values.setdefault("_".join(attribute_path), []).append(value.strip())

        children = list(element)
        text = (element.text or "").strip()
        if text or not children:
            values.setdefault(field_name, []).append(text)
        for child in children:
            collect(child, element_path)

    for child in measurement:
        collect(child, ())

    return {
        name: "; ".join(attribute_values) for name, attribute_values in values.items()
    }
