"""Export wallet details as CSV, Excel, or PDF."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.wallet_detail import full_wallet_view


def _view(limit: int = 500) -> dict[str, Any]:
    return full_wallet_view(history_limit=limit)


def export_csv(limit: int = 500) -> bytes:
    view = _view(limit)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "field", "value"])
    val = view.get("value") or {}
    for k, v in val.items():
        w.writerow(["value", k, v])
    w.writerow([])
    w.writerow(["holdings", "symbol", "qty", "mark", "value", "alloc_pct", "unrealized_pnl"])
    for h in view.get("holdings") or []:
        w.writerow(
            [
                "holding",
                h.get("symbol"),
                h.get("qty"),
                h.get("mark_price"),
                h.get("market_value"),
                h.get("allocation_pct"),
                h.get("unrealized_pnl"),
            ]
        )
    w.writerow([])
    w.writerow(["trade", "created_at", "symbol", "side", "qty", "price", "notional", "pnl", "strategy", "mode"])
    for t in view.get("trade_history") or []:
        mode = (t.get("meta") or {}).get("mode") or t.get("mode")
        w.writerow(
            [
                "trade",
                t.get("created_at"),
                t.get("symbol"),
                t.get("side"),
                t.get("qty"),
                t.get("price"),
                t.get("notional"),
                t.get("pnl"),
                t.get("strategy"),
                mode,
            ]
        )
    return buf.getvalue().encode("utf-8")


def export_excel(limit: int = 500) -> bytes:
    from openpyxl import Workbook

    view = _view(limit)
    wb = Workbook()
    # Summary
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Field", "Value"])
    for k, v in (view.get("value") or {}).items():
        ws.append([k, v])
    ws.append([])
    for k, v in (view.get("performance") or {}).items():
        ws.append([k, v])
    wal = view.get("wallet") or {}
    ws.append([])
    ws.append(["provider", wal.get("provider")])
    ws.append(["address", wal.get("address")])
    ws.append(["quote", wal.get("quote_asset")])

    wh = wb.create_sheet("Holdings")
    wh.append(["symbol", "qty", "mark_price", "market_value", "allocation_pct", "unrealized_pnl", "result"])
    for h in view.get("holdings") or []:
        wh.append(
            [
                h.get("symbol"),
                h.get("qty"),
                h.get("mark_price"),
                h.get("market_value"),
                h.get("allocation_pct"),
                h.get("unrealized_pnl"),
                h.get("result_label"),
            ]
        )

    wt = wb.create_sheet("Trades")
    wt.append(["created_at", "symbol", "side", "qty", "price", "notional", "pnl", "strategy", "mode", "status"])
    for t in view.get("trade_history") or []:
        mode = (t.get("meta") or {}).get("mode") or t.get("mode")
        wt.append(
            [
                t.get("created_at"),
                t.get("symbol"),
                t.get("side"),
                t.get("qty"),
                t.get("price"),
                t.get("notional"),
                t.get("pnl"),
                t.get("strategy"),
                mode,
                t.get("status"),
            ]
        )

    we = wb.create_sheet("EquityCurve")
    we.append(["created_at", "equity", "cash", "open_positions"])
    for e in view.get("equity_curve") or []:
        we.append([e.get("created_at"), e.get("equity"), e.get("cash"), e.get("open_positions")])

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def export_pdf(limit: int = 200) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    view = _view(limit)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm)
    styles = getSampleStyleSheet()
    story = []
    story.append(Paragraph("Orion — Wallet Report", styles["Title"]))
    story.append(Spacer(1, 0.3 * cm))
    wal = view.get("wallet") or {}
    val = view.get("value") or {}
    story.append(
        Paragraph(
            f"Provider: <b>{wal.get('provider')}</b> · Quote: {wal.get('quote_asset')} · "
            f"Address: {wal.get('address') or '—'}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 0.4 * cm))
    summary = [
        ["Total value", f"${val.get('total', 0):,.2f}"],
        ["Cash", f"${val.get('cash', 0):,.2f}"],
        ["Holdings", f"${val.get('holdings', 0):,.2f}"],
        ["Unrealized P&L", f"${val.get('unrealized_pnl', 0):,.2f}"],
        ["Realized P&L", f"${val.get('realized_pnl', 0):,.2f}"],
        ["All-time return", f"{val.get('all_time_return_pct', 0):.2f}%"],
    ]
    t = Table(summary, colWidths=[8 * cm, 6 * cm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph("Holdings", styles["Heading2"]))
    rows = [["Asset", "Value", "%", "P&L"]]
    rows.append(["CASH", f"${val.get('cash', 0):,.2f}", f"{val.get('cash_allocation_pct', 0)}%", "—"])
    for h in view.get("holdings") or []:
        rows.append(
            [
                str(h.get("symbol") or "").split("/")[0],
                f"${float(h.get('market_value') or 0):,.2f}",
                f"{h.get('allocation_pct', 0)}%",
                f"${float(h.get('unrealized_pnl') or 0):,.2f}",
            ]
        )
    th = Table(rows, colWidths=[4 * cm, 4 * cm, 3 * cm, 3 * cm])
    th.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(th)
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph("Recent trades", styles["Heading2"]))
    tr_rows = [["When", "Side", "Coin", "Notional", "P&L"]]
    for trow in (view.get("trade_history") or [])[:40]:
        tr_rows.append(
            [
                str(trow.get("created_at") or "")[:16],
                str(trow.get("side") or ""),
                str(trow.get("symbol") or "").split("/")[0],
                f"${float(trow.get('notional') or 0):,.2f}",
                f"${float(trow.get('pnl') or 0):,.2f}",
            ]
        )
    tt = Table(tr_rows, colWidths=[3.5 * cm, 2.5 * cm, 2.5 * cm, 3 * cm, 2.5 * cm])
    tt.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.2, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(tt)
    story.append(Spacer(1, 0.6 * cm))
    story.append(
        Paragraph(
            "Generated by Orion. Not financial advice. Experimental software.",
            styles["Italic"],
        )
    )
    doc.build(story)
    return buf.getvalue()
