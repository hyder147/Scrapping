# -*- coding: utf-8 -*-
"""
excel_export.py
----------------
Shared export helpers used by BOTH entry points (main.py CLI and gui.py
desktop app), so the Excel styling and Google Sheets push logic lives in
exactly one place instead of being copy-pasted in two files and drifting
apart over time.
"""

import logging

from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

logger = logging.getLogger("excel_export")

BASE_COLUMNS = ["Business Name", "Phone", "Email", "Address", "Website"]


def style_excel(path: str, columns: list, footer_note: str):
    """Apply the standard look (header fill, banded rows, borders, frozen
    header, auto-filter, footer note) to an already-written .xlsx file."""
    wb = load_workbook(path)
    ws = wb.active

    header_fill = PatternFill("solid", start_color="1F4E79", end_color="1F4E79")
    header_font = Font(name="Arial", bold=True, color="FFFFFF", size=11)
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align
        cell.border = border
    ws.row_dimensions[1].height = 28

    row_colors = ["FFFFFF", "EBF3FB"]
    data_font = Font(name="Arial", size=10)
    data_align = Alignment(vertical="center", wrap_text=False)

    for i, row in enumerate(ws.iter_rows(min_row=2), start=0):
        fill_color = row_colors[i % 2]
        fill = PatternFill("solid", start_color=fill_color, end_color=fill_color)
        for cell in row:
            cell.fill = fill
            cell.font = data_font
            cell.alignment = data_align
            cell.border = border
        ws.row_dimensions[i + 2].height = 18

    col_widths = {
        "Business Name": 32, "Phone": 18, "Email": 32,
        "Address": 40, "Website": 38, "Search Term": 18, "Location": 20,
    }
    for col_idx, _ in enumerate(ws.columns, start=1):
        header_val = ws.cell(row=1, column=col_idx).value
        width = col_widths.get(header_val, 20)
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    last_row = ws.max_row + 2
    ws.cell(row=last_row, column=1).value = footer_note
    ws.cell(row=last_row, column=1).font = Font(name="Arial", size=9, italic=True, color="808080")

    wb.save(path)


def push_to_google_sheets(df, sheet_id: str):
    """
    Optional: push the final DataFrame to a Google Sheet.
    Requires:  pip install gspread google-auth
    Plus a service-account 'credentials.json' in this folder, shared with
    that service account's email as an Editor on the target sheet.
    """
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError:
        logger.warning(
            "Google Sheets export requested but 'gspread'/'google-auth' aren't installed. "
            "Run: pip install gspread google-auth"
        )
        return

    try:
        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_file("credentials.json", scopes=scopes)
        client = gspread.authorize(creds)
        sheet = client.open_by_key(sheet_id).sheet1
        sheet.clear()
        sheet.update([df.columns.values.tolist()] + df.values.tolist())
        logger.info(f"Pushed {len(df)} rows to Google Sheet {sheet_id}")
    except FileNotFoundError:
        logger.warning("credentials.json not found — skipping Google Sheets export.")
    except Exception as e:
        logger.error(f"Google Sheets export failed: {e}")   