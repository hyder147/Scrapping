import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/"Scrapping"))
from job_store import JobStore
def test_job_cache_rate(tmp_path):
    s=JobStore(str(tmp_path/"x.db"));job=s.create_job({"q":"plumbers"});s.update_job(job,"done",100,[]);assert s.get_job(job)["status"]=="done"
    s.cache_set("k",{"a":1});assert s.cache_get("k")=={"a":1};assert s.allow("u",1);assert not s.allow("u",1)
