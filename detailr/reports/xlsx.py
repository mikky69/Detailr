"""Excel export for the BEME with live formulas (Amount = Qty × Rate)."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="1B3A6B")
ZEBRA = PatternFill("solid", fgColor="F1F4FA")
TOTAL = PatternFill("solid", fgColor="FFE9A8")
THIN = Side(style="thin", color="B8C2D6")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
NAIRA = '"₦"#,##0.00'


def _head(ws, row, labels, widths=None):
    for i, lab in enumerate(labels, 1):
        c = ws.cell(row=row, column=i, value=lab)
        c.font = Font(bold=True, color="FFFFFF"); c.fill = HEAD; c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BOX
        if widths:
            ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]


def beme_xlsx(beme: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "BILL OF ENGINEERING MEASUREMENT AND EVALUATION"; ws["A1"].font = Font(bold=True, size=14, color="1B3A6B")
    ws["A2"] = f"Project: {beme.get('title','')}    Client: {beme.get('client','')}    Location: {beme.get('location','')}"
    total_refs = []
    for b in beme["bills"]:
        sh = wb.create_sheet(f"Bill {b['no']}")
        sh["A1"] = f"BILL No. {b['no']}: {b['title']}"; sh["A1"].font = Font(bold=True, size=12, color="1B3A6B")
        _head(sh, 3, ["Item", "Description", "Unit", "Qty", "Rate (₦)", "Amount (₦)"], [8, 70, 8, 12, 16, 18])
        r = 4
        for i, it in enumerate(b["items"]):
            sh.cell(r, 1, it["item"]); sh.cell(r, 2, it["desc"]).alignment = Alignment(wrap_text=True, vertical="top")
            sh.cell(r, 3, it["unit"]); sh.cell(r, 4, it["qty"]).number_format = "#,##0.00"
            sh.cell(r, 5, it["rate"]).number_format = NAIRA
            sh.cell(r, 6, f"=D{r}*E{r}").number_format = NAIRA
            for c in range(1, 7):
                sh.cell(r, c).border = BOX
                if i % 2:
                    sh.cell(r, c).fill = ZEBRA
            r += 1
        sh.cell(r, 2, "Carried to summary").font = Font(bold=True)
        cell = sh.cell(r, 6, f"=SUM(F4:F{r-1})"); cell.number_format = NAIRA; cell.font = Font(bold=True); cell.fill = TOTAL
        total_refs.append((b["no"], b["title"], f"='Bill {b['no']}'!F{r}"))
    _head(ws, 4, ["Bill", "Description", "Amount (₦)"], [8, 60, 22])
    r = 5
    for no, title, ref in total_refs:
        ws.cell(r, 1, no); ws.cell(r, 2, title); ws.cell(r, 3, ref).number_format = NAIRA
        for c in range(1, 4):
            ws.cell(r, c).border = BOX
        r += 1
    s = beme["summary"]
    ws.cell(r, 2, "Sub-total").font = Font(bold=True); ws.cell(r, 3, f"=SUM(C5:C{r-1})").number_format = NAIRA
    sub = r; r += 1
    ws.cell(r, 2, "Contingency (%)"); ws.cell(r, 4, s["contingency_pct"]); ws.cell(r, 3, f"=C{sub}*D{r}/100").number_format = NAIRA
    cont = r; r += 1
    ws.cell(r, 2, "VAT (%)"); ws.cell(r, 4, s["vat_pct"]); ws.cell(r, 3, f"=(C{sub}+C{cont})*D{r}/100").number_format = NAIRA
    vat = r; r += 1
    ws.cell(r, 2, "GRAND TOTAL").font = Font(bold=True, size=12)
    c = ws.cell(r, 3, f"=C{sub}+C{cont}+C{vat}"); c.number_format = NAIRA; c.font = Font(bold=True, size=12); c.fill = TOTAL
    # materials
    ms = wb.create_sheet("Materials")
    ms["A1"] = "SCHEDULE OF MATERIALS"; ms["A1"].font = Font(bold=True, size=12, color="1B3A6B")
    _head(ms, 3, ["Material", "Quantity", "Unit", "Unit price (₦)", "Amount (₦)"], [42, 14, 16, 16, 18])
    r = 4
    for m in beme["materials"]:
        ms.cell(r, 1, m["material"]); ms.cell(r, 2, m["qty"]); ms.cell(r, 3, m["unit"])
        if m["rate"]:
            ms.cell(r, 4, m["rate"]).number_format = NAIRA
            ms.cell(r, 5, f"=B{r}*D{r}").number_format = NAIRA
        r += 1
    ps = wb.create_sheet("Prices")
    _head(ps, 1, ["Key", "Rate (₦)", "Unit", "Source / note"], [22, 14, 14, 60])
    for i, (k, v) in enumerate(beme["prices"].items(), 2):
        ps.cell(i, 1, k); ps.cell(i, 2, v["rate"]).number_format = NAIRA; ps.cell(i, 3, v["unit"]); ps.cell(i, 4, v["source"])
    qs = wb.create_sheet("Take-off")
    _head(qs, 1, ["Quantity", "Value"], [40, 40])
    i = 2
    for k, v in beme["quantities"].items():
        if isinstance(v, (int, float, str)):
            qs.cell(i, 1, k); qs.cell(i, 2, v); i += 1
    for rm in beme["quantities"].get("rooms", []):
        qs.cell(i, 1, f"Room: {rm['name']}"); qs.cell(i, 2, f"{rm['area']} m², perimeter {rm['perimeter']} m"); i += 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def bbs_xlsx(rows: list[dict]) -> bytes:
    wb = Workbook(); ws = wb.active; ws.title = "BBS"
    ws["A1"] = "BAR BENDING SCHEDULE – BS 8666:2020"; ws["A1"].font = Font(bold=True, size=12, color="1B3A6B")
    cols = ["Member", "Bar mark", "Type", "Size", "No. mbrs", "No. each", "Total", "Length (mm)", "Shape", "A", "B", "C", "D", "E/r", "Mass (kg)"]
    _head(ws, 3, cols, [16, 9, 7, 7, 9, 9, 9, 12, 8, 8, 8, 8, 8, 8, 12])
    r = 4
    for row in rows:
        vals = [row.get("member", ""), row.get("mark"), row.get("type", "Y"), row.get("dia"), row.get("n_members", 1),
                row.get("n_each", 1), None, row.get("length"), row.get("shape"), row.get("A"), row.get("B"), row.get("C"),
                row.get("D"), row.get("E")]
        for c, v in enumerate(vals, 1):
            ws.cell(r, c, v).border = BOX
        ws.cell(r, 7, f"=E{r}*F{r}")
        ws.cell(r, 15, f"=G{r}*H{r}/1000*D{r}^2/162.2").number_format = "0.00"
        r += 1
    ws.cell(r, 14, "TOTAL").font = Font(bold=True)
    ws.cell(r, 15, f"=SUM(O4:O{r-1})").font = Font(bold=True)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()
