# coding=utf-8
"""Dialog tests for dynadjust-pluginDialog."""

import pytest
from qgis.core import Qgis
from qgis.PyQt import QtWidgets
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox

# Imported under a neutral name for concise test references.
from dynadjustplugin.dynadjustplugin_dialog import (
    dynadjustpluginDialog as PluginDialog,
)

if Qgis.QGIS_VERSION_INT >= 40000:
    OK_BUTTON = QDialogButtonBox.StandardButton.Ok
    CANCEL_BUTTON = QDialogButtonBox.StandardButton.Cancel
    ACCEPTED = QDialog.DialogCode.Accepted
    REJECTED = QDialog.DialogCode.Rejected
else:
    OK_BUTTON = QDialogButtonBox.Ok
    CANCEL_BUTTON = QDialogButtonBox.Cancel
    ACCEPTED = QDialog.Accepted
    REJECTED = QDialog.Rejected


@pytest.fixture
def dialog(qgis_app):
    dlg = PluginDialog(None)
    yield dlg
    dlg.close()


def test_dialog_ok(dialog):
    """Clicking OK closes the dialog with Accepted."""
    dialog.button_box.button(OK_BUTTON).click()
    assert dialog.result() == ACCEPTED


def test_dialog_cancel(dialog):
    """Clicking Cancel closes the dialog with Rejected."""
    dialog.button_box.button(CANCEL_BUTTON).click()
    assert dialog.result() == REJECTED


def test_station_and_measurement_file_labels(dialog):
    assert dialog.labelStations.text() == "Station file:"
    assert dialog.labelMeasure.text() == "Measure file:"


def test_station_button_selects_stn_file(monkeypatch, dialog):
    selected_file = "C:/data/stations.stn"
    dialog_arguments = []

    def get_open_file_name(*args):
        dialog_arguments.append(args)
        return selected_file, ""

    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getOpenFileName",
        get_open_file_name,
    )

    dialog.toolButtonStation.click()

    assert dialog.textEditStationFile.toPlainText() == selected_file
    assert dialog_arguments[0][3] == "Station files (*.stn)"
