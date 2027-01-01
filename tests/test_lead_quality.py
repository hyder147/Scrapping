import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]/"Scrapping"))
from lead_quality import dedupe_leads, quality_score

def test_dedupe_by_phone():
    leads=[{"name":"A","phone":"+1 (555) 111-2222"},{"name":"A2","phone":"5551112222"}]
    assert len(dedupe_leads(leads))==1

def test_quality_score_full():
    lead={"name":"A","phone":"5551112222","email":"a@b.com","website":"example.com","address":"Main St"}
    assert quality_score(lead)==100
