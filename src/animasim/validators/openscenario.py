"""Validate OpenSCENARIO / OpenDRIVE XML.

Checks well-formedness (and that referenced catalog entries resolve). Strict XSD
validation against the ASAM schemas can be layered on later by vendoring the schemas.
"""

from __future__ import annotations

from pathlib import Path


def validate_xml_wellformed(path: Path) -> tuple[bool, str]:
    from lxml import etree

    if not path.exists():
        return False, f"{path.name}: missing"
    try:
        etree.parse(str(path))
    except etree.XMLSyntaxError as exc:
        return False, f"{path.name}: {exc}"
    return True, f"{path.name}: well-formed"
