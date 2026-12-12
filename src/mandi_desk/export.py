"""Excel download: the receipt as a spreadsheet whose formulas point at the source rows.

Generic on purpose: the MCP server describes the sheets (env["workbook"], see sheets.py) and the rows come
from the server's mandi://rows resource. This module only writes cells; it computes nothing.
"""
from __future__ import annotations

import csv
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF4CC")
ROW_REF = re.compile(r"\{\{row:(\d+)\}\}")
IN_REF = re.compile(r"\{\{in:(\w+)\}\}")
FOOT_REF = re.compile(r"\{foot(\d+)\}")


def lines_needed(env: dict) -> list[int]:
    out = set(env.get("lines_used") or [])
    for f in env.get("facts") or []:
        out.update(f.get("lines") or [])
    for sh in (env.get("workbook") or {}).get("sheets", []):
        for row in sh.get("body", []) + sh.get("footer", []):
            for cell in row:
                if isinstance(cell, str):
                    out.update(int(x) for x in ROW_REF.findall(cell))
    return sorted(out)


def _num(x: str):
    try:
        v = float(x)
        return int(v) if v.is_integer() else v
    except ValueError:
        return x


def render(env: dict, rows_csv: str) -> bytes:
    wb = Workbook()
    rows_ws = wb.active
    rows_ws.title = "Rows"
    reader = csv.reader(io.StringIO(rows_csv))
    header = next(reader, ["line"])
    rows_ws.append(header)
    where = {}
    for r in reader:
        rows_ws.append([_num(x) for x in r])
        where[int(r[0])] = rows_ws.max_row
    modal = get_column_letter(header.index("modal_price") + 1) if "modal_price" in header else "K"

    spec = env.get("workbook") or {}
    names = {}
    if spec.get("inputs"):
        wi = wb.create_sheet("Inputs", 0)
        for i, (key, label, value) in enumerate(spec["inputs"], start=1):
            wi.cell(i, 1, label)
            wi.cell(i, 2, value).fill = INPUT
            names[key] = f"Inputs!$B${i}"

    def resolve(cell, r, first, last, foot):
        if not (isinstance(cell, str) and cell.startswith("=")):
            return cell
        s = ROW_REF.sub(lambda m: f"Rows!${modal}${where[int(m.group(1))]}" if int(m.group(1)) in where else "NA()", cell)
        s = IN_REF.sub(lambda m: names[m.group(1)], s)
        s = FOOT_REF.sub(lambda m: str(foot[int(m.group(1)) - 1]), s)
        return s.replace("{r}", str(r)).replace("{first}", str(first)).replace("{last}", str(last))

    for k, sh in enumerate(spec.get("sheets", [])):
        ws = wb.create_sheet(sh["name"], k)
        ws.append(sh["header"])
        first, last = 2, 1 + len(sh["body"])
        foot = [last + 2 + i for i in range(len(sh.get("footer", [])))]
        for i, row in enumerate(sh["body"]):
            for j, cell in enumerate(row, start=1):
                ws.cell(first + i, j, resolve(cell, first + i, first, last, foot))
        for i, row in enumerate(sh.get("footer", [])):
            for j, cell in enumerate(row, start=1):
                c = ws.cell(foot[i], j, resolve(cell, foot[i], first, last, foot))
                if j <= 2 and isinstance(cell, str) and not cell.startswith("="):
                    c.font = BOLD
        if sh.get("note"):
            ws.cell((foot[-1] if foot else last) + 2, 1, sh["note"])

    wf = wb.create_sheet("Facts")
    wf.append(["id", "fact", "value", "unit", "CSV lines"])
    for f in env.get("facts") or []:
        wf.append([f.get("id"), f.get("label"), f.get("value"), f.get("unit"),
                   " ".join(str(x) for x in (f.get("lines") or []))])
    for ws in wb.worksheets:
        for c in ws[1]:
            c.font = BOLD
        ws.freeze_panes = "A2" if ws.title in ("Rows", "Facts") else None
        for i, col in enumerate(ws.columns, start=1):
            width = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[get_column_letter(i)].width = max(10, min(48, width + 2))
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()
