import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from time import monotonic, sleep

import pytest
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QCoreApplication

from dynadjustplugin.models.adjustment_results import (
    AdjustedCoordinate,
    AdjustedMeasurement,
    AdjustmentResults,
)
from dynadjustplugin.models.enums import MeasurementType
from dynadjustplugin.models.network import (
    MeasurementRecord,
    NetworkData,
    PointClusterRecord,
)
from dynadjustplugin.services.a_priori_scaling import scale_network
from dynadjustplugin.qgis.adjustment_result_layer import (
    AdjustmentResultLayerFactory,
)
from dynadjustplugin.services import dynadjust_import_service
from dynadjustplugin.services.dnaproj_conversion_service import (
    DnaProjectConversionService,
)
from dynadjustplugin.services.dynadjust_import_service import (
    add_adjustment_result_layers,
    add_stn_msr_layers,
    refresh_adjustment_outlier_layers,
    read_a_priori_stdev,
    read_confidence_interval,
    run_dynadjust_adjustment,
    run_dynadjust_import,
)


def test_a_priori_scaling_scales_stddev_linearly_and_variances_quadratically():
    network = NetworkData(
        stations=(),
        measurements=(
            MeasurementRecord(
                "G",
                "A",
                "B",
                {"stddev": "0.1", "gpsbaseline_sigmaxx": "0.01", "value": "5"},
            ),
        ),
        point_clusters=(PointClusterRecord("A", {"sigmaxx": "1e-6", "x": "1"}),),
    )

    scaled = scale_network(network, 2.0)

    assert scaled.measurements[0].attributes == {
        "stddev": "0.2",
        "gpsbaseline_sigmaxx": "0.04",
        "value": "5",
    }
    assert scaled.point_clusters[0].attributes == {"sigmaxx": "4e-06", "x": "1"}
    assert scale_network(network, 1.0) is network


def test_read_a_priori_stdev_defaults_to_one(tmp_path):
    project_file = tmp_path / "network.dnaproj"
    project_file.write_text("a-priori-stdev 2.5\n", encoding="utf-8")
    assert read_a_priori_stdev(project_file) == 2.5
    project_file.write_text("", encoding="utf-8")
    assert read_a_priori_stdev(project_file) == 1.0


def test_read_confidence_interval_uses_project_setting_as_fraction(tmp_path):
    project_file = tmp_path / "net.dnaproj"
    project_file.write_text("[adjust]\nconf-interval 99.0\n", encoding="utf-8")
    assert read_confidence_interval(project_file) == 0.99

    project_file.write_text("[adjust]\n", encoding="utf-8")
    assert read_confidence_interval(project_file) == 0.95


def _wait_for_point(layer, feature_id, expected_point):
    deadline = monotonic() + 3
    while monotonic() < deadline:
        QCoreApplication.processEvents()
        feature = layer.getFeature(feature_id)
        point = feature.geometry().asPoint()
        if (point.x(), point.y()) == expected_point:
            return feature
        sleep(0.01)
    raise AssertionError(
        "Expected station geometry {}, got {}".format(
            expected_point, (point.x(), point.y())
        )
    )


def test_prepare_imported_project_normalises_ignore_markers(
    tmp_path: Path,
):
    xml_file = tmp_path / "network.xml"
    project_file = tmp_path / "network.dnaproj"
    xml_file.write_text(
        "<DnaXmlFormat><DnaMeasurement><Type>G</Type><Ignore>true</Ignore>"
        "</DnaMeasurement><DnaMeasurement><Type>D</Type></DnaMeasurement>"
        "</DnaXmlFormat>",
        encoding="utf-8",
    )
    project_file.write_text("stn-msr-file network.xml\n", encoding="utf-8")

    dynadjust_import_service._prepare_imported_project(project_file, xml_file)

    ignores = [
        measurement.findtext("Ignore")
        for measurement in ET.parse(xml_file).getroot().findall(".//DnaMeasurement")
    ]
    assert ignores == ["*", ""]


def test_prepare_imported_project_preserves_packed_llh_coordinates(
    tmp_path: Path,
):
    project_file = tmp_path / "network.dnaproj"
    xml_file = tmp_path / "network.xml"
    project_file.write_text("stn-msr-file network.xml\n", encoding="utf-8")
    xml_file.write_text(
        """<DnaXmlFormat>
  <DnaStation><Name>upper</Name><Type>LLH</Type>
    <StationCoord><XAxis>60.3012345678</XAxis><YAxis>-120.3045678901</YAxis></StationCoord>
  </DnaStation>
  <DnaStation><Name>mixed</Name><Type>LLh</Type>
    <StationCoord><XAxis>-0.1234567890</XAxis><YAxis>10.0000000000</YAxis></StationCoord>
  </DnaStation>
  <DnaStation><Name>projected</Name><Type>XYZ</Type>
    <StationCoord><XAxis>60.3012345678</XAxis><YAxis>20</YAxis></StationCoord>
  </DnaStation>
</DnaXmlFormat>""",
        encoding="utf-8",
    )

    dynadjust_import_service._prepare_imported_project(project_file, xml_file)

    root = ET.parse(xml_file).getroot()
    stations = {
        station.findtext("Name"): station
        for station in root.findall(".//DnaStation")
    }
    assert stations["upper"].findtext("StationCoord/XAxis") == "60.3012345678"
    assert stations["upper"].findtext("StationCoord/YAxis") == "-120.3045678901"
    assert stations["mixed"].findtext("StationCoord/XAxis") == "-0.1234567890"
    assert stations["mixed"].findtext("StationCoord/YAxis") == "10.0000000000"
    assert stations["projected"].findtext("StationCoord/XAxis") == "60.3012345678"


def test_add_stn_msr_layers_creates_point_and_line_layers(tmp_path: Path, qgis_app):
    measurement_file = tmp_path / "network.xml"
    measurement_file.write_text(
        """<DnaXmlFormat type="Combined File">
          <DnaStation>
            <Name>AAA</Name><Constraints>CCC</Constraints><Type>LLH</Type>
            <StationCoord><Name>AAA-coordinate</Name><XAxis>10</XAxis><YAxis>20</YAxis><Height>100</Height><HemisphereZone>32N</HemisphereZone></StationCoord>
            <Description>Alpha station</Description>
          </DnaStation>
          <DnaStation>
            <Name>BBB</Name><Constraints>FFF</Constraints><Type>LLH</Type>
            <StationCoord><Name>BBB-coordinate</Name><XAxis>30</XAxis><YAxis>40</YAxis><Height>200</Height></StationCoord>
            <Description>Beta station</Description>
          </DnaStation>
  <DnaMeasurement>
    <Type>G</Type><ReferenceFrame>ETRS89-NOR</ReferenceFrame>
    <Epoch>18.02.2015</Epoch><First>AAA</First><Second>BBB</Second>
    <GPSBaseline>
      <X>1.1</X><Y>2.2</Y><Z>3.3</Z><MeasurementID>GPS-1</MeasurementID>
      <SigmaXX>0.01</SigmaXX><SigmaXY>0.02</SigmaXY><SigmaXZ>0.03</SigmaXZ>
      <SigmaYY>0.04</SigmaYY><SigmaYZ>0.05</SigmaYZ><SigmaZZ>0.06</SigmaZZ>
      <GPSCovariance>
        <m11>1</m11><m12>2</m12><m13>3</m13>
        <m21>4</m21><m22>5</m22><m23>6</m23>
        <m31>7</m31><m32>8</m32><m33>9</m33>
      </GPSCovariance>
    </GPSBaseline>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>A</Type><First>AAA</First><Second>BBB</Second><Third>AAA</Third>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>V</Type><First>AAA</First><Second>BBB</Second>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>Z</Type><First>AAA</First><Second>BBB</Second>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>D</Type><First>AAA</First><Second>BBB</Second>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>S</Type><First>AAA</First><Second>BBB</Second>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>L</Type><First>AAA</First><Second>BBB</Second>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>P</Type><First>AAA</First><Value>10</Value><StdDev>0.1</StdDev>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>Q</Type><First>AAA</First><Value>20</Value><StdDev>0.1</StdDev>
  </DnaMeasurement>
  <DnaMeasurement>
    <Type>R</Type><First>AAA</First><Value>30</Value><StdDev>0.1</StdDev>
  </DnaMeasurement>
</DnaXmlFormat>""",
        encoding="utf-8",
    )
    project_xml = tmp_path / "network.project.xml"
    project_xml.write_text(
        """<DnaProject source="network.dnaproj">
  <Section name="Files">
    <Setting name="stn-msr-file">network.xml</Setting>
  </Section>
</DnaProject>""",
        encoding="utf-8",
    )
    project = QgsProject()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))

    layers, skipped = add_stn_msr_layers(project_xml, project)

    assert skipped == 0
    assert len(layers) == 5
    assert all(layer.isEditable() for layer in layers)
    stations = next(layer for layer in layers if layer.name().startswith("Stations"))
    assert stations.featureCount() == 2
    assert stations.crs().authid() == "EPSG:4326"
    constraints_widget = stations.editorWidgetSetup(
        stations.fields().indexFromName("constraints")
    )
    assert constraints_widget.type() == "ValueMap"
    assert constraints_widget.config()["map"] == {
        "3D constrained": "CCC",
        "3D free": "FFF",
        "2D constrained, 1D free": "CCF",
        "2D free, 1D constrained": "FFC",
        "custom 2D constraints": "CFF",
    }
    coordinate_type_widget = stations.editorWidgetSetup(
        stations.fields().indexFromName("type")
    )
    assert coordinate_type_widget.type() == "ValueMap"
    assert coordinate_type_widget.config()["map"] == {
        "Latitude Longitude Ellipsoid height": "LLh",
        "Latitude Longitude Orthometric height": "LLH",
        "Geocentric": "XYZ",
        "Projection": "UTM",
    }
    renderer = stations.renderer()
    assert isinstance(renderer, QgsCategorizedSymbolRenderer)
    categories = {category.value(): category for category in renderer.categories()}
    assert {value: category.label() for value, category in categories.items()} == {
        "CCC": "3D constrained",
        "CCF": "2D constrained, 1D free",
        "FFC": "2D free, 1D constrained",
        "FFF": "3D free",
    }
    assert categories["CCC"].symbol().symbolLayer(0).properties()["name"] == "triangle"
    assert categories["CCF"].symbol().symbolLayer(0).properties()["name"] == "triangle"
    assert categories["FFC"].symbol().symbolLayer(0).properties()["name"] == "square"
    assert categories["FFF"].symbol().symbolLayer(0).properties()["name"] == "circle"
    assert categories["CCC"].symbol().color().alpha() == 255
    assert categories["CCF"].symbol().color().alpha() == 0
    assert categories["FFC"].symbol().color().alpha() == 255
    assert categories["FFF"].symbol().color().alpha() == 0
    for category in categories.values():
        color = category.symbol().color()
        assert (color.red(), color.green(), color.blue()) == (139, 0, 0)
        assert (
            category.symbol()
            .symbolLayer(0)
            .properties()["outline_color"]
            .startswith("139,0,0,255")
        )
    measurement_layers = [
        layer for layer in layers if layer.name().startswith("Measurements")
    ]
    assert len(measurement_layers) == 4
    angle_direction_distance_layer = next(
        layer
        for layer in measurement_layers
        if {feature["type"] for feature in layer.getFeatures()}
        == {"A", "V", "Z", "D", "S"}
    )
    gps_layer = next(
        layer
        for layer in measurement_layers
        if {feature["type"] for feature in layer.getFeatures()} == {"G"}
    )
    lvl_layer = next(
        layer
        for layer in measurement_layers
        if {feature["type"] for feature in layer.getFeatures()} == {"L"}
    )
    point_observation_layer = next(
        layer
        for layer in measurement_layers
        if {feature["type"] for feature in layer.getFeatures()} == {"P", "Q", "R"}
    )
    assert angle_direction_distance_layer.featureCount() == 5
    assert gps_layer.featureCount() == 1
    assert lvl_layer.featureCount() == 1
    assert point_observation_layer.featureCount() == 3
    assert point_observation_layer.geometryType() == QgsWkbTypes.PointGeometry
    point_observation_features = {
        feature["type"]: feature for feature in point_observation_layer.getFeatures()
    }
    assert point_observation_features["P"]["value"] == "10"
    assert point_observation_features["P"].geometry().asPoint().x() == 20
    assert point_observation_features["P"].geometry().asPoint().y() == 10
    point_renderer = point_observation_layer.renderer()
    assert isinstance(point_renderer, QgsCategorizedSymbolRenderer)
    point_categories = {
        category.value(): category for category in point_renderer.categories()
    }
    assert set(point_categories) == {"P", "Q", "R"}
    for category in point_categories.values():
        symbol = category.symbol()
        assert symbol.symbolLayerCount() == 2
        crosshair = symbol.symbolLayer(0).properties()
        center_dot = symbol.symbolLayer(1).properties()
        assert crosshair["name"] == "cross"
        assert crosshair["size"] == "3.5"
        assert crosshair["outline_width"] == "0.2"
        assert crosshair["color"].startswith("0,0,128,255")
        assert center_dot["name"] == "circle"
        assert center_dot["size"] == "0.8"
        assert center_dot["outline_width"] == "0.2"
        assert center_dot["color"].startswith("0,0,128,255")
    ignore_index = gps_layer.fields().indexFromName("ignore")
    assert ignore_index >= 0
    gps_feature = next(gps_layer.getFeatures())
    assert gps_feature["ignore"] == ""
    assert (
        gps_layer.defaultValueDefinition(ignore_index).expression() == "''"
    )
    ignore_widget = gps_layer.editorWidgetSetup(ignore_index)
    assert ignore_widget.type() == "ValueMap"
    assert ignore_widget.config()["map"] == [
        {"no": ""},
        {"no": "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}"},
        {"yes": "*"},
    ]
    assert all(
        measurement_type.description in angle_direction_distance_layer.name()
        for measurement_type in (
            MeasurementType.HORIZONTAL_ANGLES,
            MeasurementType.VERTICAL_ANGLE,
            MeasurementType.DIRECTION_SET,
            MeasurementType.SLOPE_DISTANCE,
            MeasurementType.ZENITH_DISTANCE,
        )
    )
    assert MeasurementType.GNSS_BASELINE.description in gps_layer.name()
    assert MeasurementType.ORTHOMETRIC_HEIGHT_DIFFERENCE.description in lvl_layer.name()
    assert {
        feature["type"] for feature in angle_direction_distance_layer.getFeatures()
    } == {
        "A",
        "V",
        "Z",
        "D",
        "S",
    }
    assert gps_layer.crs().authid() == "EPSG:4326"
    type_widget = gps_layer.editorWidgetSetup(gps_layer.fields().indexFromName("type"))
    assert type_widget.type() == "ValueMap"
    type_options = type_widget.config()["map"]
    assert len(type_options) == 20
    assert type_options["Horizontal angles (uncorrelated)"] == "A"
    assert type_options["Single GNSS baseline (ΔxΔyΔz)"] == "G"
    assert type_options["Vertical angle"] == "V"
    assert type_options["Zenith distance"] == "Z"
    for field_name in ("from_stn", "to_stn", "third"):
        field_index = angle_direction_distance_layer.fields().indexFromName(
            field_name
        )
        station_widget = angle_direction_distance_layer.editorWidgetSetup(field_index)
        assert station_widget.type() == "ValueRelation"
        assert station_widget.config()["Layer"] == stations.id()
        assert station_widget.config()["Key"] == "name"
        assert station_widget.config()["Value"] == "name"
    gps_renderer = gps_layer.renderer()
    assert isinstance(gps_renderer, QgsCategorizedSymbolRenderer)
    measurement_categories = {
        category.value(): category for category in gps_renderer.categories()
    }
    assert "Z" in measurement_categories
    for category in measurement_categories.values():
        line_properties = category.symbol().symbolLayer(0).properties()
        assert line_properties["line_width"] == "0.2"
        assert line_properties["line_width_unit"] == "MM"
    sd_properties = measurement_categories["S"].symbol().symbolLayer(0).properties()
    assert sd_properties["line_color"].startswith("0,0,255,255")
    assert sd_properties["line_style"] == "solid"
    s_symbol = measurement_categories["S"].symbol()
    s_marker_line = s_symbol.symbolLayer(1)
    assert s_marker_line.properties()["placements"] == "FirstVertex"
    sd_marker = s_marker_line.subSymbol()
    assert sd_marker.symbolLayer(0).properties()["name"] == "filled_arrowhead"
    assert sd_marker.symbolLayer(0).properties()["size"] == "3"
    assert sd_marker.symbolLayer(0).properties()["offset"] == "-8,0"
    assert sd_marker.symbolLayer(0).properties()["offset_unit"] == "MM"

    hd_properties = measurement_categories["D"].symbol().symbolLayer(0).properties()
    assert hd_properties["line_color"].startswith("0,0,255,255")
    assert hd_properties["customdash"] == "2;1"
    d_symbol = measurement_categories["D"].symbol()
    d_marker_line = d_symbol.symbolLayer(1)
    assert d_marker_line.properties()["placements"] == "FirstVertex"
    d_arrow = d_marker_line.subSymbol().symbolLayer(0).properties()
    assert d_arrow["angle"] == "0"
    assert d_arrow["name"] == "arrowhead"
    assert d_arrow["size"] == "3"
    assert d_arrow["offset"] == "-8,0"
    assert d_arrow["offset_unit"] == "MM"
    v_symbol = measurement_categories["V"].symbol()
    assert v_symbol.symbolLayer(1).properties()["placements"] == "FirstVertex"
    assert v_symbol.symbolLayer(0).properties()["line_color"].startswith("0,0,255,255")
    assert (
        v_symbol.symbolLayer(1).subSymbol().symbolLayer(0).properties()["name"]
        == "right_half_triangle"
    )
    v_marker_properties = (
        v_symbol.symbolLayer(1).subSymbol().symbolLayer(0).properties()
    )
    assert v_marker_properties["offset"] == "-10.5,0"
    assert v_marker_properties["offset_unit"] == "MM"
    assert v_marker_properties["size"] == "2.5"
    z_symbol = measurement_categories["Z"].symbol()
    z_marker_properties = (
        z_symbol.symbolLayer(1).subSymbol().symbolLayer(0).properties()
    )
    assert (
        z_symbol.symbolLayer(0).properties() == v_symbol.symbolLayer(0).properties()
    )
    assert z_marker_properties["name"] == "left_half_triangle"
    assert z_marker_properties["angle"] == "180"
    assert (
        measurement_categories["A"]
        .symbol()
        .symbolLayer(0)
        .properties()["line_color"]
        .startswith("0,0,255,255")
    )
    a_symbol = measurement_categories["A"].symbol()
    a_line_properties = a_symbol.symbolLayer(0).properties()
    assert a_line_properties["line_style"] == hd_properties["line_style"]
    assert a_line_properties["customdash"] == hd_properties["customdash"]
    assert a_symbol.symbolLayerCount() == 2
    a_marker_line = a_symbol.symbolLayer(1)
    assert a_marker_line.properties()["placements"] == "FirstVertex"
    a_arrow = a_marker_line.subSymbol().symbolLayer(0).properties()
    assert d_arrow["angle"] == a_arrow["angle"]
    assert a_arrow["name"] == "arrowhead"
    assert a_arrow["size"] == "3"
    assert a_arrow["color"].startswith("0,0,255,255")
    assert a_arrow["offset"] == "-8,0"
    assert a_arrow["offset_unit"] == "MM"
    gps_properties = measurement_categories["G"].symbol().symbolLayer(0).properties()
    assert gps_properties["line_color"].startswith("255,0,0,255")
    assert gps_properties["line_style"] == "solid"
    g_marker_line = measurement_categories["G"].symbol().symbolLayer(1)
    assert g_marker_line.properties()["placements"] == "CentralPoint"
    g_marker_properties = g_marker_line.subSymbol().symbolLayer(0).properties()
    assert g_marker_properties["size"] == "3"
    assert g_marker_properties["offset"] == "0,0"
    assert g_marker_properties["offset_unit"] == "MM"
    lvl_properties = measurement_categories["L"].symbol().symbolLayer(0).properties()
    assert lvl_properties["line_color"].startswith("0,128,0,255")
    assert lvl_properties["line_style"] == "solid"
    lvl_symbol = measurement_categories["L"].symbol()
    assert lvl_symbol.symbolLayerCount() == 3
    lvl_line_offsets = [
        lvl_symbol.symbolLayer(index).properties()["offset"] for index in range(2)
    ]
    assert lvl_line_offsets == ["-0.3", "0.3"]
    lvl_marker_properties = (
        lvl_symbol.symbolLayer(2).subSymbol().symbolLayer(0).properties()
    )
    assert lvl_symbol.symbolLayer(2).properties()["placements"] == "CentralPoint"
    assert lvl_marker_properties["size"] == "3"
    assert lvl_marker_properties["offset"] == "0,0"
    gps_measurement = next(gps_layer.getFeatures())
    assert gps_measurement["referenceframe"] == "ETRS89-NOR"
    assert gps_measurement["epoch"] == "18.02.2015"
    assert gps_measurement["gpsbaseline_x"] == "1.1"
    assert gps_measurement["gpsbaseline_measurementid"] == "GPS-1"
    assert gps_measurement["gpsbaseline_gpscovariance_m33"] == "9"
    assert [field.name() for field in stations.fields()] == [
        "name",
        "constraints",
        "type",
        "coord_name",
        "x_axis",
        "y_axis",
        "height",
        "hemisphere_zone",
        "description",
    ]
    station = next(stations.getFeatures())
    assert station.geometry().asPoint().x() == 20
    assert station.geometry().asPoint().y() == 10
    assert [station[field] for field in stations.fields().names()] == [
        "AAA",
        "CCC",
        "LLH",
        "AAA-coordinate",
        "10.0000000000",
        "20.0000000000",
        "100",
        "32N",
        "Alpha station",
    ]
    measurement = next(gps_layer.getFeatures())
    assert measurement["from_stn"] == "AAA"
    assert measurement["to_stn"] == "BBB"
    assert project.mapLayers()
    group = project.layerTreeRoot().findGroup(measurement_file.stem)
    assert group is not None
    assert {node.layer() for node in group.findLayers()} == set(layers)
    measurements_group = group.findGroup("Measurements")
    assert measurements_group is not None
    assert gps_layer in {node.layer() for node in measurements_group.findLayers()}
    assert stations not in {node.layer() for node in measurements_group.findLayers()}
    xml_changed_station = ET.parse(measurement_file)
    xml_changed_station.find(".//DnaStation[Name='AAA']/StationCoord/XAxis").text = "11"
    xml_changed_station.find(".//DnaStation[Name='AAA']/StationCoord/YAxis").text = "21"
    xml_changed_station.write(
        measurement_file,
        encoding="utf-8",
        xml_declaration=True,
    )
    xml_changed_feature = _wait_for_point(stations, station.id(), (21, 11))
    assert xml_changed_feature["x_axis"] == "11.0000000000"
    assert xml_changed_feature["y_axis"] == "21.0000000000"
    xml_changed_line = next(gps_layer.getFeatures()).geometry().asPolyline()
    assert (xml_changed_line[0].x(), xml_changed_line[0].y()) == (21, 11)
    xml_changed_point = point_observation_layer.getFeature(
        point_observation_features["P"].id()
    )
    assert xml_changed_point.geometry().asPoint().x() == 21
    assert xml_changed_point.geometry().asPoint().y() == 11

    if not stations.isEditable():
        assert stations.startEditing()
    assert stations.changeGeometry(
        station.id(),
        QgsGeometry.fromPointXY(QgsPointXY(25, 15)),
    )
    assert stations.commitChanges()

    updated_xml = ET.parse(measurement_file)
    updated_station = next(
        item
        for item in updated_xml.findall(".//DnaStation")
        if item.findtext("Name") == "AAA"
    )
    assert updated_station.findtext("StationCoord/XAxis") == "15.0000000000"
    assert updated_station.findtext("StationCoord/YAxis") == "25.0000000000"
    updated_feature = stations.getFeature(station.id())
    assert updated_feature["x_axis"] == "15.0000000000"
    assert updated_feature["y_axis"] == "25.0000000000"
    updated_measurement = next(gps_layer.getFeatures())
    updated_line = updated_measurement.geometry().asPolyline()
    assert (updated_line[0].x(), updated_line[0].y()) == (25, 15)
    assert (updated_line[1].x(), updated_line[1].y()) == (40, 30)
    updated_point = point_observation_layer.getFeature(
        point_observation_features["P"].id()
    )
    assert updated_point.geometry().asPoint().x() == 25
    assert updated_point.geometry().asPoint().y() == 15

    assert stations.startEditing()
    x_axis_index = stations.fields().indexFromName("x_axis")
    assert stations.changeAttributeValue(station.id(), x_axis_index, "16")
    attribute_edited_station = stations.getFeature(station.id())
    assert attribute_edited_station.geometry().asPoint().x() == 25
    assert attribute_edited_station.geometry().asPoint().y() == 16
    attribute_edited_line = next(gps_layer.getFeatures()).geometry().asPolyline()
    assert (attribute_edited_line[0].x(), attribute_edited_line[0].y()) == (25, 16)
    assert stations.commitChanges()

    updated_xml = ET.parse(measurement_file)
    updated_station = next(
        item
        for item in updated_xml.findall(".//DnaStation")
        if item.findtext("Name") == "AAA"
    )
    assert updated_station.findtext("StationCoord/XAxis") == "16.0000000000"
    assert updated_station.findtext("StationCoord/YAxis") == "25.0000000000"
    updated_station.find("StationCoord/XAxis").text = "18"
    updated_station.find("StationCoord/YAxis").text = "26"
    updated_xml.write(measurement_file, encoding="utf-8", xml_declaration=True)

    xml_edited_station = _wait_for_point(stations, station.id(), (26, 18))
    assert xml_edited_station["x_axis"] == "18.0000000000"
    assert xml_edited_station["y_axis"] == "26.0000000000"
    xml_edited_line = next(gps_layer.getFeatures()).geometry().asPolyline()
    assert (xml_edited_line[0].x(), xml_edited_line[0].y()) == (26, 18)


def test_adjusted_coordinate_marker_is_ringed_crosshair(qgis_app):
    results = AdjustmentResults(
        coordinates=(
            AdjustedCoordinate(
                "AAA",
                "CCC",
                10.0,
                20.0,
                100.0,
                101.0,
                0.1,
                0.2,
                0.3,
            ),
        ),
        measurements=(),
    )

    layer = AdjustmentResultLayerFactory.create_coordinates(
        results,
        "Adjusted coordinates",
        QgsCoordinateReferenceSystem("EPSG:4326"),
    )
    symbol = layer.renderer().symbol()
    assert symbol.symbolLayerCount() == 3
    assert [
        symbol.symbolLayer(index).properties()["name"] for index in range(3)
    ] == ["circle", "cross", "circle"]
    assert [
        symbol.symbolLayer(index).properties()["size"] for index in range(3)
    ] == ["5", "3.5", "0.8"]


def test_adjustment_measurement_layer_keeps_point_observations(qgis_app):
    results = AdjustmentResults(
        coordinates=(
            AdjustedCoordinate(
                "AAA", "CCC", 10.0, 20.0, 100.0, 101.0, 0.1, 0.2, 0.3
            ),
        ),
        measurements=tuple(
            AdjustedMeasurement(
                measurement_type,
                "AAA",
                "",
                "",
                "",
                "1.0",
                "1.1",
                0.1,
                0.01,
                0.01,
                0.01,
                1.0,
                1.0,
                False,
            )
            for measurement_type in ("P", "Q", "R")
        ),
    )

    layer = AdjustmentResultLayerFactory.create_measurements(
        results,
        "Adjusted measurements",
        QgsCoordinateReferenceSystem("EPSG:4326"),
    )

    assert layer.featureCount() == 3
    assert {feature["type"] for feature in layer.getFeatures()} == {"P", "Q", "R"}


def test_adjustment_results_replace_existing_station_coordinates(
    tmp_path: Path,
    qgis_app,
):
    project = QgsProject()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    measurement_xml = tmp_path / "network.xml"
    measurement_xml.write_text(
        """<DnaXmlFormat>
  <DnaStation><Name>AAA</Name><Constraints>CCC</Constraints><Type>LLH</Type>
    <StationCoord><Name>AAA-coordinate</Name><XAxis>10</XAxis><YAxis>20</YAxis>
      <Height>100</Height></StationCoord>
  </DnaStation>
</DnaXmlFormat>""",
        encoding="utf-8",
    )
    project_xml = tmp_path / "network.project.xml"
    project_xml.write_text(
        """<DnaProject><Section name="Files">
  <Setting name="stn-msr-file">network.xml</Setting>
</Section></DnaProject>""",
        encoding="utf-8",
    )
    original_layers, _ = add_stn_msr_layers(project_xml, project)
    original_station_layer = original_layers[0]
    project_file = tmp_path / "network.dnaproj"
    project_file.write_text("", encoding="utf-8")
    (tmp_path / "network.simult.adj.stn.xml").write_text(
        """<DnaXmlFormat>
  <DnaStation><Name>AAA</Name><Constraints>CCC</Constraints><Type>LLH</Type>
    <StationCoord><Name>AAA-coordinate</Name><XAxis>11</XAxis><YAxis>21</YAxis>
      <Height>110</Height></StationCoord>
  </DnaStation>
</DnaXmlFormat>""",
        encoding="utf-8",
    )
    (tmp_path / "network.simult.adj.msr.xml").write_text(
        "<DnaXmlFormat />",
        encoding="utf-8",
    )

    layers, skipped = add_adjustment_result_layers(project_file, project)

    feature = next(original_station_layer.getFeatures())
    point = feature.geometry().asPoint()
    assert (point.x(), point.y()) == (21.0, 11.0)
    assert feature["x_axis"] == "11.0000000000"
    assert feature["y_axis"] == "21.0000000000"
    assert feature["height"] == "110"
    assert layers[0] is original_station_layer
    assert skipped == 0
    group = project.layerTreeRoot().findGroup("network")
    assert group is not None
    assert [
        node.layer().name()
        for node in group.findLayers()
        if node.layer() is not None
    ] == ["Stations (network)"]


def test_refresh_adjustment_outlier_layer_replaces_or_removes_stale_data(
    tmp_path: Path,
    qgis_app,
):
    project = QgsProject()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    project_file = tmp_path / "network.dnaproj"
    coordinates = (
        AdjustedCoordinate("AAA", "CCC", 10, 20, 100, 101, 0.1, 0.2, 0.3),
        AdjustedCoordinate("BBB", "CCC", 11, 21, 110, 111, 0.1, 0.2, 0.3),
    )

    def measurement(value, outlier=True):
        return AdjustedMeasurement(
            "S",
            "AAA",
            "BBB",
            "",
            "",
            value,
            value,
            0.0,
            0.1,
            0.1,
            0.1,
            1.0,
            1.0,
            outlier,
        )

    old_results = AdjustmentResults(coordinates, (measurement("old"),))
    old_layer = AdjustmentResultLayerFactory.create_measurements(
        old_results,
        "Outliers (network)",
        project.crs(),
    )
    group = project.layerTreeRoot().insertGroup(0, "network")
    project.addMapLayer(old_layer, False)
    group.addLayer(old_layer)

    results_path = tmp_path / "network.results.xml"
    AdjustmentResults(
        coordinates, (measurement("new"), measurement("regular", False))
    ).write(results_path)
    assert refresh_adjustment_outlier_layers(project_file, project)

    refreshed_layers = project.mapLayersByName("Outliers (network)")
    assert len(refreshed_layers) == 1
    refreshed_layer = refreshed_layers[0]
    assert refreshed_layer.id() != old_layer.id()
    assert [
        feature["measured"] for feature in refreshed_layer.getFeatures()
    ] == ["new"]

    AdjustmentResults(coordinates, ()).write(results_path)
    assert refresh_adjustment_outlier_layers(project_file, project)
    assert len(project.mapLayersByName("Outliers (network)")) == 1
    results_group = group.findGroup("Results")
    assert results_group is not None
    assert [node.layer().name() for node in results_group.findLayers()] == [
        "Outliers (network)"
    ]


def test_refresh_adjustment_layers_syncs_adjusted_measurements_with_results_xml(
    tmp_path: Path,
    qgis_app,
):
    project = QgsProject()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    project_file = tmp_path / "network.dnaproj"
    coordinates = (
        AdjustedCoordinate("AAA", "CCC", 10, 20, 100, 101, 0.1, 0.2, 0.3),
        AdjustedCoordinate("BBB", "CCC", 11, 21, 110, 111, 0.1, 0.2, 0.3),
    )

    def results(value):
        return AdjustmentResults(
            coordinates,
            (
                AdjustedMeasurement(
                    "S", "AAA", "BBB", "", "", value, value, 0.0, 0.1, 0.1, 0.1,
                    1.0, 1.0, False,
                ),
            ),
        )

    old_layer = AdjustmentResultLayerFactory.create_measurements(
        results("old"), "Adjusted measurements (network)", project.crs()
    )
    group = project.layerTreeRoot().insertGroup(0, "network")
    project.addMapLayer(old_layer, False)
    group.addLayer(old_layer)

    results("new").write(tmp_path / "network.results.xml")
    assert refresh_adjustment_outlier_layers(project_file, project)

    layers = project.mapLayersByName("Adjusted measurements (network)")
    assert len(layers) == 1
    assert next(layers[0].getFeatures())["measured"] == "new"


def test_run_dynadjust_import_returns_project_used_to_load_export(
    tmp_path: Path,
    monkeypatch,
    qgis_app,
):
    station_file = tmp_path / "etrs89.stn"
    measurement_file = tmp_path / "etrs89.msr"
    station_file.write_text("", encoding="utf-8")
    measurement_file.write_text("", encoding="utf-8")
    output_directory = tmp_path.resolve() / "etrs89"
    executable_directory = tmp_path / "dynadjust-bin"
    executable_directory.mkdir()
    executable = executable_directory / "import.exe"
    executable.write_text("", encoding="utf-8")
    exported_xml = """<DnaXmlFormat type="Combined File">
      <DnaStation>
        <Name>AAA</Name><Constraints>CCC</Constraints><Type>LLH</Type>
        <StationCoord><Name>AAA-coordinate</Name><XAxis>10</XAxis><YAxis>20</YAxis><Height>100</Height></StationCoord>
      </DnaStation>
    </DnaXmlFormat>"""
    monkeypatch.setenv("DYNADJUST_BIN", str(executable_directory))
    monkeypatch.delenv("DYNADJUST_IMPORT_EXE", raising=False)
    monkeypatch.setattr(
        "dynadjustplugin.services.dynadjust_import_service.shutil.which",
        lambda name: None,
    )

    def run_import(arguments, **kwargs):
        assert arguments == [
            str(executable),
            "--quiet",
            "--export-xml-files",
            "--single-xml-file",
            "--output-folder",
            str(output_directory),
            "-n",
            "etrs89",
            str(station_file.resolve()),
            str(measurement_file.resolve()),
            "-r",
            "ETRS89-NOR",
        ]
        assert kwargs["cwd"] == str(output_directory)
        assert str(executable_directory) in kwargs["env"]["PATH"].split(
            os.pathsep
        )
        (output_directory / "etrs89.xml").write_text(
            exported_xml,
            encoding="utf-8",
        )
        (output_directory / "etrs89.dnaproj").write_text(
            "#general (35) VALUE\n"
            "network-name etrs89\n"
            "#import (35) VALUE\n"
            "stn-msr-file etrs89.stn\n"
            "stn-msr-file etrs89.msr\n"
            "export-xml-files yes\n"
            "output-adj-msr 0\n"
            "export-xml-stn-file no\n"
            "single-xml-file yes\n",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(arguments, 0, "", "")

    monkeypatch.setattr(
        "dynadjustplugin.services.dynadjust_import_service.subprocess.run",
        run_import,
    )
    project = QgsProject()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))

    output_project = run_dynadjust_import(
        station_file,
        measurement_file,
        "ETRS89-NOR",
        "etrs89",
    )
    assert output_project == output_directory / "etrs89.dnaproj"
    project_text = output_project.read_text(encoding="utf-8")
    assert "stn-msr-file etrs89.xml" in project_text
    assert "etrs89.stn" not in project_text
    assert "etrs89.msr" not in project_text
    assert "output-adj-msr 1" in project_text
    assert "export-xml-stn-file yes" in project_text
    assert "export-xml-msr-file" not in project_text

    project_xml = DnaProjectConversionService().convert(output_project)
    layers, skipped = add_stn_msr_layers(project_xml, project)

    assert skipped == 0
    assert len(layers) == 1
    assert layers[0].name() == "Stations (etrs89)"
    assert layers[0].featureCount() == 1
    assert layers[0].isEditable()


def test_run_dynadjust_import_finds_executable_in_plugin_folder(
    tmp_path: Path,
    monkeypatch,
):
    plugin_directory = tmp_path / "plugin"
    services_directory = plugin_directory / "services"
    services_directory.mkdir(parents=True)
    monkeypatch.setattr(
        dynadjust_import_service,
        "__file__",
        str(services_directory / "dynadjust_import_service.py"),
    )
    monkeypatch.delenv("DYNADJUST_IMPORT_EXE", raising=False)
    monkeypatch.delenv("DYNADJUST_BIN", raising=False)
    monkeypatch.setattr(dynadjust_import_service.shutil, "which", lambda name: None)
    executable = plugin_directory / "dynadjust" / "bin" / "import.exe"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")

    assert dynadjust_import_service._find_dynadjust_import_executable() == str(
        executable.resolve()
    )

def test_run_dynadjust_adjustment_uses_project_name_and_directory(
    tmp_path: Path,
    monkeypatch,
):
    project_directory = tmp_path / "project directory"
    project_directory.mkdir()
    project_file = project_directory / "network name.dnaproj"
    project_file.write_text("", encoding="utf-8")
    executable_directory = tmp_path / "dynadjust-bin"
    executable_directory.mkdir()
    executable = executable_directory / "adjust.exe"
    executable.write_text("", encoding="utf-8")
    monkeypatch.setenv("DYNADJUST_BIN", str(executable_directory))
    monkeypatch.delenv("DYNADJUST_ADJUST_EXE", raising=False)
    monkeypatch.setattr(
        dynadjust_import_service.shutil,
        "which",
        lambda name: None,
    )

    def run_adjustment(arguments, **kwargs):
        assert arguments == [
            str(executable),
            "-p",
            str(project_file.resolve().with_name("network name.adjust-run.dnaproj")),
            "--quiet",
        ]
        assert kwargs["cwd"] == str(project_directory)
        assert str(executable_directory) in kwargs["env"]["PATH"].split(
            os.pathsep
        )
        (project_directory / "network name.simult.adj.msr.xml").write_text("")
        return subprocess.CompletedProcess(arguments, 0, "", "")

    monkeypatch.setattr(
        dynadjust_import_service.subprocess,
        "run",
        run_adjustment,
    )

    assert run_dynadjust_adjustment(project_file) == project_file.resolve()


def test_run_dynadjust_adjustment_runs_geoid_when_gsb_exists(
    tmp_path: Path,
    monkeypatch,
):
    geoid_file = tmp_path / "model.gsb"
    geoid_file.write_text("", encoding="utf-8")
    project_file = tmp_path / "network.dnaproj"
    project_file.write_text(
        "ntv2-file                          model.gsb\n", encoding="utf-8"
    )
    for name in ("adjust", "geoid"):
        executable = tmp_path / "{}.exe".format(name)
        executable.write_text("", encoding="utf-8")
        monkeypatch.setenv("DYNADJUST_{}_EXE".format(name.upper()), str(executable))
    commands = []
    monkeypatch.setattr(
        dynadjust_import_service.subprocess,
        "run",
        lambda arguments, **kwargs: commands.append(arguments)
        or subprocess.CompletedProcess(arguments, 0, "", ""),
    )

    run_dynadjust_adjustment(project_file)

    assert commands[0][1:] == [
        "network",
        "--quiet",
        "-g",
        str(geoid_file.resolve()),
    ]
    assert Path(commands[1][0]).name == "adjust.exe"


def test_run_dynadjust_adjustment_reimports_project_xml_first(
    tmp_path: Path,
    monkeypatch,
):
    (tmp_path / "network.xml").write_text("<DnaXmlFormat />", encoding="utf-8")
    project_file = tmp_path / "network.dnaproj"
    project_file.write_text("stn-msr-file network.xml\n", encoding="utf-8")
    for name in ("adjust", "import"):
        executable = tmp_path / "{}.exe".format(name)
        executable.write_text("", encoding="utf-8")
        monkeypatch.setenv("DYNADJUST_{}_EXE".format(name.upper()), str(executable))
    commands = []
    monkeypatch.setattr(
        dynadjust_import_service.subprocess,
        "run",
        lambda arguments, **kwargs: commands.append(arguments)
        or subprocess.CompletedProcess(arguments, 0, "", ""),
    )

    run_dynadjust_adjustment(project_file)

    assert Path(commands[0][0]).name == "import.exe"
    assert commands[0][1:] == ["-p", str(project_file.resolve()), "--quiet"]
    assert Path(commands[1][0]).name == "adjust.exe"


def test_run_dynadjust_adjustment_surfaces_process_failure(
    tmp_path: Path,
    monkeypatch,
):
    project_file = tmp_path / "network.dnaproj"
    project_file.write_text("", encoding="utf-8")
    executable = tmp_path / "adjust.exe"
    executable.write_text("", encoding="utf-8")
    monkeypatch.setenv("DYNADJUST_ADJUST_EXE", str(executable))
    monkeypatch.setattr(
        dynadjust_import_service.subprocess,
        "run",
        lambda arguments, **kwargs: subprocess.CompletedProcess(
            arguments,
            3,
            "",
            "adjustment failed",
        ),
    )

    with pytest.raises(RuntimeError) as error:
        run_dynadjust_adjustment(project_file)

    assert "DynAdjust adjustment failed with exit code 3." in str(error.value)
    assert "adjustment failed" in str(error.value)
