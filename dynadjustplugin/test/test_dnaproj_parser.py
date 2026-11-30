import xml.etree.ElementTree as ET

from xsdata.formats.dataclass.serializers import XmlSerializer

from dynadjustplugin.models import DnaProject, DnaProjectSection, DnaProjectSetting
from dynadjustplugin.models.dnaproj_parser import (
    convert_dnaproj_to_xml,
    infer_setting_value_type,
    validate_setting_value,
)


def test_convert_dnaproj_to_xml_preserves_settings_and_empty_values(tmp_path):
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

    output_path = convert_dnaproj_to_xml(project_file)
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
    assert root.findtext("./Section[@name='import']/Setting[@name='reference-frame']") == (
        "ETRS89-NOR"
    )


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
    assert root.findtext("./Section/Setting[@name='geo-file']") is None


def test_setting_value_validation():
    assert infer_setting_value_type("yes") == "boolean"
    assert infer_setting_value_type("12") == "integer"
    assert infer_setting_value_type("0.3") == "float"
    assert infer_setting_value_type("etrs89") == "text"
    assert infer_setting_value_type("") == "text"

    assert validate_setting_value("12", "integer") == ("12", None)
    assert validate_setting_value("twelve", "integer")[1] == "expected an integer"
    assert validate_setting_value("2", "float") == ("2.0", None)
    assert validate_setting_value("NaN", "float")[1] == "expected a number"
    assert validate_setting_value("yes", "boolean") == ("yes", None)
    assert validate_setting_value("maybe", "boolean")[1] == (
        "expected yes, no, true, or false"
    )
