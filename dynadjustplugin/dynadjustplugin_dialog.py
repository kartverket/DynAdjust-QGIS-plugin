# -*- coding: utf-8 -*-
"""
/***************************************************************************
 dynadjustpluginDialog
                                 A QGIS plugin
 Description
                             -------------------
        copyright            : (C) 2026 by Sveinung Himle
        email                : sveinung.himle@kartverket.no
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

import os
from contextlib import contextmanager
from pathlib import Path
from xml.etree.ElementTree import ParseError

from qgis.PyQt import QtCore, QtWidgets, uic
from qgis.PyQt.QtGui import QIcon

from dynadjustplugin.controllers.dynadjust_plugin_controller import (
    DynAdjustPluginController,
    ProjectSettingsLoadError,
)
from dynadjustplugin.models.enums import ReferenceFrameName
from dynadjustplugin.settings_dialog import SettingsDialog

FORM_CLASS, _ = uic.loadUiType(
    os.path.join(os.path.dirname(__file__), "dynadjustplugin_dialog_base.ui")
)


class _DynAdjustImportWorker(QtCore.QThread):
    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(
        self,
        controller,
        station_file,
        measurement_file,
        reference_frame,
        network_name,
        geoid_file,
        parent=None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.station_file = station_file
        self.measurement_file = measurement_file
        self.reference_frame = reference_frame
        self.network_name = network_name
        self.geoid_file = geoid_file

    def run(self):
        try:
            output_project = self.controller.run_station_measurement_import(
                self.station_file,
                self.measurement_file,
                self.reference_frame,
                self.network_name,
                self.geoid_file,
            )
        except Exception as error:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(error) or type(error).__name__)
            return
        self.succeeded.emit(output_project)


class _DynAdjustAdjustmentWorker(QtCore.QThread):
    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, controller, project_file, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.project_file = project_file

    def run(self):
        try:
            project_file = self.controller.run_dynadjust_adjustment(
                self.project_file
            )
        except Exception as error:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(error) or type(error).__name__)
            return
        self.succeeded.emit(project_file)


class dynadjustpluginDialog(QtWidgets.QDialog, FORM_CLASS):  # noqa: N801
    def __init__(self, parent=None, controller=None):
        """Constructor."""
        super(dynadjustpluginDialog, self).__init__(parent)
        # Set up the user interface from Designer.
        # After setupUI you can access any designer object by doing
        # self.<objectname>, and you can use autoconnect slots - see
        # http://qt-project.org/doc/qt-4.8/designer-using-a-ui-file.html
        # #widgets-and-dialogs-with-auto-connect
        self.setupUi(self)
        icon_path = os.path.join(
            os.path.dirname(__file__),
            "resources",
            "kartverket_logo.png",
        )
        window_icon = QIcon(icon_path)
        if window_icon.isNull():
            raise RuntimeError(
                "Unable to load the Kartverket logo: {}".format(icon_path)
            )
        self.setWindowIcon(window_icon)
        self.comboBoxRR.addItems(
            [reference_frame.value for reference_frame in ReferenceFrameName]
        )
        self.comboBoxRR.setCurrentText(ReferenceFrameName.ETRS89_NOR.value)
        self.controller = (
            controller
            if controller is not None
            else DynAdjustPluginController(error_handler=self._show_service_error)
        )

        self.toolButtonStation.clicked.connect(self.select_station_file)
        self.toolButtonMeasure.clicked.connect(self.select_measurement_file)
        self.toolButtonGeoid.clicked.connect(self.select_geoid_file)
        self.toolButtonProject.clicked.connect(self.select_dna_project_file)
        self.pushButtonImport.clicked.connect(self.run_station_measurement_import)
        self.lineEditNetwork.textChanged.connect(
            lambda _text: self._update_import_enabled(self._is_operation_running())
        )
        self._update_import_enabled()
        self.pushButtonAdjust.clicked.connect(self.run_dynadjust_adjustment)
        self.pushButtonAddLayers.clicked.connect(self.add_layers_stn_msr)
        self.pushButtonAddLayersResults.clicked.connect(self.add_layers_results)
        self.pushButtonAddLayersOutliers.clicked.connect(self.add_layers_outliers)
        self.active_project_xml = None
        self.active_import_inputs = None
        self._import_worker = None
        self._adjust_worker = None
        self._wait_cursor_active = False
        self.textEditDnaFile.textChanged.connect(
            lambda: self._update_results_enabled(self._is_operation_running())
        )
        self._update_results_enabled()
        self.settings_dialog = SettingsDialog(self, self.controller)
        self.settingsButton.clicked.connect(self.show_settings_dialog)

    def run_station_measurement_import(self):
        if self._import_worker is not None or self._adjust_worker is not None:
            return
        if not self.lineEditNetwork.text().strip():
            return

        station_file = self.textEditStationFile.toPlainText().strip()
        measurement_file = self.textEditMeasureFile.toPlainText().strip()
        if not station_file or not measurement_file:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("Incomplete input files"),
                self.tr("Select both a station and a measurement file."),
            )
            return

        reference_frame = self.comboBoxRR.currentText()
        network_name = self.lineEditNetwork.text().strip()
        geoid_file = self.textEditGeoidFile.toPlainText().strip() or None
        self.active_project_xml = None
        self.active_import_inputs = None
        self.textEditDnaFile.clear()
        self._set_operation_busy(True)
        worker = _DynAdjustImportWorker(
            self.controller,
            station_file,
            measurement_file,
            reference_frame,
            network_name,
            geoid_file,
            self,
        )
        worker.succeeded.connect(self._finish_station_measurement_import)
        worker.failed.connect(self._show_import_failure)
        worker.finished.connect(self._on_import_worker_finished)
        worker.finished.connect(worker.deleteLater)
        self._import_worker = worker
        worker.start()

    def run_dynadjust_adjustment(self):
        if self._import_worker is not None or self._adjust_worker is not None:
            return

        project_file = self.textEditDnaFile.toPlainText().strip()
        if not project_file:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No project selected"),
                self.tr("Select or import a DNA project file before adjusting."),
            )
            return

        try:
            self.controller.commit_layer_edits(project_file)
        except (OSError, RuntimeError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to save layer edits"),
                str(error),
            )
            return

        self._set_operation_busy(True)
        worker = _DynAdjustAdjustmentWorker(
            self.controller,
            project_file,
            self,
        )
        worker.succeeded.connect(self._finish_dynadjust_adjustment)
        worker.failed.connect(self._show_adjustment_failure)
        worker.finished.connect(self._on_adjust_worker_finished)
        worker.finished.connect(worker.deleteLater)
        self._adjust_worker = worker
        worker.start()

    def _finish_station_measurement_import(self, output_project):
        self.textEditDnaFile.setPlainText(str(output_project))
        try:
            self.active_project_xml = self.controller.convert_project_file(
                output_project
            )
        except (OSError, ValueError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Project conversion failed"),
                str(error),
            )
            return

        self.active_import_inputs = (
            self.textEditStationFile.toPlainText().strip(),
            self.textEditMeasureFile.toPlainText().strip(),
            self.comboBoxRR.currentText(),
        )
        QtWidgets.QMessageBox.information(
            self,
            self.tr("DynAdjust import completed"),
            self.tr("Project file created at:\n{}").format(output_project),
        )

    def _finish_dynadjust_adjustment(self, project_file):
        update_error = None
        try:
            self.controller.update_stations_from_adjustment(project_file)
        except Exception as error:  # noqa: BLE001 - adjustment itself succeeded
            update_error = str(error) or type(error).__name__
        listing_error = None
        try:
            with self._busy_cursor():
                self.controller.write_adjustment_results(project_file)
        except Exception as error:  # noqa: BLE001 - adjustment itself succeeded
            listing_error = str(error) or type(error).__name__
        message = self.tr("Adjustment completed for:\n{}").format(project_file)
        if listing_error:
            message += "\n\n" + self.tr(
                "Adjustment results could not be stored:\n{}"
            ).format(listing_error)
        if update_error:
            message += "\n\n" + self.tr(
                "Station coordinates could not be updated:\n{}"
            ).format(update_error)
        QtWidgets.QMessageBox.information(
            self,
            self.tr("DynAdjust adjustment completed"),
            message,
        )

    def _show_import_failure(self, message):
        QtWidgets.QMessageBox.critical(
            self,
            self.tr("DynAdjust import failed"),
            message,
        )

    def _show_adjustment_failure(self, message):
        QtWidgets.QMessageBox.critical(
            self,
            self.tr("DynAdjust adjustment failed"),
            message,
        )

    def _on_import_worker_finished(self):
        self._import_worker = None
        self._set_operation_busy(False)

    def _on_adjust_worker_finished(self):
        self._adjust_worker = None
        self._set_operation_busy(False)

    @contextmanager
    def _busy_cursor(self):
        """Show the wait cursor around blocking work on the GUI thread."""
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        QtWidgets.QApplication.processEvents()
        try:
            yield
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _set_operation_busy(self, busy):
        if busy and not self._wait_cursor_active:
            QtWidgets.QApplication.setOverrideCursor(
                QtCore.Qt.CursorShape.WaitCursor
            )
            self._wait_cursor_active = True
        elif not busy and self._wait_cursor_active:
            QtWidgets.QApplication.restoreOverrideCursor()
            self._wait_cursor_active = False
        for widget in (
            self.toolButtonStation,
            self.toolButtonMeasure,
            self.toolButtonProject,
            self.comboBoxRR,
            self.pushButtonImport,
            self.pushButtonAdjust,
            self.pushButtonAddLayers,
            self.pushButtonAddLayersOutliers,
            self.button_box,
        ):
            widget.setEnabled(not busy)
        self._update_import_enabled(busy)
        self._update_results_enabled(busy)

    def _update_results_enabled(self, busy=False):
        project_text = self.textEditDnaFile.toPlainText().strip()
        has_results = False
        has_listing = False
        if project_text:
            project_path = Path(project_text)
            has_results = all(
                project_path.with_name(
                    "{}.simult.adj.{}.xml".format(project_path.stem, kind)
                ).is_file()
                for kind in ("stn", "msr")
            )
            has_listing = project_path.with_name(
                "{}.simult.adj".format(project_path.stem)
            ).is_file()
        self.pushButtonAddLayersResults.setEnabled(has_results and not busy)
        self.pushButtonAddLayersOutliers.setEnabled(has_listing and not busy)

    def _is_operation_running(self):
        return self._import_worker is not None or self._adjust_worker is not None

    def _update_import_enabled(self, busy=False):
        has_network = bool(self.lineEditNetwork.text().strip())
        self.pushButtonImport.setEnabled(has_network and not busy)

    def reject(self):
        if self._import_worker is not None or self._adjust_worker is not None:
            self._show_operation_in_progress_message()
            return
        super().reject()

    def closeEvent(self, event):
        if self._import_worker is not None or self._adjust_worker is not None:
            event.ignore()
            self._show_operation_in_progress_message()
            return
        super().closeEvent(event)

    def _show_operation_in_progress_message(self):
        QtWidgets.QMessageBox.information(
            self,
            self.tr("DynAdjust operation in progress"),
            self.tr("Wait for the DynAdjust operation to finish before closing."),
        )


    def add_layers_stn_msr(self):
        station_file = self.textEditStationFile.toPlainText().strip()
        measurement_file = self.textEditMeasureFile.toPlainText().strip()
        if self.active_import_inputs is not None:
            selected_inputs = (
                station_file,
                measurement_file,
                self.comboBoxRR.currentText(),
            )
            if (
                self.active_project_xml is None
                or self.active_import_inputs != selected_inputs
            ):
                QtWidgets.QMessageBox.warning(
                    self,
                    self.tr("DynAdjust import required"),
                    self.tr(
                        "Click Import... to run DynAdjust before adding layers."
                    ),
                )
                return

        elif self.active_project_xml is None:
            if bool(station_file) != bool(measurement_file):
                QtWidgets.QMessageBox.warning(
                    self,
                    self.tr("Incomplete input files"),
                    self.tr("Select both a station and a measurement file."),
                )
                return
            if station_file and measurement_file:
                QtWidgets.QMessageBox.warning(
                    self,
                    self.tr("DynAdjust import required"),
                    self.tr(
                        "Click Import... to run DynAdjust before adding layers."
                    ),
                )
                return
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No input selected"),
                self.tr(
                    "Select station and measurement files or a DNA project file."
                ),
            )
            return

        try:
            with self._busy_cursor():
                layers, skipped_measurements = (
                    self.controller.add_station_measurement_layers(
                        self.active_project_xml
                    )
                )
        except (OSError, ParseError, ValueError, RuntimeError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to load station and measurement data"),
                str(error),
            )
            return

        message = self.tr("Added {} QGIS layer(s):\n{}").format(
            len(layers),
            "\n".join(layer.name() for layer in layers),
        )
        if skipped_measurements:
            message += self.tr(
                "\nSkipped {} measurements with unknown stations."
            ).format(skipped_measurements)
        QtWidgets.QMessageBox.information(
            self,
            self.tr("Station and measurement data loaded"),
            message,
        )

    def add_layers_results(self):
        project_file = self.textEditDnaFile.toPlainText().strip()
        if not project_file:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No project selected"),
                self.tr("Select or import a DNA project file first."),
            )
            return

        try:
            with self._busy_cursor():
                layers, skipped_measurements = (
                    self.controller.add_adjustment_result_layers(project_file)
                )
        except (OSError, ParseError, ValueError, RuntimeError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to load adjustment results"),
                str(error),
            )
            return

        message = self.tr("Added {} QGIS layer(s):\n{}").format(
            len(layers),
            "\n".join(layer.name() for layer in layers),
        )
        if skipped_measurements:
            message += self.tr(
                "\nSkipped {} measurements with unknown stations."
            ).format(skipped_measurements)
        QtWidgets.QMessageBox.information(
            self,
            self.tr("Adjustment results loaded"),
            message,
        )

    def add_layers_outliers(self):
        project_file = self.textEditDnaFile.toPlainText().strip()
        if not project_file:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No project selected"),
                self.tr("Select or import a DNA project file first."),
            )
            return

        try:
            with self._busy_cursor():
                layers = self.controller.add_adjustment_outlier_layers(project_file)
        except (OSError, ParseError, ValueError, RuntimeError) as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to load outliers"),
                str(error),
            )
            return

        if layers:
            message = self.tr("Added {} QGIS layer(s):\n{}").format(
                len(layers),
                "\n".join(layer.name() for layer in layers),
            )
        else:
            message = self.tr("The adjustment has no outlier measurements.")
        QtWidgets.QMessageBox.information(
            self,
            self.tr("Outliers loaded"),
            message,
        )

    def show_settings_dialog(self):
        if self.active_project_xml is None:
            QtWidgets.QMessageBox.warning(
                self,
                self.tr("No project selected"),
                self.tr("Select a DNA project file first."),
            )
            return

        try:
            self.settings_dialog.load_project_xml(self.active_project_xml)
        except ProjectSettingsLoadError as error:
            QtWidgets.QMessageBox.critical(
                self,
                self.tr("Unable to load project settings"),
                str(error),
            )
            return

        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def select_dna_project_file(self):
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            self.tr("Select DNA project file"),
            "",
            self.tr("DNA project files (*.dnaproj)"),
        )
        if file_path:
            self.textEditDnaFile.setPlainText(file_path)
            self.active_project_xml = None
            self.active_import_inputs = None
            try:
                output_path = self.controller.convert_project_file(file_path)
            except (OSError, ValueError) as error:
                QtWidgets.QMessageBox.critical(
                    self,
                    self.tr("Project conversion failed"),
                    str(error),
                )
                return

            self.active_project_xml = output_path
            QtWidgets.QMessageBox.information(
                self,
                self.tr("Project converted"),
                self.tr("XML file created at:\n{}").format(output_path),
            )

    def select_station_file(self):
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            self.tr("Select station file"),
            "",
            self.tr("Station files (*.stn)"),
        )
        if file_path:
            self.textEditStationFile.setPlainText(file_path)
            self.active_project_xml = None
            self.active_import_inputs = None

    def select_measurement_file(self):
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            self.tr("Select measure file"),
            "",
            self.tr("Measure files (*.msr)"),
        )
        if file_path:
            self.textEditMeasureFile.setPlainText(file_path)
            self.active_project_xml = None
            self.active_import_inputs = None

    def select_geoid_file(self):
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            self.tr("Select geoid file"),
            "",
            self.tr("Geoid files (*.gsb)"),
        )
        if file_path:
            self.textEditGeoidFile.setPlainText(file_path)

    def _show_service_error(self, title, message):
        QtWidgets.QMessageBox.critical(self, self.tr(title), message)
