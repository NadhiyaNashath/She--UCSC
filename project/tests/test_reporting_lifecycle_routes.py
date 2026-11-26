"""Owner-only lifecycle route tests using a mocked repository."""
from uuid import UUID
from fastapi.testclient import TestClient
from app.modules.reports import router as mod
from app.modules.reports.repository import ReportRepositoryError
from app.shared.schemas.reporting import ReportReceipt
from main import create_app

RID="00000000-0000-4000-8000-000000000061"; KEY="00000000-0000-4000-8000-000000000062"
def receipt(status="received"):
 return ReportReceipt.model_validate({"report_id":RID,"reference_code":"SS-FICTIONAL","status":status,"received_at":"2026-11-26T10:00:00Z","country":"lk","region":"western","source_revision":1,"input_method":"text","subject":"me","redacted_source_text":"Fictional [PERSON_1].","english_text":"Fictional [PERSON_1].","language":"en","language_source":"detected","translation_status":"not_required","location_kind":None,"location":None,"consent":{"choice":"anonymous","consent_notice_version":"v1","notice_locale":"en","decided_at":"2026-11-26T10:00:00Z"}})
class Repo:
 def __init__(self,error=None): self.error=error; self.status="received"; self.deleted=False; self.calls=[]
 def get_owned_report_scope(self,rid):
  if self.error or self.deleted: raise ReportRepositoryError("report_not_found")
  return type("S",(),{"country":"lk","region":"western"})()
 def get_owned_report_receipt(self,rid):
  self.get_owned_report_scope(rid); return receipt(self.status)
 def get_report_receipt(self,scope,rid): self.get_owned_report_scope(rid); return receipt(self.status)
 def withdraw_report(self,scope,rid,**kw): self.calls.append("withdraw"); self.status="withdrawn"; return {"withdrawn":True,"replayed":len(self.calls)>1}
 def delete_report(self,scope,rid,**kw): self.calls.append("delete"); self.deleted=True; return {"deleted":True,"replayed":False}
def test_get_withdraw_delete_owner_and_not_found(monkeypatch):
 repo=Repo(); monkeypatch.setattr(mod,"build_report_repository",lambda u:repo)
 h={"X-Dev-Role":"traveller","Idempotency-Key":KEY}
 with TestClient(create_app()) as c:
  assert c.get(f"/reports/{RID}",headers=h).json()["status"]=="received"
  assert c.post(f"/reports/{RID}/withdraw",headers=h).status_code==200
  assert c.get(f"/reports/{RID}",headers=h).json()["status"]=="withdrawn"
  assert c.delete(f"/reports/{RID}",headers=h).status_code==204
  assert c.get(f"/reports/{RID}",headers=h).status_code==404
def test_owner_errors_are_identical_and_safe(monkeypatch,caplog):
 monkeypatch.setattr(mod,"build_report_repository",lambda u:Repo(error=True))
 with TestClient(create_app()) as c:
  a=c.get(f"/reports/{RID}",headers={"X-Dev-Role":"traveller"}); b=c.get(f"/reports/{RID}",headers={"X-Dev-Role":"traveller"})
  assert a.status_code==b.status_code==404 and a.text==b.text and RID not in a.text+caplog.text
