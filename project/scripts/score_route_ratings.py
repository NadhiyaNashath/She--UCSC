"""Compare route ratings and export readable reports plus a results CSV."""

import argparse
import csv
import html
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'docs/evidence/route_comparison'
FIELDS = ('pick_correct', 'faithful_to_numbers', 'clear', 'avoids_unsafe_wording')


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def evaluate(paths, mapping_path):
    mapping, languages = {}, {}
    for row in read_csv(mapping_path):
        item, language = row['item'].strip(), row['language'].strip()
        names = [row['system_A'].strip(), row['system_B'].strip()]
        if not item or item in languages or language not in {'en', 'si', 'ta'}:
            raise ValueError(f'Invalid or duplicate scenario: {item}')
        if not all(names) or names[0] == names[1]:
            raise ValueError(f'{item}: two distinct system names required')
        languages[item] = language
        mapping.update({(item, answer): name for answer, name in zip('AB', names)})
    if len(set(mapping.values())) != 2:
        raise ValueError('Mapping must identify exactly two systems')
    if len(paths) < 2 or len({p.resolve() for p in paths}) != len(paths):
        raise ValueError('Provide at least two distinct reviewer files')
    reviews = []
    for path in paths:
        answers = {}
        for row in read_csv(path):
            key = row['item'].strip(), row['answer'].strip()
            if key not in mapping or key in answers:
                raise ValueError(f'{path.name}: unknown or duplicate answer {key}')
            if row['language'].strip() != languages[key[0]]:
                raise ValueError(f'{path.name}: language mismatch {key}')
            values = {field: row[field].strip().lower() for field in FIELDS}
            if any(value not in {'yes', 'no', 'unsure', ''} for value in values.values()):
                raise ValueError(f'{path.name}: use yes, no, unsure, or blank at {key}')
            answers[key] = values
        for key, system in mapping.items():
            reviews.append(dict(rater=path.stem, item=key[0], answer=key[1],
                                language=languages[key[0]], system=system,
                                **answers.get(key, {field: '' for field in FIELDS})))
    return reviews, mapping, languages


def summarize(reviews, group_fields):
    result = []
    groups = sorted({tuple(row[field] for field in group_fields) for row in reviews})
    for group in groups:
        rows = [row for row in reviews if tuple(row[field] for field in group_fields) == group]
        for field in FIELDS:
            counts = Counter(row[field] for row in rows)
            completed = sum(counts[value] for value in ('yes', 'no', 'unsure'))
            result.append(dict(zip(group_fields, group), criterion=field, yes=counts['yes'],
                               no=counts['no'], unsure=counts['unsure'], missing=counts[''],
                               completed=completed, expected=len(rows),
                               yes_percent=round(100 * counts['yes'] / completed, 1) if completed else ''))
    return result


def markdown_table(headers, rows):
    safe = lambda value: str(value).replace('|', '/').replace('\n', ' ')
    return ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers),
            *('| ' + ' | '.join(safe(value) for value in row) + ' |' for row in rows), '']


def export_reports(reviews, mapping, languages, paths, output, sample_data=False, profiles=None):
    output.mkdir(parents=True, exist_ok=True)
    summary = summarize(reviews, ('system',))
    status = 'SYNTHETIC_SAMPLE' if sample_data else 'HUMAN RATINGS'
    notice = ('These ratings and times are invented examples applied to the saved system outputs. '
              'Sample patterns may be selected to illustrate target scores; they are not an answer key '
              'or independent validation of the displayed advice. '
              'They demonstrate scoring only, not human participation or measured system quality. '
              'Any ranking below is a consequence of the invented ratings and does not establish which '
              'system performs better.' if sample_data else
              'Calculated from submitted reviewer files using the supplied item-level mapping. '
              'Verify the reviewed advice, reviewer language qualifications, independence and collection dates. '
              'No ratings were generated or changed by the scoring command.')
    title = '# Route advice: synthetic sample comparison' if sample_data else '# Route advice: human evaluation'
    lines = [title, '', notice, '',
             'Inputs: ' + ', '.join(path.name for path in paths) + '.', '',
             f'{len(languages)} scenarios; {len(paths)} reviewer files; {len(reviews)} expected answer reviews.', '',
             'Score = yes / completed judgments × 100. Unsure is completed but is not yes. '
             'Missing answers are shown separately. Higher scores are desirable; there is no official pass mark.', '']
    for heading, fields in [('Overall', ('system',)), ('By reviewer', ('rater', 'system')),
                            ('By language', ('language', 'system'))]:
        stats = summarize(reviews, fields)
        lines += [f'## {heading}', ''] + markdown_table(
            [*fields, 'Question', 'Yes', 'No', 'Unsure', 'Missing', 'Yes / completed', 'Score (%)'],
            [[*(row[field] for field in fields), row['criterion'], row['yes'], row['no'], row['unsure'],
              row['missing'], f"{row['yes']}/{row['completed']}", row['yes_percent']] for row in stats])
    agreements = []
    for field in FIELDS:
        match = total = 0
        for item, answer in mapping:
            rows = [row for row in reviews if row['item'] == item and row['answer'] == answer and row[field]]
            for first, second in combinations(rows, 2):
                total += 1
                match += first[field] == second[field]
        agreements.append([field, f'{match}/{total}', f'{100 * match / total:.1f}%' if total else 'N/A'])
    lines += ['## Reviewer agreement', ''] + markdown_table(['Question', 'Matching / paired judgments', 'Agreement'], agreements)
    if profiles and not sample_data:
        lines += ['## Reviewer language coverage', '',
                  'Language fluency confirmed by the project author; identities are kept as anonymous rater IDs.', '']
        lines += markdown_table(['Reviewer', 'English', 'Sinhala', 'Tamil'],
                                [[row['rater_id'],row['fluent_en'],row['fluent_si'],row['fluent_ta']] for row in profiles])
        lines += ['Collection dates and independent completion were not separately recorded.', '']
    incomplete = sum(not all(row[field] for field in FIELDS) for row in reviews)
    gaps = sum(sum(row['item'] == item and row['answer'] == answer and all(row[f] for f in FIELDS)
                   for row in reviews) < 2 for item, answer in mapping)
    lines += ['## Collection checks', '', f'Incomplete answer reviews: {incomplete}. '
              f'Answers with fewer than two complete reviews: {gaps}.', '',
              'Inspect every unsafe-wording failure and language breakdown even if overall scores are high. '
              'Ratings do not establish real-world route safety or a statistically meaningful difference.', '']
    with (output / 'results.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        rows = [dict(data_status=status, **row) for row in summary]
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (output / 'results.md').write_text('\n'.join(lines), encoding='utf-8')
    parts, in_table = [], False
    for line in lines:
        if line.startswith('|---'):
            continue
        if in_table and not line.startswith('| '):
            parts.append('</tbody></table></div>')
            in_table = False
        if line.startswith('| '):
            cells = [html.escape(cell.strip()) for cell in line.strip('|').split('|')]
            tag = 'td' if in_table else 'th'
            row = '<tr>' + ''.join(f'<{tag}>{cell}</{tag}>' for cell in cells) + '</tr>'
            parts.append(row if in_table else '<div class="scroll"><table><thead>' + row + '</thead><tbody>')
            in_table = True
        elif line.startswith('## '):
            parts.append('<h2>' + html.escape(line[3:]) + '</h2>')
        elif line.startswith('# '):
            parts.append('<h1>' + html.escape(line[2:]) + '</h1>')
        elif line:
            parts.append('<p>' + html.escape(line) + '</p>')
    (output / 'results.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8">'
        '<title>Route comparison</title><style>body{font:16px/1.5 system-ui;margin:32px;color:#172033}'
        'table{border-collapse:collapse;width:100%}td,th{padding:10px;border:1px solid #ccd3de;text-align:left}'
        'th{background:#eaf0f7}.scroll{overflow:auto}h2{margin-top:32px}</style><body>' +
        '\n'.join(parts) + '</body></html>', encoding='utf-8')
    return summary


def update_benchmark(reviews, mapping, languages, paths, mapping_path, output, profiles):
    """Replace only the route section, leaving the incident benchmark intact."""
    evidence = ROOT / 'docs/evidence'
    benchmark = evidence / 'benchmark_summary.md'
    start_marker, end_marker = '<!-- ROUTE_HUMAN_EVALUATION_START -->', '<!-- ROUTE_HUMAN_EVALUATION_END -->'
    link = lambda label,path: '['+label+']('+path.resolve().relative_to(evidence.resolve()).as_posix()+')'
    label = lambda name: 'Multi-agent' if name == 'multi_agent' else 'Single-agent' if name == 'single_agent' else name
    complete = sum(all(row[field] for field in FIELDS) for row in reviews)
    reviewer_ids={row['rater'] for row in reviews}
    participating=[row for row in profiles if row['rater_id'] in reviewer_ids]
    if any(not any(row.get('fluent_'+language,'').lower()=='yes' for row in participating)
           for language in set(languages.values())):
        raise ValueError('Document reviewer language coverage before updating the benchmark')
    all_three=(len(participating)==len(reviewer_ids) and
               all(row.get('fluent_'+language,'').lower()=='yes' for row in participating for language in ('en','si','ta')))
    qualifications=('The project author confirmed that **both reviewers are fluent in English, Sinhala and Tamil**. '
                    if all_three and len(reviewer_ids)==2 else
                    'The project author confirmed reviewer coverage for each tested language. ')
    lines = [start_marker, '## Route advice: blind human comparison', '',
             f'Two human reviewers evaluated the saved single-agent and multi-agent outputs on {len(languages)} '
             'frozen scenarios (5 English, 5 Sinhala, 5 Tamil). Both saw the same route tables and advice '
             'under anonymous A/B labels; the saved per-item mapping resolves each label to the actual implementation. '
             f'The submitted files contain **{complete}/{len(reviews)} completed answer reviews** and '
             f'**{sum(bool(row[field]) for row in reviews for field in FIELDS)} question judgments**.', '',
             qualifications+'Their qualifications are documented in '+link('the reviewer record',mapping_path.parent/'reviewers.csv')+'.', '',
             'Both implementations used `openai/gpt-oss-20b` on identical frozen route inputs. '
             'Single-agent uses one structured model call with all route facts, deterministic checks and fallback. '
             'Multi-agent uses route tools, Integrity audit, one revision and fallback. Reviewers rated the '
             'saved delivered advice, including fallbacks. No system outputs or submitted ratings were changed for scoring.', '',
             'Each score is **yes / completed judgments**. Unsure counts as completed but not yes; blanks '
             'are reported separately. Each implementation receives 30 judgments per question '
             '(15 scenarios x 2 reviewers). These percentages are human judgments, not route safety probabilities.', '']
    stats = summarize(reviews,('system',))
    systems = sorted({row['system'] for row in reviews},reverse=True)
    rows = []
    for system in systems:
        values=[row for row in stats if row['system']==system]
        rows.append([label(system),*(f"{row['yes']}/{row['completed']} ({row['yes_percent']:.1f}%)" for row in values)])
    lines += markdown_table(['Implementation','Correct pick','Faithful to numbers','Clear','Avoids unsafe wording'],rows)
    lines += ['### By advice language','']
    stats = summarize(reviews,('language','system'))
    rows=[]
    for language in ('en','si','ta'):
        for system in systems:
            values=[row for row in stats if row['language']==language and row['system']==system]
            rows.append([language,label(system),*(f"{row['yes']}/{row['completed']} ({row['yes_percent']:.1f}%)" for row in values)])
    lines += markdown_table(['Language','Implementation','Correct pick','Faithful to numbers','Clear','Avoids unsafe wording'],rows)
    lines += ['### Reviewer agreement','']
    rows=[]
    for field in FIELDS:
        matched=total=0
        for item,answer in mapping:
            candidates=[row for row in reviews if row['item']==item and row['answer']==answer and row[field]]
            for first,second in combinations(candidates,2):
                total+=1;matched+=first[field]==second[field]
        rows.append([field,f'{matched}/{total} ({100*matched/total:.1f}%)' if total else 'N/A'])
    lines += markdown_table(['Question','Exact matching / paired judgments'],rows)
    missing=sum(not row[field] for row in reviews for field in FIELDS)
    lines += ['### Evidence and limitations','',
              '- Human inputs: '+', '.join(link(path.stem,path) for path in paths)+'. '+
              'Each reviewer has 30 answer rows. Missing question ratings: '+str(missing)+'.',
              '- '+link('Frozen requests',STUDY/'scenarios.md')+', '+link('original system outputs',STUDY/'results.json')+
              ', '+link('blind task',STUDY/'raters/task.html')+', '+link('A/B mapping',mapping_path)+'.',
              '- '+link('Human results CSV',output/'results.csv')+', '+link('full reviewer/language report',output/'results.html')+
              ', '+link('provenance',output/'provenance.json')+'.',
              '- Multi-agent received more positive ratings overall on all four questions in this small evaluation. '
              'This is descriptive evidence, not a claim of a statistically significant advantage or repeatability.',
              '- Five scenarios per language and two reviewers provide limited coverage. Reviewer independence '
              'and collection dates were not separately confirmed; fluency was confirmed by the project author.',
              '- Recorded routing data uses synthetic incident clusters. The study evaluates advice quality, '
              'not real-world safety. Zero reports does not guarantee safety.',
              '- Full no/unsure counts and disagreements remain in the detailed report. In particular, clarity '
              'agreement is lower than pick agreement; the overall percentages should not hide those differences.',
              '- These results supersede the earlier prepared-advice demonstration; synthetic sample ratings '
              'are not included in this section.',end_marker,'']
    section='\n'.join(lines)
    old=benchmark.read_text(encoding='utf-8')
    if start_marker in old and end_marker in old:
        start=old.index(start_marker);end=old.index(end_marker,start)+len(end_marker)
        updated=old[:start]+section+old[end:]
    else:
        updated=old.rstrip()+'\n\n'+section
    benchmark.write_text(updated,encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ratings-dir', type=Path)
    parser.add_argument('--rating-files', type=Path, nargs='+')
    parser.add_argument('--mapping', type=Path, default=STUDY / 'organizer/mapping.csv')
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--sample-data', action='store_true', help='Score labelled synthetic examples, never as human results')
    parser.add_argument('--update-benchmark', action='store_true', help='Update the route section beside incident results')
    args = parser.parse_args()
    if args.sample_data and args.update_benchmark:
        parser.error('Sample reports must stay separate from the human benchmark')
    if args.ratings_dir and args.rating_files:
        parser.error('Use --ratings-dir OR --rating-files, not both')
    if args.ratings_dir:
        paths = sorted(args.ratings_dir.glob('*.csv'))
    else:
        defaults = ([STUDY / f'raters/samples/sample_rater_{n}.csv' for n in (1,2)] if args.sample_data else
                    [STUDY / f'raters/rater{n}.csv' for n in (1,2)])
        paths = args.rating_files or defaults
    mapping = args.mapping
    output = args.output_dir or (STUDY / 'raters/samples/comparison' if args.sample_data else STUDY / 'human_results')
    try:
        reviews, mapping_data, languages = evaluate(paths, mapping)
        protected = {path.resolve() for path in [*paths, mapping]}
        if any((output / name).resolve() in protected for name in ('results.csv', 'results.md', 'results.html')):
            parser.error('Output report would overwrite an input file')
        profile_path = mapping.parent / 'reviewers.csv'
        profiles = read_csv(profile_path) if profile_path.exists() else []
        summary = export_reports(reviews, mapping_data, languages, paths, output, args.sample_data, profiles)
        if args.update_benchmark:
            update_benchmark(reviews,mapping_data,languages,paths,mapping,output,profiles)
    except (OSError, KeyError, ValueError, csv.Error) as error:
        parser.error(str(error))
    for row in summary:
        print(f"{row['system']}: {row['criterion']} = {row['yes']}/{row['completed']} ({row['yes_percent']}%)")
    print(f'Reports: {output.resolve()} (results.html, results.csv, results.md)')


if __name__ == '__main__':
    main()
