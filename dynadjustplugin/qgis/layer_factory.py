from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsMapLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType, QVariant


def create_string_field(name: str) -> QgsField:
    if Qgis.QGIS_VERSION_INT >= 33800:
        return QgsField(name, QMetaType.Type.QString)
    return QgsField(name, QVariant.String)


def create_double_field(name: str) -> QgsField:
    if Qgis.QGIS_VERSION_INT >= 33800:
        return QgsField(name, QMetaType.Type.Double)
    return QgsField(name, QVariant.Double)


def create_memory_layer(
    geometry_type: str,
    name: str,
    crs: QgsCoordinateReferenceSystem,
    fields: list[QgsField],
    features: list[QgsFeature],
) -> QgsVectorLayer:
    layer = QgsVectorLayer(geometry_type, name, "memory")
    if not layer.isValid():
        raise RuntimeError("Unable to create QGIS layer: {}".format(name))
    layer.setCrs(crs)

    provider = layer.dataProvider()
    if not provider.addAttributes(fields):
        raise RuntimeError("Unable to add fields to QGIS layer: {}".format(name))
    layer.updateFields()
    success, _ = provider.addFeatures(features)
    if not success:
        raise RuntimeError("Unable to populate QGIS layer: {}".format(name))
    layer.updateExtents()
    return layer


def load_symbology(
    layer: QgsVectorLayer,
    style_filename: str,
    categories=QgsMapLayer.Symbology,
) -> None:
    style_path = Path(__file__).parent.parent / "styles" / style_filename
    message, loaded = layer.loadNamedStyle(
        str(style_path),
        False,
        categories,
    )
    if not loaded:
        raise RuntimeError(
            "Unable to load QGIS style {}: {}".format(style_path, message)
        )
