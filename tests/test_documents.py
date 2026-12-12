from pathlib import Path
from xml.sax.saxutils import escape
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from academicos.workers.documents import extract


DOCX_TYPE = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Override PartName="/word/document.xml"
ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""


def write_docx(path,body,members=()):
    with ZipFile(path,"w") as archive:
        archive.writestr("[Content_Types].xml",DOCX_TYPE)
        archive.writestr("word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{body}</w:body></w:document>')
        for name,value in members:
            archive.writestr(name,value)


def write_pdf(path, stream):
    """Write a small text-layer fixture without a PDF authoring dependency."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream)+stream+b"\nendstream",
    ]
    pdf=bytearray(b"%PDF-1.4\n")
    offsets=[]
    for number,body in enumerate(objects,1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode()+body+b"\nendobj\n")
    xref=len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        pdf.extend(f"{offset:010} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(pdf)


class DocumentTests(unittest.TestCase):
    def test_docx_heading_and_table_paragraph_preserve_order(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"outline.docx"
            write_docx(path,'''<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
                <w:r><w:t>Waves</w:t></w:r></w:p>
                <w:tbl><w:tr><w:tc><w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>
                <w:r><w:t>Interference</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                <w:p><w:r><w:t>Unclassified prose.</w:t></w:r></w:p>''')
            extracted=extract(path)
            self.assertEqual(extracted["draft"],"Waves\n  Interference")
            self.assertEqual(extracted["spans"],["Paragraph 1","Paragraph 2"])
            self.assertEqual(extracted["unassigned"],1)
            self.assertIn("Unclassified prose.",extracted["source"])

    def test_docx_rejects_macros_and_embedded_content(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"outline.docx"
            write_docx(path,"",[("word/vbaProject.bin",b"test")])
            with self.assertRaises(ValueError):
                extract(path)

    @unittest.skipUnless(Path("/usr/bin/pdftotext").is_file() and
                         Path("/usr/bin/pdfinfo").is_file(),"Poppler is not installed")
    def test_pdf_page_trace_and_empty_fallback(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"outline.pdf"
            write_pdf(path,b"BT /F1 18 Tf 32 680 Td (Unit 1: Waves) Tj "
                           b"0 -32 Td (1. Interference) Tj ET")
            extracted=extract(path)
            self.assertEqual(extracted["draft"],"Unit 1: Waves\n  1. Interference")
            self.assertTrue(all(span.startswith("Page 1") for span in extracted["spans"]))
            write_pdf(path,b"")
            with self.assertRaisesRegex(ValueError,"No text was found"):
                extract(path)


    def test_reference_corpus_docx_styles_take_precedence(self):
        with TemporaryDirectory() as directory:
            for index,title in enumerate(("Waves","Motion","Optics","Botany","Structures","Vectors",
                                         "Thermal systems","Logic","French grammar","Networks")):
                with self.subTest(title=title):
                    path=Path(directory)/f"sample-{index}.docx"
                    headings=(("Heading1",title),("Heading2","1. Introduction"),
                              ("Heading3","Foundations"),("Heading2","2.3.1 Further reading"))
                    paragraphs=[f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                                f'<w:r><w:t>{escape(text)}</w:t></w:r></w:p>'
                                for style,text in headings]
                    paragraphs.append("<w:p><w:r><w:t>2026 Semester 2</w:t></w:r></w:p>")
                    write_docx(path,"".join(paragraphs))
                    result=extract(path)
                    self.assertEqual(result["draft"],
                        f"{title}\n  1. Introduction\n    Foundations\n  2.3.1 Further reading")
                    self.assertEqual(result["unassigned"],1)
                    self.assertEqual(len(result["spans"]),4)

    @unittest.skipUnless(Path("/usr/bin/pdftotext").is_file() and
                         Path("/usr/bin/pdfinfo").is_file(),"Poppler is not installed")
    def test_reference_corpus_pdf_numbering_and_unassigned_text(self):
        with TemporaryDirectory() as directory:
            for index,title in enumerate(("Optics","Mechanics","Statistics","History","Algebra","Biology",
                                         "Design","Economics","Astronomy","Chemistry"),1):
                with self.subTest(title=title):
                    path=Path(directory)/f"sample-{index}.pdf"
                    stream=(f"BT /F1 15 Tf 32 740 Td (2026 Semester 2) Tj "
                            f"0 -30 Td (Unit {index}: {title}) Tj "
                            "0 -30 Td (1. Foundations) Tj "
                            "0 -30 Td (1.1.1 Methods) Tj "
                            "0 -30 Td (2. Applications) Tj ET")
                    write_pdf(path,stream.encode())
                    result=extract(path)
                    self.assertEqual(result["draft"],
                        f"Unit {index}: {title}\n  1. Foundations\n    1.1.1 Methods\n  2. Applications")
                    self.assertEqual(result["unassigned"],1)
                    self.assertEqual(len(set(result["spans"])),4)
