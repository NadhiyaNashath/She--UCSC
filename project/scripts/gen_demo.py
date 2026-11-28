import json, uuid
base="data/legal/sources"
types=["verbal_harassment","physical_harassment","stalking","indecent_exposure","sexual_assault","assault","threat","theft","unsafe_environment"]
langs={"en":"English","si":"Sinhala","ta":"Tamil"}
today="2026-11-28T00:00:00+00:00"
for it in types:
    for lang in langs:
        sid=str(uuid.uuid4())
        title=f"DEMO Synthetic Demo Rule - {it} - {langs[lang]} - SYNTHETIC DEMO RULE, NOT REAL LAW"
        meta={
          "source_id":sid,
          "title":title,
          "jurisdiction":"LK",
          "citation":f"DEMO - SYNTHETIC DEMO RULE, NOT REAL LAW ({it}, {lang})",
          "source_url":"https://example.com/demo-not-real",
          "language":lang,
          "version":"demo-1",
          "version_date":"2026-11-28",
          "retrieved_at":today,
          "verified_by":"Synthetic demo data, not verified, not law",
          "verified_at":today,
          "reverify_by":"2027-05-28T00:00:00+00:00",
          "active":True,
          "legal_categories":["reporting_procedure","personal_safety"],
          "incident_types":[it],
          "red_flags":[],
          "subjects":["me","someone_else"],
          "authority_types":["police"]
        }
        name=f"demo-{it}-{lang}"
        json.dump(meta,open(f"{base}/{name}.json","w",encoding='utf-8'),ensure_ascii=False,indent=2)
        md=f"# {title}\n\n## Section 1 - General guidance (DEMO)\n\nThis is a synthetic demo rule, not real law. Consider reporting to the nearest authority. Keep a record of what happened. Seek support from trusted people.\n"
        open(f"{base}/{name}.md","w",encoding='utf-8').write(md)
print("generated demo files")
