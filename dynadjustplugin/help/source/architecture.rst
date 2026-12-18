Current architecture
====================

Scope
-----

This page documents the plugin as it is implemented today. It is an
architectural reference, not a proposed redesign. The diagrams and behavioral
descriptions are maintained alongside the source code.

An editable diagrams.net version is available as
:download:`architecture.drawio`.

Component overview
------------------

The plugin runs inside QGIS. QGIS supplies the plugin interface, project,
coordinate reference system, vector-layer APIs, and Qt event loop.

.. code-block:: text
   :caption: Main runtime path

   QGIS plugin loader
       |
       v
   dynadjustplugin/__init__.py
       | classFactory(iface)
       v
   dynadjustplugin/dynadjustplugin.py
       | registers menu/toolbar action and opens the dialog
       v
   dynadjustplugin/gui/dynadjustplugin_dialog.py
       | coordinates user actions
       v
   controllers/DynAdjustPluginController
       |-----------------------------|
       v                             v
   services/                    qgis/
   conversion, import,          layer factories and
   XML, settings                 station/XML synchronization
       |                             |
       +---------- models/ ----------+
                 network records,
                 enums, XML models

Responsibilities
----------------

.. list-table::
   :header-rows: 1
   :widths: 23 77

   * - Component
     - Responsibility
   * - ``__init__.py`` and ``dynadjustplugin.py``
     - Expose ``classFactory`` to QGIS, create the plugin instance, register
       the menu and toolbar action, and show the main dialog.
   * - ``gui/dynadjustplugin_dialog.py``
     - Present the main workflow, validate required selections, show progress
       and result messages, and coordinate import, adjustment, conversion,
       and layer-add actions. The form layout is defined in
       ``gui/dynadjustplugin_dialog_base.ui``.
   * - ``gui/settings_dialog.py``
     - Build a settings form from the project XML, provide file/folder
       browsing, and pass edited values to the controller. Its form is defined
       in ``gui/settings_dialog.ui``.
   * - ``controllers/dynadjust_plugin_controller.py``
     - Provide the dialog-facing facade for conversion, import, layer loading,
       and project settings operations.
   * - ``services/``
     - Validate and run DynAdjust import and adjustment commands, convert
       ``.dnaproj`` settings to XML, load DynaML network data, and
       validate/save editable project settings.
   * - ``models/``
     - Represent stations, measurements, and networks; define code/description
       enums; and provide the DynaML and project XML data models.
   * - ``qgis/``
     - Create QGIS memory layers, configure fields and styles, and synchronize
       station edits with the source XML and measurement geometries.
   * - ``styles/``
     - Supply the QGIS layer styles (``.qml``) loaded when station,
       measurement, error ellipse, height error and adjustment result layers
       are created. After an adjustment, ``<network>.simult.adj`` is parsed,
       saved as ``<network>.results.xml`` and added as adjusted coordinate and
       measurement layers.
   * - ``test/``
     - Contain pytest coverage for plugin lifecycle, dialogs, import and XML
       services, settings, enums, and QGIS integration.

Import and layer-loading flow
-----------------------------

The import command and the later loading of layers are separate operations.

.. code-block:: text
   :caption: Import, conversion, and layer creation

   User selects .stn, .msr, and reference frame
       |
       v
   Main dialog starts _DynAdjustImportWorker (QThread)
       |
       v
   Controller -> run_dynadjust_import()
       | validates inputs and locates DynAdjust's import executable
       v
   subprocess.run() in the worker thread
       | creates .dnaproj and DynaML .xml
       v
   Worker emits success/failure signal to the dialog
       |
       +-- success: convert .dnaproj to project XML and report completion
       |
       +-- later, Add Layer:
             DynAdjustXmlService reads project settings and DynaML XML
               -> creates StationRecord and MeasurementRecord data
               -> StationLayerFactory creates a point memory layer
               -> MeasurementLayerFactory creates line layers by type group
                  and a point layer for P/Q/R observations
               -> layers are made editable and added to the QGIS project

The external command invocation uses synchronous ``subprocess.run``. The
dialog starts it from a ``QThread`` worker, so the QGIS dialog remains
responsive while that call runs. Completion and failure are returned to the
dialog through Qt signals. This describes the current threading boundary; it
is not an asynchronous subprocess API.

The import service checks ``DYNADJUST_IMPORT_EXE``, ``DYNADJUST_BIN``, the
plugin's ``dynadjust`` directory, and ``PATH`` when locating the executable.
The output directory is ``<network>`` beside the selected
station file. The service verifies that the expected ``.dnaproj`` and DynaML
``.xml`` files exist before reporting success.

When a ``.dnaproj`` is selected directly, the dialog converts it to project
XML. On Add Layer, the XML service resolves the DynaML file from the
``stn-msr-file`` setting, reads stations and measurements, and reports
measurements whose station references could not be resolved as skipped.
Layer creation requires a valid CRS in the current QGIS project.

Adjustment flow
---------------

Clicking **Adjust...** runs the selected ``.dnaproj`` through
``_DynAdjustAdjustmentWorker`` on a ``QThread``. The controller calls
``run_dynadjust_adjustment``, which validates the project file and invokes
DynAdjust as ``adjust.exe <project-stem>`` with the project directory as the
working directory (``adjust`` on non-Windows platforms). The process call is
synchronous inside the worker thread; the dialog receives completion or
failure through Qt signals.

The adjustment executable is resolved from ``DYNADJUST_ADJUST_EXE``,
``DYNADJUST_BIN``, the plugin's ``dynadjust`` directory, or ``PATH``. The
service captures process output and reports non-zero exits to the dialog. The
adjustment uses the ``.dnaproj`` file shown in the main dialog. Project
settings edited in the generated XML are not written back into that
``.dnaproj`` file.

After adjustment, the service writes the results and outlier XML files. If an
Outliers layer is already loaded for that project, it is replaced with the
latest outlier measurements, and it stays loaded (empty) when the new
adjustment has no outliers. An Outliers layer is not added automatically when
none was loaded.

Station edits and source data
-----------------------------

Station layers are point memory layers. Most measurement layers are line
memory layers grouped by measurement type; P/Q/R observations share a point
memory layer. All use the current QGIS project CRS, and their fields and
styles are configured when the layers are created.

``station_xml_sync.py`` connects QGIS layer edit signals and a filesystem
watcher to the source DynaML XML:

* Committed station geometry changes are written to the corresponding XML
  coordinates using an atomic file replacement.
* LLH/LLh coordinates are decimal degrees in QGIS layers and packed
  ``DD.MMSSssssss`` values in the DynaML XML.
* Editing the station coordinate attributes updates the point geometry.
* Station geometry changes refresh connected measurement line and point
  geometries.
* External changes to the watched XML file refresh station coordinates and
  measurement geometries when the layer has no uncommitted edits.

The editable QGIS layers are in-memory working layers; the DynaML XML file is
the persisted source updated by station synchronization.

Project settings
----------------

``DnaProjectConversionService`` parses the section-based ``.dnaproj`` file
and writes a project XML document. ``ProjectSettingsService`` loads and saves
that XML document, infers setting types, and validates boolean, integer, and
numeric values before saving. ``SettingsDialog`` creates controls from the
project's sections and settings, including browse controls for file and
folder settings.

The settings workflow edits the generated project XML; it does not write
settings back into the original ``.dnaproj`` text file.

Code, tests, and packaging
--------------------------

The active runtime is organized around the plugin entry point, dialog,
controller, services, models, and QGIS integration described above. Pytest
tests are under ``dynadjustplugin/test``; ``dynadjustplugin/pyproject.toml``
contains the test path configuration. The tests that exercise QGIS require a
QGIS/PyQGIS test environment.

``dynadjustplugin/pb_tool.cfg`` defines the files and directories included in
plugin deployment. The existing ``.github/workflows/main.yml`` builds the
plugin and handles version-tagged releases. The architecture site is built
and published by ``.github/workflows/architecture-pages.yml``.

Keeping this page current
-------------------------

The documentation sources are in ``dynadjustplugin/help/source``. Changes to
the plugin or these sources trigger a Sphinx HTML build in GitHub Actions;
pull requests are build-checked, and changes pushed to ``master`` are
published to GitHub Pages.

The workflow keeps the published HTML current with merged changes, but
component responsibilities and behavior cannot be safely inferred from file
changes alone. When a change alters a runtime boundary, data flow, or behavior
described here, update this page in the same pull request. CI then verifies the
documentation and the merged version is published automatically.
