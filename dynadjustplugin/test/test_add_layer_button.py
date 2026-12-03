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
