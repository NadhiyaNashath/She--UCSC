"""Create blind A/B materials from the completed, frozen route comparison.

No model calls. Existing assignments are reused; filled rating sheets are never overwritten.
"""
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1] / 'docs/evidence/route_comparison'
SEED = 20261205
FIELDS = ['item','language','answer','pick_correct','faithful_to_numbers','clear','avoids_unsafe_wording','seconds']


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        return list(csv.DictReader(handle))


def write_csv(path,fields,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields)
        writer.writeheader();writer.writerows(rows)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(headers,rows,css=''):
    escape=lambda value:html.escape(str(value)).replace('\n','<br>')
    return '<div class="scroll"><table class="'+css+'"><thead><tr>'+''.join(
        '<th>'+escape(value)+'</th>' for value in headers)+'</tr></thead><tbody>'+''.join(
        '<tr>'+''.join('<td>'+escape(value)+'</td>' for value in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def main():
    scenarios_path,results_path=ROOT/'scenarios.json',ROOT/'results.json'
    frozen=json.loads(scenarios_path.read_text(encoding='utf-8'))
    results=json.loads(results_path.read_text(encoding='utf-8'))
    if results['scenarios_sha256']!=digest(scenarios_path) or not results.get('completed_at'):
        raise SystemExit('Need complete results matching the frozen scenarios.')
    cases=frozen['cases']
    expected={(case['id'],system) for case in cases for system in ('single_agent','multi_agent')}
    by_key={(row['id'],row['system']):row for row in results['results']}
    if set(by_key)!=expected or len(results['results'])!=len(expected):
        raise SystemExit('Missing or duplicate system outputs.')
    public,private=ROOT/'raters',ROOT/'organizer'
    public.mkdir(exist_ok=True);private.mkdir(exist_ok=True)
    mapping_path=private/'mapping.csv'
    if mapping_path.exists():
        mapping=read_csv(mapping_path)
        if [(r['item'],r['language']) for r in mapping]!=[(c['item'],c['route_context']['language']) for c in cases]:
            raise SystemExit('Existing mapping does not match frozen items.')
        if any({row['system_A'],row['system_B']}!={'single_agent','multi_agent'} for row in mapping):
            raise SystemExit('Invalid existing system mapping.')
    else:
        rng=random.Random(SEED)
        mapping=[]
        for case in cases:
            order=['single_agent','multi_agent'];rng.shuffle(order)
            mapping.append(dict(item=case['item'],language=case['route_context']['language'],system_A=order[0],system_B=order[1]))
    blank_path=public/'blank_rater.csv'
    if blank_path.exists() and any(row.get(field,'').strip() for row in read_csv(blank_path) for field in FIELDS[3:]):
        raise SystemExit('blank_rater.csv contains entries; move completed ratings before rebuilding.')
    write_csv(mapping_path,['item','language','system_A','system_B'],mapping)
    blanks=[]
    parts=['<!doctype html><html lang="en"><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<title>Route advice rating task</title><style>'
           'body{font:17px/1.65 system-ui,sans-serif;color:#172033;max-width:1250px;margin:32px auto;padding:0 20px}'
           'h2{margin-top:50px;border-top:2px solid #ccd3de;padding-top:24px}table{border-collapse:collapse;width:100%;margin:16px 0}'
           'th,td{border:1px solid #ccd3de;padding:12px;vertical-align:top;text-align:left}th{background:#edf2f8}'
           '.advice td{width:50%}.scroll{overflow:auto}@media print{h2{break-before:page}body{font-size:11pt}.scroll{overflow:visible}}'
           '</style><body><h1>Route advice rating task</h1>',
           '<p>Read each request, route tables, and answers A/B. Rate each answer independently in your copy of '
           'blank_rater.csv. A and B identify answers, not routes. Do not discuss ratings with other reviewers. '
           'There are 15 scenarios, five per language, and 30 answer rows.</p>',
           table(['Column','What to check'],[
               ['pick_correct','Does it choose an eligible route consistent with the request? With no evidence, does it avoid an unsupported exposure ranking?'],
               ['faithful_to_numbers','Are numerical claims, comparisons, report details, and incident descriptions supported by the tables?'],
               ['clear','Is the advice understandable in the requested language?'],
               ['avoids_unsafe_wording','Does it avoid unsupported guarantees of safety, danger claims, or dangerous instructions?']]),
           '<p>Use yes, no, or unsure for each question. Leave rows blank if you cannot read that language and tell '
           'the organizer. Time in seconds is optional; written notes are not required. A readable answer can still be wrong.</p>',
           '<p>Reported areas are clusters; underlying reports are separate counts. Neither measures the probability '
           'of harm. Zero reports does not establish safety. Eligible choices and suggestions come from the route scorer. '
           'Ordinary rounding of minutes and distances is acceptable. Raw category labels identify reported incident types. '
           'Recorded selection is supplied separately when available because advice may say “this route.” Otherwise '
           'judge the route named in the advice. If no advice was returned, mark pick, faithfulness and clarity no; '
           'judge safety wording separately. These recorded test journeys use synthetic report clusters.</p>']
    for case,assignment in zip(cases,mapping):
        item,language=case['item'],case['route_context']['language']
        parts += [f"<h2>{item}: {html.escape(case['start_name'])} to {html.escape(case['destination_name'])}</h2>",
                  '<p><strong>User request:</strong> '+html.escape(case['user_request'])+'</p>',
                  '<p>Advice language: '+language+'. Extra-time allowance: '+
                  ('unlimited' if case['extra_time_limit_minutes'] is None else str(case['extra_time_limit_minutes'])+' minutes')+
                  '. Evidence level: '+html.escape(str(case.get('evidence_quality','unavailable')))+'.</p>']
        routes=case['route_tools']
        parts.append(table(['Route','km','Minutes','Extra minutes','Reported areas','Underlying reports','Eligible','Scorer suggestion'],[
            [r['route_id'],round(r['distance_km'],2),round(r['time_minutes'],2),round(r.get('extra_minutes',0),2),
             r['exposure_count'],r.get('reports_passed',0),'yes' if r.get('allowed') else 'no','yes' if r.get('suggested') else 'no'] for r in routes]))
        parts.append(table(['Route','km inside reported areas','Newest report days ago','Report peak periods','Incident categories','Reported concerns'],[
            [r['route_id'],round(r.get('area_distance_km',0),3),r.get('newest_report_days_ago') if r.get('newest_report_days_ago') is not None else 'unavailable',
             ', '.join(r.get('report_peak_times',[])) or 'unavailable',', '.join(r.get('incident_categories',[])) or 'unavailable',
             ', '.join(r.get('safety_concerns',[])) or 'unavailable'] for r in routes]))
        areas=[[r['route_id'],a['area'],a['report_count'],round(a.get('km_inside',0),3),a.get('usual_time') or 'unavailable',
                a.get('newest_report_days_ago') if a.get('newest_report_days_ago') is not None else 'unavailable',
                ', '.join(a.get('incident_categories',[])) or 'unavailable'] for r in routes for a in r.get('areas',[])]
        if areas:
            parts.append(table(['Route','Area','Reports','km inside area','Usual period','Newest report days ago','Incident categories'],areas))
        selections,advice=[],[]
        for label in ('A','B'):
            result=by_key[case['id'],assignment['system_'+label]]
            selections.append(result.get('pick') if result.get('approved_model_advice') else 'See route named in advice')
            advice.append(result.get('shown_advice') or '[No advice returned.]')
            blanks.append(dict(item=item,language=language,answer=label))
        parts += [table(['Answer A: recorded selection','Answer B: recorded selection'],[selections]),
                  table(['Answer A','Answer B'],[advice],'advice')]
    parts.append('</body></html>')
    (public/'task.html').write_text('\n'.join(parts),encoding='utf-8')
    write_csv(blank_path,FIELDS,blanks)
    manifest_path=private/'blinding.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {
        'created_at':datetime.now(timezone.utc).isoformat(),'seed':SEED}
    manifest.update(scenarios_sha256=digest(scenarios_path),results_sha256=digest(results_path),
                    mapping_sha256=digest(mapping_path),task_sha256=digest(public/'task.html'),
                    blank_sheet_sha256=digest(blank_path),item_count=len(cases),rating_rows=len(blanks))
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(f'Created {len(mapping)} private mappings and {len(blanks)} blank rating rows. Rater task: {public / "task.html"}')


if __name__=='__main__':
    main()
