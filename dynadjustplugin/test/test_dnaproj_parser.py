import xml.etree.ElementTree as ET

import pytest
from xsdata.formats.dataclass.serializers import XmlSerializer

from dynadjustplugin.models import DnaProject, DnaProjectSection, DnaProjectSetting
from dynadjustplugin.services.dnaproj_conversion_service import (
    DnaProjectConversionService,
)
from dynadjustplugin.services.project_settings_service import ProjectSettingsService


def test_convert_dnaproj_to_xml_preserves_settings_and_empty_values(tmp_path):
    conversion_service = DnaProjectConversionService()
    project_file = tmp_path / "example.dnaproj"
    project_file.write_text(
        "# example project\n"
        "#general (35) VALUE\n"
        "------------------------------------------\n"
        "network-name                       etrs89\n"
        "input-folder                      C:\\\\data files\n"
        "geo-file\n"
        "#import (35) VALUE\n"
        "------------------------------------------\n"
        "reference-frame                   ETRS89-NOR\n",
        encoding="utf-8",
    )

    output_path = conversion_service.convert(project_file)
    root = ET.parse(output_path).getroot()

    assert output_path.name == "example.project.xml"
    assert root.tag == "DnaProject"
    assert root.attrib["source"] == "example.dnaproj"
    settings = {
        setting.attrib["name"]: setting.text
        for setting in root.findall("./Section[@name='general']/Setting")
    }
    assert settings == {
        "network-name": "etrs89",
        "input-folder": "C:\\\\data files",
        "geo-file": None,
    }
    assert root.findtext(
        "./Section[@name='import']/Setting[@name='reference-frame']"
    ) == ("ETRS89-NOR")


def test_convert_dnaproj_replaces_stn_msr_files_with_network_xml(tmp_path):
    project_file = tmp_path / "other.dnaproj"
    (tmp_path / "etrs89.xml").write_text("<DnaXmlFormat />", encoding="utf-8")
    project_file.write_text(
        "#general (35) VALUE\n"
        "network-name                       etrs89\n"
        "#import (35) VALUE\n"
        "stn-msr-file                      etrs89.stn\n"
        "stn-msr-file                      etrs89.msr\n"
        "reference-frame                   ETRS89-NOR\n",
        encoding="utf-8",
    )

    output_path = DnaProjectConversionService().convert(project_file)

    text = project_file.read_text(encoding="utf-8")
    assert text.count("stn-msr-file") == 1
    assert "stn-msr-file                      etrs89.xml\n" in text
    assert "reference-frame                   ETRS89-NOR" in text
    root = ET.parse(output_path).getroot()
    assert root.findtext(
        "./Section[@name='import']/Setting[@name='stn-msr-file']"
    ) == "etrs89.xml"


def test_convert_dnaproj_uses_last_value_for_duplicate_setting(tmp_path):
    project_file = tmp_path / "duplicate.dnaproj"
    project_file.write_text(
        "#general (35) VALUE\n"
        "network-name etrs89-old\n"
        "network-name etrs89\n",
        encoding="utf-8",
    )

    output_path = DnaProjectConversionService().convert(project_file)
    root = ET.parse(output_path).getroot()
    settings = root.findall("./Section[@name='general']/Setting[@name='network-name']")

    assert len(settings) == 1
    assert settings[0].text == "etrs89"


def test_dnaproj_model_serializes_to_project_xml():
    project = DnaProject(
        source="etrs89.dnaproj",
        section=[
            DnaProjectSection(
                name="general",
                setting=[
                    DnaProjectSetting(name="network-name", value="etrs89"),
                    DnaProjectSetting(name="geo-file"),
                ],
            )
        ],
    )

    root = ET.fromstring(XmlSerializer().render(project))

    assert root.tag == "DnaProject"
    assert root.attrib == {"source": "etrs89.dnaproj"}
    assert root.findtext("./Section/Setting[@name='network-name']") == "etrs89"
    assert root.find("./Section/Setting[@name='geo-file']") is not None
    assert not root.findtext("./Section/Setting[@name='geo-file']")


def test_setting_value_validation():
    settings_service = ProjectSettingsService()
    assert settings_service.infer_setting_value_type("yes") == "boolean"
    assert settings_service.infer_setting_value_type("12") == "integer"
    assert settings_service.infer_setting_value_type("0.3") == "float"
    assert settings_service.infer_setting_value_type("etrs89") == "text"
    assert settings_service.infer_setting_value_type("") == "text"

    assert settings_service.validate_setting_value("12", "integer") == ("12", None)
    assert (
        settings_service.validate_setting_value("twelve", "integer")[1]
        == "expected an integer"
    )
    assert settings_service.validate_setting_value("2", "float") == ("2.0", None)
    assert (
        settings_service.validate_setting_value("NaN", "float")[1]
        == "expected a number"
    )
    assert settings_service.validate_setting_value("yes", "boolean") == ("yes", None)
    assert settings_service.validate_setting_value("maybe", "boolean")[1] == (
        "expected yes, no, true, or false"
    )


def test_settings_service_saves_validated_values(tmp_path):
    project_xml = tmp_path / "settings.xml"
    project_xml.write_text(
        """<DnaProject source="network.dnaproj">
  <Section name="general">
    <Setting name="iterations">12</Setting>
    <Setting name="enabled">yes</Setting>
  </Section>
</DnaProject>""",
        encoding="utf-8",
    )
    service = ProjectSettingsService()
    project = service.load(project_xml)
    settings = project.section[0].setting
    assert project.section[1].setting[0].name == "a-priori-stdev"
    assert project.section[1].setting[0].value == "1.0"

    service.save(
        project,
        project_xml,
        {
            id(settings[0]): "13",
            id(settings[1]): False,
            id(project.section[1].setting[0]): "2.5",
        },
    )

    saved_root = ET.parse(project_xml).getroot()
    assert saved_root.findtext("./Section/Setting[@name='iterations']") == "13"
    assert saved_root.findtext("./Section/Setting[@name='enabled']") == "no"
    assert saved_root.findtext("./Section/Setting[@name='a-priori-stdev']") == "2.5"
