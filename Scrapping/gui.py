# -*- coding: utf-8 -*-
"""
gui.py
------
Desktop GUI for the Lead Scraper. This is the file PyInstaller should
package (see BUILD.md): `pyinstaller --onefile --windowed --name
"LeadScraperPro" gui.py`.

It reuses the exact same engine as the CLI (scraper.py, ai_processor.py,
google_places_source.py, excel_export.py, license_manager.py) — no logic
is duplicated here, only the Tkinter window and the thread that drives it.
"""
import asyncio
import logging
import os
import queue
import sys
import threading
import webbrowser
from datetime import datetime

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

import pandas as pd

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from scraper import YellowPagesScraper
from google_places_source import search_places
from ai_processor import AIProcessor
from excel_export import BASE_COLUMNS, style_excel, push_to_google_sheets
import license_manager as lic

APP_TITLE = "Lead Scraper Pro"

# ⚠️ Put your own Gumroad / Lemon Squeezy (or other storefront) link here —
# it's shown as a button on the license-activation screen.
BUY_URL = "https://example.com/buy-lead-scraper-pro"

DEFAULT_OUTPUT_FILE = "YellowPages_Leads.xlsx"


# ---------------------------------------------------------------------------
# Logging -> queue, so the background thread can safely feed the Text widget
# on the main thread (Tkinter is not thread-safe).
# ---------------------------------------------------------------------------
class QueueLogHandler(logging.Handler):
    def __init__(self, log_queue: "queue.Queue"):
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record):
        try:
            self.log_queue.put(self.format(record))
        except Exception:
            pass


def setup_logging(log_queue: "queue.Queue"):
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")

    handler = QueueLogHandler(log_queue)
    handler.setFormatter(fmt)
    root.addHandler(handler)

    try:
        file_handler = logging.FileHandler("scraper.log", encoding="utf-8")
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except Exception:
        pass  # non-fatal if the folder is read-only


# ---------------------------------------------------------------------------
# License-activation modal — shown before the main window if not licensed
# ---------------------------------------------------------------------------
class LicenseDialog(tk.Toplevel):
    def __init__(self, master, on_success):
        super().__init__(master)
        self.title("Activate License")
        self.resizable(False, False)
        self.on_success = on_success
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.grab_set()  # modal

        frm = ttk.Frame(self, padding=24)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text=APP_TITLE, font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=2, pady=(0, 10)
        )
        ttk.Label(
            frm,
            text="This copy isn't activated yet.\n"
                 "Enter the email and license key from your purchase receipt.",
            justify="center",
        ).grid(row=1, column=0, columnspan=2, pady=(0, 15))

        ttk.Label(frm, text="Email:").grid(row=2, column=0, sticky="e", padx=4, pady=4)
        self.email_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.email_var, width=34).grid(row=2, column=1, pady=4)

        ttk.Label(frm, text="License key:").grid(row=3, column=0, sticky="e", padx=4, pady=4)
        self.key_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.key_var, width=34).grid(row=3, column=1, pady=4)

        self.error_lbl = ttk.Label(frm, text="", foreground="#B00020")
        self.error_lbl.grid(row=4, column=0, columnspan=2, pady=(4, 0))

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, pady=(14, 0))
        ttk.Button(btns, text="Activate", command=self._activate).pack(side="left", padx=5)
        ttk.Button(btns, text="Buy a license", command=lambda: webbrowser.open(BUY_URL)).pack(
            side="left", padx=5
        )

        self.bind("<Return>", lambda _e: self._activate())

    def _activate(self):
        email = self.email_var.get().strip()
        key = self.key_var.get().strip()
        if not email or not key:
            self.error_lbl.config(text="Enter both your email and license key.")
            return
        if lic.validate_key(key, email):
            lic.save_license(key, email)
            self.destroy()
            self.on_success()
        else:
            self.error_lbl.config(text="That key doesn't match that email. Check both and try again.")

    def _on_close(self):
        self.master.destroy()
        sys.exit(0)


# ---------------------------------------------------------------------------
# Main application window
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("720x640")
        self.minsize(640, 560)

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        setup_logging(self.log_queue)
        self.logger = logging.getLogger("gui")

        self.running = False
        self.stop_event = threading.Event()

        self.withdraw()  # hide main window until licensed
        if lic.is_licensed():
            self._build_ui()
            self.deiconify()
        else:
            LicenseDialog(self, on_success=self._on_licensed)

        self.after(150, self._poll_log_queue)

    def _on_licensed(self):
        self._build_ui()
        self.deiconify()

    # -- UI construction ----------------------------------------------------
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        form = ttk.Frame(self, padding=14)
        form.pack(fill="x")

        # Search term(s)
        ttk.Label(form, text="Search term(s):").grid(row=0, column=0, sticky="w", **pad)
        self.search_var = tk.StringVar(value="Plumbers")
        ttk.Entry(form, textvariable=self.search_var, width=40).grid(row=0, column=1, columnspan=2, sticky="we", **pad)
        ttk.Label(form, text="comma-separated for multiple", foreground="#666").grid(row=0, column=3, sticky="w")

        # Location(s)
        ttk.Label(form, text="Location(s):").grid(row=1, column=0, sticky="w", **pad)
        self.location_var = tk.StringVar(value="Los Angeles, CA")
        ttk.Entry(form, textvariable=self.location_var, width=40).grid(row=1, column=1, columnspan=2, sticky="we", **pad)
        ttk.Label(form, text="semicolon-separated for multiple", foreground="#666").grid(row=1, column=3, sticky="w")

        # Max results
        ttk.Label(form, text="Max results per search:").grid(row=2, column=0, sticky="w", **pad)
        self.max_var = tk.StringVar(value="50")
        ttk.Entry(form, textvariable=self.max_var, width=10).grid(row=2, column=1, sticky="w", **pad)

        # Data source
        ttk.Label(form, text="Data source:").grid(row=3, column=0, sticky="w", **pad)
        self.source_var = tk.StringVar(value="yellowpages")
        src_frame = ttk.Frame(form)
        src_frame.grid(row=3, column=1, columnspan=3, sticky="w")
        ttk.Radiobutton(
            src_frame, text="YellowPages (scrape)", variable=self.source_var,
            value="yellowpages", command=self._on_source_change,
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            src_frame, text="Google Places API (official, no email data)", variable=self.source_var,
            value="google", command=self._on_source_change,
        ).pack(side="left")

        # Google API key (only relevant for google source)
        self.api_key_lbl = ttk.Label(form, text="Google API key:")
        self.api_key_lbl.grid(row=4, column=0, sticky="w", **pad)
        self.api_key_var = tk.StringVar()
        self.api_key_entry = ttk.Entry(form, textvariable=self.api_key_var, width=40, show="•")
        self.api_key_entry.grid(row=4, column=1, columnspan=2, sticky="we", **pad)

        # Headless + proxy (only relevant for yellowpages source)
        self.headless_var = tk.BooleanVar(value=False)
        self.headless_chk = ttk.Checkbutton(form, text="Run headless (no visible browser window)", variable=self.headless_var)
        self.headless_chk.grid(row=5, column=0, columnspan=2, sticky="w", **pad)

        ttk.Label(form, text="Proxy file (optional):").grid(row=6, column=0, sticky="w", **pad)
        self.proxy_var = tk.StringVar()
        self.proxy_entry = ttk.Entry(form, textvariable=self.proxy_var, width=32)
        self.proxy_entry.grid(row=6, column=1, sticky="we", **pad)
        self.proxy_btn = ttk.Button(form, text="Browse…", command=self._browse_proxy)
        self.proxy_btn.grid(row=6, column=2, sticky="w")

        # Output file
        ttk.Label(form, text="Output Excel file:").grid(row=7, column=0, sticky="w", **pad)
        self.output_var = tk.StringVar(value=DEFAULT_OUTPUT_FILE)
        ttk.Entry(form, textvariable=self.output_var, width=32).grid(row=7, column=1, sticky="we", **pad)
        ttk.Button(form, text="Save as…", command=self._browse_output).grid(row=7, column=2, sticky="w")

        # Google Sheet ID (optional, works with either source)
        ttk.Label(form, text="Google Sheet ID (optional):").grid(row=8, column=0, sticky="w", **pad)
        self.sheet_id_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.sheet_id_var, width=40).grid(row=8, column=1, columnspan=2, sticky="we", **pad)

        form.columnconfigure(1, weight=1)

        # Run / Stop buttons + status
        action_frame = ttk.Frame(self, padding=(14, 0))
        action_frame.pack(fill="x")
        self.run_btn = ttk.Button(action_frame, text="Run", command=self._on_run)
        self.run_btn.pack(side="left")
        self.stop_btn = ttk.Button(action_frame, text="Stop", command=self._on_stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(action_frame, textvariable=self.status_var, foreground="#444").pack(side="left", padx=10)

        # Log output
        log_frame = ttk.Frame(self, padding=14)
        log_frame.pack(fill="both", expand=True)
        ttk.Label(log_frame, text="Log:").pack(anchor="w")
        self.log_text = scrolledtext.ScrolledText(log_frame, height=16, state="disabled", wrap="word")
        self.log_text.pack(fill="both", expand=True)

        self._on_source_change()  # set initial enabled/disabled state

    # -- Field enable/disable based on data source --------------------------
    def _on_source_change(self):
        is_google = self.source_var.get() == "google"
        self.api_key_entry.config(state="normal" if is_google else "disabled")
        self.api_key_lbl.config(foreground="black" if is_google else "#999")
        self.headless_chk.config(state="disabled" if is_google else "normal")
        self.proxy_entry.config(state="disabled" if is_google else "normal")
        self.proxy_btn.config(state="disabled" if is_google else "normal")

    def _browse_proxy(self):
        path = filedialog.askopenfilename(title="Select proxy list (.txt)", filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if path:
            self.proxy_var.set(path)

    def _browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Save leads as…", defaultextension=".xlsx",
            filetypes=[("Excel workbook", "*.xlsx")], initialfile=self.output_var.get(),
        )
        if path:
            self.output_var.set(path)

    # -- Log queue polling (runs on the main/UI thread) ----------------------
    def _poll_log_queue(self):
        try:
            while True:
                line = self.log_queue.get_nowait()
                self.log_text.config(state="normal")
                self.log_text.insert("end", line + "\n")
                self.log_text.see("end")
                self.log_text.config(state="disabled")
        except queue.Empty:
            pass
        self.after(150, self._poll_log_queue)

    # -- Run / Stop -----------------------------------------------------------
    def _on_run(self):
        if self.running:
            return

        search_terms = [s.strip() for s in self.search_var.get().split(",") if s.strip()]
        locations = [l.strip() for l in self.location_var.get().split(";") if l.strip()]

        if not search_terms or not locations:
            messagebox.showerror("Missing input", "Enter at least one search term and one location.")
            return
        try:
            max_results = int(self.max_var.get())
            if max_results <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid input", "Max results must be a positive whole number.")
            return

        source = self.source_var.get()
        api_key = self.api_key_var.get().strip()
        if source == "google" and not api_key:
            messagebox.showerror("Missing API key", "Enter your Google Places API key, or switch to YellowPages.")
            return

        output_path = self.output_var.get().strip() or DEFAULT_OUTPUT_FILE
        headless = self.headless_var.get()
        proxy_file = self.proxy_var.get().strip() or None
        sheet_id = self.sheet_id_var.get().strip() or None

        self.running = True
        self.stop_event.clear()
        self.run_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status_var.set("Running…")
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")

        thread = threading.Thread(
            target=self._run_scrape_thread,
            args=(search_terms, locations, max_results, output_path, source, api_key, headless, proxy_file, sheet_id),
            daemon=True,
        )
        thread.start()

    def _on_stop(self):
        self.stop_event.set()
        self.status_var.set("Stopping… (finishing current page)")
        self.stop_btn.config(state="disabled")

    def _run_scrape_thread(self, *args):
        try:
            result = asyncio.run(self._scrape_async(*args))
            self.after(0, self._on_done, result, None)
        except Exception as e:
            self.after(0, self._on_done, None, e)

    async def _scrape_async(self, search_terms, locations, max_results, output_path,
                             source, api_key, headless, proxy_file, sheet_id):
        processor = AIProcessor()
        tag_columns = len(search_terms) * len(locations) > 1
        all_rows = []

        proxies = []
        if proxy_file:
            try:
                with open(proxy_file, "r", encoding="utf-8") as f:
                    proxies = [line.strip() for line in f if line.strip()]
            except FileNotFoundError:
                self.logger.warning(f"Proxy file not found: {proxy_file}")

        scraper = None
        if source == "yellowpages":
            scraper = YellowPagesScraper(headless=headless, proxies=proxies)
            self.logger.info("Launching browser...")
            await scraper.start()

        try:
            for term in search_terms:
                for loc in locations:
                    if self.stop_event.is_set():
                        self.logger.info("Stop requested — ending run.")
                        raise _StopRequested()

                    self.logger.info("=" * 50)
                    self.logger.info(f"Search: {term}  |  Where: {loc}")
                    self.logger.info("=" * 50)

                    if source == "yellowpages":
                        raw = await scraper.scrape_listings(
                            term, loc, max_results, stop_event=self.stop_event
                        )
                    else:
                        raw = await asyncio.to_thread(search_places, api_key, term, loc, max_results)

                    for r in raw:
                        clean = processor.clean_record(r, term if tag_columns else "", loc if tag_columns else "")
                        all_rows.append(clean)
                        self.logger.info(f"OK  {clean['Business Name'] or '(unnamed)'}")
        except _StopRequested:
            pass
        finally:
            if scraper:
                await scraper.close()

        if not all_rows:
            self.logger.warning("No records collected.")
            return None

        columns = BASE_COLUMNS + (["Search Term", "Location"] if tag_columns else [])
        df = pd.DataFrame(all_rows)[columns]

        self.logger.info(f"Writing {len(df)} records to {output_path} ...")
        df.to_excel(output_path, index=False)

        source_label = "yellowpages.com" if source == "yellowpages" else "Google Places API"
        footer = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  Source: {source_label}"
        style_excel(output_path, columns, footer)

        if sheet_id:
            try:
                await asyncio.to_thread(push_to_google_sheets, df, sheet_id)
            except Exception as e:
                self.logger.warning(f"Google Sheets push failed: {e}")

        self.logger.info(f"Done. {len(df)} rows saved.")
        return output_path

    def _on_done(self, output_path, error):
        self.running = False
        self.run_btn.config(state="normal")
        self.stop_btn.config(state="disabled")

        if error:
            self.status_var.set("Error — see log.")
            messagebox.showerror("Scrape failed", str(error))
            return

        if not output_path:
            self.status_var.set("Finished — no results.")
            messagebox.showinfo("No results", "The run finished but no listings were collected. Check the log for details.")
            return

        self.status_var.set("Done.")
        if messagebox.askyesno("Done!", f"Saved to:\n{output_path}\n\nOpen the file now?"):
            self._open_file(output_path)

    @staticmethod
    def _open_file(path):
        try:
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606 (intentional, user-initiated)
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except Exception:
            pass


class _StopRequested(Exception):
    """Internal signal used to unwind the search loop cleanly on Stop."""
    pass


if __name__ == "__main__":
    app = App()
    app.mainloop()