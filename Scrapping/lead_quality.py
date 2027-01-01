"""Lead cleaning, deduplication and quality scoring."""
import re
from urllib.parse import urlparse

def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def normalize_phone(value):
    digits=re.sub(r"\D", "", str(value or ""))
    return digits[-10:] if len(digits)>10 else digits

def normalize_website(value):
    value=clean_text(value).lower()
    if not value: return ""
    if "://" not in value: value="https://"+value
    host=urlparse(value).netloc.removeprefix("www.")
    return host

def lead_key(lead):
    return (normalize_phone(lead.get("phone")) or normalize_website(lead.get("website")) or clean_text(lead.get("name")).lower())

def dedupe_leads(leads):
    seen={}; result=[]
    for lead in leads:
        key=lead_key(lead)
        if not key or key in seen: continue
        seen[key]=lead; result.append(lead)
    return result

def quality_score(lead):
    score=0
    if clean_text(lead.get("name")): score+=20
    if len(normalize_phone(lead.get("phone")))>=7: score+=25
    if "@" in clean_text(lead.get("email")): score+=25
    if normalize_website(lead.get("website")): score+=20
    if clean_text(lead.get("address")): score+=10
    return score
