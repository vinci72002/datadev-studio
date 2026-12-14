from base64 import b64encode
from html import escape
from io import BytesIO
from typing import Literal

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt

from .document import Diagram, Paragraph, SolutionDocument, Table, chapters
from .graphs import graph_connections, graph_markup, graph_png

ExportFormat = Literal["docx", "pdf", "md"]
MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
}
PDF_STYLE = """
@page {
  size: A4;
  margin: 17mm 15mm 19mm;
  @bottom-center { content: "第 " counter(page) " / " counter(pages) " 页"; color: #556480; }
}
body { font-family: 'Noto Sans CJK SC', sans-serif; color: #172642; font-size: 10pt; }
h1 { font-size: 22pt; margin-bottom: 10pt; }
h2 { font-size: 14pt; color: #304fcf; margin: 15pt 0 6pt; break-after: avoid; }
p { margin: 5pt 0; line-height: 1.5; overflow-wrap: anywhere; }
.notice { color: #8a4b0f; }
table { border-collapse: collapse; table-layout: fixed; width: 100%; margin: 6pt 0; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th, td { padding: 4.5pt; border: 0.5pt solid #d6dfef; vertical-align: top; overflow-wrap: anywhere; }
th { background: #edf2ff; text-align: left; }
figure { margin: 5pt 0; break-inside: avoid; }
figcaption { color: #344782; font-weight: bold; }
figure img { max-width: 100%; max-height: 155mm; width: auto; height: auto; }
"""


def render_markdown(document: SolutionDocument) -> bytes:
    def text(value: str) -> str:
        escaped = escape(value).replace("\\", "\\\\").replace("|", "\\|")
        return escaped.replace("`", "\\`").replace("\n", "<br>")

    output = [f"# {text(document.title)}"]
    if document.notice:
        output.append(f"> {text(document.notice)}")
    for heading, blocks in chapters(document):
        output.append(f"## {heading}")
        for block in blocks:
            if isinstance(block, Paragraph):
                output.append(text(block.text))
            elif isinstance(block, Table):
                rows = [block.headers, tuple("---" for _ in block.headers), *block.rows]
                output.append("\n".join(f"| {' | '.join(text(cell) for cell in row)} |" for row in rows))
            else:
                output.append(f"**{block.title}**\n\n```mermaid\n{graph_markup(block.flow)}\n```")
                output.append("\n".join(f"- {text(row)}" for row in graph_connections(block.flow)))
    return ("\n\n".join(output) + "\n").encode("utf-8")


def render_docx(document: SolutionDocument) -> bytes:
    word = Document()
    word.core_properties.title = document.title
    word.core_properties.subject = document.project
    normal = word.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10)
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    page = word.sections[0]
    page.page_width, page.page_height = Mm(210), Mm(297)
    page.left_margin = page.right_margin = Mm(17)
    page.top_margin = page.bottom_margin = Mm(17)

    word.add_heading(document.title, level=0)
    if document.notice:
        word.add_paragraph(document.notice)
    for heading, blocks in chapters(document):
        word.add_heading(heading, level=1)
        for block in blocks:
            if isinstance(block, Paragraph):
                word.add_paragraph(block.text)
            elif isinstance(block, Table):
                native = word.add_table(rows=1, cols=len(block.headers))
                native.style = "Light Shading Accent 1"
                header = native.rows[0]
                repeat = OxmlElement("w:tblHeader")
                repeat.set(qn("w:val"), "true")
                header._tr.get_or_add_trPr().append(repeat)
                for cell, text in zip(header.cells, block.headers):
                    cell.text = text
                for row in block.rows:
                    for cell, value in zip(native.add_row().cells, row):
                        cell.text = value
            else:
                caption = word.add_paragraph(block.title)
                caption.paragraph_format.keep_with_next = True
                png, width, height = graph_png(block.flow)
                word.add_picture(BytesIO(png), width=Inches(min(6.8, 6.2 * width / height)))
                for connection in graph_connections(block.flow):
                    word.add_paragraph(connection)
    buffer = BytesIO()
    word.save(buffer)
    return buffer.getvalue()


def render_pdf(document: SolutionDocument) -> bytes:
    from weasyprint import HTML

    def text(value: str) -> str:
        return escape(value).replace("\n", "<br>")

    output = [
        f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{text(document.title)}</title><style>{PDF_STYLE}</style></head><body>',
        f"<h1>{text(document.title)}</h1>",
    ]
    if document.notice:
        output.append(f'<p class="notice">{text(document.notice)}</p>')
    for heading, blocks in chapters(document):
        output.append(f"<h2>{heading}</h2>")
        for block in blocks:
            if isinstance(block, Paragraph):
                output.append(f"<p>{text(block.text)}</p>")
            elif isinstance(block, Table):
                output.append("<table><thead><tr>" + "".join(f"<th>{text(header)}</th>" for header in block.headers) + "</tr></thead><tbody>")
                output += ["<tr>" + "".join(f"<td>{text(cell)}</td>" for cell in row) + "</tr>" for row in block.rows]
                output.append("</tbody></table>")
            else:
                png, _, _ = graph_png(block.flow)
                data = b64encode(png).decode("ascii")
                output.append(f'<figure><figcaption>{text(block.title)}</figcaption><img alt="{escape(block.title)}" src="data:image/png;base64,{data}"></figure>')
                output += [f"<p>{text(connection)}</p>" for connection in graph_connections(block.flow)]
    return HTML(string="".join(output) + "</body></html>").write_pdf()


def render_document(document: SolutionDocument, format: ExportFormat) -> bytes:
    return {"docx": render_docx, "pdf": render_pdf, "md": render_markdown}[format](document)
