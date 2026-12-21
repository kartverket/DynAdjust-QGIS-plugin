"""Load, validate, and save DynAdjust project settings."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Mapping

from xsdata.exceptions import ParserError, SerializerError
from xsdata.formats.dataclass.parsers import XmlParser
from xsdata.formats.dataclass.serializers import XmlSerializer
from xsdata.formats.dataclass.serializers.config import SerializerConfig

from dynadjustplugin.models import DnaProject
from dynadjustplugin.models.dnaproj_xml import DnaProjectSection, DnaProjectSetting

A_PRIORI_STDEV = "a-priori-stdev"
DEFAULT_A_PRIORI_STDEV = "1.0"

_BOOLEAN_VALUES = {"yes", "no", "true", "false"}
_INTEGER_VALUE = re.compile(r"[+-]?\d+")
_FLOAT_VALUE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


class ProjectSettingsLoadError(ValueError):
    pass


class InvalidProjectSettingsError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Invalid setting values:\n{}".format("\n".join(errors)))


class ProjectSettingsSaveError(RuntimeError):
    pass


class ProjectSettingsService:
    def load(self, xml_file: str | Path) -> DnaProject:
        try:
            project = XmlParser().parse(str(xml_file), DnaProject)
        except (OSError, ParserError, ValueError) as error:
            raise ProjectSettingsLoadError(str(error)) from error
        self._ensure_a_priori_stdev(project)
        return project

    @staticmethod
    def _ensure_a_priori_stdev(project: DnaProject) -> None:
        """Offer the placeholder a-priori-stdev setting when the file lacks it."""
        if any(
            setting.name == A_PRIORI_STDEV
            for section in project.section
            for setting in section.setting
        ):
            return
        section = next(
            (item for item in project.section if item.name == "adjust"), None
        )
        if section is None:
            section = DnaProjectSection(name="adjust")
            project.section.append(section)
        section.setting.append(
            DnaProjectSetting(name=A_PRIORI_STDEV, value=DEFAULT_A_PRIORI_STDEV)
        )

    def save(
        self,
        project: DnaProject,
        xml_file: str | Path,
        values: Mapping[int, str | bool],
    ) -> None:
        new_values = {}
        errors = []
        for section in project.section:
            for setting in section.setting:
                key = id(setting)
                if key not in values:
                    raise ValueError(
                        "No edited value was provided for setting {!r}.".format(
                            setting.name
                        )
                    )
                input_value = values[key]
                if isinstance(input_value, bool):
                    original = (setting.value or "").strip().lower()
                    choices = (
                        ("yes", "no")
                        if original in ("yes", "no")
                        else ("true", "false")
                    )
                    value = choices[0] if input_value else choices[1]
                else:
                    value, validation_error = self.validate_setting_value(
                        input_value,
                        self.infer_setting_value_type(setting.value),
                    )
                    if validation_error is not None:
                        errors.append(
                            "[{}] {}: {} (value {!r}).".format(
                                section.name,
                                setting.name,
                                validation_error,
                                input_value,
                            )
                        )
                        continue
                new_values[key] = value

        if errors:
            raise InvalidProjectSettingsError(errors)

        for section in project.section:
            for setting in section.setting:
                setting.value = new_values[id(setting)]

        try:
            serializer = XmlSerializer(config=SerializerConfig(indent="  "))
            xml_content = serializer.render(project)
            with open(xml_file, "w", encoding="utf-8") as output:
                output.write(xml_content)
        except (OSError, SerializerError) as error:
            raise ProjectSettingsSaveError(str(error)) from error

    @staticmethod
    def infer_setting_value_type(value: str | None) -> str:
        normalized = (value or "").strip()
        lowered = normalized.lower()
        if lowered in _BOOLEAN_VALUES:
            return "boolean"
        if _INTEGER_VALUE.fullmatch(normalized):
            return "integer"
        if _FLOAT_VALUE.fullmatch(normalized):
            return "float"
        return "text"

    @staticmethod
    def validate_setting_value(
        value: str, expected_type: str
    ) -> tuple[str | None, str | None]:
        normalized = value.strip()

        if expected_type == "boolean":
            if normalized.lower() in _BOOLEAN_VALUES:
                return normalized, None
            return None, "expected yes, no, true, or false"
        if expected_type == "integer":
            if not _INTEGER_VALUE.fullmatch(normalized):
                return None, "expected an integer"
            return normalized, None
        if expected_type == "float":
            if not _FLOAT_VALUE.fullmatch(normalized):
                return None, "expected a number"
            try:
                number = Decimal(normalized)
            except InvalidOperation:
                return None, "expected a number"
            if not number.is_finite():
                return None, "expected a finite number"
            if "." not in normalized and "e" not in normalized.lower():
                normalized += ".0"
            return normalized, None
        if expected_type == "text":
            return value, None
        raise ValueError("Unknown setting value type: {}".format(expected_type))
