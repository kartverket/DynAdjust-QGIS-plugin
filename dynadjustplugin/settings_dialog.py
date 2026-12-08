import os
from functools import partial
from pathlib import Path

from qgis.PyQt import QtWidgets, uic

from dynadjustplugin.controllers.dynadjust_plugin_controller import (
    DynAdjustPluginController,
    InvalidProjectSettingsError,
    ProjectSettingsSaveError,
)

SETTINGS_FORM_CLASS, _ = uic.loadUiType(
    os.path.join(os.path.dirname(__file__), "settings_dialog.ui")
)


class SettingsDialog(QtWidgets.QDialog, SETTINGS_FORM_CLASS):
    def __init__(self, parent=None, controller=None):
        super(SettingsDialog, self).__init__(parent)
        self.setupUi(self)
        self.controller = (
            controller if controller is not None else DynAdjustPluginController()
        )

        self.formLayout = QtWidgets.QFormLayout(self.widgetSettings)
        self.scroll_area = QtWidgets.QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.widgetSettings)

        dialog_layout = QtWidgets.QVBoxLayout(self)
        dialog_layout.setContentsMargins(0, 0, 0, 0)
        dialog_layout.addWidget(self.scroll_area)
        dialog_layout.addWidget(self.buttonBox)

        self._project = None
        self._xml_file = None
        self._value_fields = {}
        save_button = self.buttonBox.button(
            QtWidgets.QDialogButtonBox.StandardButton.Save
        )
        save_button.setText(self.tr("Save and close"))
        save_button.clicked.connect(self.save_project_xml)
        self.buttonBox.rejected.connect(self.reject)

    def load_project_xml(self, xml_file):
        project = self.controller.load_project_settings(xml_file)

        while self.formLayout.rowCount():
            self.formLayout.removeRow(0)

        self._project = project
        self._xml_file = xml_file
        self._value_fields.clear()

        for section in project.section:
            section_label = QtWidgets.QLabel(section.name)
            section_label.setStyleSheet("font-weight: bold;")
            self.formLayout.addRow(section_label)

            for setting in section.setting:
                value = (setting.value or "").strip()
                normalized_value = value.lower()
                path_type = self._path_type(setting.name)

                if normalized_value in ("yes", "no", "true", "false"):
                    value_field = QtWidgets.QCheckBox()
                    value_field.setChecked(normalized_value in ("yes", "true"))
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
        for section in self._project.section:
            for setting in section.setting:
                value_field = self._value_fields[id(setting)]
                new_values[id(setting)] = (
                    value_field.isChecked()
                    if isinstance(value_field, QtWidgets.QCheckBox)
                    else value_field.text()
                )

        try:
            self.controller.save_project_settings(
                self._project,
                self._xml_file,
                new_values,
            )
        except InvalidProjectSettingsError as error:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("Invalid setting values"),
                str(error),
            )
            return str(error)
        except ProjectSettingsSaveError as error:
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
