# -*- coding: utf-8 -*-
"""
scraper.py
----------
Single source of truth for the YellowPages scraping engine. Both main.py
(CLI) and gui.py (desktop app) import YellowPagesScraper from here — the
scraping logic is no longer duplicated between the two entry points.
"""
import asyncio
import logging
import random
import re
from urllib.parse import urlparse

from playwright.async_api import async_playwright

logger = logging.getLogger("scraper")

BLOCK_KEYWORDS = ("captcha", "verify you are human", "are you a robot", "access denied")

EMAIL_BLACKLIST = {"png", "jpg", "gif", "svg", "woff", "example", "sentry", "wixpress"}
PHONE_PATTERN = re.compile(r"\(\d{3}\)\s?\d{3}-\d{4}|\d{3}-\d{3}-\d{4}")

# Broadened vs. the original: allows apostrophes/hyphens in city names
# (Coeur d'Alene, Wilkes-Barre) and an optional ZIP+4 suffix.
ADDRESS_PATTERN = re.compile(
    r"(?:\d{1,6}[^\n,]{2,60},\s*)?[A-Za-z .'\-]{2,40},\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?"
)
SERVING_PATTERN = re.compile(r"Serving the[^\n]{2,60}area", re.IGNORECASE)


def _slugify(text: str) -> str:
    """Convert 'Los Angeles, CA' -> 'los-angeles-ca', 'Plumbers' -> 'plumbers'."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def _domain_of(url: str) -> str:
    """Extract bare domain (no www., no scheme) from a URL for comparison."""
    if not url:
        return ""
    try:
        netloc = urlparse(url if "//" in url else f"//{url}").netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def normalize_phone_key(phone: str) -> str:
    """Digits-only phone number, used as the primary dedupe key."""
    return re.sub(r"\D", "", phone or "")


def _extract_email_from_html(html: str, preferred_domain: str = "") -> str:
    """
    Regex-scan raw page HTML for an email address. If the business's own
    website domain is known, prefer an email on that same domain over a
    generic one (filters out ads/widgets picking up unrelated addresses).
    """
    matches = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", html)
    candidates = [e for e in matches if not any(b in e.lower() for b in EMAIL_BLACKLIST)]
    if not candidates:
        return ""
    if preferred_domain:
        domain_matches = [e for e in candidates if e.lower().endswith("@" + preferred_domain)]
        if domain_matches:
            return domain_matches[0]
    return candidates[0]


async def _first_text(card, selectors):
    for sel in selectors:
        el = await card.query_selector(sel)
        if el:
            txt = (await el.inner_text()).strip()
            if txt:
                return txt
    return ""


async def _first_attr(card, selectors, attr):
    for sel in selectors:
        el = await card.query_selector(sel)
        if el:
            val = await el.get_attribute(attr)
            if val:
                return val
    return ""


async def _extract_address_from_microdata(card) -> str:
    """
    Schema.org microdata fallback. A lot of business-directory templates
    (including past and present YellowPages markup) tag address parts with
    itemprop attributes regardless of what CSS class names they use that
    year — those attributes tend to be far more stable than class names.
    """
    try:
        street = await _first_text(card, ["[itemprop='streetAddress']"])
        city = await _first_text(card, ["[itemprop='addressLocality']"])
        region = await _first_text(card, ["[itemprop='addressRegion']"])
        postal = await _first_text(card, ["[itemprop='postalCode']"])
    except Exception:
        return ""
    parts = [p for p in [street, city] if p]
    tail = " ".join(p for p in [region, postal] if p)
    if tail:
        parts.append(tail)
    return ", ".join(parts)


async def _extract_address_from_text(card) -> str:
    """Class-name-independent fallback: regex-match 'Street, City, ST 00000'."""
    try:
        full_text = await card.inner_text()
    except Exception:
        return ""
    match = ADDRESS_PATTERN.search(full_text)
    if match:
        return match.group(0).strip()
    match = SERVING_PATTERN.search(full_text)
    if match:
        return match.group(0).strip()
    return ""


async def _extract_website_from_text(card) -> str:
    """Class-name-independent fallback: find <a>Website</a> pointing off-site."""
    try:
        links = await card.query_selector_all("a")
    except Exception:
        return ""
    for link in links:
        try:
            text = (await link.inner_text()).strip().lower()
            if text == "website":
                href = await link.get_attribute("href")
                if href and "yellowpages.com" not in href:
                    return href
        except Exception:
            continue
    return ""


def _stopped(stop_event) -> bool:
    return bool(stop_event and stop_event.is_set())


class YellowPagesScraper:
    def __init__(self, headless: bool = False, proxies: "list | None" = None):
        """
        headless : run Chromium without a visible window (good for servers / bulk runs)
        proxies  : optional list of proxy server strings, e.g.
                   ["http://user:pass@host:port", "http://host2:port2"]
                   One is chosen at random for this session.
        """
        self.browser = None
        self.context = None
        self.page = None
        self.headless = headless
        self.proxies = proxies or []

    async def start(self):
        self.playwright = await async_playwright().start()

        launch_kwargs = dict(
            headless=self.headless,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )

        proxy_cfg = None
        if self.proxies:
            chosen = random.choice(self.proxies)
            proxy_cfg = {"server": chosen}
            logger.info(f"Using proxy: {chosen}")

        self.browser = await self.playwright.chromium.launch(**launch_kwargs)
        self.context = await self.browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            proxy=proxy_cfg,
        )
        self.page = await self.context.new_page()

    async def _goto_with_retry(self, page, url: str, attempts: int = 3) -> bool:
        """
        Navigate with automatic retry + exponential backoff. Returns True on
        success, False if all attempts failed (network error / persistent block).
        """
        delay = 3
        for attempt in range(1, attempts + 1):
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                return True
            except Exception as e:
                logger.warning(f"Navigation attempt {attempt}/{attempts} failed for {url}: {e}")
                if attempt < attempts:
                    await asyncio.sleep(delay)
                    delay *= 2
        return False

    async def _check_blocked(self, page) -> bool:
        """Detect CAPTCHA / bot-block pages so we can back off instead of
        silently returning zero results."""
        try:
            text = (await page.content()).lower()
        except Exception:
            return False
        return any(kw in text for kw in BLOCK_KEYWORDS)

    async def scrape_listings(
        self,
        search_term: str,
        location: str,
        max_results: int = 50,
        on_progress=None,
        stop_event=None,
    ):
        """
        on_progress: optional async or sync callback called as
                     on_progress(listings_so_far) periodically, so the caller
                     can write a checkpoint file in case the run is interrupted.
        stop_event : optional threading.Event (or similar with .is_set()).
                     When set, the scraper stops as soon as it notices —
                     lets a GUI's "Stop" button cancel a running search.
        """
        friendly_url = f"https://www.yellowpages.com/{_slugify(location)}/{_slugify(search_term)}"
        query = search_term.replace(" ", "+")
        loc = location.replace(" ", "+")
        query_url = (
            f"https://www.yellowpages.com/search"
            f"?search_terms={query}&geo_location_terms={loc}"
        )

        CARD_SELECTORS    = ["div.result", "div.srp-listing", "div.search-results div.v-card"]
        NAME_SELECTORS    = ["a.business-name", "h2.n a", "a.n"]
        PHONE_SELECTORS   = ["div.phones.phone.primary", "div.phone", "span.phone"]
        STREET_SELECTORS  = ["span.street-address"]
        CITY_SELECTORS    = ["span.locality"]
        WEBSITE_SELECTORS = ["a.track-visit-website", "a.website-link", "[itemprop='url']"]
        NEXT_SELECTORS    = ["a.next", "a[aria-label='Next']"]

        listings = []
        seen_keys = set()  # for deduplication (phone number, else name+address)
        page_num = 1
        base_url = friendly_url
        consecutive_blocks = 0

        while len(listings) < max_results:
            if _stopped(stop_event):
                logger.info("Stop requested — ending this search early.")
                break

            if page_num == 1:
                url = base_url
            else:
                sep = "&" if "?" in base_url else "?"
                url = f"{base_url}{sep}page={page_num}"

            logger.info(f"Page {page_num}: {url}")
            ok = await self._goto_with_retry(self.page, url)
            if not ok:
                logger.error(f"Giving up on page {page_num} after repeated navigation failures.")
                break

            if await self._check_blocked(self.page):
                consecutive_blocks += 1
                backoff = min(60, 10 * consecutive_blocks)
                logger.warning(
                    f"Block/CAPTCHA page detected. Backing off {backoff}s "
                    f"(consecutive blocks: {consecutive_blocks})."
                )
                await asyncio.sleep(backoff)
                if consecutive_blocks >= 3:
                    logger.error("Persistent blocking detected. Stopping this search.")
                    break
                continue  # retry same page_num after backoff
            else:
                consecutive_blocks = 0

            await asyncio.sleep(random.uniform(2, 4))

            cards = []
            for sel in CARD_SELECTORS:
                cards = await self.page.query_selector_all(sel)
                if cards:
                    break

            if not cards and page_num == 1 and base_url == friendly_url:
                logger.info("No cards on friendly URL. Retrying with query-string URL...")
                base_url = query_url
                url = base_url
                ok = await self._goto_with_retry(self.page, url)
                if not ok:
                    break
                await asyncio.sleep(random.uniform(2, 4))
                for sel in CARD_SELECTORS:
                    cards = await self.page.query_selector_all(sel)
                    if cards:
                        break

            if not cards:
                logger.info(f"No cards found on page {page_num}. Stopping.")
                break

            logger.info(f"{len(cards)} cards on page {page_num}")

            new_count = 0
            for card in cards:
                if len(listings) >= max_results:
                    break
                try:
                    data = {}
                    data["business_name"] = await _first_text(card, NAME_SELECTORS)
                    data["phone"] = await _first_text(card, PHONE_SELECTORS)

                    street = await _first_text(card, STREET_SELECTORS)
                    city = await _first_text(card, CITY_SELECTORS)
                    address = f"{street}, {city}".strip(", ")
                    if not address:
                        address = await _extract_address_from_microdata(card)
                    if not address:
                        address = await _extract_address_from_text(card)
                    data["address"] = address

                    website = await _first_attr(card, WEBSITE_SELECTORS, "href")
                    if not website:
                        website = await _extract_website_from_text(card)
                    data["website"] = website

                    detail_href = await _first_attr(card, NAME_SELECTORS, "href")
                    data["detail_url"] = (
                        f"https://www.yellowpages.com{detail_href}"
                        if detail_href and detail_href.startswith("/")
                        else detail_href
                    )

                    # --- Deduplication ---
                    phone_key = normalize_phone_key(data["phone"])
                    dedupe_key = phone_key if phone_key else (
                        f"{data['business_name'].lower()}|{data['address'].lower()}"
                    )
                    if dedupe_key in seen_keys:
                        logger.debug(f"Skipping duplicate: {data['business_name']}")
                        continue
                    seen_keys.add(dedupe_key)

                    listings.append(data)
                    new_count += 1

                except Exception as e:
                    logger.warning(f"Card parse error: {e}")
                    continue

            logger.info(f"{new_count} new unique listings added (total: {len(listings)})")

            if on_progress:
                result = on_progress(listings)
                if asyncio.iscoroutine(result):
                    await result

            next_el = None
            for sel in NEXT_SELECTORS:
                next_el = await self.page.query_selector(sel)
                if next_el:
                    break
            if not next_el:
                logger.info("No next page found. Done paginating.")
                break

            page_num += 1

        if not listings and not _stopped(stop_event):
            logger.warning(
                "Standard search-results parsing found 0 listings "
                "(this can happen when the search term doesn't match YellowPages' "
                "exact category name, e.g. 'Roofers' vs 'Roofing Contractors'). "
                "Trying a structure-independent fallback: scanning the page for "
                "business detail-page links directly..."
            )
            listings = await self._fallback_via_detail_links(max_results, seen_keys, on_progress, stop_event)

        logger.info(f"Total unique listings collected before email fetch: {len(listings)}")

        for i, item in enumerate(listings, start=1):
            if _stopped(stop_event):
                logger.info("Stop requested — skipping remaining email lookups.")
                break
            if item.get("email"):
                continue  # already filled in by the fallback path
            if item.get("detail_url"):
                try:
                    item["email"] = await self._get_email_from_detail(
                        item["detail_url"], preferred_domain=_domain_of(item.get("website", ""))
                    )
                    await asyncio.sleep(random.uniform(0.8, 1.8))
                except Exception:
                    item["email"] = ""
            else:
                item["email"] = ""
            if i % 10 == 0:
                logger.info(f"Email fetch progress: {i}/{len(listings)}")
                if on_progress:
                    result = on_progress(listings)
                    if asyncio.iscoroutine(result):
                        await result

        return listings

    async def _fallback_via_detail_links(self, max_results: int, seen_keys: set, on_progress=None, stop_event=None):
        """
        Structure-independent fallback used when normal card parsing finds
        nothing (e.g. the friendly-URL category slug didn't match, or the
        query-string search page has a different layout than expected).

        Every YellowPages business detail page URL contains '/mip/' — this
        holds true regardless of what search term or category was used, so
        we scan for those links directly instead of relying on any specific
        CSS class name, then visit each one to pull out the business's info.
        """
        try:
            anchors = await self.page.query_selector_all("a[href*='/mip/']")
        except Exception:
            anchors = []

        detail_urls = []
        seen_urls = set()
        for a in anchors:
            href = await a.get_attribute("href")
            if not href:
                continue
            if href.startswith("/"):
                href = f"https://www.yellowpages.com{href}"
            base_url = href.split("?")[0]
            if base_url in seen_urls:
                continue
            seen_urls.add(base_url)
            detail_urls.append(href)
            if len(detail_urls) >= max_results:
                break

        if not detail_urls:
            logger.warning(
                "Fallback found no business links on this page either. "
                "This search term/location combination may genuinely have no "
                "results on YellowPages, or the page failed to load."
            )
            return []

        logger.info(f"Fallback found {len(detail_urls)} business links. Fetching details for each...")

        listings = []
        detail_page = await self.context.new_page()
        try:
            for i, url in enumerate(detail_urls, start=1):
                if _stopped(stop_event):
                    logger.info("Stop requested — ending fallback fetch early.")
                    break
                data = await self._extract_from_detail_page(detail_page, url)
                if data:
                    phone_key = normalize_phone_key(data.get("phone", ""))
                    dedupe_key = phone_key if phone_key else (
                        f"{data.get('business_name', '').lower()}|{data.get('address', '').lower()}"
                    )
                    if dedupe_key not in seen_keys:
                        seen_keys.add(dedupe_key)
                        listings.append(data)
                if i % 5 == 0:
                    logger.info(f"Fallback detail fetch progress: {i}/{len(detail_urls)}")
                    if on_progress:
                        result = on_progress(listings)
                        if asyncio.iscoroutine(result):
                            await result
                await asyncio.sleep(random.uniform(0.5, 1.2))
        finally:
            await detail_page.close()

        return listings

    async def _extract_from_detail_page(self, detail_page, url: str):
        """
        Visit a single business detail page and pull out name/phone/address/
        website/email using regex on the visible page text — no dependence
        on specific CSS classes, so this works even if YellowPages changes
        their markup.
        """
        ok = await self._goto_with_retry(detail_page, url, attempts=2)
        if not ok:
            return None
        await asyncio.sleep(1)

        try:
            business_name = ""
            h1 = await detail_page.query_selector("h1")
            if h1:
                business_name = (await h1.inner_text()).strip()
            if not business_name:
                title = await detail_page.title()
                business_name = title.split("|")[0].split(" - ")[0].strip()

            body_text = await detail_page.inner_text("body")

            phone_match = PHONE_PATTERN.search(body_text)
            phone = phone_match.group(0) if phone_match else ""

            address = ""
            addr_match = ADDRESS_PATTERN.search(body_text)
            if addr_match:
                address = addr_match.group(0)
            else:
                serving_match = SERVING_PATTERN.search(body_text)
                if serving_match:
                    address = serving_match.group(0)

            website = await _extract_website_from_text(await detail_page.query_selector("body"))

            content = await detail_page.content()
            email = _extract_email_from_html(content, preferred_domain=_domain_of(website))

            return {
                "business_name": business_name,
                "phone": phone,
                "address": address,
                "website": website,
                "email": email,
                "detail_url": url,
            }
        except Exception as e:
            logger.warning(f"Detail-page extraction failed for {url}: {e}")
            return None

    async def _get_email_from_detail(self, url: str, preferred_domain: str = "") -> str:
        """
        Fetch the detail page and extract a business email. If the business's
        own website domain is known, prefer an email on that same domain
        (e.g. info@acmeplumbing.com over a generic gmail/hotmail address) —
        this filters out unrelated addresses picked up from ads/widgets.
        """
        detail_page = await self.context.new_page()
        try:
            ok = await self._goto_with_retry(detail_page, url, attempts=2)
            if not ok:
                return ""
            await asyncio.sleep(1)
            content = await detail_page.content()
            return _extract_email_from_html(content, preferred_domain)
        except Exception:
            return ""
        finally:
            await detail_page.close()

    async def close(self):
        if self.browser:
            await self.browser.close()
        if hasattr(self, "playwright"):
            await self.playwright.stop()