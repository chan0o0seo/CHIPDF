"""Compact batches preserve engine metadata, user symbols, and partial work."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/chipdf-ja-ko/scripts/batch_tools.py'
spec = importlib.util.spec_from_file_location('batch_tools', SCRIPT)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class BatchToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'qa', prefix='compact-')
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.sources = self.work / 'sources.json'
        self.entries = []
        for n, (source, target) in enumerate([('「待って！」', ''), ('登場人物', ''), ('確認済み', '확인 완료')], 1):
            self.entries.append({'id': f'long-unique-id-{n}', 'page': n,
                                 'source': source, 'source_sha256': hashlib.sha256(source.encode()).hexdigest(),
                                 'speaker': 'speaker' if n == 1 else '', 'context': 'scene one',
                                 'source_rect': [10, 20, 300, 80], 'target': target,
                                 'crop': str(self.work / f'crop-{n}.png')})
        self.save(self.sources, {'schema': 'chipdf-ja-ko/1', 'project_id': 'project-uuid',
                                 'entries': self.entries, 'glossary': ['approved-term']})

    def save(self, path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), 'utf-8')

    def run_cli(self, *args, ok=True):
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = helper.main(list(map(str, args)))
        result = json.loads(stream.getvalue())
        self.assertEqual(code, 0 if ok else 1, result)
        return result

    def pack(self, *args):
        return self.run_cli('pack', self.sources, '--output', self.work / 'batch', *args)

    def merge(self, entries, *args, ok=True):
        self.save(self.work / 'answers.json', {'entries': entries})
        return self.run_cli('merge', self.work / 'batch', self.work / 'answers.json',
                            '--output', self.work / 'translations.json', *args, ok=ok)

    def test_pack_omits_metadata_and_existing_targets_but_preserves_context(self):
        view = self.pack('--limit', 1)
        self.assertEqual((view['count'], view['remaining']), (1, 1))
        self.assertEqual(view['items'][0]['source'], '「待って！」')
        self.assertEqual(view['items'][0]['speaker'], 'speaker')
        self.assertNotIn('source_sha256', view['items'][0])
        self.assertNotIn('crop', view['items'][0])
        detail = self.run_cli('detail', self.work / 'batch', '--n', 1)
        self.assertEqual(detail, self.entries[0])
        context = helper.read(self.work / 'batch/context.json')
        self.assertEqual(context['glossary'], ['approved-term'])

    def test_pages_offset_and_explicit_revision_selection(self):
        view = self.pack('--pages', '1-3', '--include-translated', '--offset', 2)
        self.assertEqual(view['count'], 1)
        self.assertEqual(view['items'][0]['target'], '확인 완료')

    def test_partial_merge_preserves_hashes_defaults_and_title_alignment(self):
        self.pack()
        defaults = self.work / 'defaults.json'
        self.save(defaults, {'font_family': '맑은 고딕', 'font_size': 18})
        result = self.merge([{'n': 2, 'target': '등장인물', 'role': 'title', 'layout': {'align': 'center'}}],
                            '--defaults', defaults)
        self.assertEqual((result['merged'], result['pending']), (1, 1))
        data = helper.read(self.work / 'translations.json')
        self.assertEqual(data['project_id'], 'project-uuid')
        row = data['entries'][0]
        self.assertEqual(row['id'], self.entries[1]['id'])
        self.assertEqual(row['source_sha256'], self.entries[1]['source_sha256'])
        self.assertEqual(row['layout'], {'font_family': '맑은 고딕', 'font_size': 18, 'align': 'center'})
        self.assertNotIn('role', row)

    def test_dialogue_symbols_are_kept_and_all_lines_are_left_aligned(self):
        self.pack()
        self.merge([{'n': 1, 'target': '「잠깐,\n기다려！」', 'role': 'dialogue'}])
        row = helper.read(self.work / 'translations.json')['entries'][0]
        self.assertEqual(row['target'], '「잠깐,\n기다려！」')
        self.assertEqual(row['layout']['align'], 'left')

    def test_symbol_normalization_is_rejected_without_creating_output(self):
        self.pack()
        result = self.merge([{'n': 1, 'target': '"기다려!"', 'role': 'dialogue'}], ok=False)
        self.assertIn('symbols changed', result['error'])
        self.assertFalse((self.work / 'translations.json').exists())

    def test_centered_dialogue_is_rejected(self):
        self.pack()
        result = self.merge([{'n': 1, 'target': '「기다려！」', 'role': 'dialogue',
                              'layout': {'align': 'center'}}], ok=False)
        self.assertIn('left-aligned', result['error'])

    def test_corrected_ocr_keeps_original_hash(self):
        self.pack()
        self.merge([{'n': 1, 'corrected_source': '『待って！』', 'target': '『기다려！』'}])
        row = helper.read(self.work / 'translations.json')['entries'][0]
        self.assertEqual(row['source_sha256'], self.entries[0]['source_sha256'])
        self.assertEqual(row['corrected_source'], '『待って！』')

    def test_stale_source_and_duplicate_answers_are_rejected(self):
        self.pack()
        result = self.merge([{'n': 1, 'target': '「기다려！」'}, {'n': 1, 'target': '「기다려！」'}], ok=False)
        self.assertIn('duplicate', result['error'])
        self.sources.write_text(self.sources.read_text('utf-8') + '\n', 'utf-8')
        result = self.merge([{'n': 1, 'target': '「기다려！」'}], ok=False)
        self.assertIn('snapshot changed', result['error'])

    def test_output_is_not_overwritten(self):
        self.pack()
        output = self.work / 'translations.json'
        output.write_text('existing result', 'utf-8')
        self.merge([{'n': 1, 'target': '「기다려！」'}], ok=False)
        self.assertEqual(output.read_text('utf-8'), 'existing result')

    def test_invalid_layout_and_missing_pages_are_rejected(self):
        self.pack()
        result = self.merge([{'n': 1, 'target': '「기다려！」', 'layout': {'offset_x': 5}}], ok=False)
        self.assertIn('Unsupported layout', result['error'])
        self.run_cli('pack', self.sources, '--pages', '4', '--output', self.work / 'invalid', ok=False)
        self.assertFalse((self.work / 'invalid').exists())

    def test_export_summary_preserves_warnings_and_omitted_issue_count(self):
        report = {'pdf': 'result.pdf', 'pdf_bytes': 100000, 'size_ratio': 4,
                  'raster_pages': [2], 'image_text_pages': [3],
                  'report': {'blocking_count': 12, 'pages': [1, 2, 3],
                             'issues': [{'page': n, 'code': 'missing', 'message': 'Check original',
                                         'blocking': True, 'private_extra': 'unneeded'} for n in range(12)]}}
        result = helper.summary(report, 2)
        self.assertTrue(result['needs_review'])
        self.assertEqual(result['issues_omitted'], 10)
        self.assertEqual(result['raster_pages'], [2])
        self.assertNotIn('private_extra', result['issues'][0])
        self.assertFalse(helper.summary({'blocking_count': 0, 'issues': []})['needs_review'])

    def test_cli_runs_without_engine_dependencies(self):
        result = subprocess.run([sys.executable, str(SCRIPT), 'pack', str(self.sources),
                                 '--output', str(self.work / 'batch'), '--limit', '1'],
                                capture_output=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['items'][0]['source'], '「待って！」')


if __name__ == '__main__':
    unittest.main()
