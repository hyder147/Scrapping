# -*- coding: utf-8 -*-
"""
google_places_source.py
------------------------
Legal, official alternative to the YellowPages scraper. Uses the customer's
OWN Google Places API key (they get one free from Google Cloud Console,
free tier covers a generous number of requests per month).

Note: Google Places does NOT return email addresses (Google doesn't expose
that for privacy reasons). Business name, phone, address, and website are
available; Email will be left blank for this source.
"""

import logging
import time
import urllib.parse
import urllib.request
import json

logger = logging.getLogger("google_places")

TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"


def _http_get(url: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params)
    full_url = f"{url}?{query}"
    with urllib.request.urlopen(full_url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_places(api_key: str, search_term: str, location: str, max_results: int = 50):
    """
    Returns a list of dicts shaped like the scraper's output, so it can be
    passed straight into ai_processor.clean_record() the same way.
    """
    if not api_key:
        raise ValueError("Google Places API key is required for this data source.")

    query = f"{search_term} in {location}"
    results = []
    next_page_token = None

    while len(results) < max_results:
        params = {"query": query, "key": api_key}
        if next_page_token:
            params = {"pagetoken": next_page_token, "key": api_key}
            time.sleep(2)  # Google requires a short delay before a page token becomes valid

        data = _http_get(TEXT_SEARCH_URL, params)
        status = data.get("status")

        if status == "REQUEST_DENIED":
            raise RuntimeError(f"Google API request denied: {data.get('error_message', 'check your API key/billing')}")
        if status == "OVER_QUERY_LIMIT":
            raise RuntimeError("Google Places API quota exceeded for this key.")
        if status not in ("OK", "ZERO_RESULTS"):
            raise RuntimeError(f"Google Places API error: {status}")

        for place in data.get("results", []):
            if len(results) >= max_results:
                break
            results.append({
                "place_id": place.get("place_id"),
                "business_name": place.get("name", ""),
                "address": place.get("formatted_address", ""),
                "rating": place.get("rating", ""),
            })

        next_page_token = data.get("next_page_token")
        if not next_page_token:
            break

    logger.info(f"Google Places text search returned {len(results)} results.")

    # Fetch phone + website via Place Details (Text Search doesn't include these)
    for i, place in enumerate(results, start=1):
        try:
            details = _http_get(DETAILS_URL, {
                "place_id": place["place_id"],
                "fields": "formatted_phone_number,website",
                "key": api_key,
            })
            result = details.get("result", {})
            place["phone"] = result.get("formatted_phone_number", "")
            place["website"] = result.get("website", "")
            place["email"] = ""  # Google Places never provides email addresses
        except Exception as e:
            logger.warning(f"Could not fetch details for {place.get('business_name')}: {e}")
            place["phone"] = ""
            place["website"] = ""
            place["email"] = ""

        if i % 10 == 0:
            logger.info(f"Detail fetch progress: {i}/{len(results)}")

    return results