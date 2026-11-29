import csv,json
rows=[
 ["11111111-1111-1111-1111-111111111111","helpline","1938 - kaantha","1938 - penngal","Women's Helpline 1938",json.dumps({"phones":["1938"]}),json.dumps(["si","ta","en"]),json.dumps(["colombo"]),"24/7","si","https://www.women.gov.lk/","Team checked against official website (prototype), not phone-verified","2026-11-28T00:00:00+00:00","2027-05-28T00:00:00+00:00","true"],
]
cols=["resource_id","category","name_si","name_ta","name_en","contact_details_json","languages_supported_json","districts_served_json","hours","hours_language","source_url","verified_by","verified_at","reverify_by","active"]
with open("data/support_resources.csv","w",encoding="utf-8",newline="") as f:
    w=csv.writer(f); w.writerow(cols); w.writerows(rows)
print("written")
