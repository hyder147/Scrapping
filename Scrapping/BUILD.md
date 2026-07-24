# Packaging Guide — Turning this into a sellable .exe / .app

This turns the GUI into a single file your customers can double-click,
with no Python installation required on their end.

## 0. Before you do anything else — activate your own copy once

The GUI now requires a license key at startup (this was previously built
but never actually enforced). Generate a key for yourself so you can test:

```
python license_manager.py you@yourdomain.com
```

This prints a license key. Run `python gui.py`, and on the activation
screen enter the same email + that key. It's saved locally so you won't
be asked again on that machine.

## 1. Install PyInstaller (only on YOUR machine, not the customer's)
```
pip install pyinstaller
```

## 2. Build the executable

Use the provided helper script instead of typing the command by hand —
it also runs `playwright install chromium` for you first.

### Windows (.exe)
Double-click `build_windows.bat`, or run it from a terminal:
```
build_windows.bat
```

### Mac (.app)
```
chmod +x build_mac.sh
./build_mac.sh
```

The output will be in `dist/LeadScraperPro.exe` (or `dist/LeadScraperPro.app`
on Mac). **You must build the Windows version on a Windows machine and the
Mac version on a Mac** — PyInstaller doesn't cross-compile.

Both scripts point PyInstaller at `gui.py`, which is the actual desktop
app (window, license screen, Run/Stop buttons, log panel). Don't point
PyInstaller at `main.py` or `scraper.py` — those have no window at all.

## 3. Important — Chromium needs to be bundled too

Playwright's browser binary is NOT automatically included by PyInstaller.
The simplest reliable approach for a customer-facing build:

- The Google-Places-only path never touches Playwright at all, so
  customers who only use that data source need nothing extra.
- For the YellowPages path, ship instructions telling the customer to run
  `playwright install chromium` once after installing — OR use
  `pyinstaller --add-data` to bundle the Chromium folder from
  `%LOCALAPPDATA%\ms-playwright` (Windows) / `~/Library/Caches/ms-playwright`
  (Mac) into the build. This adds ~300MB to your installer, so weigh that
  against a one-time setup step for customers who choose the scraping option.

## 4. Before shipping — checklist

- [x] `SECRET_KEY` in `license_manager.py` has been regenerated from the
      original template's placeholder value. If you ever hand this code to
      a contractor, upload it anywhere public, or share it further, generate
      a new one yourself and swap it in — anyone who has the current value
      can forge valid license keys. (See the comment above `SECRET_KEY` for
      a one-liner that generates a fresh one.)
- [ ] Fill in `BUY_URL` near the top of `gui.py` with your real Gumroad /
      Lemon Squeezy checkout link (shown on the "Buy a license" button).
- [ ] Test the .exe/.app on a clean machine (a VM with no Python installed)
      to make sure nothing is missing — including the license screen and
      BOTH data sources end-to-end.
- [ ] Include `Disclaimer.md` in the download package.
- [ ] Set up a way to run `license_manager.py <email>` yourself after each
      sale to generate that customer's key (keep this script OFF the
      machines you ship to customers — it contains your SECRET_KEY).

## 5. Distribution

Upload the built .exe/.app to Gumroad or Lemon Squeezy along with a short
setup guide (screenshot-based works well for non-technical buyers). Both
platforms can auto-email the download link after purchase; you'll
separately email the license key once you've generated it for that buyer
(or automate that with their webhook + your `generate_key()` function).