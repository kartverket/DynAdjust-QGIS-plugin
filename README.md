# DynAdjust-QGIS-plugin
QGIS plugin - Least squares adjustment software

## Importing the DynaML models

Install the checkout in editable mode from the repository root:

```shell
python -m pip install -e .
```

Then import the generated model classes from any Python project using that
environment:

```python
from dynadjustplugin.models import DnaMeasurement, DnaXmlFormat
```

Install the XML extra (`python -m pip install ".[xml]"`) to use xsdata's XML
parser and serializer.

### Setting up an environment

Jump to the root folder of repo.

```shell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r dynadjustplugin\requirements.txt
```

## Running DynAdjust file imports

The plugin's **Import...** button runs DynAdjust's `import.exe` asynchronously
so the QGIS dialog remains responsive while the import runs. Configure its
location using `DYNADJUST_IMPORT_EXE` (full executable path) or `DYNADJUST_BIN`
(containing folder); otherwise the plugin searches its bundled `dynadjust`
folder and then `PATH`. Restart QGIS after changing environment variables. The
import creates a `.dnaproj` and a single DynaML XML file under
`<network>` folder beside the selected station file. The generated
`.dnaproj` is shown in the dialog and converted; **Add Layer** loads its
associated DynaML XML into QGIS.

## Running DynAdjust adjustments

The **Adjust...** button runs DynAdjust's `adjust.exe` against the `.dnaproj`
shown in the dialog. The plugin passes the project basename from its directory
and runs the command in a worker thread so the QGIS dialog remains responsive.
Configure the executable using `DYNADJUST_ADJUST_EXE` (full path) or
`DYNADJUST_BIN` (containing folder); otherwise the plugin searches its bundled
`dynadjust` folder and then `PATH`. The adjustment uses the `.dnaproj` file;
settings edited in the separate generated project XML are not written back to
that file.

## How to run plugin in debug mode

```Python console in QGIS
import debugpy
debugpy.configure(python=r"C:\Program Files\QGIS 4.0.3\bin\python3.exe")
debugpy.listen(("localhost", 5678))
debugpy.wait_for_client()
```

## Architecture

The current plugin architecture is documented on
[GitHub Pages](https://kartverket.github.io/DynAdjust-QGIS-plugin/). The
documentation source is in
[`dynadjustplugin/help/source/architecture.rst`](dynadjustplugin/help/source/architecture.rst),
with an editable
[diagrams.net file](dynadjustplugin/help/source/architecture.drawio).


## Run to run tests locally from VS code

Please first activate .venv environment


```
cd C:\Users\himsve\source\repos\DynAdjust-QGIS-plugin
set QT_QPA_PLATFORM=offscreen
"C:\Program Files\QGIS 4.0.3\bin\python-qgis.bat" -c "import sys; sys.path.insert(0, r'%TEMP%\pt'); import pytest; sys.exit(pytest.main(['dynadjustplugin/test','-q','-p','no:cacheprovider']))"
```
