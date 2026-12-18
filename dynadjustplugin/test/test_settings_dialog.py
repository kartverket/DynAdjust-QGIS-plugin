from dynadjustplugin.gui.settings_dialog import SettingsDialog


def test_load_project_xml_uses_form_layout_and_replaces_rows(tmp_path, qgis_app):
    project_xml = tmp_path / "project.xml"
    project_xml.write_text(
        """<DnaProject source="project.dnaproj">
  <Section name="First">
    <Setting name="one">value</Setting>
    <Setting name="two">value</Setting>
  </Section>
</DnaProject>""",
        encoding="utf-8",
    )
    dialog = SettingsDialog()

    dialog.load_project_xml(project_xml)
    assert dialog.formLayout.rowCount() == 3

    project_xml.write_text(
        """<DnaProject source="project.dnaproj">
  <Section name="Second">
    <Setting name="three">value</Setting>
  </Section>
</DnaProject>""",
        encoding="utf-8",
    )
    dialog.load_project_xml(project_xml)

    assert dialog.formLayout.rowCount() == 2
    dialog.close()
