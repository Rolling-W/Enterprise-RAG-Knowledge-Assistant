
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zipfile import BadZipFile

from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from backend.ingestion.models import DocumentElement


class DOCXParser:
    """Parse DOCX paragraphs, headings, and tables in document order."""

    def parse(self, file_path: str) -> list[DocumentElement]:
        path = Path(file_path)

        try:
            document = Document(str(path))
        except (
            PackageNotFoundError,
            BadZipFile,
            XMLSyntaxError,
            ValueError,
            KeyError,
        ) as exc:
            raise ValueError(
                "Invalid or corrupted DOCX document"
            ) from exc

        elements: list[DocumentElement] = []

        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                text = block.text.strip()
                element_type = self._get_paragraph_type(block)

            elif isinstance(block, Table):
                text = self._extract_table_text(block)
                element_type = "Table"

            else:
                continue

            if not text:
                continue

            sequence = len(elements)

            element_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"{path.name}:{sequence}:{text}",
                )
            )

            elements.append(
                DocumentElement(
                    element_id=element_id,
                    text=text,
                    element_type=element_type,
                    source_file=path.name,
                    page_number=1,
                    sequence=sequence,
                    bbox=None,
                    line_start=None,
                    line_end=None,
                )
            )

        return elements

    @staticmethod
    def _get_paragraph_type(paragraph: Paragraph) -> str:
        """Identify headings and regular text using paragraph styles."""

        style_name = (
            paragraph.style.name
            if paragraph.style is not None
            else ""
        ) or ""

        normalized_style = style_name.strip().lower()

        if (
            normalized_style == "title"
            or normalized_style.startswith("heading ")
        ):
            return "Title"

        if normalized_style.startswith("list"):
            return "ListItem"

        return "NarrativeText"

    @staticmethod
    def _extract_table_text(table: Table) -> str:
        """Convert table rows into readable, delimiter-separated text."""

        rows: list[str] = []

        for row in table.rows:
            cells = [
                " ".join(cell.text.split())
                for cell in row.cells
            ]

            if any(cells):
                rows.append(" | ".join(cells))

        return "\n".join(rows)
