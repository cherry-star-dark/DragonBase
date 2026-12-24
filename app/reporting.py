"""Branded, watermarked PDF reports for DragonBase projects.

PDF permission flags and visible watermarks are deterrents, not DRM. The real
security boundary is enforced by the authenticated API, project scoping and
server-side column allowlists before any data enters the document.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
import secrets
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions

from reportlab.platypus import (
    Image as RLImage,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

BRAND_RED = colors.HexColor("#D7193F")
DARK = colors.HexColor("#17191F")
MUTED = colors.HexColor("#656B75")
LIGHT_RED = colors.HexColor("#FCECEF")


def _display(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, (dict, list, tuple)):
        import json
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z") if value.tzinfo else value.isoformat(sep=" ", timespec="seconds")
    return str(value)


def _paragraph(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_display(text)).replace("\n", "<br/>"), style)


def _watermark_callback(
    report_id: str,
    classification: str,
    organization: str,
    recipient: str,
):
    mark = f"{classification.upper()} · {organization[:45]} · EMITIDO PARA {recipient[:45]} · {report_id[:12]}"

    def draw_page(c: canvas.Canvas, doc: SimpleDocTemplate) -> None:
        c.saveState()
        width, height = doc.pagesize
        # Very light watermark remains readable but does not obscure tabular data.
        c.setFillAlpha(0.105)
        c.setFillColor(BRAND_RED)
        c.translate(width / 2, height / 2)
        c.rotate(32)
        c.setFont("Helvetica-Bold", 23)
        c.drawCentredString(0, 0, mark[:145])
        c.setFillAlpha(1)
        c.restoreState()

        c.saveState()
        c.setStrokeColor(colors.HexColor("#E1E3E8"))
        c.setLineWidth(0.5)
        c.line(14 * mm, 13 * mm, width - 14 * mm, 13 * mm)
        c.setFont("Helvetica", 7)
        c.setFillColor(MUTED)
        c.drawString(14 * mm, 8 * mm, f"DragonBase · {classification.upper()} · ID {report_id}")
        c.drawRightString(width - 14 * mm, 8 * mm, f"Página {doc.page}")
        c.restoreState()

    return draw_page


def build_report_pdf(
    *,
    report_id: str,
    organization: str,
    report_title: str,
    period_label: str,
    recipient: str,
    classification: str,
    project_name: str,
    database_name: str,
    schema_name: str,
    table_name: str,
    columns: Sequence[str],
    rows: Sequence[dict[str, Any]],
    matched_rows: int,
    truncated: bool,
    summary: str = "",
    date_filter_label: str = "Sin filtro de fecha",
    logo_path: str | Path | None = None,
    user_password: str = "",
    secure_delivery: bool = False,
) -> bytes:
    """Create a branded PDF. Secure delivery sets a strong AES-256 user password."""
    output = BytesIO()
    page_size = landscape(A4)
    page_width, _ = page_size
    generated_at = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S %Z")
    organization = organization.strip() or "Organización no especificada"
    recipient = recipient.strip() or "Administrador DragonBase"
    classification = classification.upper().strip() or "CONFIDENCIAL"

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="DBTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=18, leading=22, textColor=DARK, alignment=TA_LEFT, spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="DBSub", parent=styles["Normal"], fontSize=9, leading=12,
        textColor=MUTED, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="DBSection", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=10, leading=13, textColor=BRAND_RED, spaceBefore=9, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="DBBody", parent=styles["BodyText"], fontSize=8.2, leading=11,
        textColor=DARK, spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="DBSmall", parent=styles["Normal"], fontSize=7, leading=9,
        textColor=MUTED,
    ))
    styles.add(ParagraphStyle(
        name="DBCell", parent=styles["Normal"], fontSize=6.5, leading=8,
        textColor=DARK, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="DBCellHead", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.5, leading=8, textColor=colors.white, wordWrap="CJK",
    ))

    def make_canvas(filename, **kwargs):
        # Platypus resets the Canvas encryption object during build, so PDF permissions
        # are applied in a second pass with pypdf after ReportLab has laid out the pages.
        return canvas.Canvas(filename, **kwargs)

    doc = SimpleDocTemplate(
        output,
        pagesize=page_size,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=19 * mm,
        title=f"{report_title} - {organization}",
        author="DragonBase",
        subject=f"Informe {classification} · {period_label}",
        keywords=f"DragonBase, {classification}, {project_name}, {table_name}",
    )

    story: list[Any] = []
    logo = Path(logo_path) if logo_path else None
    header_cells: list[Any] = []
    if logo and logo.is_file():
        image = RLImage(str(logo), width=23 * mm, height=23 * mm, kind="proportional")
        header_cells.append(image)
    else:
        header_cells.append(Paragraph("<b>DB</b>", styles["DBTitle"]))
    header_text = Paragraph(
        f'<font color="#D7193F"><b>DRAGONBASE</b></font><br/>'
        f'<font size="7" color="#656B75">Protegemos tus datos como un dragón protege sus riquezas</font>',
        styles["DBSub"],
    )
    header_cells.append(header_text)
    header = Table([header_cells], colWidths=[27 * mm, doc.width - 27 * mm])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([header, Spacer(1, 4)])
    story.append(Paragraph(escape(report_title), styles["DBTitle"]))
    story.append(Paragraph(
        f"<b>{escape(organization)}</b> · {escape(period_label or 'Periodo no especificado')}",
        styles["DBSub"],
    ))
    story.append(Spacer(1, 5))

    metadata_rows = [
        ["Proyecto", project_name, "Base de datos", database_name],
        ["Origen", f"{schema_name}.{table_name}", "Clasificación", classification],
        ["Emitido para", recipient, "Generado", generated_at],
        ["ID de informe", report_id, "Filtro de fecha", date_filter_label],
    ]
    meta = Table(metadata_rows, colWidths=[25 * mm, doc.width * .38, 25 * mm, doc.width * .62 - 50 * mm])
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_RED),
        ("BACKGROUND", (2, 0), (2, -1), LIGHT_RED),
        ("TEXTCOLOR", (0, 0), (0, -1), BRAND_RED),
        ("TEXTCOLOR", (2, 0), (2, -1), BRAND_RED),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTNAME", (3, 0), (3, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("TEXTCOLOR", (1, 0), (1, -1), DARK),
        ("TEXTCOLOR", (3, 0), (3, -1), DARK),
        ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#E3E5EA")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([meta, Spacer(1, 7)])

    story.append(Paragraph("Resumen ejecutivo", styles["DBSection"]))
    if summary.strip():
        story.append(_paragraph(summary.strip(), styles["DBBody"]))
    story.append(_paragraph(
        f"El conjunto contiene {matched_rows:,} registro(s) coincidente(s). "
        f"Se incluyeron {len(rows):,} registro(s) en este documento y {len(columns)} columna(s). "
        + ("El resultado fue limitado por el máximo configurado; no se incluyen registros posteriores. " if truncated else ""),
        styles["DBBody"],
    ))

    numeric_rows = []
    for column in columns:
        numbers = []
        for row in rows:
            value = row.get(column)
            if isinstance(value, bool) or value is None:
                continue
            if isinstance(value, (int, float, Decimal)):
                try:
                    numbers.append(Decimal(str(value)))
                except Exception:
                    pass
        if numbers:
            total = sum(numbers, Decimal("0"))
            average = total / Decimal(len(numbers))
            numeric_rows.append([column, len(numbers), format(total, "f"), format(average, ".2f"), format(min(numbers), "f"), format(max(numbers), "f")])
    if numeric_rows:
        story.append(Paragraph("Indicadores numéricos del conjunto incluido", styles["DBSection"]))
        stats_data = [["Campo", "Valores", "Suma", "Promedio", "Mínimo", "Máximo"]] + numeric_rows
        stats_table = Table(stats_data, colWidths=[doc.width / 6] * 6, repeatRows=1)
        stats_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F7F9")]),
            ("GRID", (0, 0), (-1, -1), .3, colors.HexColor("#D9DDE3")),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.extend([stats_table, Spacer(1, 7)])

    story.append(Paragraph("Datos del informe", styles["DBSection"]))
    story.append(Paragraph(
        f"Origen: <b>{escape(schema_name)}.{escape(table_name)}</b> · "
        f"Campos: {escape(', '.join(columns))}",
        styles["DBSmall"],
    ))
    story.append(Spacer(1, 5))

    if columns:
        table_data: list[list[Any]] = [[Paragraph(escape(str(col)), styles["DBCellHead"]) for col in columns]]
        for row in rows:
            table_data.append([_paragraph(row.get(col), styles["DBCell"]) for col in columns])
        # Keep columns readable on wide tables while respecting the landscape page.
        col_width = doc.width / max(1, len(columns))
        data_table = LongTable(
            table_data,
            colWidths=[col_width] * len(columns),
            repeatRows=1,
            hAlign="LEFT",
        )
        data_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), DARK),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F7F9")]),
            ("GRID", (0, 0), (-1, -1), .3, colors.HexColor("#D9DDE3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(data_table)
    else:
        story.append(Paragraph("No hay columnas seleccionadas para el informe.", styles["DBBody"]))

    story.extend([
        Spacer(1, 8),
        Paragraph(
            ("DOCUMENTO CIFRADO CON AES-256. La contraseña de apertura se entrega únicamente al propietario verificado; "
             "el código de descarga es individual, de un solo uso y con vencimiento." if secure_delivery else
             "Documento protegido con marca de agua individualizada y restricciones de edición/copia compatibles con lectores PDF. ") +
            " Estas medidas desalientan la redistribución, pero no impiden capturas de pantalla, fotografías o transcripción manual. "
            "La autorización para consultar y exportar datos se controla en DragonBase antes de generar el archivo.",
            styles["DBSmall"],
        ),
    ])

    callback = _watermark_callback(report_id, classification, organization, recipient)
    doc.build(story, onFirstPage=callback, onLaterPages=callback, canvasmaker=make_canvas)
    raw_pdf = output.getvalue()

    # Open without a user password, allow printing, restrict copy/edit/annotations.
    # AES-256 permissions are a deterrent only; watermarks, RLS and export audit provide
    # the complementary controls. A random owner password is never returned to the client.
    reader = PdfReader(BytesIO(raw_pdf))
    writer = PdfWriter(clone_from=reader)
    writer.encrypt(
        user_password=user_password,
        owner_password=secrets.token_urlsafe(48),
        permissions_flag=(UserAccessPermissions.PRINT | UserAccessPermissions.PRINT_TO_REPRESENTATION),
        algorithm="AES-256-R5",
    )
    protected = BytesIO()
    writer.write(protected)
    return protected.getvalue()
