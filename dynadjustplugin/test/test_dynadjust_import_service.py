from pathlib import Path

from qgis.core import QgsCoordinateReferenceSystem, QgsProject

from dynadjustplugin.services.dynadjust_import_service import add_stn_msr_layers


def test_add_stn_msr_layers_creates_point_and_line_layers(tmp_path: Path, qgis_app):
    measurement_file = tmp_path / "network.xml"
    measurement_file.write_text(
        """<DnaXmlFormat type="Combined File">
  <DnaStation>
    <StationCoord><Name>AAA</Name><XAxis>10</XAxis><YAxis>20</YAxis></StationCoord>
  </DnaStation>
  <DnaStation>
    <StationCoord><Name>BBB</Name><XAxis>30</XAxis><YAxis>40</YAxis></StationCoord>
  </DnaStation>
  <DnaMeasurement>
    <Type>G</Type><First>AAA</First><Second>BBB</Second>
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
    assert len(layers) == 2
    stations, measurements = layers
    assert stations.featureCount() == 2
    assert measurements.featureCount() == 1
    assert stations.crs().authid() == "EPSG:4326"
    assert measurements.crs().authid() == "EPSG:4326"
    assert next(stations.getFeatures()).geometry().asPoint().x() == 10
    measurement = next(measurements.getFeatures())
    assert measurement["from_stn"] == "AAA"
    assert measurement["to_stn"] == "BBB"
    assert project.mapLayers()
