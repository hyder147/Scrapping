import re

class AIProcessor:
    """
    Cleans and normalises raw business data scraped from Yellow Pages.
    No external AI API needed — uses regex + string rules for speed and reliability.
    """

    def clean_phone(self, raw: str) -> str:
        if not raw:
            return ""
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 10:
            return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
        if len(digits) == 11 and digits[0] == "1":
            return f"({digits[1:4]}) {digits[4:7]}-{digits[7:]}"
        return raw.strip()

    def clean_name(self, raw: str) -> str:
        if not raw:
            return ""
        # Title-case, strip trailing punctuation
        return re.sub(r"[.,:;]+$", "", raw.strip()).title()

    def clean_address(self, raw: str) -> str:
        if not raw:
            return ""
        cleaned = " ".join(raw.split()).strip(", ")
        # Remove stray space(s) before commas, e.g. "123 Main St , LA" -> "123 Main St, LA"
        cleaned = re.sub(r"\s+,", ",", cleaned)
        return cleaned

    def clean_website(self, raw: str) -> str:
        if not raw:
            return ""
        url = raw.strip()
        if url and not url.startswith("http"):
            url = "https://" + url
        return url

    def clean_email(self, raw: str) -> str:
        if not raw:
            return ""
        return raw.strip().lower()

    def clean_rating(self, raw: str) -> str:
        if not raw:
            return ""
        try:
            val = float(re.sub(r"[^\d.]", "", raw))
            return f"{val:.1f} / 5.0"
        except ValueError:
            return raw.strip()

    def clean_record(self, record: dict, search_term: str = "", location: str = "") -> dict:
        """
        Takes a raw dict from the scraper and returns a cleaned dict
        ready for Excel export. search_term/location are only included
        as columns when a multi-search run needs to tell rows apart.
        """
        cleaned = {
            "Business Name": self.clean_name(record.get("business_name", "")),
            "Phone":         self.clean_phone(record.get("phone", "")),
            "Email":         self.clean_email(record.get("email", "")),
            "Address":       self.clean_address(record.get("address", "")),
            "Website":       self.clean_website(record.get("website", "")),
        }
        if search_term or location:
            cleaned["Search Term"] = search_term
            cleaned["Location"] = location
        return cleaned