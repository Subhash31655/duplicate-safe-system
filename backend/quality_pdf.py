
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)


def generate_quality_pdf(report, dataset_name):

    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#17365D"),
        fontSize=20,
        spaceAfter=8 * mm,
    )

    normal_style = ParagraphStyle(
        "ReportNormal",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
    )

    heading_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#17365D"),
        fontSize=13,
        spaceBefore=3 * mm,
        spaceAfter=4 * mm,
    )

    cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        wordWrap="CJK",
    )

    header_style = ParagraphStyle(
        "TableHeader",
        parent=cell_style,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    elements = []

    # PAGE 1: SUMMARY REPORT

    elements.append(
        Paragraph("DATA QUALITY REPORT", title_style)
    )

    elements.append(
        Paragraph(
            f"<b>Dataset:</b> {escape(str(dataset_name))}",
            normal_style,
        )
    )

    elements.append(Spacer(1, 5 * mm))

    elements.append(
        Paragraph(
            f"<b>Data Quality Score:</b> "
            f"{report['quality_score']} / 100",
            heading_style,
        )
    )

    elements.append(
        Paragraph(
            f"<b>Quality Status:</b> "
            f"{escape(str(report['quality_status']).upper())}",
            normal_style,
        )
    )

    elements.append(Spacer(1, 7 * mm))

    # SUMMARY METRICS

    summary_data = [
        ["Metric", "Value"],
        ["Total Records", report["total_records"]],
        ["Total Columns", report["total_columns"]],
        ["Missing Values", report["total_missing_values"]],
        ["Duplicate Records", report["duplicate_records"]],
        ["Invalid Emails", report["total_invalid_emails"]],
        ["Invalid Phone Numbers", report["total_invalid_phone_numbers"]],
        ["Inconsistent Values", report["total_inconsistent_values"]],
        ["Total Quality Issues", report["total_quality_issues"]],
    ]

    summary_table = Table(
        summary_data,
        colWidths=[85 * mm, 85 * mm],
        hAlign="LEFT",
    )

    summary_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0),
             colors.HexColor("#17365D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ])
    )

    elements.append(summary_table)

    # PAGE 2: COLUMN-WISE ANALYSIS

    elements.append(PageBreak())

    elements.append(
        Paragraph("COLUMN-WISE ANALYSIS", heading_style)
    )

    headers = [
        "Column",
        "Data Type",
        "Missing",
        "Unique",
        "Type Status",
        "Invalid Email Count",
        "Invalid Phone Count",
        "Inconsistent Count",
        "Sample Values",
    ]

    column_widths = [
        25 * mm,
        20 * mm,
        14 * mm,
        15 * mm,
        24 * mm,
        25 * mm,
        27 * mm,
        25 * mm,
        69 * mm,
    ]

    column_data = [
        [
            Paragraph(escape(header), header_style)
            for header in headers
        ]
    ]

    # Limit samples to prevent oversized table cells
    MAX_SAMPLES = 5

    for column in report["columns"]:

        invalid_emails = column.get("invalid_emails", [])
        invalid_phones = column.get("invalid_phone_numbers", [])
        inconsistent_values = column.get("inconsistent_values", [])
        sample_values = column.get("sample_values", [])

        samples = sample_values[:MAX_SAMPLES]

        sample_text = ", ".join(
            map(str, samples)
        ) or "-"

        if len(sample_values) > MAX_SAMPLES:
            sample_text += (
                f" ... and {len(sample_values) - MAX_SAMPLES} more"
            )

        row = [
            column.get("column_name", "-"),
            column.get("data_type", "-"),
            column.get("missing_values", 0),
            column.get("unique_values", 0),
            column.get("data_type_status", "-"),
            len(invalid_emails),
            len(invalid_phones),
            len(inconsistent_values),
            sample_text,
        ]

        column_data.append([
            Paragraph(escape(str(value)), cell_style)
            for value in row
        ])

    column_table = Table(
        column_data,
        colWidths=column_widths,
        repeatRows=1,
        hAlign="LEFT",
        splitByRow=1,
    )

    column_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0),
             colors.HexColor("#17365D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white,
                colors.HexColor("#F2F6FA"),
            ]),
            ("PADDING", (0, 0), (-1, -1), 5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ])
    )

    elements.append(column_table)

    elements.append(Spacer(1, 8 * mm))

    # CONCLUSION

    elements.append(
        Paragraph("CONCLUSION", heading_style)
    )

    score = float(report["quality_score"])

    if score >= 80:
        conclusion = (
            "The dataset has good overall quality. "
            "However, the identified data quality issues should "
            "be reviewed and corrected before final processing."
        )

    elif score >= 50:
        conclusion = (
            "The dataset has moderate quality. "
            "Several data quality issues were identified and "
            "should be reviewed before further processing."
        )

    else:
        conclusion = (
            "The dataset has poor quality. "
            "Several data quality issues require attention "
            "and correction before further processing."
        )

    elements.append(
        Paragraph(conclusion, normal_style)
    )

    # GENERATE PDF

    doc.build(elements)

    buffer.seek(0)

    return buffer
