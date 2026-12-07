from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.models import utc_now
from .pdf_files import download


def report(title, columns, rows, filename, *, notes=()):
    output = BytesIO()
    doc = SimpleDocTemplate(output, leftMargin=38, rightMargin=38, topMargin=48, bottomMargin=42)
    styles = getSampleStyleSheet()
    body = ParagraphStyle("SIGEM tabla", fontSize=9, leading=12, splitLongWords=True)

    def paragraph(value, style=body):
        return Paragraph(escape(str(value if value not in (None, "") else "—")).replace("\n", "<br/>"), style)

    header = [paragraph(name, ParagraphStyle("Columna", parent=body, textColor=colors.white))
              for name in columns]
    table = LongTable([header] + [[paragraph(value if value is not None else "—") for value in row]
                                  for row in rows], repeatRows=1, splitInRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#122B49")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story = [paragraph(title, styles["Title"]), Spacer(1, 8)]
    story.extend(paragraph(note, styles["BodyText"]) for note in notes)
    if not rows:
        story.append(paragraph("No hay registros para los filtros seleccionados.", styles["BodyText"]))
    story.extend([Spacer(1, 10), table])
    generated = utc_now().strftime("%d/%m/%Y %H:%M UTC")

    def page(canvas, layout):
        canvas.setTitle(title)
        canvas.setFillColor(colors.HexColor("#122B49"))
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(38, layout.pagesize[1] - 27, "SIGEM · Sistema Inteligente de Gestión Municipal")
        canvas.setFont("Helvetica", 9)
        canvas.drawString(38, 23, f"Generado: {generated}")
        canvas.drawRightString(layout.pagesize[0] - 38, 23, f"Página {layout.page}")

    doc.build(story, onFirstPage=page, onLaterPages=page)
    return download(output.getvalue(), filename)

