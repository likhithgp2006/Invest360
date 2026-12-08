"""
PDF (ReportLab) and Excel (openpyxl) report generators using real user portfolio data.
"""
from collections import defaultdict
import io
from typing import Any

from django.utils import timezone
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.portfolio.analytics import (
    compute_analytics,
    compute_dashboard_summary,
    compute_pnl_report,
)
from apps.portfolio.models import PortfolioSnapshot, Transaction

REPORT_TITLES = {
    "complete": "Complete Investment Report",
    "broker_wise": "Broker-Wise Investment Report",
    "pnl": "Profit & Loss Report",
    "sector_wise": "Sector-Wise Allocation Report",
    "monthly_performance": "Monthly Performance Report",
    "tax_summary": "Consolidated Capital Gains Report",
}


def _collect_report_sections(user, report_type: str) -> dict[str, Any]:
    summary = compute_dashboard_summary(user)
    analytics = compute_analytics(user)
    pnl_data = compute_pnl_report(user)

    sections: list[dict[str, Any]] = []

    if report_type in ("complete", "broker_wise"):
        rows = [
            [
                b["broker_name"],
                b["account_label"],
                b["status"],
                b["holdings_count"],
                f"{b['invested_value']:,.2f}",
                f"{b['current_value']:,.2f}",
            ]
            for b in summary["broker_summary"]
        ]
        sections.append(
            {
                "heading": "Broker-Wise Summary",
                "headers": ["Broker", "Account", "Status", "Holdings", "Invested (INR)", "Current Value (INR)"],
                "rows": rows,
            }
        )

    if report_type in ("complete", "sector_wise"):
        rows = [
            [
                s["sector"],
                s["holdings_count"],
                f"{s['invested']:,.2f}",
                f"{s['current_value']:,.2f}",
                f"{s['pnl']:,.2f}",
                f"{s['share_pct']:.2f}%",
            ]
            for s in analytics.get("sector_allocation", [])
        ]
        sections.append(
            {
                "heading": "Sector-Wise Allocation",
                "headers": ["Sector", "Holdings", "Invested (INR)", "Current Value (INR)", "P&L (INR)", "Share %"],
                "rows": rows,
            }
        )

    if report_type in ("complete", "pnl"):
        rows = [
            [
                h["symbol"],
                h["broker_name"],
                h["sector"],
                f"{h['quantity']:g}",
                f"{h['average_price']:,.2f}",
                f"{h['last_price']:,.2f}" if h["price_available"] else "Unavailable",
                f"{h['invested_value']:,.2f}",
                f"{h['current_value']:,.2f}",
                f"{h['unrealized_pnl']:+,.2f}",
                f"{h['return_pct']:+.2f}%",
            ]
            for h in pnl_data["holdings"]
        ]
        sections.append(
            {
                "heading": "Holdings & Profit/Loss Breakdown",
                "headers": [
                    "Symbol",
                    "Broker",
                    "Sector",
                    "Qty",
                    "Avg Price",
                    "Last Price",
                    "Invested",
                    "Current",
                    "Unrealized P&L",
                    "Return %",
                ],
                "rows": rows,
            }
        )

    if report_type == "monthly_performance":
        snapshots = list(PortfolioSnapshot.objects.filter(user=user).order_by("recorded_at"))
        by_month: dict[str, PortfolioSnapshot] = {}
        for snap in snapshots:
            key = snap.recorded_at.strftime("%Y-%m")
            by_month[key] = snap  # keep latest snapshot in each month
        rows = []
        for ym, snap in sorted(by_month.items()):
            inv = float(snap.total_invested)
            cur = float(snap.current_value)
            pnl = float(snap.unrealized_pnl)
            ret = (pnl / inv * 100.0) if inv > 0 else 0.0
            rows.append(
                [
                    ym,
                    snap.accounts_count,
                    snap.holdings_count,
                    f"{inv:,.2f}",
                    f"{cur:,.2f}",
                    f"{pnl:+,.2f}",
                    f"{ret:+.2f}%",
                ]
            )
        sections.append(
            {
                "heading": "Monthly Portfolio Snapshots",
                "headers": ["Month", "Accounts", "Holdings", "Invested (INR)", "Current Value (INR)", "Unrealized P&L", "Return %"],
                "rows": rows,
            }
        )

    if report_type == "tax_summary":
        sells = list(
            Transaction.objects.filter(user=user, tx_type="SELL")
            .select_related("broker_account")
            .order_by("-executed_at")
        )
        rows = []
        for tx in sells:
            rows.append(
                [
                    tx.executed_at.strftime("%Y-%m-%d"),
                    tx.symbol,
                    tx.broker_account.broker_name,
                    f"{float(tx.quantity):g}",
                    f"{float(tx.price):,.2f}",
                    f"{float(tx.total_amount):,.2f}",
                    f"{float(tx.realized_pnl):+,.2f}" if tx.realized_pnl is not None else "Not specified",
                    "Confirmed" if tx.is_confirmed else "Inferred",
                ]
            )
        sections.append(
            {
                "heading": "Consolidated Sell Transactions & Estimated Realized Gains",
                "headers": ["Date", "Symbol", "Broker", "Qty", "Sell Price", "Sale Value", "Realized P&L", "Source"],
                "rows": rows,
            }
        )

    return {
        "title": REPORT_TITLES.get(report_type, "Invest360 Portfolio Report"),
        "generated_at": timezone.now().strftime("%Y-%m-%d %H:%M IST"),
        "summary": summary,
        "sections": sections,
    }


def build_pdf_report(user, report_type: str) -> tuple[bytes, int]:
    data = _collect_report_sections(user, report_type)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=28,
        rightMargin=28,
        topMargin=28,
        bottomMargin=28,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>Invest360 — {data['title']}</b>", styles["Title"]),
        Paragraph(
            f"Generated for {user.full_name or user.email} on {data['generated_at']}",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    summary = data["summary"]
    kpi_table = Table(
        [
            ["Total Invested (INR)", "Current Value (INR)", "Unrealized P&L (INR)", "Realized P&L (INR)", "Return %", "Accounts"],
            [
                f"{summary['total_invested']:,.2f}",
                f"{summary['current_value']:,.2f}",
                f"{summary['unrealized_pnl']:+,.2f}",
                f"{summary['realized_pnl']:+,.2f}",
                f"{summary['overall_return_pct']:+.2f}%",
                str(summary["accounts_count"]),
            ],
        ],
        repeatRows=1,
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(kpi_table)
    elements.append(Spacer(1, 16))

    total_rows = 0
    for sec in data["sections"]:
        elements.append(Paragraph(f"<b>{sec['heading']}</b>", styles["Heading2"]))
        elements.append(Spacer(1, 6))
        if not sec["rows"]:
            elements.append(Paragraph("No records available for this section yet.", styles["Normal"]))
            elements.append(Spacer(1, 10))
            continue

        total_rows += len(sec["rows"])
        table_data = [sec["headers"]] + sec["rows"]
        tbl = Table(table_data, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(tbl)
        elements.append(Spacer(1, 14))

    doc.build(elements)
    return buf.getvalue(), total_rows


def build_excel_report(user, report_type: str) -> tuple[bytes, int]:
    data = _collect_report_sections(user, report_type)
    wb = openpyxl.Workbook()
    ws_summary = wb.active
    ws_summary.title = "Overview"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws_summary.append(["Invest360 Portfolio Report", data["title"]])
    ws_summary.append(["Account Holder", user.full_name or user.email])
    ws_summary.append(["Generated At", data["generated_at"]])
    ws_summary.append([])
    summary = data["summary"]
    ws_summary.append(["Metric", "Value"])
    for cell in ws_summary[5]:
        cell.fill = header_fill
        cell.font = header_font
    ws_summary.append(["Total Invested (INR)", summary["total_invested"]])
    ws_summary.append(["Current Value (INR)", summary["current_value"]])
    ws_summary.append(["Unrealized P&L (INR)", summary["unrealized_pnl"]])
    ws_summary.append(["Realized P&L (INR)", summary["realized_pnl"]])
    ws_summary.append(["Overall Return %", summary["overall_return_pct"]])
    ws_summary.append(["Holdings Count", summary["holdings_count"]])
    ws_summary.append(["Connected Accounts", summary["accounts_count"]])

    total_rows = 0
    for sec in data["sections"]:
        sheet_title = sec["heading"][:28]
        ws = wb.create_sheet(title=sheet_title)
        ws.append(sec["headers"])
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        for row in sec["rows"]:
            ws.append(row)
            total_rows += 1

        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 38)

    ws_summary.column_dimensions["A"].width = 26
    ws_summary.column_dimensions["B"].width = 32

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), total_rows
