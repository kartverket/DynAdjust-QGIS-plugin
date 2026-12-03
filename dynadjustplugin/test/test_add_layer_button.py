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
