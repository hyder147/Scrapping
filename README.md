## 🎬 Scraper Demo Video

[![Scraper Demo](https://img.youtube.com/vi/yOJwciOiizY/hqdefault.jpg)](https://youtu.be/yOJwciOiizY)















# Lead Scraper Pro

A desktop tool for scraping business leads (name, phone, address, website, email) from Yellow Pages and Google Places, exporting results directly to Excel. Built for local lead-generation and outreach workflows, with a licensing system for commercial distribution.

## 🎬 Project Demo

<!-- Drag your demo video here on GitHub's web editor — it'll auto-generate the embed link -->

## Features

- Scrape business listings from **Yellow Pages** (via browser automation) or **Google Places API**
- AI-assisted data processing/cleanup of scraped results
- Export results directly to Excel (`.xlsx`)
- Optional Google Sheets export
- Simple desktop GUI (Tkinter) — no command line needed for end users
- CLI mode also available for automation/scripting
- Proxy support for scraping at scale
- Offline license-key system for commercial/paid distribution (HMAC-signed keys, no server required)
- Packagable into a standalone `.exe` (Windows) / `.app` (Mac) via PyInstaller

## Tech Stack

- **Python 3**
- **Playwright** — browser automation for Yellow Pages scraping
- **Pandas + openpyxl** — data handling and Excel export
- **Tkinter** — desktop GUI
- **Google Places API** — alternative data source
- **gspread + google-auth** — optional Google Sheets export
- **PyInstaller** — packaging into standalone executables

## Getting Started

### Prerequisites

- Python 3.10+
- [Google Places API key](https://developers.google.com/maps/documentation/places/web-service/get-api-key) (only if using the Google Places data source)

### Setup

```bash
cd Scrapping
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium   # only needed for the Yellow Pages source
```

### Running

**GUI mode:**
```bash
python gui.py
```

**CLI mode:**
```bash
python main.py --source google --api-key YOUR_GOOGLE_API_KEY --search-term "plumbers" --location "New York, NY"
```

## Licensing System

This project includes an offline license-key system (`license_manager.py`) intended for selling the packaged app commercially. To generate a license key for a customer:

```bash
python license_manager.py customer@email.com
```

> **Note:** `SECRET_KEY` in `license_manager.py` must be kept private — anyone with it can generate valid license keys. Regenerate it before distributing this code further (see comments in the file).

## Legal / Disclaimer

This tool automates access to publicly viewable web pages. See [`Scrapping/Disclaimer.md`](Scrapping/Disclaimer.md) for full terms — in short, **you are responsible** for complying with target websites' Terms of Service and applicable data-protection/anti-spam laws in your jurisdiction when using this tool.

## Packaging for Distribution

See [`Scrapping/BUILD.md`](Scrapping/BUILD.md) for instructions on building a standalone `.exe` / `.app` with PyInstaller.

## License

This project currently has no open-source license specified — all rights reserved by the author unless stated otherwise.
