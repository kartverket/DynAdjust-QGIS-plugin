from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

from qgis.PyQt import QtWidgets
from qgis.PyQt.QtCore import QCoreApplication

from dynadjustplugin.dynadjustplugin_dialog import dynadjustpluginDialog


def _wait_for_import(dialog):
    deadline = monotonic() + 3
    while dialog._import_worker is not None and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(0.01)
    QCoreApplication.processEvents()
    assert dialog._import_worker is None


def test_add_layer_button_imports_the_selected_project(monkeypatch, qgis_app):
    project_xml = "project.xml"
    layer = Mock()
    layer.name.return_value = "Stations"
    controller = Mock()
    controller.add_station_measurement_layers.return_value = ([layer], 0)
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "information",
        lambda *args: None,
    )
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.active_project_xml = project_xml

    try:
        dialog.AddLayer.click()
    finally:
        dialog.close()

    controller.add_station_measurement_layers.assert_called_once_with(project_xml)


def test_import_button_converts_generated_project_for_add_layer(
    monkeypatch,
    qgis_app,
):
    station_file = "C:/data/etrs89.stn"
    measurement_file = "C:/data/etrs89.msr"
    output_project = "C:/data/dynadjust_import/etrs89/etrs89.dnaproj"
    project_xml = "C:/data/dynadjust_import/etrs89/etrs89.project.xml"
    layer = Mock()
    layer.name.return_value = "Stations"
    controller = Mock()
    controller.run_station_measurement_import.return_value = output_project
    controller.convert_project_file.return_value = project_xml
    controller.add_station_measurement_layers.return_value = ([layer], 0)
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "information",
        lambda *args: None,
    )
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText(station_file)
    dialog.textEditMeasureFile.setPlainText(measurement_file)

    try:
        dialog.pushButtonImport.click()
        _wait_for_import(dialog)
        controller.run_station_measurement_import.assert_called_once_with(
            station_file,
            measurement_file,
            "ETRS89-NOR",
        )
        controller.convert_project_file.assert_called_once_with(output_project)
        assert dialog.textEditDnaFile.toPlainText() == output_project
        assert dialog.active_project_xml == project_xml
        assert dialog.active_import_inputs == (
            station_file,
            measurement_file,
            "ETRS89-NOR",
        )
        dialog.AddLayer.click()
    finally:
        dialog.close()

    controller.add_station_measurement_layers.assert_called_once_with(project_xml)


def test_import_button_runs_dynadjust_without_blocking_dialog(
    monkeypatch,
    qgis_app,
):
    station_file = "C:/data/etrs89.stn"
    measurement_file = "C:/data/etrs89.msr"
    output_project = "C:/data/dynadjust_import/etrs89/etrs89.dnaproj"
    project_xml = "C:/data/dynadjust_import/etrs89/etrs89.project.xml"
    import_started = Event()
    allow_import_to_finish = Event()

    def run_import(*args):
        import_started.set()
        allow_import_to_finish.wait(timeout=2)
        return output_project

    controller = Mock()
    controller.run_station_measurement_import.side_effect = run_import
    controller.convert_project_file.return_value = project_xml
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "information",
        lambda *args: None,
    )
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText(station_file)
    dialog.textEditMeasureFile.setPlainText(measurement_file)

    try:
        dialog.pushButtonImport.click()
        assert import_started.wait(timeout=1)
        assert not allow_import_to_finish.is_set()
        assert not dialog.pushButtonImport.isEnabled()

        allow_import_to_finish.set()
        _wait_for_import(dialog)

        assert dialog.active_project_xml == project_xml
    finally:
        allow_import_to_finish.set()
        _wait_for_import(dialog)
        dialog.close()


def test_import_button_reports_background_failure(monkeypatch, qgis_app):
    controller = Mock()
    controller.run_station_measurement_import.side_effect = RuntimeError(
        "DynAdjust import failed."
    )
    critical = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", critical)
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText("C:/data/etrs89.stn")
    dialog.textEditMeasureFile.setPlainText("C:/data/etrs89.msr")

    try:
        dialog.pushButtonImport.click()
        _wait_for_import(dialog)
        critical.assert_called_once_with(
            dialog,
            "DynAdjust import failed",
            "DynAdjust import failed.",
        )
        assert dialog.pushButtonImport.isEnabled()
    finally:
        dialog.close()


def test_import_button_rejects_partial_file_input(monkeypatch, qgis_app):
    controller = Mock()
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText("C:/data/etrs89.stn")
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)

    try:
        dialog.pushButtonImport.click()
    finally:
        dialog.close()

    warning.assert_called_once()
    controller.run_station_measurement_import.assert_not_called()
