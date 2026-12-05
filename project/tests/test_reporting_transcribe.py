"""R4 route tests: fictional PCM only; no provider/network access."""
import asyncio
from types import SimpleNamespace
from uuid import UUID
import pytest
from fastapi.testclient import TestClient
from app.core.auth import CurrentUser
from app.modules.reports import router as route_module
from app.modules.reports import transcription as limiter_module
from app.modules.reports.provider_tools import ProviderAdapterError, SpeechResult, SpeechSegment
from app.modules.reports.transcription import TranscriptionAdmission
from main import create_app

PCM=b"FICTIONAL_AUDIO_BYTES_0770000000"; TRANSCRIPT="Fictional private transcript Nila 0770000000"; RATE="8000"; LANGUAGE="en"; TOKEN="fictional-token-must-not-appear"
class Fake:
 def __init__(self,error=None,wait=None): self.error,self.wait,self.calls=error,wait,0
 async def transcribe(self,*args):
  self.calls+=1
  if self.wait: await self.wait.wait()
  if self.error: raise self.error
  return SpeechResult(TRANSCRIPT,(SpeechSegment(TRANSCRIPT,0,1,-.1,.1,False),))
def hdr(role="traveller"): return {"X-Dev-Role":role,"X-Sample-Rate-Hz":RATE,"X-Voice-Language":LANGUAGE}
@pytest.fixture
def client(monkeypatch):
 fake,limit=Fake(),TranscriptionAdmission(); monkeypatch.setattr(route_module,"build_transcriber",lambda:fake); monkeypatch.setattr(route_module,"admission",limit)
 with TestClient(create_app()) as c: yield c,fake,limit
def private(text): return all(x not in text for x in (PCM.decode(),TRANSCRIPT,RATE,LANGUAGE,TOKEN))
def test_leaks(client,caplog):
 c,f,_=client; r=c.post("/reports/transcribe",content=PCM,headers={"X-Dev-Role":"traveller"}); assert r.status_code==422 and private(r.text+caplog.text)
 f.error=ProviderAdapterError("TRANSCRIPTION_FAILED"); r=c.post("/reports/transcribe",content=PCM,headers=hdr()); assert r.status_code==502 and private(r.text+caplog.text)
def test_limits_headers_auth(client):
 c,f,_=client
 assert c.post("/reports/transcribe",content=b"x"*10000001,headers=hdr()).status_code==413
 assert c.post("/reports/transcribe",content=b"x"*(8000*2*56),headers=hdr()).status_code==422
 for h in ({},{"X-Sample-Rate-Hz":"bad","X-Voice-Language":LANGUAGE},{"X-Sample-Rate-Hz":RATE,"X-Voice-Language":"bad"}): assert c.post("/reports/transcribe",content=PCM,headers={"X-Dev-Role":"traveller",**h}).status_code==422
 assert c.post("/reports/transcribe",content=PCM,headers=hdr("officer")).status_code==403
 assert c.post("/reports/transcribe",content=PCM,headers={"X-Sample-Rate-Hz":RATE,"X-Voice-Language":LANGUAGE}).status_code==401
 assert f.calls==0
def test_rate_limit(client,monkeypatch):
 c,_,_=client; now=[1.0]; monkeypatch.setattr(limiter_module,"monotonic",lambda:now[0])
 for _ in range(10): assert c.post("/reports/transcribe",content=PCM,headers=hdr()).status_code==200
 r=c.post("/reports/transcribe",content=PCM,headers=hdr()); assert r.status_code==429 and r.json()["error"]["code"]=="TRANSCRIPTION_RATE_LIMITED"
async def stream(data): yield data
@pytest.mark.asyncio
@pytest.mark.parametrize("error",[None,ProviderAdapterError("TRANSCRIPTION_FAILED"),ProviderAdapterError("PROCESSING_TIMEOUT")])
async def test_release_after_success_error_timeout(monkeypatch,error):
 f,l=Fake(error),TranscriptionAdmission(); monkeypatch.setattr(route_module,"build_transcriber",lambda:f); monkeypatch.setattr(route_module,"admission",l); u=CurrentUser(id=UUID(int=9),email="fictional@example.invalid",role="traveller")
 await route_module.transcribe_report(SimpleNamespace(headers={},stream=lambda:stream(PCM)),RATE,LANGUAGE,u)
 o=route_module.owner_hash(u.id,route_module.get_settings().get_report_owner_pepper()); assert await l.acquire(o,10,600)
@pytest.mark.asyncio
async def test_release_after_disconnect(monkeypatch):
 event=asyncio.Event(); f,l=Fake(wait=event),TranscriptionAdmission(); monkeypatch.setattr(route_module,"build_transcriber",lambda:f); monkeypatch.setattr(route_module,"admission",l); u=CurrentUser(id=UUID(int=10),email="fictional@example.invalid",role="traveller")
 task=asyncio.create_task(route_module.transcribe_report(SimpleNamespace(headers={},stream=lambda:stream(PCM)),RATE,LANGUAGE,u))
 while not f.calls: await asyncio.sleep(0)
 task.cancel()
 with pytest.raises(asyncio.CancelledError): await task
 o=route_module.owner_hash(u.id,route_module.get_settings().get_report_owner_pepper()); assert await l.acquire(o,10,600)
def test_success_returns_a_fresh_transcription_id_and_no_audio(client):
 c,_,_=client; first=c.post("/reports/transcribe",content=PCM,headers=hdr()); second=c.post("/reports/transcribe",content=PCM,headers=hdr())
 assert first.status_code==second.status_code==200
 ids=[UUID(r.json()["transcription_id"]) for r in (first,second)]; assert ids[0]!=ids[1] and ids[0].version==4
 assert set(first.json())=={"transcription_id","transcript","segments"} and PCM.decode() not in first.text
