"""
Yellow Pages Lead Scraper
--------------------------
Scrapes business listings and exports to a formatted Excel file.

Requirements:
    pip install -r requirements.txt
    playwright install chromium

Basic usage:
    python main.py
    python main.py --search "Electricians" --location "Chicago, IL" --max 100
    python main.py --search "Plumbers,Electricians" --location "LA, CA;Chicago, IL"
    python main.py --headless
    python main.py --proxy-file proxies.txt
    python main.py --sheet-id 1AbCdEfGhIjKlmNoPqRsTuVwXyZ
    python main.py --yes   # skip the interactive disclaimer prompt
    python main.py --source google --api-key YOUR_GOOGLE_PLACES_KEY

NOTE: On first run (and every run, unless --yes is passed) you must read
and accept the disclaimer shown at startup. See DISCLAIMER.md for the
full terms of use before using or reselling this tool.

NOTE: First run also asks for a license key/email (see license_manager.py).
"""

import argparse
import asyncio
import logging
import sys
from datetime import datetime

import pandas as pd

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from scraper import YellowPagesScraper
from ai_processor import AIProcessor
from google_places_source import search_places
from excel_export import BASE_COLUMNS, style_excel, push_to_google_sheets
from license_manager import cli_activate_if_needed

# ---------------------------------------------------------------------------
# Defaults (used only when the matching --flag isn't passed on the command line)
# ---------------------------------------------------------------------------
DEFAULT_SEARCH_TERM = "Plumbers"
DEFAULT_LOCATION    = "Los Angeles, CA"
DEFAULT_MAX_RESULTS = 50
DEFAULT_OUTPUT_FILE = "YellowPages_Leads.xlsx"
CHECKPOINT_FILE     = "_checkpoint.csv"

logger = logging.getLogger("main")


# ---------------------------------------------------------------------------
# Logging setup — mirrors everything to both the console and scraper.log
# ---------------------------------------------------------------------------
def setup_logging():
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%H:%M:%S")

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    file_handler = logging.FileHandler("scraper.log", encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)


# ---------------------------------------------------------------------------
# CLI arguments
# ---------------------------------------------------------------------------
def parse_args():
    p = argparse.ArgumentParser(description="Yellow Pages Lead Scraper")
    p.add_argument(
        "--search", default=DEFAULT_SEARCH_TERM,
        help="Search term(s), comma-separated for multiple, e.g. 'Plumbers,Electricians'"
    )
    p.add_argument(
        "--location", default=DEFAULT_LOCATION,
        help="Location(s), semicolon-separated for multiple, e.g. 'LA, CA;Chicago, IL'"
    )
    p.add_argument("--max", type=int, default=DEFAULT_MAX_RESULTS, help="Max results per search")
    p.add_argument("--output", default=DEFAULT_OUTPUT_FILE, help="Output .xlsx filename")
    p.add_argument("--headless", action="store_true", help="Run browser without a visible window")
    p.add_argument(
        "--source", choices=["yellowpages", "google"], default="yellowpages",
        help="Data source: 'yellowpages' scrapes yellowpages.com (default); "
             "'google' uses the official Google Places API (requires --api-key, "
             "no email addresses, no ToS risk)."
    )
    p.add_argument(
        "--api-key", default=None,
        help="Google Places API key. Required when --source google."
    )
    p.add_argument(
        "--proxy-file", default=None,
        help="Path to a text file with one proxy URL per line, e.g. http://user:pass@host:port"
    )
    p.add_argument(
        "--sheet-id", default=None,
        help="Google Sheet ID to also push results to (requires credentials.json + gspread)"
    )
    p.add_argument(
        "--yes", action="store_true",
        help="Skip the interactive disclaimer prompt (you still confirm you've read "
             "DISCLAIMER.md by using this flag)"
    )
    return p.parse_args()


def load_proxies(path):
    if not path:
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            proxies = [line.strip() for line in f if line.strip()]
        logger.info(f"Loaded {len(proxies)} proxies from {path}")
        return proxies
    except FileNotFoundError:
        logger.warning(f"Proxy file '{path}' not found — continuing without a proxy.")
        return []


DISCLAIMER_SUMMARY = """
================================================================
  Yellow Pages Lead Scraper — Disclaimer
================================================================
  This tool automates browsing of publicly viewable pages on
  yellowpages.com. It is NOT affiliated with or endorsed by
  YP LLC / Yellowpages.com.

  By continuing, YOU confirm that:
   - You are responsible for complying with yellowpages.com's
     Terms of Service and any applicable law in your jurisdiction.
   - You will not use extracted data for spam / unlawful outreach.
   - The author/seller of this tool is not liable for how you
     use it or for any consequences of that use.

  Full text: see DISCLAIMER.md in this folder.
================================================================
"""


def confirm_disclaimer(skip_prompt: bool) -> bool:
    """
    Show the disclaimer and require explicit acceptance before the scraper
    runs. Also logs acceptance (or --yes usage) to disclaimer_acceptance.log
    with a timestamp, so there is a record that the user was shown the terms.
    """
    print(DISCLAIMER_SUMMARY)

    if skip_prompt:
        accepted = True
        method = "--yes flag"
    else:
        answer = input("Type 'I AGREE' to continue, or anything else to cancel: ").strip()
        accepted = answer == "I AGREE"
        method = "typed 'I AGREE'"

    try:
        with open("disclaimer_acceptance.log", "a", encoding="utf-8") as f:
            f.write(
                f"{datetime.now().isoformat()} | accepted={accepted} | method={method}\n"
            )
    except Exception:
        pass  # logging the acceptance is best-effort, never block on it

    if not accepted:
        print("\nDisclaimer not accepted. Exiting without running the scraper.")
        return False
    return True


# ---------------------------------------------------------------------------
# Core run for a single (search_term, location) pair
# ---------------------------------------------------------------------------
async def run_one_search(source, scraper, api_key, processor, search_term, location, max_results, tag_columns):
    logger.info("=" * 55)
    logger.info(f"  Search : {search_term}")
    logger.info(f"  Where  : {location}")
    logger.info(f"  Max    : {max_results} listings")
    logger.info(f"  Source : {'YellowPages (scrape)' if source == 'yellowpages' else 'Google Places API'}")
    logger.info("=" * 55)

    def save_checkpoint(listings_so_far):
        try:
            rows = [
                processor.clean_record(
                    r, search_term if tag_columns else "", location if tag_columns else ""
                )
                for r in listings_so_far
            ]
            pd.DataFrame(rows).to_csv(CHECKPOINT_FILE, index=False)
        except Exception as e:
            logger.warning(f"Checkpoint save failed (non-fatal): {e}")

    if source == "yellowpages":
        raw_results = await scraper.scrape_listings(
            search_term, location, max_results, on_progress=save_checkpoint
        )
    else:
        # search_places() makes blocking HTTP calls — run it off the event
        # loop thread so it behaves the same as the async YellowPages path.
        raw_results = await asyncio.to_thread(
            search_places, api_key, search_term, location, max_results
        )

    if not raw_results:
        logger.warning(f"No results for '{search_term}' in '{location}'.")
        return []

    cleaned = []
    for i, record in enumerate(raw_results, start=1):
        try:
            clean = processor.clean_record(
                record, search_term if tag_columns else "", location if tag_columns else ""
            )
            cleaned.append(clean)
            logger.info(f"[{i:>2}/{len(raw_results)}] OK  {clean['Business Name'] or '(unnamed)'}")
        except Exception as e:
            logger.warning(f"[{i:>2}/{len(raw_results)}] Skipped — {e}")

    return cleaned


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
async def main():
    setup_logging()
    args = parse_args()

    if not confirm_disclaimer(args.yes):
        return

    if not cli_activate_if_needed():
        return

    if args.source == "google" and not args.api_key:
        logger.error("--source google requires --api-key YOUR_GOOGLE_PLACES_KEY")
        return

    search_terms = [s.strip() for s in args.search.split(",") if s.strip()]
    locations = [l.strip() for l in args.location.split(";") if l.strip()]
    tag_columns = len(search_terms) * len(locations) > 1  # add Search Term/Location cols if multiple runs

    proxies = load_proxies(args.proxy_file) if args.source == "yellowpages" else []

    logger.info("Lead Scraper starting...")

    try:
        pd.DataFrame([{"Status": "OK"}]).to_excel("_write_test.xlsx", index=False)
        import os
        os.remove("_write_test.xlsx")
        logger.info("Folder write access confirmed.")
    except Exception as e:
        logger.error(f"Cannot write Excel files: {e}")
        logger.error("Make sure openpyxl is installed: pip install openpyxl")
        return

    processor = AIProcessor()
    scraper = None

    if args.source == "yellowpages":
        scraper = YellowPagesScraper(headless=args.headless, proxies=proxies)
        logger.info("Launching browser...")
        try:
            await scraper.start()
        except Exception as e:
            logger.error(f"Browser launch failed: {e}")
            logger.error("Run: playwright install chromium")
            return

    all_rows = []
    try:
        for search_term in search_terms:
            for location in locations:
                rows = await run_one_search(
                    args.source, scraper, args.api_key, processor,
                    search_term, location, args.max, tag_columns
                )
                all_rows.extend(rows)
    finally:
        if scraper:
            await scraper.close()

    if not all_rows:
        logger.error("No clean records collected across all searches.")
        return

    columns = BASE_COLUMNS + (["Search Term", "Location"] if tag_columns else [])
    df = pd.DataFrame(all_rows)[columns]

    logger.info(f"Writing {len(df)} records to Excel...")
    df.to_excel(args.output, index=False)

    logger.info("Applying formatting...")
    source_label = "yellowpages.com" if args.source == "yellowpages" else "Google Places API"
    footer = (
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
        f"Source: {source_label}  |  Searches: {len(search_terms) * len(locations)}"
    )
    style_excel(args.output, columns, footer)

    if args.sheet_id:
        push_to_google_sheets(df, args.sheet_id)

    logger.info(f"SUCCESS! '{args.output}' is ready in your folder.")
    logger.info(f"Columns: {', '.join(df.columns.tolist())}")
    logger.info(f"Rows   : {len(df)}")

    try:
        import os
        if os.path.exists(CHECKPOINT_FILE):
            os.remove(CHECKPOINT_FILE)
    except Exception:
        pass

    input("\nPress Enter to exit...")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nCancelled by user. Partial progress may be saved in _checkpoint.csv")
    except Exception:
        import traceback
        print("\n--- ERROR LOG ---")
        traceback.print_exc()
        input("\nPress Enter to exit...")