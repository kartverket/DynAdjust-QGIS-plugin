"""Parse DynAdjust project files and convert them to XML."""

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path

_SECTION_HEADER = re.compile(r"^#([A-Za-z][A-Za-z0-9_-]*)\s+\(\d+\)")


class DnaProjectConversionService:
    def parse(self, project_file: str | Path) -> dict[str, dict[str, str]]:
        project_path = Path(project_file)
        if not project_path.is_file():
            raise FileNotFoundError("Project file not found: {}".format(project_path))

        sections = {}
        current_section = None
        with project_path.open(encoding="utf-8-sig") as source:
            for line_number, line in enumerate(source, start=1):
                stripped = line.strip()
                if not stripped:
                    continue

                section_match = _SECTION_HEADER.match(stripped)
                if section_match:
                    current_section = section_match.group(1)
                    if current_section in sections:
                        raise ValueError(
                            "Duplicate section {!r} on line {}".format(
                                current_section, line_number
                            )
                        )
                    sections[current_section] = {}
                    continue

                if stripped.startswith("#") or re.fullmatch(r"[-\s]+", stripped):
                    continue
                if current_section is None:
                    raise ValueError(
                        "Setting found outside a section on line {}".format(line_number)
                    )

                parts = stripped.split(None, 1)
                key = parts[0]
                value = parts[1] if len(parts) == 2 else ""
                sections[current_section][key] = value

        if not sections:
            raise ValueError("No project sections found in {}".format(project_path))
        return sections

    def use_network_xml(self, project_file: str | Path) -> bool:
        """Replace raw ``stn-msr-file`` entries with ``<network-name>.xml``.

        Only applies when that XML file exists beside the project file.
        Returns True if the project file was rewritten.
        """
        project_path = Path(project_file)
        sections = self.parse(project_path)
        network_name = next(
            (
                settings["network-name"].strip()
                for settings in sections.values()
                if settings.get("network-name", "").strip()
            ),
            project_path.stem,
        )
        xml_name = "{}.xml".format(network_name)
        if not (project_path.parent / xml_name).is_file():
            return False

        text = project_path.read_text(encoding="utf-8-sig")
        updated: list[str] = []
        replaced = False
        changed = False
        for line in text.splitlines(keepends=True):
            match = re.match(r"^(\s*stn-msr-file\s+)(\S.*?)(\r?\n?)$", line)
            if match is None:
                updated.append(line)
                continue
            if not replaced:
                updated.append("{}{}{}".format(match.group(1), xml_name, match.group(3)))
                replaced = True
                changed = changed or match.group(2).strip() != xml_name
            else:
                changed = True
        if not changed:
            return False
        project_path.write_text("".join(updated), encoding="utf-8")
        return True

    def apply_xml_settings(
        self,
        project_file: str | Path,
        xml_file: str | Path,
    ) -> bool:
        """Write settings edited in the ``.project.xml`` back to the project file.

        Existing settings are updated and non-empty settings missing from the
        project file are appended to their section.
        Returns True if the project file was rewritten.
        """
        project_path = Path(project_file)
        edited = {
            section.get("name"): {
                setting.get("name"): (setting.text or "").strip()
                for setting in section.findall("Setting")
            }
            for section in ET.parse(xml_file).getroot().findall("Section")
        }

        updated: list[str] = []
        current_section = None
        changed = False
        seen: set[str] = set()

        def flush_missing() -> None:
            nonlocal changed
            if current_section not in edited:
                return
            if updated and not updated[-1].endswith("\n"):
                updated[-1] += "\n"
            # Insert before trailing blank lines so the section layout is kept.
            position = len(updated)
            while position > 0 and not updated[position - 1].strip():
                position -= 1
            for key, value in edited[current_section].items():
                if key not in seen and value:
                    updated.insert(position, "{} {}\n".format(key, value))
                    position += 1
                    changed = True

        text = project_path.read_text(encoding="utf-8-sig")
        for line in text.splitlines(keepends=True):
            stripped = line.strip()
            section_match = _SECTION_HEADER.match(stripped)
            if section_match:
                flush_missing()
                current_section = section_match.group(1)
                seen = set()
            elif (
                current_section in edited
                and stripped
                and not stripped.startswith("#")
                and not re.fullmatch(r"[-\s]+", stripped)
            ):
                match = re.match(r"^([ \t]*)(\S+)([ \t]*)(.*?)(\r?\n?)$", line)
                key = match.group(2)
                seen.add(key)
                new_value = edited[current_section].get(key)
                if new_value is not None and new_value != match.group(4).strip():
                    padding = match.group(3) or " "
                    line = "{}{}{}{}{}".format(
                        match.group(1), key, padding, new_value, match.group(5)
                    )
                    changed = True
            updated.append(line)
        flush_missing()
        if changed:
            project_path.write_text("".join(updated), encoding="utf-8")
        return changed

    def convert(
        self,
        project_file: str | Path,
        output_file: str | Path | None = None,
    ) -> Path:
        project_path = Path(project_file)
        self.use_network_xml(project_path)
        sections = self.parse(project_path)
        output_path = (
            Path(output_file)
            if output_file is not None
            else project_path.with_name("{}.project.xml".format(project_path.stem))
        )

        root = ET.Element("DnaProject", source=project_path.name)
        for section_name, settings in sections.items():
            section = ET.SubElement(root, "Section", name=section_name)
            for key, value in settings.items():
                setting = ET.SubElement(section, "Setting", name=key)
                setting.text = value or None

        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(output_path, encoding="utf-8", xml_declaration=True)
        return output_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a DynAdjust .dnaproj settings file to XML."
    )
    parser.add_argument("project_file", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()

    output_path = DnaProjectConversionService().convert(
        args.project_file,
        args.output,
    )
    print("Wrote {}".format(output_path))


if __name__ == "__main__":
    main()
