import os
from functools import partial
from pathlib import Path

from qgis.PyQt import uic
from qgis.PyQt import QtWidgets
from xsdata.formats.dataclass.parsers import XmlParser
from xsdata.formats.dataclass.serializers import XmlSerializer
from xsdata.formats.dataclass.serializers.config import SerializerConfig
from xsdata.exceptions import SerializerError

from dynadjustplugin.models import DnaProject
from dynadjustplugin.models.dnaproj_parser import (
    infer_setting_value_type,
    validate_setting_value,
)

SETTINGS_FORM_CLASS, _ = uic.loadUiType(
    os.path.join(os.path.dirname(__file__), "settings_dialog.ui")
)


class SettingsDialog(QtWidgets.QDialog, SETTINGS_FORM_CLASS):
    def __init__(self, parent=None):
        super(SettingsDialog, self).__init__(parent)
        self.setupUi(self)

        self.scroll_area = QtWidgets.QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.formLayoutWidget)

        dialog_layout = QtWidgets.QVBoxLayout(self)
        dialog_layout.setContentsMargins(0, 0, 0, 0)
        dialog_layout.addWidget(self.scroll_area)
        dialog_layout.addWidget(self.buttonBox)

        self._project = None
        self._xml_file = None
        self._value_fields = {}
        self._boolean_values = {}
        self._value_types = {}
        save_button = self.buttonBox.button(
            QtWidgets.QDialogButtonBox.StandardButton.Save
        )
        save_button.setText(self.tr("Save and close"))
        save_button.clicked.connect(self.save_project_xml)
        self.buttonBox.rejected.connect(self.reject)

    def load_project_xml(self, xml_file):
        project = XmlParser().parse(str(xml_file), DnaProject)

        while self.formLayout.rowCount():
            self.formLayout.removeRow(0)

        self._project = project
        self._xml_file = xml_file
        self._value_fields.clear()
        self._boolean_values.clear()
        self._value_types.clear()

        for section in project.section:
            section_label = QtWidgets.QLabel(section.name)
            section_label.setStyleSheet("font-weight: bold;")
            self.formLayout.addRow(section_label)

            for setting in section.setting:
                value = (setting.value or "").strip()
                normalized_value = value.lower()
                value_type = infer_setting_value_type(value)
                path_type = self._path_type(setting.name)
                self._value_types[id(setting)] = value_type

                if value_type == "boolean":
                    value_field = QtWidgets.QCheckBox()
                    boolean_values = (
                        ("yes", "no")
                        if normalized_value in ("yes", "no")
                        else ("true", "false")
                    )
                    value_field.setChecked(
                        normalized_value in ("yes", "true")
                    )
                    self._boolean_values[id(setting)] = boolean_values
                else:
                    value_field = QtWidgets.QLineEdit(value)

                value_field.setToolTip(setting.value or "")
                if path_type is not None:
                    if isinstance(value_field, QtWidgets.QLineEdit):
                        value_field.setReadOnly(True)
                    field_widget = QtWidgets.QWidget()
                    field_layout = QtWidgets.QHBoxLayout(field_widget)
                    field_layout.setContentsMargins(0, 0, 0, 0)
                    field_layout.addWidget(value_field, 1)

                    browse_button = QtWidgets.QToolButton()
                    browse_button.setText("Browse...")
                    browse_button.clicked.connect(
                        partial(
                            self.browse_path,
                            value_field,
                            setting.name,
                            path_type,
                        )
                    )
                    field_layout.addWidget(browse_button)
                    self.formLayout.addRow(setting.name, field_widget)
                else:
                    self.formLayout.addRow(setting.name, value_field)
                self._value_fields[id(setting)] = value_field

        self.setWindowTitle("Project settings - {}".format(project.source))

    @staticmethod
    def _path_type(setting_name):
        lowered_name = setting_name.lower()
        if lowered_name.endswith("-folder"):
            return "folder"
        if lowered_name.endswith("-file"):
            return "file"
        return None

    def browse_path(self, value_field, setting_name, path_type, _checked=False):
        initial_path = Path(self._xml_file).parent
        current_value = value_field.text().strip()
        if current_value:
            current_path = Path(current_value)
            if not current_path.is_absolute():
                current_path = initial_path / current_path
            if path_type == "folder" and current_path.is_dir():
                initial_path = current_path
            elif current_path.parent.is_dir():
                initial_path = current_path.parent

        if path_type == "folder":
            selected_path = QtWidgets.QFileDialog.getExistingDirectory(
                self,
                self.tr("Select folder for {}").format(setting_name),
                str(initial_path),
            )
        else:
            selected_path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self,
                self.tr("Select file for {}").format(setting_name),
                str(initial_path),
                self.tr("All files (*)"),
            )

        if selected_path:
            value_field.setText(selected_path)

    def save_project_xml(self) -> str | None:
        if self._project is None or self._xml_file is None:
            error_message = "Load a project before saving settings."
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No project loaded"),
                self.tr(error_message),
            )
            return error_message

        new_values = {}
        errors = []
        for section in self._project.section:
            for setting in section.setting:
                value_field = self._value_fields[id(setting)]
                boolean_values = self._boolean_values.get(id(setting))
                if boolean_values is None:
                    value_type = self._value_types[id(setting)]
                    value, validation_error = validate_setting_value(
                        value_field.text(), value_type
                    )
                    if validation_error is not None:
                        errors.append(
                            "[{}] {}: {} (value {!r}).".format(
                                section.name,
                                setting.name,
                                validation_error,
                                value_field.text(),
                            )
                        )
                        continue
                else:
                    value = (
                        boolean_values[0]
                        if value_field.isChecked()
                        else boolean_values[1]
                    )
                new_values[id(setting)] = value

        if errors:
            error_message = "Invalid setting values:\n{}".format(
                "\n".join(errors)
            )
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("Invalid setting values"),
                error_message,
            )
            return error_message

        for section in self._project.section:
            for setting in section.setting:
                setting.value = new_values[id(setting)]

        try:
            serializer = XmlSerializer(config=SerializerConfig(indent="  "))
            xml_content = serializer.render(self._project)
            with open(self._xml_file, "w", encoding="utf-8") as output:
                output.write(xml_content)
        except (OSError, SerializerError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to save project settings"),
                str(error),
            )
            return str(error)

        QtWidgets.QMessageBox.information(
            self,
            self.tr("Settings saved"),
            self.tr("Settings saved to:\n{}").format(self._xml_file),
        )
        self.accept()
        return None