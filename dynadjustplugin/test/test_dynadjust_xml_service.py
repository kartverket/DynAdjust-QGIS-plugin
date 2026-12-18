from dynadjustplugin.models import NetworkData
from dynadjustplugin.models.coordinate_format import (
    decimal_degrees_to_packed_dms,
)
from dynadjustplugin.services.dynadjust_xml_service import DynAdjustXmlService


def test_load_project_network_returns_model_records(tmp_path):
    measurement_file = tmp_path / "network.xml"
    measurement_file.write_text(
        """<DnaXmlFormat>
  <DnaStation>
    <Name>AAA</Name><Constraints>CCC</Constraints><Type>LLH</Type>
    <StationCoord><Name>AAA-coordinate</Name><XAxis>10</XAxis><YAxis>20</YAxis></StationCoord>
  </DnaStation>
  <DnaStation>
    <Name>BBB</Name><Constraints>FFF</Constraints><Type>LLH</Type>
    <StationCoord><Name>BBB-coordinate</Name><XAxis>30</XAxis><YAxis>40</YAxis></StationCoord>
  </DnaStation>
  <DnaMeasurement>
    <Type>G</Type><Ignore>true</Ignore><First>AAA</First><Second>BBB</Second>
    <GPSBaseline><X>1.25</X></GPSBaseline>
  </DnaMeasurement>
  <DnaMeasurement><Type>P</Type><First>AAA</First><Value>10</Value></DnaMeasurement>
  <DnaMeasurement><Type>Q</Type><First>AAA</First><Value>20</Value></DnaMeasurement>
  <DnaMeasurement><Type>R</Type><First>AAA</First><Value>30</Value></DnaMeasurement>
  <DnaMeasurement>
    <Type>S</Type><First>missing</First><Second>BBB</Second>
  </DnaMeasurement>
</DnaXmlFormat>""",
        encoding="utf-8",
    )
    project_file = tmp_path / "network.project.xml"
    project_file.write_text(
        """<DnaProject><Section name="Files">
  <Setting name="stn-msr-file">network.xml</Setting>
</Section></DnaProject>""",
        encoding="utf-8",
    )

    measurement_path, network = DynAdjustXmlService().load_project_network(project_file)

    assert measurement_path == measurement_file
    assert isinstance(network, NetworkData)
    assert network.stations[0].point_x == 20
    assert network.stations[0].point_y == 10
    assert network.measurements[0].attributes["gpsbaseline_x"] == "1.25"
    assert network.measurements[0].attributes["ignore"] == "*"
    assert [measurement.type_code for measurement in network.measurements[1:]] == [
        "P",
        "Q",
        "R",
    ]
    assert all(not measurement.to_station for measurement in network.measurements[1:])
    assert network.skipped_measurements == 1


def test_llh_and_llh_station_coordinates_are_decimal_in_network_records(tmp_path):
    measurement_file = tmp_path / "network.xml"
    measurement_file.write_text(
        """<DnaXmlFormat>
  <DnaStation><Name>upper</Name><Constraints>CCC</Constraints><Type>LLH</Type>
    <StationCoord><Name>upper-coordinate</Name><XAxis>60.3012345678</XAxis><YAxis>-120.3045678901</YAxis></StationCoord>
  </DnaStation>
  <DnaStation><Name>mixed</Name><Constraints>CCC</Constraints><Type>LLh</Type>
    <StationCoord><Name>mixed-coordinate</Name><XAxis>-0.1234567890</XAxis><YAxis>10.0000000000</YAxis></StationCoord>
  </DnaStation>
  <DnaStation><Name>projected</Name><Constraints>CCC</Constraints><Type>XYZ</Type>
    <StationCoord><Name>projected-coordinate</Name><XAxis>60.3012345678</XAxis><YAxis>20</YAxis></StationCoord>
  </DnaStation>
</DnaXmlFormat>""",
        encoding="utf-8",
    )

    _, network = DynAdjustXmlService().load_measurement_network(measurement_file)

    upper, mixed, projected = network.stations
    assert upper.x_axis == "60.5034293550"
    assert upper.y_axis == "-120.5126885836"
    assert (upper.point_x, upper.point_y) == (-120.5126885836, 60.503429355)
    assert mixed.x_axis == "-0.2096021917"
    assert mixed.y_axis == "10.0000000000"
    assert projected.x_axis == "60.3012345678"
    assert projected.y_axis == "20"


def test_decimal_degrees_are_stored_as_packed_dms():
    assert decimal_degrees_to_packed_dms("60.5034293550") == "60.3012345678"
    assert decimal_degrees_to_packed_dms("-120.5126885836") == "-120.3045678901"
    assert decimal_degrees_to_packed_dms("-0.2096021917") == "-0.1234567890"
    assert decimal_degrees_to_packed_dms("12.99999999996") == "13.0000000000"
