# Changelog — pre-sale fixes

## 1. `gui.py` now contains an actual GUI
Previously `gui.py` was just an unwired duplicate of the scraper class —
no window, no widgets, no `__main__` entry point. It's now a real Tkinter
desktop app: search/location/max-results fields, a data-source picker,
proxy + headless options, a Run/Stop button pair, a live log panel, and a
license-activation screen shown on first launch. This is the file
`BUILD.md` / the `build_windows.bat` / `build_mac.sh` scripts package.

## 2. License check is now actually enforced
`license_manager.py` existed before but nothing called it. Now:
- `main.py` (CLI) calls `cli_activate_if_needed()` at startup — prompts
  once for email + key, then remembers it.
- `gui.py` shows a modal activation screen before the main window if
  `is_licensed()` returns False.
Both read/write the same `~/.yp_lead_scraper/license.json`, so activating
in one entry point also activates the other on that machine.

## 3. `SECRET_KEY` regenerated
The placeholder value from the original template has been replaced with
a fresh random key (see the comment above it in `license_manager.py`).
Regenerate it again yourself if this code is ever shared beyond your own
machine — the comment includes a one-line command to do that.

## 4. Google Places is now a real, selectable data source
`google_places_source.py` existed but nothing called it. Both entry
points now let you choose it:
- CLI: `python main.py --source google --api-key YOUR_KEY`
- GUI: radio button next to "YellowPages (scrape)"
Google Places never returns email addresses (Google doesn't expose them),
so that column is simply blank for this source — that's expected, not a bug.

## 5. Scraper extraction hardened (best-effort — please test)
`scraper.py` (previously duplicated with drift between `scraper.py` and
`gui.py`) is now the single source of truth, and address/website
extraction got two additional fallback layers:
- schema.org microdata (`itemprop="streetAddress"` etc.), which tends to
  survive site redesigns better than CSS class names
- a broadened regex fallback (handles ZIP+4, apostrophes/hyphens in city
  names)
**This could not be verified against the live yellowpages.com site from
the environment used to make these fixes** (no network path to it there).
Run a real search and check the Address/Website columns — if they're
still coming back empty for real listings, save `scraper.log` from that
run so the actual current page structure can be diagnosed.

## 6. Packaging — scripts provided, but not yet run
`build_windows.bat` and `build_mac.sh` automate the steps `BUILD.md`
describes. **Nobody has run them yet** — PyInstaller can't cross-compile,
so the .exe must be built on an actual Windows machine and the .app on an
actual Mac. Do that, then test the result on a clean VM (no Python
installed) before shipping, per the `BUILD.md` checklist.

## Also fixed / cleaned up
- Removed the duplicated `style_excel()` / `push_to_google_sheets()`
  functions (they lived in `main.py` only; now both `main.py` and `gui.py`
  import them from the new shared `excel_export.py`).
- Added an optional `stop_event` to `YellowPagesScraper.scrape_listings()`
  so the GUI's Stop button can actually interrupt a running search.

## Still your call to make
- Fill in `BUY_URL` at the top of `gui.py` with your real storefront link.
- Decide on and test your actual sale/delivery process (Gumroad/Lemon
  Squeezy webhook → `generate_key()`, or manual for now).
- `.vs/` and `__pycache__/` folders and the three near-duplicate
  `*_Test*.xlsx` / `*_Check*.xlsx` files should not ship — they were IDE
  clutter, not part of the product.