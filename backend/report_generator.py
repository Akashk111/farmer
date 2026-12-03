import io
import json
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


FOREST_GREEN = colors.HexColor("#1B5E20")
FRESH_GREEN = colors.HexColor("#2E7D32")
SOFT_GREEN_BG = colors.HexColor("#E8F5E9")
WARN_BG = colors.HexColor("#FFF8E1")
WARN_BORDER = colors.HexColor("#F9A825")
CHARCOAL = colors.HexColor("#1F2933")
MUTED = colors.HexColor("#52606D")


def _fmt_val(val, suffix=""):
    if val is None or val == "":
        return "Not Provided (NULL)"
    return f"{val}{suffix}"


def build_recommendation_pdf(recommendation, farmer, farm, data_sources) -> bytes:
    """Generate a structured, professional PDF decision-support report using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="Crop Choice Planner Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=FOREST_GREEN,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=MUTED,
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=FOREST_GREEN,
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodyTextCustom",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=CHARCOAL,
        leading=13,
    )
    small_style = ParagraphStyle(
        "SmallNote",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=MUTED,
        leading=11.5,
    )

    story = []

    # Header
    story.append(Paragraph("CROP CHOICE PLANNER", title_style))
    story.append(
        Paragraph(
            f"Smart Agricultural Decision Support System Report &bull; Report #{recommendation.id} &bull; Generated {recommendation.created_at.strftime('%Y-%m-%d %H:%M UTC')}",
            subtitle_style,
        )
    )

    # Farmer & Farm Summary Table
    story.append(Paragraph("1. Farmer & Farm Profile Summary", section_style))
    missing_fields = json.loads(recommendation.missing_fields_json or "[]")
    farm_name = farm.farm_name if farm else "Ad-hoc Farm Evaluation"
    farm_area = f"{farm.land_area} {farm.land_area_unit}" if farm else "Not Specified"

    meta_rows = [
        ["Farmer Name", farmer.full_name, "District / Taluk", f"{recommendation.district} / {_fmt_val(recommendation.taluk)}"],
        ["Mobile / Email", f"{farmer.mobile_number} | {farmer.email}", "Farm Profile", f"{farm_name} ({farm_area})"],
        ["Season", recommendation.season, "Water Availability", _fmt_val(recommendation.water_availability)],
        ["Soil Type", _fmt_val(recommendation.soil_type), "Soil pH", _fmt_val(recommendation.soil_ph)],
        [
            "NPK (kg/ha)",
            f"N: {_fmt_val(recommendation.nitrogen)} | P: {_fmt_val(recommendation.phosphorus)} | K: {_fmt_val(recommendation.potassium)}",
            "Rainfall (mm)",
            f"Expected: {_fmt_val(recommendation.expected_rainfall_mm)} | Hist: {_fmt_val(recommendation.historical_rainfall_mm)}",
        ],
        [
            "Data Completeness",
            f"{recommendation.data_completeness_pct:.1f}% ({'Provisional' if recommendation.is_provisional else 'Complete'})",
            "Missing Inputs",
            ", ".join(missing_fields) if missing_fields else "None",
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[34 * mm, 55 * mm, 34 * mm, 55 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), SOFT_GREEN_BG),
                ("BACKGROUND", (2, 0), (2, -1), SOFT_GREEN_BG),
                ("TEXTCOLOR", (0, 0), (-1, -1), CHARCOAL),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD2D9")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)

    # Missing-data warning banner if provisional
    if recommendation.is_provisional:
        story.append(Spacer(1, 6))
        warn_tbl = Table(
            [
                [
                    Paragraph(
                        f"<b>MISSING DATA & UNCERTAINTY WARNING:</b> Data completeness is {recommendation.data_completeness_pct:.1f}%. "
                        f"Missing fields ({', '.join(missing_fields)}) were kept as NULL and NOT substituted with zero. "
                        "This recommendation is provisional until missing farm soil/rainfall tests are updated.",
                        body_style,
                    )
                ]
            ],
            colWidths=[178 * mm],
        )
        warn_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), WARN_BG),
                    ("BOX", (0, 0), (-1, -1), 1, WARN_BORDER),
                    ("PADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(warn_tbl)

    # Top Recommended Crops Table
    story.append(Paragraph("2. Top Recommended Crops & Factor Scores", section_style))
    top_details = recommendation.details[:5]
    crop_rows = [["Rank", "Crop", "Final Score", "Soil / Season / Water / Risk", "Suitability & Risk"]]
    for d in top_details:
        s_txt = f"{d.soil_score:.0f}" if d.soil_score is not None else "NULL"
        se_txt = f"{d.season_score:.0f}" if d.season_score is not None else "NULL"
        w_txt = f"{d.water_score:.0f}" if d.water_score is not None else "NULL"
        r_txt = f"{d.risk_score:.0f}" if d.risk_score is not None else "NULL"
        crop_rows.append(
            [
                f"#{d.rank_position}",
                f"{d.crop.crop_name}\n({d.crop.scientific_name})",
                f"{d.final_score:.1f} / 100",
                f"{s_txt} / {se_txt} / {w_txt} / {r_txt}",
                f"{d.suitability_label}\n{d.risk_category}",
            ]
        )

    crop_table = Table(crop_rows, colWidths=[14 * mm, 44 * mm, 26 * mm, 50 * mm, 44 * mm])
    crop_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FOREST_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT_GREEN_BG]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD2D9")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(crop_table)

    # Detailed Explanations
    story.append(Paragraph("3. Recommendation Explanations, Water & Estimated Costs", section_style))
    land_acres = float(recommendation.land_size or 1.0)
    for d in top_details:
        est_cost = (
            f"Est. Expense: Rs. {int(d.crop.estimated_cost_per_acre_inr * land_acres):,} (for {land_acres:g} ac — Demo Ref.)"
            if d.crop.estimated_cost_per_acre_inr
            else "Est. Expense: N/A"
        )
        water_txt = f"Water: {d.crop.water_requirement} ({int(d.crop.min_rainfall_mm)}-{int(d.crop.max_rainfall_mm)} mm) | Duration: {d.crop.growing_duration_days} days"
        story.append(
            Paragraph(
                f"<b>#{d.rank_position} {d.crop.crop_name} ({d.final_score:.1f}/100 - {d.suitability_label}):</b> "
                f"{d.explanation_en} <i>[{water_txt} | {est_cost}]</i>",
                body_style,
            )
        )
        story.append(Spacer(1, 4))

    # 7-Stage Farming Calendar Summary for Top Crop
    if top_details:
        from backend.agri_advisors import generate_crop_calendar

        top_crop = top_details[0].crop
        story.append(Paragraph(f"4. Indicative 7-Stage Farming Calendar ({top_crop.crop_name})", section_style))
        cal_stages = generate_crop_calendar(
            top_crop.crop_name,
            top_crop.growing_duration_days,
            recommendation.created_at.date(),
            recommendation.district,
        )
        cal_rows = [["Stage", "Target Window", "Key Field Activity"]]
        for st in cal_stages:
            cal_rows.append([f"{st['step']}. {st['stage']}", st["window_label"], st["tasks"]])
        cal_table = Table(cal_rows, colWidths=[42 * mm, 42 * mm, 94 * mm])
        cal_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), FOREST_GREEN),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT_GREEN_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD2D9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(cal_table)

    # Data Sources & Provenance
    story.append(Paragraph("5. Agricultural Data Sources & Quality Status", section_style))
    for src in data_sources:
        story.append(
            Paragraph(
                f"&bull; <b>{src.dataset_name}</b> — {src.source_organization} "
                f"(Updated: {src.last_updated.isoformat()}, Status: {src.quality_status})",
                small_style,
            )
        )

    # Disclaimer
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "<b>Disclaimer:</b> Crop Choice Planner provides agricultural decision support using recorded agronomic ranges and demonstration datasets. "
            "Scores are NOT predictions or guarantees of crop yield, weather outcomes, or future market profits. Consult your local Krishi Vigyan Kendra (KVK) or Agricultural Officer before major seasonal investments.",
            small_style,
        )
    )

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def build_soil_health_pdf(inputs: dict, analysis: dict) -> bytes:
    """Generate a downloadable 11-parameter Soil Health Summary PDF report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="Soil Health Analysis Report",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("SHTitle", parent=styles["Heading1"], fontSize=17, textColor=FOREST_GREEN, spaceAfter=4)
    section_style = ParagraphStyle("SHSection", parent=styles["Heading2"], fontSize=12, textColor=FOREST_GREEN, spaceBefore=10, spaceAfter=6)
    body_style = ParagraphStyle("SHBody", parent=styles["Normal"], fontSize=9.5, textColor=CHARCOAL, leading=13)
    small_style = ParagraphStyle("SHSmall", parent=styles["Normal"], fontSize=8.5, textColor=MUTED, leading=11.5)

    story = [
        Paragraph("CROP CHOICE PLANNER — SOIL HEALTH ANALYSIS REPORT", title_style),
        Paragraph(f"Soil Class: {analysis.get('soil_type', 'Not Specified')} | Complete 11-Parameter Soil Health Check", small_style),
        Spacer(1, 8),
        Paragraph("1. Tested & Reported Soil Parameters (11 Indicators)", section_style),
    ]

    micro = analysis.get("micronutrients") or {}
    rows = [
        ["Parameter", "Measured Input", "Analytical Status"],
        ["Soil pH", _fmt_val(inputs.get("soil_ph")), analysis.get("ph_status", "Missing")],
        ["Nitrogen (N)", _fmt_val(inputs.get("nitrogen"), " kg/ha"), analysis.get("n_status", "Missing")],
        ["Phosphorus (P)", _fmt_val(inputs.get("phosphorus"), " kg/ha"), analysis.get("p_status", "Missing")],
        ["Potassium (K)", _fmt_val(inputs.get("potassium"), " kg/ha"), analysis.get("k_status", "Missing")],
        ["Organic Carbon", _fmt_val(inputs.get("organic_carbon"), "%"), analysis.get("oc_status", "Missing")],
        ["Sulphur (S)", micro.get("Sulphur", "Missing"), micro.get("Sulphur", "Missing")],
        ["Zinc (Zn)", micro.get("Zinc", "Missing"), micro.get("Zinc", "Missing")],
        ["Iron (Fe)", micro.get("Iron", "Missing"), micro.get("Iron", "Missing")],
        ["Copper (Cu)", micro.get("Copper", "Missing"), micro.get("Copper", "Missing")],
        ["Manganese (Mn)", micro.get("Manganese", "Missing"), micro.get("Manganese", "Missing")],
        ["Boron (B)", micro.get("Boron", "Missing"), micro.get("Boron", "Missing")],
    ]
    tbl = Table(rows, colWidths=[52 * mm, 56 * mm, 70 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FOREST_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT_GREEN_BG]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD2D9")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)
    story.append(Paragraph("2. Soil-Management Guidance", section_style))
    for rec in analysis.get("recommendations", []):
        story.append(Paragraph(f"&bull; {rec}", body_style))
        story.append(Spacer(1, 3))
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<b>Advisory Disclaimer:</b> {analysis.get('disclaimer', '')}", small_style))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
