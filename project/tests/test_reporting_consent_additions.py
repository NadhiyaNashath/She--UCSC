"""Consent and tap-detail routes use mocked owner repositories only."""
from fastapi.testclient import TestClient
from app.modules.reports import router as mod
from app.modules.reports.repository import ReportRepositoryError
from main import create_app
RID="00000000-0000-4000-8000-000000000071"; KEY="00000000-0000-4000-8000-000000000072"
class Repo:
 def __init__(self,error=None): self.error=error; self.calls=[]
 def get_owned_report_scope(self,r):
  if self.error: raise ReportRepositoryError(self.error)
  return type("S",(),{"country":"lk","region":"western"})()
 def update_report_consent(self,*a,**k): self.calls.append((a,k)); return {"consent_id":RID,"replayed":len(self.calls)>1}
 def add_report_addition(self,*a,**k): self.calls.append((a,k)); return {"addition_id":RID,"created":len(self.calls)==1}
def h(): return {"X-Dev-Role":"traveller","Idempotency-Key":KEY}
def test_consent_and_tap_details_owner_replay(monkeypatch):
 repo=Repo(); monkeypatch.setattr(mod,"build_report_repository",lambda u:repo)
 with TestClient(create_app()) as c:
  body={"share_identity":True,"notice_version":"v1","notice_locale":"en"}
  assert c.patch(f"/reports/{RID}/consent",json=body,headers=h()).status_code==200
  assert c.patch(f"/reports/{RID}/consent",json=body,headers=h()).json()["replayed"] is True
  assert c.post(f"/reports/{RID}/details",json={"lighting":"dark"},headers=h()).status_code==200
def test_owner_errors_validation_and_leaks(monkeypatch,caplog):
 monkeypatch.setattr(mod,"build_report_repository",lambda u:Repo("report_withdrawn"))
 with TestClient(create_app()) as c:
  r=c.patch(f"/reports/{RID}/consent",json={"share_identity":True,"notice_version":"v1","notice_locale":"en"},headers=h()); assert r.status_code==409 and RID not in r.text+caplog.text
  assert c.post(f"/reports/{RID}/details",json={"lighting":"invalid"},headers=h()).status_code==422
  assert c.post(f"/reports/{RID}/details",json={"lighting":"dark","extra":"x"},headers=h()).status_code==422
