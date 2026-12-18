from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

from qgis.PyQt import QtWidgets
from qgis.PyQt.QtCore import QCoreApplication

from dynadjustplugin.gui.dynadjustplugin_dialog import dynadjustpluginDialog


def _wait_for_import(dialog):
    deadline = monotonic() + 3
    while dialog._import_worker is not None and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(0.01)
    QCoreApplication.processEvents()
    assert dialog._import_worker is None


def _wait_for_adjustment(dialog):
    deadline = monotonic() + 3
    while dialog._adjust_worker is not None and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(0.01)
    QCoreApplication.processEvents()
    assert dialog._adjust_worker is None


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
        dialog.pushButtonAddLayers.click()
    finally:
        dialog.close()

    controller.add_station_measurement_layers.assert_called_once_with(project_xml)


def test_import_button_converts_generated_project_for_add_layer(
    monkeypatch,
    qgis_app,
):
    station_file = "C:/data/etrs89.stn"
    measurement_file = "C:/data/etrs89.msr"
    output_project = "C:/data/etrs89/etrs89.dnaproj"
    project_xml = "C:/data/etrs89/etrs89.project.xml"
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
    dialog.lineEditNetwork.setText("etrs89")

    try:
        dialog.pushButtonImport.click()
        _wait_for_import(dialog)
        controller.run_station_measurement_import.assert_called_once_with(
            station_file,
            measurement_file,
            "ETRS89-NOR",
            "etrs89",
            None,
        )
        controller.convert_project_file.assert_called_once_with(output_project)
        assert dialog.textEditDnaFile.toPlainText() == output_project
        assert dialog.active_project_xml == project_xml
        assert dialog.active_import_inputs == (
            station_file,
            measurement_file,
            "ETRS89-NOR",
        )
        dialog.pushButtonAddLayers.click()
    finally:
        dialog.close()

    controller.add_station_measurement_layers.assert_called_once_with(project_xml)


def test_import_button_runs_dynadjust_without_blocking_dialog(
    monkeypatch,
    qgis_app,
):
    station_file = "C:/data/etrs89.stn"
    measurement_file = "C:/data/etrs89.msr"
    output_project = "C:/data/etrs89/etrs89.dnaproj"
    project_xml = "C:/data/etrs89/etrs89.project.xml"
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
    dialog.lineEditNetwork.setText("etrs89")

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
    dialog.lineEditNetwork.setText("etrs89")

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
    dialog.lineEditNetwork.setText("etrs89")
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)

    try:
        dialog.pushButtonImport.click()
    finally:
        dialog.close()

    warning.assert_called_once()
    controller.run_station_measurement_import.assert_not_called()


def test_adjust_button_runs_the_selected_project_in_a_worker(
    monkeypatch,
    qgis_app,
):
    project_file = "C:/data/etrs89/etrs89.dnaproj"
    adjustment_started = Event()
    allow_adjustment_to_finish = Event()

    def run_adjustment(selected_project):
        assert selected_project == project_file
        adjustment_started.set()
        allow_adjustment_to_finish.wait(timeout=2)
        return project_file

    controller = Mock()
    controller.run_dynadjust_adjustment.side_effect = run_adjustment
    information = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", information)
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditDnaFile.setPlainText(project_file)

    try:
        dialog.pushButtonAdjust.click()
        assert adjustment_started.wait(timeout=1)
        assert not dialog.pushButtonAdjust.isEnabled()
        assert not dialog.pushButtonImport.isEnabled()

        allow_adjustment_to_finish.set()
        _wait_for_adjustment(dialog)

        controller.run_dynadjust_adjustment.assert_called_once_with(project_file)
        information.assert_called_once_with(
            dialog,
            "DynAdjust adjustment completed",
            "Adjustment completed for:\n{}".format(project_file),
        )
        assert dialog.pushButtonAdjust.isEnabled()
    finally:
        allow_adjustment_to_finish.set()
        _wait_for_adjustment(dialog)
        dialog.close()


def test_adjust_button_requires_a_selected_project(
    monkeypatch,
    qgis_app,
):
    controller = Mock()
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)
    dialog = dynadjustpluginDialog(controller=controller)

    try:
        dialog.pushButtonAdjust.click()
    finally:
        dialog.close()

    warning.assert_called_once_with(
        dialog,
        "No project selected",
        "Select or import a DNA project file before adjusting.",
    )
    controller.run_dynadjust_adjustment.assert_not_called()


def test_adjustment_completion_refreshes_outlier_layer_after_writing_results(
    monkeypatch,
    qgis_app,
):
    project_file = "C:/data/network.dnaproj"
    calls = []
    controller = Mock()
    controller.write_adjustment_results.side_effect = (
        lambda selected_project: calls.append(("write", selected_project))
    )
    controller.refresh_adjustment_outlier_layers.side_effect = (
        lambda selected_project: calls.append(("refresh", selected_project))
    )
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", Mock())
    dialog = dynadjustpluginDialog(controller=controller)

    try:
        dialog._finish_dynadjust_adjustment(project_file)
    finally:
        dialog.close()

    assert calls == [
        ("write", project_file),
        ("refresh", project_file),
    ]


def test_adjust_button_reports_background_failure(monkeypatch, qgis_app):
    controller = Mock()
    controller.run_dynadjust_adjustment.side_effect = RuntimeError(
        "DynAdjust adjustment failed."
    )
    critical = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", critical)
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditDnaFile.setPlainText("C:/data/network.dnaproj")

    try:
        dialog.pushButtonAdjust.click()
        _wait_for_adjustment(dialog)
    finally:
        dialog.close()

    critical.assert_called_once_with(
        dialog,
        "DynAdjust adjustment failed",
        "DynAdjust adjustment failed.",
    )
    assert dialog.pushButtonAdjust.isEnabled()

def test_add_layers_results_button_adds_adjusted_layers(
    monkeypatch, qgis_app, tmp_path
):
    project_file = str(tmp_path / "etrs89.dnaproj")
    layer = Mock()
    layer.name.return_value = "Stations (etrs89 adjusted)"
    controller = Mock()
    controller.add_adjustment_result_layers.return_value = ([layer], 0)
    information = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", information)
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditDnaFile.setPlainText(project_file)

    try:
        assert not dialog.pushButtonAddLayersResults.isEnabled()
        for kind in ("stn", "msr"):
            (tmp_path / "etrs89.simult.adj.{}.xml".format(kind)).write_text("")
        dialog.textEditDnaFile.setPlainText(project_file)
        assert dialog.pushButtonAddLayersResults.isEnabled()
        dialog.pushButtonAddLayersResults.click()
    finally:
        dialog.close()

    controller.add_adjustment_result_layers.assert_called_once_with(project_file)
    information.assert_called_once()
