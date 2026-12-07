"""Compact ChiPDF translation batches and reports. Python standard library only."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys

SYMBOLS = frozenset('「」『』“”‘’（）【】〔〕〈〉《》…‥—―〜～！？\"\'')
LAYOUT_FIELDS = {'rect', 'font_size', 'font_family', 'align', 'writing_mode', 'vertical_align'}
LEFT_ROLES = {'body', 'dialogue', 'description'}
OTHER_ROLES = {'title', 'label', 'button', 'vertical'}


def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_new(path, data):
    path = Path(path)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        stream.write('\n')


def emit(data):
    print(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False))


def pages(spec):
    if not spec:
        return None
    selected = set()
    for part in spec.split(','):
        bounds = part.strip().split('-')
        if len(bounds) not in (1, 2):
            raise ValueError('Use one-based --pages 1-3,5.')
        first, last = int(bounds[0]), int(bounds[-1])
        if first < 1 or last < first or last-first > 10000:
            raise ValueError('Invalid page range.')
        selected.update(range(first, last+1))
    return selected


def pack(args):
    source_path = args.sources.resolve()
    source = read(source_path)
    if source.get('schema') != 'chipdf-ja-ko/1' or not source.get('project_id'):
        raise ValueError('Expected a ChiPDF sources.json snapshot.')
    entries = source.get('entries')
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ValueError('Expected a source entries array.')
    ids = [e.get('id') for e in entries]
    if any(not isinstance(key, str) or not key for key in ids) or len(set(ids)) != len(ids):
        raise ValueError('Unknown or duplicate source ID.')
    if not 1 <= args.limit <= 100 or args.offset < 0:
        raise ValueError('Use --limit 1..100 and nonnegative --offset.')
    selected_pages = pages(args.pages)
    if selected_pages and not selected_pages.issubset({e.get('page') for e in entries}):
        raise ValueError('Requested page has no source entries; inspect that page separately.')
    eligible = [(n, row) for n, row in enumerate(entries, 1)
                if (selected_pages is None or row.get('page') in selected_pages)
                and (args.include_translated or not row.get('target', '').strip())]
    selected = eligible[args.offset:args.offset+args.limit]
    if not selected:
        raise ValueError('No matching pending entries. Check pages, offset, or --include-translated.')
    items, mapping = [], {}
    for n, row in selected:
        original = row.get('source')
        if not isinstance(original, str) or not original.strip():
            raise ValueError(f'Empty source for entry {n}.')
        if hashlib.sha256(original.encode('utf-8')).hexdigest() != row.get('source_sha256'):
            raise ValueError(f'Source hash mismatch for entry {n}; prepare a fresh snapshot.')
        item = {'n': n, 'page': row.get('page'), 'source': original}
        for key in ('speaker', 'context', 'target'):
            if row.get(key):
                item[key] = row[key]
        confidence = row.get('confidence')
        if isinstance(confidence, (int, float)) and confidence < 80:
            item['confidence'] = confidence
        items.append(item)
        mapping[str(n)] = row
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    state = {'schema': 'chipdf-compact-batch/1', 'source_path': str(source_path),
             'source_file_sha256': digest(source_path), 'project_id': source['project_id'],
             'entries': mapping}
    write_new(directory / 'batch.json', state)
    write_new(directory / 'context.json', {key: source[key] for key in ('glossary', 'translation_memory') if key in source})
    view = {'batch': str(directory), 'count': len(items),
            'remaining': max(0, len(eligible)-args.offset-len(items)), 'items': items}
    write_new(directory / 'view.json', view)
    return view


def load_batch(path):
    state = read(Path(path) / 'batch.json')
    if state.get('schema') != 'chipdf-compact-batch/1':
        raise ValueError('Unsupported batch schema.')
    if digest(state['source_path']) != state['source_file_sha256']:
        raise ValueError('Source snapshot changed; pack a fresh batch before merging.')
    return state


def validate_layout(layout):
    if not isinstance(layout, dict) or set(layout) - LAYOUT_FIELDS:
        raise ValueError('Unsupported layout fields.')
    if 'align' in layout and layout['align'] not in ('left', 'center', 'right'):
        raise ValueError('Invalid align.')
    if 'writing_mode' in layout and layout['writing_mode'] not in ('horizontal', 'vertical-rl'):
        raise ValueError('Invalid writing_mode.')
    if 'vertical_align' in layout and layout['vertical_align'] not in ('top', 'center', 'bottom'):
        raise ValueError('Invalid vertical_align.')
    if 'font_family' in layout and (not isinstance(layout['font_family'], str) or not layout['font_family'].strip()):
        raise ValueError('font_family must be nonempty.')
    size = layout.get('font_size')
    if size is not None and (type(size) not in (int, float) or not math.isfinite(size) or not 9 <= size <= 300):
        raise ValueError('font_size must be 9..300.')
    if 'rect' in layout:
        rect = layout['rect']
        if (not isinstance(rect, list) or len(rect) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in rect)
                or min(rect[2:]) < 24):
            raise ValueError('rect must be [x,y,width,height] with width/height >=24.')


def merge(args):
    state = load_batch(args.batch)
    answers = read(args.answers)
    rows = answers.get('entries') if isinstance(answers, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError('Supply a nonempty answers entries array.')
    defaults = read(args.defaults) if args.defaults else {}
    validate_layout(defaults)
    merged, seen, symbol_changes = [], set(), []
    for row in rows:
        if not isinstance(row, dict) or set(row) - {'n', 'target', 'layout', 'role', 'corrected_source'}:
            raise ValueError('Unsupported answer fields.')
        n = row.get('n')
        if type(n) is not int or str(n) not in state['entries'] or n in seen:
            raise ValueError(f'Unknown or duplicate answer number: {n}')
        seen.add(n)
        original = state['entries'][str(n)]
        target = row.get('target')
        if not isinstance(target, str) or not target.strip() or len(target) > 120000:
            raise ValueError(f'Empty or oversized target: {n}')
        corrected = row.get('corrected_source')
        if corrected is not None and (not isinstance(corrected, str) or not corrected.strip() or len(corrected) > 30000):
            raise ValueError(f'Invalid corrected_source: {n}')
        source = corrected if corrected is not None else original['source']
        if [c for c in source if c in SYMBOLS] != [c for c in target if c in SYMBOLS]:
            symbol_changes.append(n)
        layout = deepcopy(defaults)
        overrides = row.get('layout', {})
        validate_layout(overrides)
        layout.update(overrides)
        role = row.get('role', 'body')
        if role not in LEFT_ROLES | OTHER_ROLES:
            raise ValueError(f'Invalid role for {n}.')
        vertical = layout.get('writing_mode') == 'vertical-rl'
        if role == 'vertical' and not vertical:
            raise ValueError(f'Vertical role needs writing_mode vertical-rl: {n}')
        if not vertical and role in LEFT_ROLES:
            if layout.get('align', 'left') != 'left':
                raise ValueError(f'Body/dialogue must be left-aligned: {n}')
            layout['align'] = 'left'
        item = {'id': original['id'], 'source_sha256': original['source_sha256'],
                'target': target, 'layout': layout}
        if corrected is not None:
            item['corrected_source'] = corrected
        merged.append(item)
    if symbol_changes and not args.reviewed_symbol_changes:
        raise ValueError(f'Source symbols changed in entries {symbol_changes}. Check original/OCR; do not normalize symbols.')
    output = args.output.resolve()
    write_new(output, {'schema': 'chipdf-ja-ko/1', 'project_id': state['project_id'], 'entries': merged})
    return {'translations': str(output), 'merged': len(merged),
            'pending': len(state['entries'])-len(merged), 'reviewed_symbol_changes': symbol_changes}


def summary(data, limit=10):
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object report.')
    keys = ('project', 'pdf', 'preview', 'applied', 'text_mode', 'pdf_bytes', 'size_ratio',
            'removed_source_text', 'raster_pages', 'image_text_pages', 'warning', 'error')
    result = {key: data[key] for key in keys if key in data}
    report = data.get('report', data)
    if not isinstance(report, dict):
        raise ValueError('Expected a report object.')
    for key in ('blocking_count', 'page_count', 'pages'):
        if key in report and not isinstance(report[key], (list, dict)):
            result[key] = report[key]
    issues = report.get('issues', [])
    if not isinstance(issues, list):
        raise ValueError('Expected an issues array.')
    if issues:
        result['issues_count'] = len(issues)
        result['issues'] = [{key: item[key] for key in ('page', 'id', 'code', 'message', 'blocking') if key in item}
                            for item in issues[:limit]]
        if len(issues) > limit:
            result['issues_omitted'] = len(issues)-limit
    raster, image_text = data.get('raster_pages', []), data.get('image_text_pages', [])
    ratio = data.get('size_ratio', 0)
    result['needs_review'] = bool(report.get('blocking_count') or issues or raster or image_text
                                  or data.get('warning') or data.get('error')
                                  or isinstance(ratio, (int, float)) and ratio > 3)
    return result


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('pack', help='Show a bounded batch while keeping full IDs/hashes on disk.')
    p.add_argument('sources', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--pages')
    p.add_argument('--offset', type=int, default=0)
    p.add_argument('--limit', type=int, default=40)
    p.add_argument('--include-translated', action='store_true')
    p = commands.add_parser('detail', help='Read only one entry, including its crop and coordinates.')
    p.add_argument('batch', type=Path)
    p.add_argument('--n', type=int, required=True)
    p = commands.add_parser('merge', help='Restore IDs/hashes and check symbols and alignment.')
    p.add_argument('batch', type=Path)
    p.add_argument('answers', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--defaults', type=Path)
    p.add_argument('--reviewed-symbol-changes', action='store_true')
    p = commands.add_parser('summary', help='Show export/layout issues without dumping full reports.')
    p.add_argument('report', type=Path)
    p.add_argument('--limit', type=int, default=10)
    args = parser.parse_args(argv)
    try:
        if args.command == 'pack':
            result = pack(args)
        elif args.command == 'merge':
            result = merge(args)
        elif args.command == 'detail':
            state = load_batch(args.batch)
            if str(args.n) not in state['entries']:
                raise ValueError('Unknown batch entry number.')
            result = state['entries'][str(args.n)]
        else:
            if not 1 <= args.limit <= 100:
                raise ValueError('Use --limit 1..100.')
            result = {'report_file': str(args.report.resolve()), **summary(read(args.report), args.limit)}
        emit(result)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        emit({'error': str(exc)})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
