"""Small HTTP API + dashboard using only Python standard library."""
import json
from http.server import BaseHTTPRequestHandler,HTTPServer
from job_store import JobStore
from lead_quality import dedupe_leads,quality_score
store=JobStore()
class Handler(BaseHTTPRequestHandler):
    def send_json(self,data,code=200):
        body=json.dumps(data).encode();self.send_response(code);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health":return self.send_json({"status":"ok"})
        if self.path.startswith("/jobs/"):
            job=store.get_job(int(self.path.split("/")[-1]));return self.send_json(job or {"error":"not found"},200 if job else 404)
        self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers();self.wfile.write(b"<h1>Lead Scraper Pro</h1><p>API: /health, POST /jobs, GET /jobs/{id}</p>")
    def do_POST(self):
        if not store.allow(self.client_address[0]):return self.send_json({"error":"rate limited"},429)
        data=json.loads(self.rfile.read(int(self.headers.get("Content-Length",0))) or b"{}")
        if self.path=="/jobs":
            job_id=store.create_job(data);leads=dedupe_leads(data.get("leads",[]));
            for lead in leads:lead["quality_score"]=quality_score(lead)
            store.update_job(job_id,"done",100,leads);return self.send_json({"job_id":job_id,"status":"done","leads":leads},201)
        return self.send_json({"error":"not found"},404)
if __name__=="__main__":HTTPServer(("0.0.0.0",8000),Handler).serve_forever()
