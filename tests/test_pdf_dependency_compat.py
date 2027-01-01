"""PDF dependency pins and synthetic extraction coverage for the pypdf 7.x bump."""

from __future__ import annotations

import io
import re
from importlib.metadata import version
from pathlib import Path

from packaging.version import Version

from app.services.planning_documents import extract_document

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
CONSTRAINTS = ROOT / "requirements-runtime-constraints.txt"
MIN_PYPDF = Version("7.2.0")
SYNTHETIC_PDF_TEXT = "Synthetic planning item CP23-008"


def _requirement_specs(path: Path) -> dict[str, str]:
    specs: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+)\s*(.*)$", line)
        if match is None:
            continue
        specs[match.group(1).lower()] = match.group(2).strip()
    return specs


def _exact_pin(spec: str) -> Version:
    match = re.fullmatch(r"==\s*([0-9][0-9A-Za-z_.+-]*)", spec)
    assert match is not None, f"expected an exact pin, got {spec!r}"
    return Version(match.group(1))


def _minimum_allowed(spec: str) -> Version:
    exact = re.search(r"==\s*([0-9][0-9A-Za-z_.+-]*)", spec)
    if exact is not None:
        return Version(exact.group(1))
    floor = re.search(r">=\s*([0-9][0-9A-Za-z_.+-]*)", spec)
    assert floor is not None, f"expected a minimum pypdf version, got {spec!r}"
    return Version(floor.group(1))


def _synthetic_text_pdf(text: str) -> bytes:
    """Build a one-page synthetic PDF with extractable Helvetica text."""
    import pypdf

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    contents = pypdf.generic.DecodedStreamObject()
    contents.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
    page[pypdf.generic.NameObject("/Contents")] = contents
    page[pypdf.generic.NameObject("/Resources")] = pypdf.generic.DictionaryObject(
        {
            pypdf.generic.NameObject("/Font"): pypdf.generic.DictionaryObject(
                {
                    pypdf.generic.NameObject("/F1"): pypdf.generic.DictionaryObject(
                        {
                            pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Font"),
                            pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject(
                                "/Type1"
                            ),
                            pypdf.generic.NameObject("/BaseFont"): pypdf.generic.NameObject(
                                "/Helvetica"
                            ),
                        }
                    )
                }
            )
        }
    )
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_pypdf_and_sqlalchemy_pins_agree_across_requirement_files():
    requirements = _requirement_specs(REQUIREMENTS)
    constraints = _requirement_specs(CONSTRAINTS)

    constrained_pypdf = _exact_pin(constraints["pypdf"])
    requirements_pypdf_floor = _minimum_allowed(requirements["pypdf"])
    assert constrained_pypdf >= MIN_PYPDF
    assert requirements_pypdf_floor >= MIN_PYPDF
    assert constrained_pypdf >= requirements_pypdf_floor

    requirements_sqlalchemy = _exact_pin(requirements["sqlalchemy"])
    constraints_sqlalchemy = _exact_pin(constraints["sqlalchemy"])
    assert requirements_sqlalchemy == constraints_sqlalchemy


def test_installed_pypdf_meets_cve_fix_floor():
    installed = Version(version("pypdf"))
    constraints = _requirement_specs(CONSTRAINTS)
    assert installed >= MIN_PYPDF
    assert installed == _exact_pin(constraints["pypdf"])


def test_extracts_expected_text_from_generated_synthetic_pdf():
    pdf_bytes = _synthetic_text_pdf(SYNTHETIC_PDF_TEXT)
    assert pdf_bytes.startswith(b"%PDF-")

    result = extract_document(
        pdf_bytes,
        "application/pdf",
        source_url="https://example.test/synthetic-agenda.pdf",
    )

    assert SYNTHETIC_PDF_TEXT in result.text
    assert result.sections[0].page_number == 1
    assert result.sections[0].citation == "https://example.test/synthetic-agenda.pdf#page-1"
