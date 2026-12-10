# coding=utf-8
"""Dialog tests for dynadjust-pluginDialog."""

from pathlib import Path

import pytest
from qgis.core import Qgis
from qgis.PyQt import QtWidgets
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox

# Imported under a neutral name for concise test references.
from dynadjustplugin.models.enums import ReferenceFrameName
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


@pytest.mark.skip(reason="The dialog button box no longer has an OK button")
def test_dialog_ok(dialog):
    """Clicking OK closes the dialog with Accepted."""
    dialog.button_box.button(OK_BUTTON).click()
    assert dialog.result() == ACCEPTED


@pytest.mark.skip(reason="The dialog button box no longer has a Cancel button")
def test_dialog_cancel(dialog):
    """Clicking Cancel closes the dialog with Rejected."""
    dialog.button_box.button(CANCEL_BUTTON).click()
    assert dialog.result() == REJECTED


def test_station_and_measurement_file_labels(dialog):
    assert dialog.labelStations.text() == "Station file:"
    assert dialog.labelMeasure.text() == "Measure file:"


def test_dialog_window_icon_uses_kartverket_logo(dialog):
    logo_path = Path(__file__).parent.parent / "resources" / "kartverket_logo.png"
    expected_icon = QIcon(str(logo_path))

    assert (
        dialog.windowIcon().pixmap(32, 32).toImage()
        == expected_icon.pixmap(32, 32).toImage()
    )


def test_reference_frame_combo_uses_enum_values(dialog):
    actual_values = [
        dialog.comboBoxRR.itemText(index)
        for index in range(dialog.comboBoxRR.count())
    ]
    expected_values = [
        reference_frame.value for reference_frame in ReferenceFrameName
    ]

    assert actual_values == expected_values


def test_reference_frame_combo_defaults_to_etrs89_nor(dialog):
    assert dialog.comboBoxRR.currentText() == ReferenceFrameName.ETRS89_NOR.value


@pytest.mark.parametrize(
    ("button_name", "field_name", "selected_file", "expected_filter"),
    [
        (
            "toolButtonStation",
            "textEditStationFile",
            "C:/data/stations.stn",
            "Station files (*.stn)",
        ),
        (
            "toolButtonMeasure",
            "textEditMeasureFile",
            "C:/data/measurements.msr",
            "Measure files (*.msr)",
        ),
        (
            "toolButtonGeoid",
            "textEditGeoidFile",
            "C:/data/model.gsb",
            "Geoid files (*.gsb)",
        ),
    ],
)
def test_file_buttons_select_matching_files(
    monkeypatch, dialog, button_name, field_name, selected_file, expected_filter
):
    dialog_arguments = []

    def get_open_file_name(*args):
        dialog_arguments.append(args)
        return selected_file, ""

    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getOpenFileName",
        get_open_file_name,
    )

    getattr(dialog, button_name).click()

    assert getattr(dialog, field_name).toPlainText() == selected_file
    assert dialog_arguments[0][3] == expected_filter
