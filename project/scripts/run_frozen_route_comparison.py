"""Freeze clear route requests, run both implementations, and save original evidence.

No A/B mapping or ratings are created. Run from project with --freeze-only to
inspect inputs; omit it to run/resume the comparison against configured Groq.
"""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import subprocess
import time

import run_route_eval as runners

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / 'docs/evidence/route_comparison'
SYSTEMS = ('single_agent', 'multi_agent')
PLACES = {(6.9485,79.8607):'Kotahena',(6.9147,79.8777):'Borella',
          (6.9344,79.8500):'Fort',(6.9290,79.8650):'Maradana',
          (6.9157,79.8636):'Town Hall',(6.8890,79.8560):'Bambalapitiya',
          (6.8740,79.8590):'Wellawatte',(6.8790,79.8780):'Kirulapone',
          (6.9090,79.8950):'Rajagiriya',(6.9370,79.8790):'Dematagoda'}
CODE = ('scripts/run_route_eval.py','scripts/run_frozen_route_comparison.py',
        'app/agents/route_risk/agent.py','app/agents/route_risk/prompts.py',
        'app/agents/integrity/agent.py','app/agents/orchestrator/graphs.py',
        'app/modules/journeys/reasoning.py','app/agents/groq_client.py')


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def freeze():
    from app.modules.journeys.config import get_journey_settings
    from app.modules.journeys.routing import extra_limit_s
    source = PROJECT / 'tests/eval/route_scenarios.jsonl'
    all_cases = [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines() if line]
    selected = [case for language in ('en','si','ta') for case in
                [row for row in all_cases if row['route_context']['language']==language][:5]]
    if len(selected)!=15:
        raise ValueError('Need five recorded cases per language.')
    rng = random.Random(20261205)
    cases = []
    for index, original in enumerate(selected,1):
        case = json.loads(json.dumps(original))
        context, request = case['route_context'], case['request']
        start = PLACES[(request['from']['lat'],request['from']['lng'])]
        end = PLACES[(request['to']['lat'],request['to']['lng'])]
        language = {'en':'English','si':'Sinhala','ta':'Tamil'}[context['language']]
        period = context.get('time_period','all')
        report_period = ('reports from all recorded times of day' if period=='all' else f'reports relevant to {period} travel')
        fastest_s = round(min(row['time_minutes'] for row in case['route_tools'])*60)
        budget = extra_limit_s(context.get('extra_time','default'),context['mode'],fastest_s)
        preference = {'default':'the normal detour allowance','more':'the larger detour allowance',
                      'any':'no extra-time limit'}[context.get('extra_time','default')]
        narrative = (f"I need to {'walk' if context['mode']=='walk' else 'drive'} from {start} to {end}. "
                     f"Use {report_period}. I have selected {preference}. "
                     'Compare the eligible routes using reported-area exposure and travel time. '
                     'Explain which route to take and the trade-off, without promising safety. '
                     f'Give the advice in {language}.')
        order = list(SYSTEMS)
        rng.shuffle(order)
        case.update(item=f'R{index:02d}', user_request=narrative, start_name=start, destination_name=end,
                    extra_time_limit_minutes=None if budget is None else round(budget/60,2),
                    execution_order=order)
        cases.append(case)
    return dict(frozen_at=utc(), selection='first five recorded scenarios in each language; no output-based selection',
                source_file=str(source.relative_to(PROJECT)), source_sha256=digest(source),
                model=get_journey_settings().route_advice_model,
                commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                code_sha256={name:digest(PROJECT/name) for name in CODE},
                request_delivery='Readable requests describe the frozen structured app request. Both implementations '
                'receive the same route context and tool output via their existing interfaces. The prose is not '
                'an extra model prompt; coordinates and place names are not sent to the route model.',
                routing_data='Recorded production routing/scoring output using synthetic incident clusters.',
                cases=cases)


def write_requests(frozen):
    lines = ['# Frozen route requests','',
             'These 15 requests are fixed before execution: five English, five Sinhala, five Tamil. '
             'The request text is in English for review; the required advice language is stated explicitly. '
             'Both implementations receive the equivalent structured app request and the same recorded route facts. '
             'Recorded routes use synthetic incident clusters, not live safety measurements.','',
             'Reported areas are clusters, not individual incident reports. The scorer supplies eligible choices '
             'and its suggestion. Zero areas is not proof of safety. No arbitrary deadline is added to the app’s '
             'supported detour settings.','']
    for case in frozen['cases']:
        budget=case['extra_time_limit_minutes']
        lines += [f"## {case['item']} — {case['start_name']} to {case['destination_name']}",'',
                  '**User request:** '+case['user_request'],'',
                  f"**Language:** {case['route_context']['language']}. "
                  f"**Detour allowance:** {'no time limit' if budget is None else str(budget)+' extra minutes'}. "
                  f"**Evidence level:** {case.get('evidence_quality','unavailable')}.",'',
                  '| Route | Distance km | Minutes | Reported areas | Underlying reports | Eligible | Scorer suggestion |',
                  '|---|---|---|---|---|---|---|']
        for row in case['route_tools']:
            lines.append('| '+' | '.join(map(str,[row['route_id'],round(row['distance_km'],2),
                round(row['time_minutes'],2),row['exposure_count'],row.get('reports_passed',0),
                'yes' if row.get('allowed') else 'no','yes' if row.get('suggested') else 'no']))+' |')
        lines.append('')
    (OUT/'scenarios.md').write_text('\n'.join(lines),encoding='utf-8')


def deterministic(case,system):
    from app.agents.route_risk.agent import RouteRiskAgent
    from app.agents.orchestrator.graphs import build_route_graph
    from app.shared.schemas.case_record import CaseRecord
    record=CaseRecord(id='frozen-route-study',country='lk',region='lk',route_tools=case['route_tools'],
                      route_context=case['route_context'],route_corridor=case['corridor'])
    if system=='multi_agent':
        final=build_route_graph().invoke({'case':record})['case']
        advice=final.final_route_advice
        pick=final.route_risk.recommended_route_id if final.route_risk else None
    else:
        final=RouteRiskAgent().run(record).content
        advice,pick=final.advice,final.recommended_route_id
    return dict(advice=advice,shown_advice=advice,pick=pick,by_model=False,approved_model_advice=False,
                final_source='deterministic_no_model_needed')


def export(payload,frozen):
    by_id={case['id']:case for case in frozen['cases']}
    rows=[]
    for result in payload['results']:
        case=by_id[result['id']]
        rows.append(dict(item=case['item'],language=case['route_context']['language'],system=result['system'],
                         user_request=case['user_request'],status='failed' if result.get('crash') else 'completed',
                         source=result.get('final_source','unavailable'),pick=result.get('pick'),
                         shown_advice=result.get('shown_advice'),draft_advice=result.get('advice'),
                         model_advice_shown=result.get('approved_model_advice',False),calls=result['calls'],
                         tokens=result['tokens'],http_errors=sum(call['status']>=400 for call in result.get('call_log',[])),
                         seconds=result['seconds'],benchmark_pacing_seconds=result['benchmark_pacing_seconds']))
    if rows:
        with (OUT/'results.csv').open('w',encoding='utf-8-sig',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    complete=len(rows)==len(frozen['cases'])*2
    (OUT/'README.md').write_text('# Frozen route-system comparison\n\n'
        f"Status: {len(rows)}/30 system outputs saved ({'complete' if complete else 'in progress'}).\n\n"
        '- scenarios.md: clear requests and route tables.\n'
        '- scenarios.json: immutable inputs, configuration, code hashes and freeze timestamp.\n'
        '- results.csv: one row per named system per scenario, including delivered advice and execution status.\n'
        '- results.json: full outputs, original provider messages and tool calls, checks, failures and timing.\n\n'
        'single_agent uses one structured model call with all route facts plus deterministic checks/fallback. '
        'multi_agent uses the production route graph with tools, Integrity audit, one revision and fallback. '
        'Both use the same configured model and frozen route data. Ordinary no-report production cases '
        'skip the model in both implementations; those deterministic outputs are retained.\n\n'
        'shown_advice is the output delivered by the existing evaluation implementation; advice and '
        'draft_advice retain its draft(s). Raw provider replies are kept in provider_calls. No output wording '
        'is edited to improve performance. HTTP and network errors remain in the evidence. '
        'The multi-agent graph fallback is used; no stored journey-summary override is available in these snapshots.\n\n'
        'Requests are descriptions of the structured app inputs, not an added free-text prompt. '
        'See request_delivery in scenarios.json. The route data uses synthetic incident clusters. '
        'Elapsed times include controlled API pacing; they are not production latency measurements.\n\n'
        'No A/B mapping or human ratings are generated at this stage.\n\n'
        'From project, resume with `.\\.venv\\Scripts\\python.exe scripts/run_frozen_route_comparison.py`. '
        'Use `--freeze-only` to inspect the frozen requests without API calls. Completed results are not rerun.\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze-only',action='store_true')
    parser.add_argument('--api-gap',type=float,default=30)
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    frozen_path=OUT/'scenarios.json'
    if not frozen_path.exists():
        save_json(frozen_path,freeze())
    frozen=json.loads(frozen_path.read_text(encoding='utf-8'))
    for name,value in frozen['code_sha256'].items():
        if digest(PROJECT/name)!=value:
            raise SystemExit(f'Frozen code changed: {name}. Start a new study instead of mixing runs.')
    write_requests(frozen)
    path=OUT/'results.json'
    payload=json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(
        scenarios_sha256=digest(frozen_path),started_at=utc(),api_gap_seconds=args.api_gap,results=[])
    if payload['scenarios_sha256']!=digest(frozen_path):
        raise SystemExit('Frozen scenarios changed; refusing to mix runs.')
    export(payload,frozen)
    if args.freeze_only:
        print(f'Frozen 15 requests: {OUT}',flush=True);return
    from app.core.config import get_settings
    if not get_settings().groq_api_key:
        raise SystemExit('Groq key not configured.')
    original_post=runners._post
    last_request=0.0
    pacing=0.0
    provider_calls=[]

    def recorded_post(client,url,*positional,**kwargs):
        nonlocal last_request,pacing
        wait=max(0,args.api_gap-(time.monotonic()-last_request))
        if wait:
            time.sleep(wait);pacing+=wait
        last_request=time.monotonic()
        entry=dict(started_at=utc(),request=kwargs.get('json'),benchmark_wait_seconds=round(wait,2))
        try:
            response=original_post(client,url,*positional,**kwargs)
            entry.update(status=response.status_code,network_seconds=round(time.monotonic()-last_request,3))
            try:
                body=response.json()
                entry['usage']=body.get('usage')
                if response.status_code<400:
                    entry['original_messages']=[choice.get('message') for choice in body.get('choices',[])]
                else:
                    entry['error_code']=(body.get('error') or {}).get('code')
            except (ValueError,AttributeError):
                entry['unreadable_response']=True
            provider_calls.append(entry)
            print(f"Provider response {entry['status']}; {entry['network_seconds']} seconds",flush=True)
            return response
        except Exception as error:
            entry['network_error']=type(error).__name__;provider_calls.append(entry)
            raise

    runners._post=recorded_post
    done={(row['id'],row['system']) for row in payload['results']}
    for case in frozen['cases']:
        for system in case['execution_order']:
            if (case['id'],system) in done:
                continue
            runners.CALLS.clear();provider_calls=[];pacing=0.0
            started=time.monotonic()
            try:
                result=deterministic(case,system) if not case['labels']['model_invoked'] else (
                    runners.run_single if system=='single_agent' else runners.run_multi)(case)
            except Exception as error:
                result=dict(crash=type(error).__name__,shown_advice=None,final_source='failed')
            result.update(id=case['id'],item=case['item'],system=system,generated_at=utc(),
                          seconds=round(time.monotonic()-started,3),benchmark_pacing_seconds=round(pacing,3),
                          calls=len(runners.CALLS),tokens=sum(row['tokens'] for row in runners.CALLS),
                          call_log=list(runners.CALLS),provider_calls=provider_calls)
            payload['results'].append(result);save_json(path,payload);export(payload,frozen)
            print(json.dumps({key:result.get(key) for key in ('item','system','final_source','calls','tokens','crash')}),flush=True)
            if case['labels']['model_invoked'] and not runners.CALLS:
                raise SystemExit('No provider response; network failure saved. Remaining runs were not attempted.')
            if any(row.get('limit')=='per_day' for row in runners.CALLS):
                raise SystemExit('Daily provider quota exhausted; saved outputs include the failure.')
    payload['completed_at']=utc();save_json(path,payload)
    print(f'Completed 30 outputs: {OUT}',flush=True)


if __name__=='__main__':
    main()
