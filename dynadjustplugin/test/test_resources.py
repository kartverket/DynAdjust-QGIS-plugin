# coding=utf-8
"""Resource sanity tests for dynadjust-plugin."""

from pathlib import Path


def test_icon_file_exists():
    """The configured Kartverket icon exists in the plugin resources."""
    plugin_dir = Path(__file__).parent.parent
    icon_path = plugin_dir / "resources" / "kartverket_logo.png"
    assert icon_path.is_file(), f"kartverket_logo.png not found at {icon_path}"


def test_icon_loads_in_qgis(qgis_app):
    """The toolbar icon can be loaded by QGIS from the packaged resource path."""
    from qgis.PyQt.QtGui import QIcon
    icon_path = Path(__file__).parent.parent / "resources" / "kartverket_logo.png"
    icon = QIcon(str(icon_path))
    assert not icon.isNull()
