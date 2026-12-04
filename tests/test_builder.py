import copy
import importlib.util
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = load('independent_history', 'history.py')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = self.h.DB_FILE
        self.h.DB_FILE = Path(self.temp.name) / 'history.sqlite3'
        self.original = self.h.FILE
        self.original_template = self.h.TEMPLATE_FILE
        self.h.FILE = Path(self.temp.name) / 'history.json'
        self.h.TEMPLATE_FILE = Path(self.temp.name) / 'template.json'
        template = ROOT / 'data' / 'prompt_history_template.json'
        self.h.TEMPLATE_FILE.write_text(template.read_text(encoding='utf-8'), encoding='utf-8')

    def tearDown(self):
        self.h.DB_FILE = self.original_db
        self.h.FILE = self.original
        self.h.TEMPLATE_FILE = self.original_template
        self.temp.cleanup()

    def test_missing_history_uses_template_then_saved_history(self):
        self.h.TEMPLATE_FILE.write_text(
            '{"version": 2, "history": {"subject": [{"text": "Default", "photo_ids": []}]}}',
            encoding='utf-8')
        self.assertEqual(self.h.read_history()['subject'], ['Default'])
        self.assertTrue(self.h.DB_FILE.exists())
        self.assertFalse(self.h.FILE.exists())
        self.h.add_entries({'subject': 'Saved'})
        self.assertEqual(self.h.read_history()['subject'], ['Saved', 'Default'])
        self.h.TEMPLATE_FILE.write_text('{"version": 2, "history": {}}', encoding='utf-8')
        self.assertEqual(self.h.read_history()['subject'], ['Saved', 'Default'])

    def test_add_deduplicate_delete(self):
        self.h.add_entries({'subject': 'A', 'appearance': 'White shirt'})
        self.h.add_entries({'subject': 'B'})
        self.h.add_entries({'subject': 'A'})
        self.assertEqual(self.h.read_history()['subject'], ['A', 'B'])
        self.assertEqual(self.h.read_history()['appearance'], ['White shirt'])
        self.h.delete_entry('subject', 'A')
        self.assertEqual(self.h.read_history()['subject'], ['B'])
        self.h.clear_field('subject')
        self.assertEqual(self.h.read_history()['subject'], [])

    def test_edit_history_preserves_photo_ids_order_and_other_fields(self):
        self.h.add_entries({'subject': 'Shared', 'pose': 'Shared'}, photo_id='one')
        self.h.add_entries({'subject': 'Later'}, photo_id='two')
        self.h.add_entries({'subject': 'Shared'}, photo_id='three')
        before = self.h.read_history()['subject']
        self.h.update_entry('subject', 'Shared', 'Edited')
        self.assertEqual(self.h.read_history()['subject'],
                         ['Edited' if value == 'Shared' else value for value in before])
        self.assertEqual(self.h.read_photo_id('one'),
                         {'subject': 'Edited', 'pose': 'Shared'})
        self.assertEqual(self.h.read_photo_id('three'), {'subject': 'Edited'})
        self.assertEqual(self.h.read_history()['pose'], ['Shared'])
        with self.assertRaises(ValueError):
            self.h.update_entry('subject', 'Edited', 'Later')
        self.assertEqual(self.h.read_photo_id('one')['subject'], 'Edited')

    def test_invalid_and_unicode(self):
        self.h.add_entries({'environment': '東京・夕暮れ'})
        self.assertEqual(self.h.read_history()['environment'], ['東京・夕暮れ'])
        with self.assertRaises(ValueError):
            self.h.add_entries({'unknown': 'x'})

    def test_blank_ignored(self):
        self.h.add_entries({'subject': '  '})
        self.assertEqual(self.h.read_history()['subject'], [])

    def test_split_fields_have_independent_history(self):
        self.h.add_entries({
            'appearance': 'White shirt', 'hair_makeup': 'Short hair',
            'pose': 'Standing', 'expression': 'Smiling',
        })
        history = self.h.read_history()
        self.assertEqual(history['appearance'], ['White shirt'])
        self.assertEqual(history['hair_makeup'], ['Short hair'])
        self.assertEqual(history['pose'], ['Standing'])
        self.assertEqual(history['expression'], ['Smiling'])

    def test_existing_history_loads_with_new_fields(self):
        self.h.FILE.write_text('{"version": 1, "history": {"appearance": ["Old look"], "pose": ["Old pose"]}}', encoding='utf-8')
        history = self.h.read_history()
        self.assertEqual(history['appearance'], ['Old look'])
        self.assertEqual(history['pose'], ['Old pose'])
        self.assertEqual(history['hair_makeup'], [])
        self.assertEqual(history['expression'], [])

    def test_photo_id_reuses_text_and_restores_only_enabled_fields(self):
        self.h.add_entries({'subject': 'A', 'lighting': 'soft'}, photo_id='A-1',
                           enabled={'subject': True, 'lighting': False})
        self.h.add_entries({'subject': 'A', 'lighting': 'hard'}, photo_id='B-2')
        self.assertEqual(self.h.read_photo_ids()['A-1'], {'subject': 'A'})
        self.assertEqual(self.h.read_photo_ids()['B-2'],
                         {'subject': 'A', 'lighting': 'hard'})
        saved = json.dumps(self.h.export_data())
        self.assertIn('"photo_ids": [', saved)
        self.assertIn('"A-1"', saved)
        self.assertIn('"B-2"', saved)

    def test_resaving_id_moves_association_and_deletion_updates_index(self):
        self.h.add_entries({'subject': 'Old', 'pose': 'Standing'}, photo_id='photo:1')
        with self.assertRaises(self.h.PhotoIdConflict) as raised:
            self.h.add_entries({'subject': 'New'}, photo_id='photo:1')
        self.assertEqual(raised.exception.fields, ['subject'])
        self.assertEqual(self.h.read_photo_ids()['photo:1'],
                         {'subject': 'Old', 'pose': 'Standing'})
        self.h.add_entries({'subject': 'New'}, photo_id='photo:1', overwrite=True)
        self.assertEqual(self.h.read_photo_ids()['photo:1'], {'subject': 'New'})
        self.h.delete_entry('subject', 'New')
        self.assertNotIn('photo:1', self.h.read_photo_ids())

    def test_same_text_and_new_field_do_not_require_confirmation(self):
        self.h.add_entries({'subject': 'Same'}, photo_id='shared')
        self.h.add_entries({'subject': 'Same', 'pose': 'Standing'}, photo_id='shared')
        self.assertEqual(self.h.read_photo_ids()['shared'],
                         {'subject': 'Same', 'pose': 'Standing'})

    def test_conflicts_report_all_changed_enabled_fields(self):
        self.h.add_entries({'subject': 'Old', 'pose': 'Old pose', 'lighting': 'Soft'},
                           photo_id='shared')
        with self.assertRaises(self.h.PhotoIdConflict) as raised:
            self.h.add_entries({'subject': 'New', 'pose': 'New pose', 'lighting': 'Hard'},
                               photo_id='shared', enabled={'lighting': False})
        self.assertEqual(raised.exception.fields, ['subject', 'pose'])
        self.assertEqual(self.h.read_photo_ids()['shared']['lighting'], 'Soft')

    def test_rename_photo_id_updates_all_fields_without_changing_text(self):
        self.h.add_entries({'subject': 'Same', 'pose': 'Standing'}, photo_id='old')
        self.h.add_entries({'subject': 'Same'}, photo_id='other')
        original_history = self.h.read_history()
        result = self.h.rename_photo_id('old', 'new-1')
        self.assertEqual(result['history'], original_history)
        self.assertNotIn('old', result['photo_ids'])
        self.assertEqual(result['photo_ids']['new-1'],
                         {'subject': 'Same', 'pose': 'Standing'})
        self.assertEqual(result['photo_ids']['other'], {'subject': 'Same'})
        self.assertEqual(self.h.read_photo_ids(), result['photo_ids'])

    def test_rename_rejects_empty_duplicate_and_invalid_ids(self):
        self.h.add_entries({'subject': 'A'}, photo_id='old')
        self.h.add_entries({'pose': 'B'}, photo_id='taken')
        for new_id in ('', 'taken', 'bad id', 'old', 'a' * 33):
            with self.subTest(new_id=new_id), self.assertRaises(ValueError):
                self.h.rename_photo_id('old', new_id)
        with self.assertRaises(ValueError):
            self.h.rename_photo_id('missing', 'new')
        self.assertEqual(set(self.h.read_photo_ids()), {'old', 'taken'})

    def test_delete_photo_id_preserves_history_and_other_ids(self):
        self.h.add_entries({'subject': 'A', 'pose': 'Standing'}, photo_id='delete-me')
        self.h.add_entries({'subject': 'A'}, photo_id='keep-me')
        original_history = self.h.read_history()
        result = self.h.delete_photo_id('delete-me')
        self.assertEqual(result['history'], original_history)
        self.assertEqual(result['photo_ids'], {'keep-me': {'subject': 'A'}})
        self.assertNotIn('delete-me', json.dumps(self.h.export_data()))
        with self.assertRaises(ValueError):
            self.h.delete_photo_id('delete-me')

    def test_all_entries_are_retained(self):
        self.h.add_entries({'subject': 'Pinned'}, photo_id='pin')
        self.h.add_entries({'subject': 'One'})
        self.h.add_entries({'subject': 'Two'})
        self.assertEqual(self.h.read_history()['subject'], ['Two', 'One', 'Pinned'])
        self.assertEqual(self.h.read_photo_ids()['pin'], {'subject': 'Pinned'})

    def test_auto_id_and_validation(self):
        result = self.h.add_entries({'subject': 'A'}, photo_id='')
        self.assertRegex(result['saved_photo_id'], r'^\d{12}$')
        for photo_id in ('a b', '日本語', 'a' * 33, 'bad&'):
            with self.subTest(photo_id=photo_id), self.assertRaises(ValueError):
                self.h.add_entries({'subject': 'B'}, photo_id=photo_id)
        self.assertEqual(self.h.read_history()['subject'], ['A'])
        self.h.add_entries({'subject': 'B'}, photo_id='a' * 32)
        self.assertEqual(self.h.read_photo_id('a' * 32), {'subject': 'B'})
        self.h.rename_photo_id('a' * 32, 'b' * 32)
        self.assertEqual(self.h.read_photo_id('b' * 32), {'subject': 'B'})
        self.h.add_entries({'subject': 'Parenthesized'}, photo_id='photo(1)')
        self.assertEqual(self.h.read_photo_id('photo(1)'), {'subject': 'Parenthesized'})
        with self.assertRaises(ValueError):
            self.h.add_entries({'subject': 'C'}, photo_id='unused', enabled={'subject': False})
        self.assertNotIn('C', self.h.read_history()['subject'])

    def test_export_import_round_trip_preserves_history_and_photo_ids(self):
        self.h.add_entries({'subject': '東京', 'lighting': 'Soft'}, photo_id='photo-1')
        self.h.add_entries({'subject': 'Another'}, photo_id='photo-2')
        backup = json.loads(json.dumps(self.h.export_data(), ensure_ascii=False))
        self.assertEqual(backup['version'], 2)
        self.assertEqual(backup['history']['subject'][1]['photo_ids'], ['photo-1'])
        self.h.clear_field('subject')
        self.h.clear_field('lighting')
        self.assertNotIn('photo-1', self.h.read_photo_ids())
        restored = self.h.import_data(backup)
        self.assertEqual(restored['photo_ids']['photo-1'],
                         {'subject': '東京', 'lighting': 'Soft'})
        self.assertEqual(self.h.export_data(), backup)

    def test_invalid_import_does_not_replace_existing_history(self):
        self.h.add_entries({'subject': 'Keep'}, photo_id='keep')
        before = self.h.export_data()
        good = self.h.export_data()
        bad_cases = [
            None,
            {'version': 1, 'history': good['history']},
            {'version': 2, 'history': {}},
        ]
        duplicate_text = copy.deepcopy(good)
        duplicate_text['history']['subject'].append(copy.deepcopy(
            duplicate_text['history']['subject'][0]))
        bad_cases.append(duplicate_text)
        duplicate_id = copy.deepcopy(good)
        duplicate_id['history']['subject'].append(
            {'text': 'Other', 'photo_ids': ['keep']})
        bad_cases.append(duplicate_id)
        bad_id = copy.deepcopy(good)
        bad_id['history']['subject'][0]['photo_ids'] = ['bad id']
        bad_cases.append(bad_id)
        for bad in bad_cases:
            with self.subTest(data=bad), self.assertRaises(ValueError):
                self.h.import_data(bad)
            self.assertEqual(self.h.export_data(), before)


    def test_migration_preserves_v2_order_ids_and_original(self):
        data = self.h._empty()
        data['history']['subject'] = [
            {'text': '東京', 'photo_ids': ['z-last', 'a-first']},
            {'text': 'Older', 'photo_ids': ['old']},
        ]
        data['history']['lighting'] = [{'text': '東京', 'photo_ids': ['z-last']}]
        source = json.dumps(data, ensure_ascii=False)
        self.h.FILE.write_text(source, encoding='utf-8')
        self.assertEqual(self.h.export_data(), data)
        self.assertEqual(self.h.FILE.read_text(encoding='utf-8'), source)
        self.h.add_entries({'subject': 'New'}, return_state=False)
        self.h.FILE.write_text('invalid now; must not be reimported', encoding='utf-8')
        self.assertEqual(self.h.read_history()['subject'], ['New', '東京', 'Older'])
        with sqlite3.connect(self.h.DB_FILE) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM texts WHERE text = ?', ('東京',)).fetchone()[0], 1)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_failed_migration_is_rolled_back_and_can_be_retried(self):
        source = '{bad JSON'
        self.h.FILE.write_text(source, encoding='utf-8')
        with self.assertRaises(RuntimeError):
            self.h.migrate()
        self.assertEqual(self.h.FILE.read_text(encoding='utf-8'), source)
        with sqlite3.connect(self.h.DB_FILE) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [])
        self.h.FILE.write_text('{"version": 1, "history": {"subject": ["Recovered"]}}', encoding='utf-8')
        self.assertEqual(self.h.read_history()['subject'], ['Recovered'])

    def test_migration_rejects_invalid_associations_without_losing_source(self):
        data = self.h._empty()
        data['history']['subject'] = [{'text': 'A', 'photo_ids': ['same']},
                                      {'text': 'B', 'photo_ids': ['same']}]
        source = json.dumps(data)
        self.h.FILE.write_text(source, encoding='utf-8')
        with self.assertRaises(ValueError):
            self.h.migrate()
        self.assertEqual(self.h.FILE.read_text(encoding='utf-8'), source)

    def test_cli_migration_is_idempotent(self):
        self.h.FILE.write_text('{"version": 1, "history": {"subject": ["Imported"]}}', encoding='utf-8')
        command = [sys.executable, str(ROOT / 'migrate_history.py'), '--source', str(self.h.FILE),
                   '--database', str(self.h.DB_FILE)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.h.add_entries({'subject': 'Keep'}, return_state=False)
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.h.read_history()['subject'], ['Keep', 'Imported'])

    def test_large_history_pagination_and_indexed_lookup(self):
        data = self.h._empty()
        data['history']['subject'] = [
            {'text': f'Entry {i}', 'photo_ids': [f'photo-{i}'] if i % 10 == 0 else []}
            for i in range(5000)
        ]
        self.h.import_data(data)
        collected = []
        cursor = None
        while True:
            page = self.h.read_history_page('subject', cursor, page_size=127)
            self.assertLessEqual(len(page['items']), 127)
            self.assertEqual(page['has_photo_id'], [int(text.split()[1]) % 10 == 0 for text in page['items']])
            collected.extend(page['items'])
            cursor = page['next_cursor']
            if cursor is None:
                break
        self.assertEqual(collected, [f'Entry {i}' for i in range(5000)])
        self.assertEqual(self.h.read_photo_id('photo-4990'), {'subject': 'Entry 4990'})
        self.assertIsNone(self.h.read_photo_id('missing'))
        self.assertEqual(len(self.h.list_photo_ids()), 500)
        with sqlite3.connect(self.h.DB_FILE) as conn:
            plan = str(conn.execute('EXPLAIN QUERY PLAN SELECT t.text, h.position FROM history h '
                'JOIN texts t ON t.id = h.text_id WHERE h.field = ? AND h.position < ? '
                'ORDER BY h.position DESC, h.text_id LIMIT ?', ('subject', 2500, 101)).fetchall())
            self.assertIn('history_recent', plan)
            self.assertNotIn('TEMP B-TREE', plan)
        with patch.object(self.h, '_state', side_effect=AssertionError('Autosave loaded full state')):
            self.h.add_entries({'subject': 'Autosaved'}, return_state=False)
        self.assertEqual(len(self.h.read_history()['subject']), 5001)

    def test_history_page_photo_id_status_tracks_field_and_deletion(self):
        data = self.h._empty()
        data['history']['subject'] = [
            {'text': 'Assigned', 'photo_ids': ['one', 'two']},
            {'text': 'Shared', 'photo_ids': []},
        ]
        data['history']['pose'] = [{'text': 'Shared', 'photo_ids': ['one']}]
        self.h.import_data(data)
        page = self.h.read_history_page('subject')
        self.assertEqual(page['items'], ['Assigned', 'Shared'])
        self.assertEqual(page['has_photo_id'], [True, False])
        self.assertEqual(self.h.read_history_page('pose')['has_photo_id'], [True])
        self.h.delete_photo_id('one')
        self.assertEqual(self.h.read_history_page('subject')['has_photo_id'], [True, False])
        self.assertEqual(self.h.read_history_page('pose')['has_photo_id'], [False])
        self.h.delete_photo_id('two')
        self.assertEqual(self.h.read_history_page('subject')['has_photo_id'], [False, False])

    def test_cascade_and_shared_text_cleanup(self):
        self.h.add_entries({'subject': 'Shared', 'pose': 'Shared'}, photo_id='one')
        self.h.delete_entry('subject', 'Shared')
        self.assertEqual(self.h.read_photo_id('one'), {'pose': 'Shared'})
        with sqlite3.connect(self.h.DB_FILE) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM texts').fetchone()[0], 1)
        self.h.clear_field('pose')
        with sqlite3.connect(self.h.DB_FILE) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM texts').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT count(*) FROM photo_fields').fetchone()[0], 0)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_concurrent_writes_do_not_lose_entries(self):
        def save(i):
            self.h.add_entries({'subject': f'Entry {i}'}, photo_id=f'id-{i}', return_state=False)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(save, range(40)))
        self.assertEqual(set(self.h.read_history()['subject']), {f'Entry {i}' for i in range(40)})
        self.assertEqual(len(self.h.read_photo_ids()), 40)
        with sqlite3.connect(self.h.DB_FILE) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_import_failure_rolls_back_entire_database(self):
        self.h.add_entries({'subject': 'Keep'}, photo_id='keep')
        before = self.h.export_data()
        with patch.object(self.h, '_insert_backup', side_effect=RuntimeError('Interrupted')):
            with self.assertRaises(RuntimeError):
                self.h.import_data(self.h._empty())
        self.assertEqual(self.h.export_data(), before)


class TestImageToTextSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import types
        package = types.ModuleType('test_image_to_text')
        package.__path__ = [str(ROOT)]
        history = load('image_to_text_history', 'history.py')
        cls.history = history
        with patch.dict(sys.modules, {'test_image_to_text': package,
                                      'test_image_to_text.history': history}):
            spec = importlib.util.spec_from_file_location('test_image_to_text.nodes', ROOT / 'nodes.py')
            cls.nodes = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.nodes)

    def setUp(self):
        self.entries = {field: '' for field in self.nodes.FIELDS}
        self.entries['subject'] = 'A person'
        self.raw = json.dumps(self.entries)

    def test_json_validation_rejects_missing_extra_and_nonstring_fields(self):
        for invalid in ('not json', '{}', json.dumps({**self.entries, 'extra': 'x'}),
                        json.dumps({**self.entries, 'subject': 12})):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.nodes.parse_image_tags(invalid)

    def test_json_validation_explains_empty_and_non_json_model_output(self):
        with self.assertRaisesRegex(ValueError, 'tags_json is empty'):
            self.nodes.parse_image_tags('  \n')
        with self.assertRaisesRegex(ValueError, "generated_text starts with '<think>"):
            self.nodes.parse_image_tags('<think>analysis</think>')

    def test_json_validation_accepts_only_complete_json_fence(self):
        for raw in (f'```json\n{self.raw}\n```', f'```\n{self.raw}\n```',
                    f'  ```JSON\r\n{self.raw}\r\n```  '):
            with self.subTest(raw=raw):
                self.assertEqual(self.nodes.parse_image_tags(raw), self.entries)
        with self.assertRaises(ValueError):
            self.nodes.parse_image_tags(f'```json\n{self.raw}\n```\nextra text')

    def test_json_validation_repairs_only_missing_outer_braces(self):
        body = self.raw[1:-1]
        titled_body = json.dumps({'title': 'Parisian Street Portrait', **self.entries})[1:-1]
        for raw in (body, body + '}', '{' + body, titled_body + '}'):
            with self.subTest(raw=raw):
                self.assertEqual(self.nodes.parse_image_tags(raw), self.entries)
        for raw in (body + ' trailing text', '"title": "incomplete",',
                    body + '}, {"subject": "extra"}', '{' + body[:-10]):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.nodes.parse_image_tags(raw)

    def test_title_is_allowed_and_used_as_photo_id(self):
        raw = json.dumps({'title': 'A Photo Title', **self.entries})
        self.assertEqual(self.nodes.parse_image_tags(raw), self.entries)
        with patch.object(self.nodes, 'list_photo_ids', return_value=[]), patch.object(self.nodes, 'add_entries') as add:
            result = self.nodes.Krea2ImageToTextSave().process(raw, 'Auto')
        self.assertEqual(result['result'][1], 'A_Photo_Title')
        self.assertEqual(result['ui']['image_to_text'][0]['entries'], self.entries)
        self.assertTrue(result['ui']['image_to_text'][0]['title_derived'])
        add.assert_called_once_with(self.entries, photo_id='A_Photo_Title',
                                    overwrite=False, return_state=False)

    def test_title_photo_id_uses_next_free_suffix(self):
        original_db = self.history.DB_FILE
        with tempfile.TemporaryDirectory() as directory:
            self.history.DB_FILE = Path(directory) / 'history.sqlite3'
            try:
                for photo_id in ('Naive_cat', 'Naive_cat(1)', 'Naive_cat(3)'):
                    self.history.add_entries({'subject': photo_id}, photo_id=photo_id)
                raw = json.dumps({'title': 'Naive cat', **self.entries})
                node = self.nodes.Krea2ImageToTextSave()
                manual = node.process(raw, 'Manual')
                self.assertEqual(manual['result'][1], 'Naive_cat(2)')
                self.assertFalse(manual['ui']['image_to_text'][0]['saved'])
                auto = node.process(raw, 'Auto')
                self.assertEqual(auto['result'][1], 'Naive_cat(2)')
                self.assertEqual(self.history.read_photo_id('Naive_cat(2)'), {'subject': 'A person'})
                self.assertEqual(node.process(raw, 'Manual')['result'][1], 'Naive_cat(4)')
                self.assertEqual(node.process(raw, 'Manual', 'explicit')['result'][1], 'explicit')
            finally:
                self.history.DB_FILE = original_db

    def test_title_suffix_stays_within_photo_id_limit(self):
        title = 'a' * 32
        with patch.object(self.nodes, 'list_photo_ids',
                          return_value=[title, 'a' * 29 + '(1)']):
            result = self.nodes.Krea2ImageToTextSave().process(
                json.dumps({'title': title, **self.entries}), 'Manual')
        self.assertEqual(result['result'][1], 'a' * 29 + '(2)')

    def test_external_photo_id_takes_precedence_over_title(self):
        raw = json.dumps({'title': 'Ignored Title', **self.entries})
        result = self.nodes.Krea2ImageToTextSave().process(raw, 'Manual', 'external-1')
        self.assertEqual(result['result'][1], 'external-1')
        with self.assertRaisesRegex(ValueError, 'Photo ID'):
            self.nodes.Krea2ImageToTextSave().process(raw, 'Manual', 'invalid & id')

    def test_title_photo_id_normalizes_model_output(self):
        raw = json.dumps({'title': 'Invalid & Title', **self.entries})
        result = self.nodes.Krea2ImageToTextSave().process(raw)
        self.assertEqual(result['result'][1], 'Invalid_Title')
        long_title = json.dumps({'title': 'A very long photographic title', **self.entries})
        result = self.nodes.Krea2ImageToTextSave().process(long_title)
        self.assertEqual(result['result'][1], 'A_very_long_photographic_title')
        fullwidth_title = json.dumps({'title': 'Ｐｏｒｔｒａｉｔ', **self.entries})
        result = self.nodes.Krea2ImageToTextSave().process(fullwidth_title)
        self.assertEqual(result['result'][1], 'Portrait')
        result = self.nodes.Krea2ImageToTextSave().process(raw, 'Manual', 'external-1')
        self.assertEqual(result['result'][1], 'external-1')
        with patch.object(self.nodes, 'datetime') as clock:
            clock.now.return_value.strftime.return_value = '261202040000'
            for title in ('', '日本語'):
                with self.subTest(title=title):
                    result = self.nodes.Krea2ImageToTextSave().process(
                        json.dumps({'title': title, **self.entries}))
                    self.assertEqual(result['result'][1], '261202040000')
        with self.assertRaisesRegex(ValueError, 'title must be a string'):
            self.nodes.Krea2ImageToTextSave().process(
                json.dumps({'title': None, **self.entries}))

    def test_manual_does_not_save_until_button_action(self):
        with patch.object(self.nodes, 'add_entries') as add:
            result = self.nodes.Krea2ImageToTextSave().process(self.raw, 'Manual', 'source-1')
        add.assert_not_called()
        self.assertEqual(result['result'], ('Subject:\nA person', 'source-1'))
        self.assertFalse(result['ui']['image_to_text'][0]['saved'])

    def test_auto_saves_and_reports_photo_id(self):
        with patch.object(self.nodes, 'add_entries') as add:
            result = self.nodes.Krea2ImageToTextSave().process(self.raw, 'Auto', '', False)
        photo_id = result['result'][1]
        self.assertRegex(photo_id, r'^\d{12}$')
        add.assert_called_once_with(self.entries, photo_id=photo_id,
                                    overwrite=False, return_state=False)
        self.assertTrue(result['ui']['image_to_text'][0]['saved'])

    def test_auto_save_is_readable_by_existing_reference_storage(self):
        original_db = self.history.DB_FILE
        with tempfile.TemporaryDirectory() as directory:
            self.history.DB_FILE = Path(directory) / 'history.sqlite3'
            try:
                result = self.nodes.Krea2ImageToTextSave().process(
                    self.raw, 'Auto', 'image-1')
                self.assertEqual(result['result'][1], 'image-1')
                self.assertEqual(self.history.read_photo_id('image-1'),
                                 {'subject': 'A person'})
            finally:
                self.history.DB_FILE = original_db


class TestCompose(unittest.TestCase):
    def test_headings_blank_and_disabled(self):
        # Avoid importing ComfyUI's server (which isn't needed for node functionality).
        import sys
        import types
        from unittest.mock import patch
        package = types.ModuleType('testphoto')
        package.__path__ = [str(ROOT)]
        with patch.dict(sys.modules, {'testphoto': package, 'testphoto.history': load('history_for_node', 'history.py')}):
            spec = importlib.util.spec_from_file_location('testphoto.nodes', ROOT / 'nodes.py')
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        self.assertEqual(mod.NODE_ID, 'MagichanLab_Krea2PhotoPromptBuilder')
        self.assertEqual(mod.NODE_CLASS_MAPPINGS, {
            mod.NODE_ID: mod.Krea2PhotoPromptBuilder,
            mod.REFERENCE_NODE_ID: mod.Krea2PhotoPromptReference,
            mod.IMAGE_TO_TEXT_NODE_ID: mod.Krea2ImageToTextSave,
        })
        self.assertEqual(mod.NODE_DISPLAY_NAME_MAPPINGS, {
            mod.NODE_ID: 'Krea2 Photo Prompt Builder',
            mod.REFERENCE_NODE_ID: 'Krea2 Photo Prompt Reference',
            mod.IMAGE_TO_TEXT_NODE_ID: 'Krea2 Image to Text Save',
        })
        output = mod.compose_prompt(
            {'subject': ' A woman ', 'appearance': 'black hair', 'lighting': '  '},
            {'subject': True, 'appearance': False})
        self.assertEqual(output, 'Subject:\nA woman')
        output2 = mod.compose_prompt({'subject': 'A woman', 'lighting': 'soft light'},
                                     {'subject': True, 'lighting': True})
        self.assertEqual(output2, 'Subject:\nA woman\n\nLighting:\nsoft light')
        split = mod.compose_prompt({
            'appearance': 'White shirt', 'hair_makeup': 'Short hair',
            'pose': 'Standing', 'expression': 'Smiling',
        }, {})
        self.assertEqual(split, 'Clothing:\nWhite shirt\n\nHair & Makeup:\nShort hair'
                         '\n\nPosing:\nStanding\n\nExpression:\nSmiling')
        inputs = mod.Krea2PhotoPromptBuilder.INPUT_TYPES()['required']
        self.assertNotIn('history_limit', inputs)
        for field in ('appearance', 'hair_makeup', 'pose', 'expression'):
            self.assertIn(field, inputs)
            self.assertNotIn(f'use_{field}', inputs)
        self.assertEqual(mod.Krea2PhotoPromptBuilder.INPUT_TYPES()['hidden'],
                         {'prompt': 'PROMPT', 'unique_id': 'UNIQUE_ID'})
        builder = mod.Krea2PhotoPromptBuilder()
        prompt = {'7': {'inputs': {'subject': ['2', 0], 'lighting': 'Soft light'}}}
        self.assertEqual(builder.build(prompt=prompt, unique_id='7', subject='External text',
                                       lighting='Soft light', auto_save_history=False),
                         ('Lighting:\nSoft light',))
        self.assertEqual(builder.build(prompt={'7': {'inputs': {'subject': 'Local text'}}},
                                       unique_id='7', subject='Local text',
                                       auto_save_history=False), ('Subject:\nLocal text',))
        with patch.object(mod, 'add_entries') as save:
            builder.build(prompt=prompt, unique_id='7', subject='External text',
                          lighting='Soft light')
            self.assertFalse(save.call_args.kwargs['enabled']['subject'])
            self.assertTrue(save.call_args.kwargs['enabled']['lighting'])

    def test_reference_reads_current_combination_without_writing(self):
        import sys
        import types
        from unittest.mock import patch
        history = load('history_for_reference', 'history.py')
        with tempfile.TemporaryDirectory() as directory:
            history.DB_FILE = Path(directory) / 'history.sqlite3'
            history.FILE = Path(directory) / 'history.json'
            history.add_entries({'subject': ' A woman ', 'lighting': 'Soft light',
                                 'pose': 'Unused'}, photo_id='photo-1',
                                enabled={'pose': False})
            package = types.ModuleType('testreference')
            package.__path__ = [str(ROOT)]
            with patch.dict(sys.modules, {'testreference': package,
                                          'testreference.history': history}):
                spec = importlib.util.spec_from_file_location('testreference.nodes', ROOT / 'nodes.py')
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            reference = mod.Krea2PhotoPromptReference()
            self.assertEqual(set(reference.INPUT_TYPES()['required']), {'photo_id'})
            self.assertEqual(reference.INPUT_TYPES()['required']['photo_id'][0],
                             [mod.SELECT_PHOTO_ID, 'photo-1'])
            before = history.export_data()
            self.assertEqual(reference.build('photo-1'),
                             ('Subject:\nA woman\n\nLighting:\nSoft light',))
            self.assertEqual(history.export_data(), before)
            self.assertEqual(set(reference.INPUT_TYPES()['optional']),
                             {'additional_tag', 'additional_prompt'})
            for field, label in mod.HEADINGS.items():
                with self.subTest(tag=label):
                    expected = {'subject': 'A woman', 'lighting': 'Soft light'}
                    expected[field] = '\n'.join(filter(None, [expected.get(field, ''),
                                                              'trigger_one, trigger_two']))
                    self.assertEqual(
                        reference.build('photo-1', label, ' trigger_one, trigger_two '),
                        (mod.compose_prompt(expected, {}),))
            self.assertEqual(reference.build('photo-1', 'Subject', '  '),
                             reference.build('photo-1'))
            self.assertEqual(reference.build('photo-1'),
                             ('Subject:\nA woman\n\nLighting:\nSoft light',))
            self.assertEqual(history.export_data(), before)
            self.assertEqual(reference.IS_CHANGED('photo-1', 'Subject', 'trigger'),
                             reference.IS_CHANGED('photo-1'))
            with self.assertRaisesRegex(ValueError, 'Unknown additional prompt tag'):
                reference.build('photo-1', 'invalid', 'trigger')
            with self.assertRaisesRegex(ValueError, 'Select a Photo ID'):
                reference.build(mod.SELECT_PHOTO_ID)
            with self.assertRaisesRegex(ValueError, 'does not exist'):
                reference.build('missing')
            cache_key = reference.IS_CHANGED('photo-1')
            history.add_entries({'subject': 'Updated'}, photo_id='photo-1', overwrite=True)
            self.assertNotEqual(reference.IS_CHANGED('photo-1'), cache_key)
            self.assertEqual(reference.build('photo-1'), ('Subject:\nUpdated',))


class TestImages(unittest.TestCase):
    @staticmethod
    def image_module():
        import types
        package = types.ModuleType('testimages')
        package.__path__ = [str(ROOT)]
        with patch.dict(sys.modules, {'testimages': package,
                                      'testimages.history': load('history_for_images', 'history.py')}):
            spec = importlib.util.spec_from_file_location('testimages.images', ROOT / 'images.py')
            images = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(images)
        return images

    def test_local_example_lookup_uses_supported_files_only(self):
        images = self.image_module()
        with tempfile.TemporaryDirectory() as directory:
            images.IMAGE_DIR = Path(directory) / 'images'
            self.assertEqual(images.photo_images(), {})
            images.IMAGE_DIR.mkdir()
            (images.IMAGE_DIR / 'photo-1.jpg').write_bytes(b'jpg')
            (images.IMAGE_DIR / 'photo-1.png').write_bytes(b'png')
            (images.IMAGE_DIR / 'photo-2.webp').write_bytes(b'webp')
            (images.IMAGE_DIR / 'invalid name.jpg').write_bytes(b'bad')
            (images.IMAGE_DIR / 'photo-3.svg').write_text('<svg/>')
            (images.IMAGE_DIR / 'linked.jpg').symlink_to(images.IMAGE_DIR / 'photo-1.jpg')
            found = images.photo_images()
            self.assertEqual(set(found), {'photo-1', 'photo-2'})
            self.assertEqual(found['photo-1'].name, 'photo-1.png')

    def test_completed_generation_saves_linked_output_as_thumbnail(self):
        from PIL import Image
        from types import SimpleNamespace
        images = self.image_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'output'
            output.mkdir()
            images.IMAGE_DIR = root / 'images'
            Image.new('RGB', (1200, 600), 'red').save(output / 'generated.webp')
            Image.new('RGB', (1200, 600), 'blue').save(output / 'unrelated.png')
            prompt = {
                '1': {'class_type': 'MagichanLab_Krea2PhotoPromptBuilder',
                      'inputs': {'photo_id': 'saved-1', 'subject': 'Portrait',
                                 'pose': ['9', 0]}},
                '2': {'class_type': 'CLIPTextEncode', 'inputs': {'text': ['1', 0]}},
                '3': {'class_type': 'SaveImage', 'inputs': {'images': ['2', 0]}},
                '4': {'class_type': 'SaveImage', 'inputs': {}},
            }
            history_item = {'prompt': (0, 'prompt-1', prompt), 'outputs': {
                '3': {'images': [{'filename': 'generated.webp', 'subfolder': '', 'type': 'output'}]},
                '4': {'images': [{'filename': 'unrelated.png', 'subfolder': '', 'type': 'output'}]},
            }}
            folder_paths = SimpleNamespace(get_directory_by_type=lambda kind: str(output))
            self.assertEqual(images.save_generated_thumbnails(
                history_item, {'saved-1': {'subject': 'Portrait'}}, folder_paths), ['saved-1'])
            with Image.open(images.IMAGE_DIR / 'saved-1.png') as thumbnail:
                self.assertEqual(thumbnail.size, (256, 128))
                red, green, blue = thumbnail.getpixel((0, 0))
                self.assertGreater(red, 250)
                self.assertLess(green, 5)
                self.assertLess(blue, 5)
            self.assertEqual(list(images.IMAGE_DIR.iterdir()), [images.IMAGE_DIR / 'saved-1.png'])

    def test_changed_prompt_preserves_existing_thumbnail_until_saved_values_match(self):
        from PIL import Image
        from types import SimpleNamespace
        images = self.image_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'output'
            output.mkdir()
            images.IMAGE_DIR = root / 'images'
            images.IMAGE_DIR.mkdir()
            Image.new('RGB', (32, 32), 'red').save(images.IMAGE_DIR / 'saved.png')
            Image.new('RGB', (64, 64), 'blue').save(output / 'generated.png')
            inputs = {'photo_id': 'saved', 'subject': 'Edited portrait',
                      'lighting': ['9', 0]}
            prompt = {'1': {'class_type': 'MagichanLab_Krea2PhotoPromptBuilder',
                            'inputs': inputs},
                      '2': {'class_type': 'SaveImage', 'inputs': {'images': ['1', 0]}}}
            history_item = {'prompt': (0, 'prompt-2', prompt), 'outputs': {
                '2': {'images': [{'filename': 'generated.png', 'subfolder': '', 'type': 'output'}]}}}
            folder_paths = SimpleNamespace(get_directory_by_type=lambda kind: str(output))
            old_bytes = (images.IMAGE_DIR / 'saved.png').read_bytes()
            self.assertEqual(images.save_generated_thumbnails(
                history_item, {'saved': {'subject': 'Original portrait'}}, folder_paths), [])
            self.assertEqual((images.IMAGE_DIR / 'saved.png').read_bytes(), old_bytes)
            self.assertEqual(images.save_generated_thumbnails(
                history_item, {'saved': {'subject': 'Edited portrait'}}, folder_paths), ['saved'])
            with Image.open(images.IMAGE_DIR / 'saved.png') as thumbnail:
                self.assertEqual(thumbnail.getpixel((0, 0)), (0, 0, 255))

    def test_generation_ignores_unsaved_ids_and_escaping_paths(self):
        from types import SimpleNamespace
        images = self.image_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'output'
            output.mkdir()
            images.IMAGE_DIR = root / 'images'
            (root / 'outside.png').write_bytes(b'outside')
            prompt = {'1': {'class_type': 'MagichanLab_Krea2PhotoPromptBuilder',
                            'inputs': {'photo_id': 'saved'}},
                      '2': {'class_type': 'SaveImage', 'inputs': {'images': ['1', 0]}}}
            history_item = {'prompt': (0, 'prompt-2', prompt), 'outputs': {
                '2': {'images': [{'filename': '../outside.png', 'subfolder': '', 'type': 'output'}]}}}
            folder_paths = SimpleNamespace(get_directory_by_type=lambda kind: str(output))
            self.assertEqual(images.save_generated_thumbnails(history_item, {'saved': {}}, folder_paths), [])
            self.assertEqual(images.save_generated_thumbnails(history_item, {}, folder_paths), [])
            self.assertFalse(images.IMAGE_DIR.exists())


if __name__ == '__main__':
    unittest.main()
