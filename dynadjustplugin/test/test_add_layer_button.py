from unittest.mock import Mock

from qgis.PyQt import QtWidgets

from dynadjustplugin.dynadjustplugin_dialog import dynadjustpluginDialog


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


def test_add_layer_button_imports_selected_station_and_measurement_files(
    monkeypatch,
    qgis_app,
):
    station_file = "C:/data/etrs89.stn"
    measurement_file = "C:/data/etrs89.msr"
    layer = Mock()
    layer.name.return_value = "Stations"
    controller = Mock()
    controller.add_station_measurement_layers_from_files.return_value = ([layer], 0)
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "information",
        lambda *args: None,
    )
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText(station_file)
    dialog.textEditMeasureFile.setPlainText(measurement_file)
    dialog.comboBoxRR.setCurrentText("ETRS89-NOR")

    try:
        dialog.AddLayer.click()
    finally:
        dialog.close()

    controller.add_station_measurement_layers_from_files.assert_called_once_with(
        station_file,
        measurement_file,
        "ETRS89-NOR",
    )
    controller.add_station_measurement_layers.assert_not_called()


def test_add_layer_button_rejects_partial_file_input(monkeypatch, qgis_app):
    controller = Mock()
    dialog = dynadjustpluginDialog(controller=controller)
    dialog.textEditStationFile.setPlainText("C:/data/etrs89.stn")
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)

    try:
        dialog.AddLayer.click()
    finally:
        dialog.close()

    warning.assert_called_once()
    controller.add_station_measurement_layers_from_files.assert_not_called()
