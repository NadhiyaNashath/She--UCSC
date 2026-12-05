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


def export_reports(reviews, mapping, languages, paths, output, sample_data=False):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ratings-dir', type=Path)
    parser.add_argument('--rating-files', type=Path, nargs='+')
    parser.add_argument('--mapping', type=Path, default=STUDY / 'organizer/mapping.csv')
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--sample-data', action='store_true', help='Score labelled synthetic examples, never as human results')
    args = parser.parse_args()
    if args.ratings_dir and args.rating_files:
        parser.error('Use --ratings-dir OR --rating-files, not both')
    if args.ratings_dir:
        paths = sorted(args.ratings_dir.glob('*.csv'))
    else:
        defaults = ([STUDY / f'raters/samples/sample_rater_{n}.csv' for n in (1,2)] if args.sample_data else
                    [STUDY / f'raters/returned/reviewer_{n}.csv' for n in (1,2)])
        paths = args.rating_files or defaults
    mapping = args.mapping
    output = args.output_dir or (STUDY / 'raters/samples/comparison' if args.sample_data else STUDY / 'human_results')
    try:
        reviews, mapping_data, languages = evaluate(paths, mapping)
        protected = {path.resolve() for path in [*paths, mapping]}
        if any((output / name).resolve() in protected for name in ('results.csv', 'results.md', 'results.html')):
            parser.error('Output report would overwrite an input file')
        summary = export_reports(reviews, mapping_data, languages, paths, output, args.sample_data)
    except (OSError, KeyError, ValueError, csv.Error) as error:
        parser.error(str(error))
    for row in summary:
        print(f"{row['system']}: {row['criterion']} = {row['yes']}/{row['completed']} ({row['yes_percent']}%)")
    print(f'Reports: {output.resolve()} (results.html, results.csv, results.md)')


if __name__ == '__main__':
    main()
