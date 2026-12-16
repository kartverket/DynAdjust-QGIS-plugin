from dynadjustplugin.models import NetworkData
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
    assert network.measurements[0].attributes["ignore"] == "false"
    assert [measurement.type_code for measurement in network.measurements[1:]] == [
        "P",
        "Q",
        "R",
    ]
    assert all(not measurement.to_station for measurement in network.measurements[1:])
    assert network.skipped_measurements == 1
