"""Regression checks for the four agreed pipeline invariants."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import unicodedata

from clean import FIELDS, LIGHT_FIELDS, HEAVY_FIELDS, REVIEW_FIELDS, InputError, read_review_rows, apply_batch_review, load_config, run, write_csv
from text_rules import MEANING_TERMS, PersonRedactor, Segmenter, early_noise, redact


HERE = Path(__file__).resolve().parent


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = load_config(HERE / 'config.json')

    def source(self, texts):
        path = self.root / 'input.csv'
        rows = []
        for i, text in enumerate(texts):
            rows.append(dict(record_id=str(i), platform='facebook', content_type='comment',
                source_url='https://facebook.com/posts/123', parent_id='123', source_id=str(i),
                published_at='2023-02-01', collected_at='2026-11-22', original_text=text,
                collection_method='manual', permission_basis='public_data', source_type='community', collector_id='TV1'))
        write_csv(path, FIELDS, rows)
        return path

    def test_compact_headers_english_and_complete_details(self):
        source = self.source(['Em muốn học bổng MEXT để du học Nhật.', 'Mình muốn học đại học.'])
        folder = self.root / 'out'
        run([source], self.config, folder, local_review=True)
        for name, fields in [('clean_light.csv', LIGHT_FIELDS), ('clean_heavy.csv', HEAVY_FIELDS),
                             ('can_duyet.csv', REVIEW_FIELDS)]:
            with (folder / name).open(encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(tuple(csv.DictReader(stream).fieldnames), fields)
        self.assertEqual(len(LIGHT_FIELDS), 7)
        self.assertEqual(len(HEAVY_FIELDS), 7)
        self.assertEqual(len(REVIEW_FIELDS), 11)
        for path in folder.rglob('*.csv'):
            with path.open(encoding='utf-8-sig', newline='') as stream:
                fields = csv.DictReader(stream).fieldnames
                self.assertTrue(all(field.isascii() and field.isidentifier() for field in fields), str(path))
                self.assertNotIn('ghi_chu_xu_ly', fields)
                self.assertNotIn('ly_do_loai', fields)
        full = read(folder / 'chi_tiet/da_dat.csv')[0]
        pending = read(folder / 'chi_tiet/review_details.csv')[0]
        self.assertEqual(tuple(full)[:13], FIELDS)
        self.assertEqual(tuple(pending)[:13], FIELDS)
        self.assertIn('processing_notes', full)
        self.assertIn('drop_reason', full)
        self.assertEqual(read(folder / 'clean_light.csv')[0]['record_id'], full['record_id'])
        self.assertEqual(read(folder / 'can_duyet.csv')[0]['record_id'], pending['record_id'])
        self.assertEqual(read_review_rows(folder / 'can_duyet.csv')[0]['run_id'], pending['run_id'])

    def test_compact_review_rejects_missing_details_wrong_run_and_edits(self):
        source = self.source(['Mình muốn học đại học.'])
        folder = self.root / 'first'
        run([source], self.config, folder)
        original = read(folder / 'can_duyet.csv')
        moved = self.root / 'moved.csv'
        write_csv(moved, REVIEW_FIELDS, original)
        with self.assertRaisesRegex(InputError, 'REVIEW_DETAILS_MISSING'):
            read_review_rows(moved)
        for invalid in [original * 2, [original[0] | {'record_id': 'unknown'}],
                        [original[0] | {'cleaned_text': 'changed content'}]]:
            write_csv(folder / 'can_duyet.csv', REVIEW_FIELDS, invalid)
            with self.assertRaisesRegex(InputError, 'MISMATCH_OR_DUPLICATE'):
                read_review_rows(folder / 'can_duyet.csv')
        other_source = self.source(['Mình muốn học đại học ngành kinh tế.'])
        other = self.root / 'other'
        run([other_source], self.config, other)
        write_csv(other / 'can_duyet.csv', REVIEW_FIELDS, original)
        with self.assertRaisesRegex(InputError, 'MISMATCH_OR_DUPLICATE'):
            read_review_rows(other / 'can_duyet.csv')

    def test_readable_review_and_drop_reasons_keep_all_causes(self):
        source = self.source(['Mình muốn học đại học, víe.',
                              'Em muốn xin học bổng MEXT để du học Nhật.',
                              'Em muốn xin học bổng MEXT để du học Nhật.',
                              'Hay quá ạ',
                              'Em muốn làm việc ở Nhật sau khi tốt nghiệp.',
                              'I want to know what they study and how they learn.'])
        rows = read(source)
        rows[4]['published_at'] = '2021-01-01'
        write_csv(source, FIELDS, rows)
        folder = self.root / 'out'
        run([source], self.config, folder)
        pending = read(folder / 'can_duyet.csv')
        self.assertEqual(len(pending), 1)
        reason = pending[0]['review_reason']
        self.assertIn('víe', reason)
        self.assertIn('visa', reason)
        self.assertIn('ngữ cảnh', reason)
        self.assertIn('Nhật', reason)
        self.assertNotIn('TEENCODE_UNCERTAIN', reason)
        self.assertEqual(read_review_rows(folder / 'can_duyet.csv')[0]['review_reason'], reason)
        dropped = read(folder / 'chi_tiet/da_loai.csv')
        self.assertEqual(len(dropped), 4)
        self.assertTrue(all(r['drop_reason'] and r['drop_reason_codes'] for r in dropped))
        by_code = {r['drop_reason_codes']: r['drop_reason'] for r in dropped}
        self.assertIn('2021-01-01', by_code['BEFORE_CUTOFF'])
        self.assertIn('2022-01-01', by_code['BEFORE_CUTOFF'])
        self.assertIn('tiếng Anh', by_code['LANG_ENGLISH_DOMINANT'])
        self.assertIn('tương tác', by_code['LOW_INFORMATION'])
        duplicate = next(r for r in dropped if r['drop_reason_codes'].startswith('DUP_'))
        self.assertIn('Bản sao', duplicate['drop_reason'])
        self.assertIn(duplicate['duplicate_of'], duplicate['drop_reason'])

    def test_common_abbreviations_pass_and_review_exports_use_polite_suggestions(self):
        source = self.source(['A cho e hỏi học c3 GDTX có đi du học Nhật được không?',
                              'Em muốn du học Nhật, c.'])
        folder = self.root / 'out'
        report = run([source], self.config, folder)
        self.assertEqual(report['status_counts'], {'PASS': 1, 'REVIEW': 1, 'DROP': 0})
        text = read(folder / 'clean_light.csv')[0]['cleaned_text']
        self.assertIn('anh cho em', text)
        self.assertIn('cấp 3 giáo dục thường xuyên', text)
        pending = read(folder / 'can_duyet.csv')[0]
        self.assertIn('cậu|chị|con', pending['review_reason'])
        excluded = self.config['teencode']['policy']['excluded_suggestion_terms']
        for path in folder.rglob('*.csv'):
            contents = path.read_text(encoding='utf-8-sig')
            for term in excluded:
                self.assertNotIn(term, contents, str(path))

    def test_noise_is_decided_before_redaction_and_does_not_remove_questions(self):
        source = self.source(['😂', 'hay quá ạ 😊', ''])
        with patch('clean.redact', side_effect=AssertionError('noise must exit first')):
            report = run([source], self.config, self.root / 'noise')
        self.assertEqual(report['status_counts'], {'PASS': 0, 'REVIEW': 0, 'DROP': 3})
        self.assertEqual(report['missing_entries'], 500)
        self.assertEqual(early_noise('Cảm ơn ad, em muốn hỏi học phí trường Nhật.', self.config['noise_phrases']), '')

    def test_contacts_and_whitelist_are_locked_before_ner(self):
        redactor = PersonRedactor(['MEXT', 'Tokyo Tech'], entity_names=['MEXT', 'Tokyo Tech'])
        scans = []
        def ner(scan):
            scans.append(scan)
            self.assertNotIn('Tokyo Tech', scan)
            self.assertNotIn('MEXT', scan)
            self.assertNotIn('0900000000', scan)
            self.assertNotIn('example.com', scan)
            self.assertNotIn('ABcd', scan)
            return [(token, '', '', 'O') for token in scan.split()]
        redactor.ner = ner
        text = 'Đỗ học bổng MEXT, Tokyo Tech. 0900000000 a@example.com https://example.com/ABcd'
        cleaned, hits = redact(text, redactor)
        self.assertTrue(scans)
        self.assertIn('Đỗ học bổng MEXT', cleaned)
        self.assertIn('Tokyo Tech', cleaned)
        for marker in ('[SDT]', '[EMAIL]', '[LINK]'):
            self.assertIn(marker, cleaned)
        self.assertNotIn('[TEN]', cleaned)

    def test_decomposed_names_and_domain_terms(self):
        redactor = PersonRedactor(['Tokyo Tech', 'MEXT'])
        text, _ = redact(unicodedata.normalize('NFD', 'Đỗ Văn Mẫu muốn học ở Tokyo Tech và xin học bổng MEXT.'), redactor)
        self.assertNotIn('Đỗ Văn Mẫu', text)
        self.assertIn('[TEN]', text)
        self.assertIn('Tokyo Tech', text)
        self.assertIn('MEXT', text)
        self.assertTrue(unicodedata.is_normalized('NFC', text))

    def test_successful_masking_is_note_not_review(self):
        source = self.source(['Đỗ Văn Mẫu muốn du học Nhật Bản, số 0900000000, a@example.com https://example.com/Info'])
        folder = self.root / 'out'
        report = run([source], self.config, folder)
        self.assertEqual(report['status_counts'], {'PASS': 1, 'REVIEW': 0, 'DROP': 0})
        row = read(folder / 'chi_tiet/da_dat.csv')[0]
        for marker in ('TEN', 'SDT', 'EMAIL', 'LINK'):
            self.assertIn(f'Đã che [{marker}]', row['processing_notes'])
        self.assertEqual(read(folder / 'can_duyet.csv'), [])

    def test_school_list_keeps_known_entities_and_unknown_detection_requires_review(self):
        redactor = PersonRedactor(self.config['protected_names'], entity_names=self.config['protected_names'])
        text, hits = redact('Review trường đại học Nhật: Aichi, Nihon, Meji, Sophia, Chuo, Toyo, Shibaura.', redactor)
        self.assertNotIn('[TEN]', text)
        self.assertNotIn('PII_UNCERTAIN', hits)
        redactor.ner = lambda text: [('Xyzabc', '', '', 'B-PER')]
        text, hits = redact('Xyzabc', redactor)
        self.assertIn('PII_UNCERTAIN', hits)

    def test_target_and_qa_size_cannot_be_lowered_to_pad_pass(self):
        for name, value in [('min_final_entries', 100), ('quality_sample_size', 10), ('quality_sample_size', 51)]:
            config = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
            config[name] = value
            path = self.root / 'config.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'QA_OR_TARGET'):
                load_config(path)

    def test_segmentation_call_and_mandatory_words(self):
        segment = Segmenter(self.config['phrases'], self.config['stopwords'])
        with patch.object(segment, 'word_tokenize', wraps=segment.word_tokenize) as tokenize:
            result = segment('đầu vào khó và học bổng du học làm thêm')
        self.assertTrue(all(call.kwargs['format'] == 'text' for call in tokenize.call_args_list))
        self.assertTrue({'đầu_vào', 'học_bổng', 'du_học', 'làm_thêm'} <= set(result.split()))
        self.assertNotIn('và', result.split())
        for term in MEANING_TERMS:
            self.assertEqual(segment(term), term)
            with self.assertRaises(ValueError):
                Segmenter([], [term])

    def test_qa_only_pass_capped_at_40_and_no_padding(self):
        source = self.source([f'Em muốn xin học bổng du học Nhật kỳ {i}.' for i in range(60)] + ['víe'])
        folder = self.root / 'out'
        config = self.config | {'near_similarity': 1}
        report = run([source], config, folder)
        self.assertEqual(report['status_counts'], {'PASS': 60, 'REVIEW': 1, 'DROP': 0})
        qa = read(folder / 'chi_tiet/mau_kiem_tra_qa.csv')
        self.assertEqual(len(qa), 40)
        self.assertTrue(all(row['status'] == 'PASS' for row in qa))
        self.assertTrue({r['row_ref'] for r in qa}.isdisjoint(r['row_ref'] for r in read_review_rows(folder / 'can_duyet.csv')))
        self.assertEqual(report['missing_entries'], 440)
        self.assertIn('440', read(folder / 'thong_ke.csv')[-1]['warning'])
        self.assertEqual(len(read(folder / 'clean_light.csv')), 60)
        again = self.root / 'again'
        run([source], config, again)
        self.assertEqual(read(again / 'chi_tiet/mau_kiem_tra_qa.csv'), qa)

    def test_batch_decisions_replay_history_and_sync_all_outputs(self):
        source = self.source(['Em muốn xin học bổng MEXT để đi du học Nhật.',
                              'Mình muốn học đại học.', 'Em chỉ cần xin ít víe thôi ạ.',
                              'Chưa đủ tiền', 'Chi phí sống ở Nhật như thế nào?'])
        raw = source.read_bytes()
        initial = self.root / 'initial'
        run([source], self.config, initial)
        before = {str(p.relative_to(initial)): p.read_bytes() for p in initial.rglob('*') if p.is_file()}
        pending = read_review_rows(initial / 'can_duyet.csv')
        ids = {r['row_ref']: r['record_id'] for r in pending}
        refs = [r['row_ref'] for r in pending]
        choices = {refs[0]: 'KEEP', refs[1]: 'DROP', refs[2]: 'ESCALATE', refs[3]: 'KEEP'}
        second = self.root / 'second'
        report = apply_batch_review([source], self.config, initial, second, choices, 'Nam lê')
        self.assertEqual(report['status_counts'], {'PASS': 3, 'REVIEW': 1, 'DROP': 1})
        light, heavy = read(second / 'clean_light.csv'), read(second / 'clean_heavy.csv')
        self.assertEqual([r['record_id'] for r in light], [r['record_id'] for r in heavy])
        self.assertEqual([r['record_id'] for r in light][1:], [ids[refs[0]], ids[refs[3]]])
        self.assertTrue(all(r['analysis_text'] for r in heavy))
        self.assertEqual(read(second / 'chi_tiet/da_loai.csv')[0]['drop_reason_codes'], 'MANUAL_DROP')
        self.assertEqual(read(second / 'thong_ke.csv')[-1]['missing_entries'], '497')
        # Importing the pending CSV beside its ledger also preserves earlier KEEP/DROP.
        csv_rows = read(second / 'can_duyet.csv')
        csv_rows[0].update(decision='KEEP', reviewer='TV2')
        write_csv(second / 'can_duyet.csv', tuple(csv_rows[0]), csv_rows)
        imported = self.root / 'imported'
        run([source], self.config, imported, decisions=second / 'can_duyet.csv')
        self.assertEqual(len(read(imported / 'clean_light.csv')), 4)
        self.assertEqual(len(read(imported / 'chi_tiet/da_loai.csv')), 1)
        third = self.root / 'third'
        apply_batch_review([source], self.config, second, third, {refs[2]: 'KEEP'}, 'Mai Nguyễn')
        self.assertEqual(len(read(third / 'clean_light.csv')), 4)
        self.assertEqual([r['record_id'] for r in read(third / 'clean_light.csv')],
                         [r['record_id'] for r in light] + [ids[refs[2]]])
        self.assertEqual(len(read(third / 'chi_tiet/da_loai.csv')), 1)
        self.assertEqual(read(third / 'can_duyet.csv'), [])
        self.assertEqual(len(read(third / 'chi_tiet/lich_su_duyet.csv')), 4)
        reviewers = {r['row_ref']: r['reviewer'] for r in read(third / 'chi_tiet/lich_su_duyet.csv')}
        self.assertEqual(reviewers[refs[2]], 'Mai Nguyễn')
        self.assertTrue(all(reviewers[ref] == 'Nam lê' for ref in (refs[0], refs[1], refs[3])))
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(before, {str(p.relative_to(initial)): p.read_bytes() for p in initial.rglob('*') if p.is_file()})

    def test_batch_failure_keeps_previous_snapshot(self):
        source = self.source(['Mình muốn học đại học.'])
        initial = self.root / 'initial'
        run([source], self.config, initial)
        ref = read_review_rows(initial / 'can_duyet.csv')[0]['row_ref']
        self.source(['Mình muốn học đại học. Nội dung đã sửa.'])
        destination = self.root / 'bad'
        with self.assertRaisesRegex(InputError, 'REVIEW_SOURCE_MISMATCH'):
            apply_batch_review([source], self.config, initial, destination, {ref: 'KEEP'}, 'TV1')
        self.assertFalse(destination.exists())
        self.assertEqual(len(read(initial / 'can_duyet.csv')), 1)

    def test_exact_short_duplicates_and_foreign_language_scope(self):
        source = self.source(['Du học Nhật', 'Du học Nhật', '私は日本で働きたいです。',
                              'Em muốn đi du học Hàn Quốc.', 'Em muốn apply học bổng MEXT với sempai ạ.'])
        folder = self.root / 'out'
        run([source], self.config, folder)
        dropped = read(folder / 'chi_tiet/da_loai.csv')
        self.assertEqual(len(dropped), 3)
        reasons = '|'.join(r['drop_reason_codes'] for r in dropped)
        for reason in ('DUP_EXACT', 'LANG_NON_VI', 'OUTSIDE_JAPAN'):
            self.assertIn(reason, reasons)
        self.assertEqual(len(read(folder / 'clean_light.csv')), 2)


if __name__ == '__main__':
    unittest.main()
