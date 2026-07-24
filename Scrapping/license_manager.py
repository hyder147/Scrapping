# -*- coding: utf-8 -*-
"""
license_manager.py
-------------------
Simple OFFLINE license-key system for a one-time-purchase desktop tool.

How it works:
    - Every key is tied to the customer's name/email (so keys can't be
      freely shared without also sharing who they were issued to).
    - The key is a Base32 string containing the customer id + an HMAC
      signature, signed with a SECRET only you (the seller) know.
    - Validation happens fully offline on the customer's machine — no
      server or internet connection needed to check a key. This keeps
      the desktop tool simple and works even if your website goes down.

IMPORTANT — before shipping to customers:
    Change SECRET_KEY below to your own random, private value and NEVER
    share it or commit it to a public repo. Anyone with SECRET_KEY can
    generate valid license keys.

This is "good enough" protection for an indie/small-business tool — it
stops casual copying and makes pirated keys traceable to who leaked them.
It is not unbreakable (no offline license system fully is).
"""

import base64
import hashlib
import hmac
import json
import os
import re

# ⚠️ This has already been regenerated to a random value for you (it was a
# placeholder in the original template). Because it now lives in a chat
# transcript and in this file, treat it as semi-public: if you ever hand
# this codebase to a contractor, upload it anywhere public, or share this
# conversation, generate a brand-new random value before shipping again —
# e.g. `python -c "import secrets,string;print(''.join(secrets.choice(string.ascii_letters+string.digits+'!@#$%^&*') for _ in range(32)))"`
SECRET_KEY = b"REMOVED"

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".yp_lead_scraper")
LICENSE_FILE = os.path.join(CONFIG_DIR, "license.json")


def _sign(customer_id: str) -> str:
    """HMAC-SHA256 signature, truncated and Base32-encoded for a short key."""
    sig = hmac.new(SECRET_KEY, customer_id.encode("utf-8"), hashlib.sha256).digest()
    return base64.b32encode(sig[:10]).decode("utf-8").rstrip("=")


def generate_key(customer_id: str) -> str:
    """
    SELLER-SIDE FUNCTION. Run this yourself (e.g. in a small script) after
    a sale to generate a key for that customer.

    customer_id: something unique to the buyer, e.g. their email address.
    Returns a license key string like: JSMITH-EXAMPLE-COM-K7QX9F2H3R
    """
    clean_id = re.sub(r"[^A-Za-z0-9]+", "-", customer_id.strip().upper()).strip("-")
    signature = _sign(clean_id)
    return f"{clean_id}-{signature}"


def validate_key(license_key: str, customer_id: str) -> bool:
    """
    Check whether license_key is valid for the given customer_id.
    Used inside the app at startup.
    """
    if not license_key or "-" not in license_key:
        return False
    expected = generate_key(customer_id)
    return hmac.compare_digest(license_key.strip(), expected)


def save_license(license_key: str, customer_id: str):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(LICENSE_FILE, "w", encoding="utf-8") as f:
        json.dump({"license_key": license_key, "customer_id": customer_id}, f)


def load_saved_license():
    """Returns (license_key, customer_id) if a license was saved before, else (None, None)."""
    try:
        with open(LICENSE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("license_key"), data.get("customer_id")
    except Exception:
        return None, None


def is_licensed() -> bool:
    """Convenience check used at app startup."""
    key, cid = load_saved_license()
    if not key or not cid:
        return False
    return validate_key(key, cid)


def cli_activate_if_needed() -> bool:
    """
    Terminal/CLI activation gate. Call this near the top of main.py's
    main() — if a valid license is already saved it returns True
    immediately and silently; otherwise it prompts once for the buyer's
    email + license key, validates, and saves it for next time.

    Returns True if the program should continue running, False if it
    should exit (no valid license entered).
    """
    if is_licensed():
        return True

    print("=" * 55)
    print("  License required")
    print("=" * 55)
    print("  This copy hasn't been activated yet. If you purchased this")
    print("  tool, enter the email and license key from your receipt.")
    print("=" * 55)

    email = input("Email used at purchase: ").strip()
    key = input("License key: ").strip()

    if email and key and validate_key(key, email):
        save_license(key, email)
        print("License accepted. Starting...\n")
        return True

    print("\nInvalid license key for that email address. Exiting.")
    return False


if __name__ == "__main__":
    # Seller-side CLI: run `python license_manager.py customer@email.com`
    # to generate a key you can email to that customer after purchase.
    import sys
    if len(sys.argv) != 2:
        print("Usage: python license_manager.py <customer_email_or_id>")
    else:
        key = generate_key(sys.argv[1])
        print(f"Customer : {sys.argv[1]}")
        print(f"License  : {key}")