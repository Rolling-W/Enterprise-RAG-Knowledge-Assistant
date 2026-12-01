
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document

from backend.ingestion.docx_parser import DOCXParser
from backend.ingestion.upload_adapter import parse_uploaded_document


class DOCXParserTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.file_path = (
            Path(self.temp_dir.name) / "employee-policy.docx"
        )

        document = Document()

        document.add_heading("Employee Benefits", level=0)
        document.add_heading("Annual Leave", level=1)

        document.add_paragraph(
            "Employees receive 23 days of annual leave."
        )

        document.add_paragraph("")

        document.add_paragraph(
            "Manager approval is required.",
            style="List Bullet",
        )

        document.add_heading("Travel Policy", level=1)

        table = document.add_table(rows=3, cols=2)

        table.cell(0, 0).text = "Category"
        table.cell(0, 1).text = "Daily Limit"

        table.cell(1, 0).text = "Meals"
        table.cell(1, 1).text = "$75"

        table.cell(2, 0).text = "Accommodation"
        table.cell(2, 1).text = "$200"

        document.add_paragraph(
            "All expenses require receipts."
        )

        document.save(str(self.file_path))

        self.parser = DOCXParser()

    def test_element_types_and_document_order(self):
        elements = self.parser.parse(str(self.file_path))

        self.assertEqual(len(elements), 7)

        self.assertEqual(
            [element.element_type for element in elements],
            [
                "Title",
                "Title",
                "NarrativeText",
                "ListItem",
                "Title",
                "Table",
                "NarrativeText",
            ],
        )

        self.assertEqual(
            [element.sequence for element in elements],
            list(range(7)),
        )

        self.assertEqual(elements[0].text, "Employee Benefits")
        self.assertEqual(elements[1].text, "Annual Leave")

        self.assertEqual(
            elements[2].text,
            "Employees receive 23 days of annual leave.",
        )

        self.assertEqual(
            elements[3].text,
            "Manager approval is required.",
        )

        self.assertEqual(elements[4].text, "Travel Policy")

        self.assertEqual(
            elements[6].text,
            "All expenses require receipts.",
        )

    def test_table_extraction(self):
        elements = self.parser.parse(str(self.file_path))

        table = next(
            element
            for element in elements
            if element.element_type == "Table"
        )

        self.assertEqual(
            table.text,
            "Category | Daily Limit\n"
            "Meals | $75\n"
            "Accommodation | $200",
        )

    def test_source_metadata(self):
        elements = self.parser.parse(str(self.file_path))

        for element in elements:
            self.assertEqual(
                element.source_file,
                "employee-policy.docx",
            )
            self.assertEqual(element.page_number, 1)
            self.assertIsNone(element.bbox)
            self.assertIsNone(element.line_start)
            self.assertIsNone(element.line_end)

    def test_stable_and_unique_element_ids(self):
        first = self.parser.parse(str(self.file_path))
        second = self.parser.parse(str(self.file_path))

        first_ids = [
            element.element_id for element in first
        ]

        second_ids = [
            element.element_id for element in second
        ]

        self.assertEqual(first_ids, second_ids)
        self.assertEqual(
            len(first_ids),
            len(set(first_ids)),
        )

    def test_empty_document(self):
        empty_path = (
            Path(self.temp_dir.name) / "empty.docx"
        )

        Document().save(str(empty_path))

        elements = self.parser.parse(str(empty_path))

        self.assertEqual(elements, [])

    def test_upload_adapter_chunking(self):
        chunks = parse_uploaded_document(
            filename=self.file_path.name,
            content=self.file_path.read_bytes(),
            document_id="docx-test-001",
            department="Finance",
            permission_level=2,
        )

        self.assertGreaterEqual(len(chunks), 2)

        annual_leave_chunks = [
            chunk
            for chunk in chunks
            if "23 days of annual leave" in chunk.content
        ]

        travel_policy_chunks = [
            chunk
            for chunk in chunks
            if "Accommodation | $200" in chunk.content
        ]

        self.assertTrue(annual_leave_chunks)
        self.assertTrue(travel_policy_chunks)

        self.assertFalse(
            any(
                "Accommodation | $200" in chunk.content
                for chunk in annual_leave_chunks
            )
        )

        self.assertTrue(
            any(
                chunk.title == "Annual Leave"
                for chunk in annual_leave_chunks
            )
        )

        self.assertTrue(
            any(
                chunk.title == "Travel Policy"
                for chunk in travel_policy_chunks
            )
        )

    def test_chunk_metadata_and_access_control(self):
        chunks = parse_uploaded_document(
            filename=self.file_path.name,
            content=self.file_path.read_bytes(),
            document_id="docx-test-002",
            department="Finance",
            permission_level=2,
        )

        self.assertTrue(chunks)

        for chunk in chunks:
            self.assertEqual(
                chunk.document_id,
                "docx-test-002",
            )
            self.assertEqual(chunk.department, "Finance")
            self.assertEqual(chunk.permission_level, 2)

            self.assertEqual(
                chunk.source_file,
                self.file_path.name,
            )

            self.assertEqual(chunk.page_start, 1)
            self.assertEqual(chunk.page_end, 1)

            self.assertIsNone(chunk.line_start)
            self.assertIsNone(chunk.line_end)

            self.assertTrue(chunk.element_ids)
            self.assertTrue(chunk.content.strip())

        chunk_ids = [chunk.chunk_id for chunk in chunks]

        self.assertEqual(
            len(chunk_ids),
            len(set(chunk_ids)),
        )

    def test_empty_docx_upload_adapter(self):
        empty_path = (
            Path(self.temp_dir.name) / "empty.docx"
        )

        Document().save(str(empty_path))

        chunks = parse_uploaded_document(
            filename=empty_path.name,
            content=empty_path.read_bytes(),
            document_id="docx-test-empty",
            department="General",
            permission_level=1,
        )

        self.assertEqual(chunks, [])

    def test_invalid_docx_document(self):
        invalid_path = (
            Path(self.temp_dir.name) / "invalid.docx"
        )

        invalid_path.write_bytes(
            b"This is not a valid DOCX document."
        )

        with self.assertRaisesRegex(
            ValueError,
            "Invalid or corrupted DOCX document",
        ):
            self.parser.parse(str(invalid_path))

    def test_invalid_docx_upload_adapter(self):
        with self.assertRaisesRegex(
            ValueError,
            "Invalid or corrupted DOCX document",
        ):
            parse_uploaded_document(
                filename="invalid.docx",
                content=b"Invalid DOCX content",
                document_id="docx-test-invalid",
                department="General",
                permission_level=1,
            )


if __name__ == "__main__":
    unittest.main()
