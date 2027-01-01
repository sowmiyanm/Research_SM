#!/usr/bin/env python3
"""Serve the latest generated Excel report as a read-only local web app."""

import argparse
import json
import math
import re
import sys
import threading
import webbrowser
from datetime import date, datetime, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zipfile import BadZipFile
from urllib.parse import parse_qs, urlparse

from openpyxl import load_workbook
import report_help
from openpyxl.utils import coordinate_to_tuple
from openpyxl.utils.cell import range_boundaries


HERE = Path(__file__).resolve().parent
REPORT_PATTERN = re.compile(r"^Delivery_Report_(\d{4}-\d{2}-\d{2})(?:_\d{4})?\.xlsx$")
WORKBOOK_LOCK = threading.RLock()
WORKBOOK_CACHE = {"signature": None, "workbook": None, "path": None}


def find_latest_report(directory=HERE):
    reports = []
    for path in directory.glob("Delivery_Report_*.xlsx"):
        match = REPORT_PATTERN.match(path.name)
        if path.is_file() and match:
            reports.append((match.group(1), path.stat().st_mtime_ns, path))
    if not reports:
        return None
    return max(reports, key=lambda item: (item[0], item[1]))[2]


def get_workbook():
    report_path = find_latest_report()
    if report_path is None:
        raise FileNotFoundError("No Delivery_Report_YYYY-MM-DD.xlsx report was found.")

    stat = report_path.stat()
    signature = (str(report_path), stat.st_mtime_ns, stat.st_size)
    with WORKBOOK_LOCK:
        if WORKBOOK_CACHE["signature"] != signature:
            previous = WORKBOOK_CACHE["workbook"]
            workbook = load_workbook(report_path, data_only=True, read_only=False)
            WORKBOOK_CACHE.update(
                signature=signature,
                workbook=workbook,
                path=report_path,
            )
            if previous is not None:
                previous.close()
        return report_path, WORKBOOK_CACHE["workbook"]


def header_metadata(worksheet):
    candidates = {}
    filter_row = None
    if worksheet.auto_filter.ref:
        min_col, min_row, _max_col, _max_row = range_boundaries(worksheet.auto_filter.ref)
        filter_row = min_row
        candidates[filter_row] = (100000, 100000)

    freeze = worksheet.freeze_panes
    if freeze:
        freeze_row = coordinate_to_tuple(freeze)[0] if isinstance(freeze, str) else freeze.row
        if freeze_row > 1:
            candidates.setdefault(freeze_row - 1, (0, 0))

    styled_rows = []
    dense_rows = []
    for row_number in range(1, min(worksheet.max_row, 25) + 1):
        cells = [
            cell for cell in worksheet[row_number]
            if cell.value is not None and cell.value != ""
        ]
        if not cells:
            continue
        styled = sum(1 for cell in cells if cell.font.bold and cell.fill.fill_type)
        dense_rows.append((len(cells), row_number))
        if styled:
            styled_rows.append((styled, len(cells), row_number))

    for styled, filled, row_number in sorted(styled_rows, reverse=True)[:10]:
        candidates.setdefault(row_number, (styled, filled))

    if not candidates and dense_rows:
        max_filled = max(count for count, _row in dense_rows)
        for count, row_number in dense_rows:
            if count >= max(2, int(max_filled * 0.6)):
                candidates[row_number] = (0, count)

    if filter_row is not None:
        default_row = filter_row
    elif styled_rows:
        default_row = max(styled_rows)[2]
    elif candidates:
        default_row = max(candidates, key=lambda row: (candidates[row][1], -row))
    else:
        default_row = 1

    ordered_candidates = [default_row]
    for row_number in sorted(candidates):
        if row_number not in ordered_candidates:
            ordered_candidates.append(row_number)
    return default_row, ordered_candidates[:12]


def json_value(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def sheet_summary(worksheet):
    header_row, header_candidates = header_metadata(worksheet)
    return {
        "name": worksheet.title,
        "rows": worksheet.max_row,
        "columns": worksheet.max_column,
        "headerRow": header_row,
        "headerCandidates": header_candidates,
    }


def sheet_payload(worksheet):
    header_row, header_candidates = header_metadata(worksheet)
    # Store an explicit format for each numeric cell. Different sections of
    # Action Plan reuse a column for e.g. risk, stop price and quantity.
    formats = ["General"] * worksheet.max_column  # legacy API supplies column count
    rows = []
    for row_number, cells in enumerate(
        worksheet.iter_rows(
            min_row=1,
            max_row=worksheet.max_row,
            max_col=worksheet.max_column,
        ),
        start=1,
    ):
        values = [json_value(cell.value) for cell in cells]
        if not any(value is not None and value != "" for value in values):
            continue
        numeric_formats = {i: cell.number_format for i, cell in enumerate(cells)
                           if isinstance(values[i], (int, float)) and cell.number_format != "General"}
        rows.append({"excelRow": row_number, "values": values, "formats": numeric_formats})

    sections = report_help.sections_for(worksheet)
    known_headers = report_help.header_rows(worksheet)
    if known_headers and not sections:
        header_row = known_headers[0]
        header_candidates = [header_row]
    if worksheet.title == "Daily Bands" and worksheet.max_row >= 2:
        header_row, header_candidates = 2, [2]
    if worksheet.title == "Guide":
        header_row, header_candidates = 1, [1]
    metric_help = {str(n): {str(c.column-1): report_help.metric(c.value) for c in worksheet[n]
                           if c.value is not None and report_help.metric(c.value)}
                   for n in set(header_candidates + known_headers)}
    return {
        **sheet_summary(worksheet),
        "headerRow": header_row,
        "headerCandidates": header_candidates,
        "sections": sections,
        "help": report_help.TABS.get(worksheet.title, "Read the worksheet notes and verify source dates."),
        "metricHelp": metric_help,
        "actions": report_help.ACTIONS,
        "columnFormats": formats,
        "data": rows,
    }


def report_metadata(path):
    # Read the signature of the loaded workbook under the lock. The file
    # might already have been replaced on disk since it was opened.
    _, modified, size = WORKBOOK_CACHE["signature"]
    return {
        "report": path.name,
        "version": f"{path.name}/{modified}/{size}",
        "modified": datetime.fromtimestamp(modified / 1e9).astimezone().isoformat(timespec="minutes"),
    }


def send_json(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


class ReportViewerHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self.serve_static("report_viewer.html", "text/html; charset=utf-8")
        elif parsed.path == "/styles.css":
            self.serve_static("report_viewer.css", "text/css; charset=utf-8")
        elif parsed.path == "/app.js":
            self.serve_static("report_viewer.js", "text/javascript; charset=utf-8")
        elif parsed.path == "/api/sheets":
            self.serve_sheets()
        elif parsed.path == "/api/sheet":
            self.serve_sheet(parse_qs(parsed.query).get("name", [""])[0])
        else:
            self.send_error(404)

    def serve_static(self, filename, content_type):
        path = HERE / filename
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def serve_sheets(self):
        try:
            with WORKBOOK_LOCK:
                path, workbook = get_workbook()
                payload = {
                    **report_metadata(path),
                    "sheets": [sheet_summary(ws) for ws in workbook.worksheets],
                    "freshness": ({str(r[0]): str(r[1]) for r in workbook["Data Status"].iter_rows(min_row=3, values_only=True)
                                   if r[0] is not None} if "Data Status" in workbook else {}),
                }
            send_json(self, 200, payload)
        except (OSError, ValueError, BadZipFile) as exc:
            send_json(self, 404, {"error": str(exc)})

    def serve_sheet(self, name):
        try:
            with WORKBOOK_LOCK:
                path, workbook = get_workbook()
                if name not in workbook.sheetnames:
                    send_json(self, 404, {"error": "Worksheet not found in the latest report."})
                    return
                payload = {**report_metadata(path), **sheet_payload(workbook[name])}
            send_json(self, 200, payload)
        except (OSError, ValueError, BadZipFile) as exc:
            send_json(self, 404, {"error": str(exc)})

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        description="Open a read-only localhost viewer for the latest Excel report."
    )
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")

    try:
        report, _workbook = get_workbook()
    except (OSError, ValueError, BadZipFile) as exc:
        raise SystemExit(f"Cannot start report viewer: {exc}") from exc

    address = ("127.0.0.1", args.port)
    try:
        server = ThreadingHTTPServer(address, ReportViewerHandler)
    except OSError as exc:
        raise SystemExit(f"Cannot start report viewer on port {args.port}: {exc}") from exc

    url = f"http://127.0.0.1:{args.port}/"
    print(f"Read-only report viewer for {report.name}")
    print(f"Open {url}  (press Ctrl+C in this terminal to stop)")
    webbrowser.open(url, new=1)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping report viewer.")
    finally:
        server.server_close()
        with WORKBOOK_LOCK:
            workbook = WORKBOOK_CACHE["workbook"]
            if workbook is not None:
                workbook.close()
                WORKBOOK_CACHE.update(signature=None, workbook=None, path=None)


if __name__ == "__main__":
    main()
