"""SQLite resumable jobs, cache and rate limiting."""
import json, sqlite3, time
class JobStore:
    def __init__(self,path="lead_scraper.db"):
        self.db=sqlite3.connect(path); self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,status TEXT,query TEXT,progress INTEGER DEFAULT 0,result TEXT);CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,value TEXT,expires REAL);CREATE TABLE IF NOT EXISTS rate(bucket TEXT PRIMARY KEY,count INTEGER,window_start REAL);""")
    def create_job(self,query):
        cur=self.db.execute("INSERT INTO jobs(status,query) VALUES(?,?)",("queued",json.dumps(query)));self.db.commit();return cur.lastrowid
    def update_job(self,job_id,status,progress=0,result=None):
        self.db.execute("UPDATE jobs SET status=?,progress=?,result=? WHERE id=?",(status,progress,json.dumps(result or []),job_id));self.db.commit()
    def get_job(self,job_id):
        row=self.db.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone();return dict(row) if row else None
    def cache_get(self,key):
        row=self.db.execute("SELECT value FROM cache WHERE key=? AND expires>?",(key,time.time())).fetchone();return json.loads(row[0]) if row else None
    def cache_set(self,key,value,ttl=86400):
        self.db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)",(key,json.dumps(value),time.time()+ttl));self.db.commit()
    def allow(self,bucket,limit=60,window=60):
        now=time.time();row=self.db.execute("SELECT count,window_start FROM rate WHERE bucket=?",(bucket,)).fetchone()
        if not row or now-row[1]>=window:
            self.db.execute("INSERT OR REPLACE INTO rate VALUES(?,?,?)",(bucket,1,now));self.db.commit();return True
        if row[0]>=limit:return False
        self.db.execute("UPDATE rate SET count=count+1 WHERE bucket=?",(bucket,));self.db.commit();return True
