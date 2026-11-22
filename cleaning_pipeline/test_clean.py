import csv
from datetime import date
import json
import math
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import unicodedata

from clean import CHECK_FIELDS, FIELDS, STATUSES, STATUS_FILES, InputError, inspect_url, load_config, parse_date, run, write_csv
from text_rules import Segmenter, language, redact, light_text


HERE = Path(__file__).resolve().parent
RELEVANT = 'Em muốn du học Nhật Bản và đang tìm hiểu học bổng cho trường tiếng.'


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


class PipelineTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = load_config(HERE / 'config.json')

    def write(self, name, overrides, *, keyword=False):
        path = self.root / name
        fields = FIELDS + (('search_keyword',) if keyword else ())
        with path.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for index, row in enumerate(overrides, 1):
                writer.writerow(dict(record_id=f'row-{index}', platform='youtube', content_type='comment',
                                     source_id='', parent_id='DemoVid0001', original_text=RELEVANT,
                                     source_url='https://youtu.be/DemoVid0001', published_at='2022-02-01',
                                     collected_at='2024-08-01', collection_method='api',
                                     permission_basis='official_api', source_type='unknown',
                                     collector_id='TV3') | row)
        return path

    def rows_by_line(self, folder):
        rows = [row for status in STATUSES for row in read(folder / STATUS_FILES[status])]
        self.assertEqual(len(rows), len({row['row_ref'] for row in rows}))
        return {int(row['input_line']): row for row in rows}

    def test_date_formats_and_vietnam_boundary(self):
        for value, day in [('2022-01-31T16:59:59Z', 31), ('2022-01-31T17:00:00Z', 1),
                           ('2022-02-01T00:00:00+07:00', 1), ('01/02/2022', 1),
                           ('2022-02-01T00:00:00', 1)]:
            with self.subTest(value=value):
                self.assertEqual(parse_date(value), date(2022, 1 if day == 31 else 2, day))
        self.assertEqual(parse_date('2024-02-29'), date(2024, 2, 29))
        for bad in ('', '2022-02-29', '2022/01/02', '2022-01-01T99:00', '20220101'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_date(bad)

    def test_date_status_and_configurable_cutoff(self):
        path = self.write('dates.csv', [dict(published_at=value) for value in
                                       ('2021-12-31T16:59:59Z', '2021-12-31T17:00:00Z', '', '2022-02-30')])
        output = self.root / 'out'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertEqual([rows[line]['status'] for line in range(2, 6)],
                         ['DROP', 'PASS', 'REVIEW', 'REVIEW'])
        self.assertEqual({e['error_code'] for e in read(output / 'chi_tiet/errors.csv')},
                         {'PUBLISHED_AT_INVALID', 'PUBLISHED_AT_MISSING'})
        new_output = self.root / 'later'
        run([path], self.config | {'min_published_date': date(2022, 2, 2)}, new_output)
        self.assertEqual(self.rows_by_line(new_output)[3]['reasons'], 'BEFORE_CUTOFF')

    def test_language_unicode_and_phrase_segmentation(self):
        for value, reason in [('Tuyệt!', 'LANG_SHORT'), ('Minh muon du hoc Nhat Ban.', 'LANG_UNACCENTED'),
                              ('Em đang học tiếng Nhật but I want to check the cost.', 'LANG_MIXED'),
                              ('I want to know what they study and how they learn.', 'LANG_ENGLISH_DOMINANT')]:
            with self.subTest(value=value):
                self.assertEqual(language(value, 5)[1], reason)
        text = unicodedata.normalize('NFD', 'Em chưa thể xin visa du học Nhật Bản.\nEm không muốn bỏ học bổng.')
        path = self.write('unicode.csv', [dict(original_text=text)])
        output = self.root / 'out'
        run([path], self.config, output)
        row = self.rows_by_line(output)[2]
        self.assertTrue(unicodedata.is_normalized('NFC', row['original_text']))
        self.assertIn('\n', row['original_text'])
        self.assertNotIn('\n', row['cleaned_text'])
        self.assertIn('chưa_thể xin visa_du_học nhật_bản', row['analysis_text'])
        self.assertIn('không muốn bỏ học_bổng', row['analysis_text'])
        self.assertEqual(row['status'], 'PASS')
        segment = Segmenter(['visa du học', 'du học'], ['em', 'học'])
        self.assertEqual(segment('Em xin visa du học. chưa [EMAIL] đi'), 'xin visa_du_học chưa đi')
        with self.assertRaises(ValueError):
            Segmenter([], ['không'])

    def test_underthesea_segments_words_outside_project_vocabulary(self):
        segment = Segmenter([], [])
        self.assertEqual(segment('Em muốn tìm hiểu kinh tế và công nghệ.'),
                         'em muốn tìm_hiểu kinh_tế và công_nghệ')

    def test_school_questions_are_not_false_language_or_spam_alerts(self):
        examples = [
            'Có ai review 兵庫県立大学 k ạ',
            'Cho mình xin review trường Okayama. Cảm ơn ad và mọi người rất nhiều!',
            'Cho em xin tí review Tokyo tech được khum ạ',
            'em xin review trường Tokyo Woman’s Medical University với ạ',
            'Cho em hỏi các trường công quốc lập lúc tuyển sinh hệ tiếng Nhật có yêu cầu bằng tiếng Anh không?',
        ]
        path = self.write('schools.csv', [dict(original_text=t) for t in examples])
        output = self.root / 'schools'
        report = run([path], self.config, output)
        self.assertEqual(report['status_counts']['PASS'], len(examples))
        self.assertIn('兵庫県立大学', self.rows_by_line(output)[2]['cleaned_text'])

    def test_school_context_does_not_override_other_review_reasons(self):
        path = self.write('guards.csv', [
            dict(original_text='Cho em hỏi điều kiện tuyển sinh trường Nhật, inbox ngay để nhận tư vấn.'),
            dict(original_text='Cho em xin review Tokyo Tech, bt.'),
            dict(original_text='Cho em xin review Tokyo Tech.', published_at=''),
            dict(original_text='Cho em xin review Tokyo Tech.', published_at='2021-01-01'),
            dict(original_text='I want to know what they study and how they learn at Tokyo Tech.'),
            dict(original_text='Cho em xin review Tokyo Tech. 私は日本で働きたいです。日本語で大学の入学条件について詳しく教えてください。'),
            dict(original_text='Cho em xin review trường ở Tokyo, liên hệ test@example.com.'),
            dict(original_text='Cho em xin review cảnh đẹp Tokyo.'),
        ])
        output = self.root / 'guards'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        for line, reason in enumerate(('SPAM_POSSIBLE', 'TEENCODE_UNCERTAIN',
                                      'PUBLISHED_AT_MISSING', 'BEFORE_CUTOFF',
                                      'LANG_ENGLISH_DOMINANT', 'LANG_MIXED',
                                      'PII_REVIEW', 'RELEVANCE_UNCERTAIN'), 2):
            if reason == 'PII_REVIEW':
                self.assertEqual(rows[line]['status'], 'PASS')
                self.assertIn('Đã che [EMAIL]', rows[line]['processing_notes'])
            else:
                with self.subTest(line=line):
                    self.assertNotEqual(rows[line]['status'], 'PASS')
                    self.assertIn(reason, rows[line]['reasons'])

    def test_scholarship_result_not_person_and_entrance_meaning_preserved(self):
        path = self.write('meaning.csv', [
            dict(original_text='Đỗ HB Mext mà lại còn là SV Titech, quá đỉnh luôn ấy ạ'),
            dict(original_text='Đỗ Văn Mẫu muốn xin học bổng MEXT để đi du học Nhật.'),
            dict(original_text='Titech xịn không có gì để chê. Điểm trừ duy nhất: đầu vào khó'),
        ])
        output = self.root / 'meaning'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertIn('đỗ học bổng mext', rows[2]['cleaned_text'])
        self.assertNotIn('[TEN]', rows[2]['cleaned_text'])
        self.assertIn('[TEN]', rows[3]['cleaned_text'])
        self.assertNotIn('đỗ văn mẫu', rows[3]['cleaned_text'])
        self.assertIn('đầu_vào', rows[4]['analysis_text'].split())
        self.assertIn('điểm_trừ', rows[4]['analysis_text'].split())

    def test_full_preprocessing_and_deliverables(self):
        path = self.write('stages.csv', [
            dict(original_text='<p>Em ko muốn mất #học_bổng MEXT và em cần chuẩn bị COE để apply đh Tokyo ạ.</p>'),
            dict(original_text='hay quá 😂'),
            dict(original_text='I want to know what they study and how they learn.'),
            dict(original_text='Mình muốn đẹppppp và quáaaa!', published_at='2021-12-31'),
        ])
        output = self.root / 'stages'
        report = run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertEqual(rows[2]['status'], 'PASS')
        for token in ('không', 'học_bổng_mext', 'đại_học_tokyo', 'coe', 'apply'):
            self.assertIn(token, rows[2]['analysis_text'].split())
        self.assertNotIn('và', rows[2]['analysis_text'].split())
        self.assertIn(' và ', read(output / 'clean_light.csv')[0]['cleaned_text'])
        self.assertEqual(len(read(output / 'clean_heavy.csv')), 1)
        self.assertIn('LOW_INFORMATION', rows[3]['reasons'])
        self.assertIn('LANG_ENGLISH_DOMINANT', rows[4]['reasons'])
        self.assertIn('đẹp', rows[5]['analysis_text'].split())
        self.assertIn('quá', rows[5]['analysis_text'].split())
        self.assertFalse(report['meets_target'])
        self.assertEqual(sum(int(row['removed'] or 0) for row in read(output / 'thong_ke.csv')), 3)
        self.assertEqual(len(read(output / 'chi_tiet/mau_kiem_tra_qa.csv')), 1)
        self.assertEqual(len(read(output / 'chi_tiet/before_after.csv')), 1)

    def test_local_review_keeps_source_url_and_distinct_text_versions(self):
        source_url = 'https://facebook.com/permalink.php?story_fbid=123&id=456&token=private-token'
        path = self.write('review.csv', [dict(
            original_text='Em ko muốn mất học bổng MEXT và em cần đi du học Nhật Bản ạ!!!',
            platform='facebook', source_url=source_url)])
        raw = path.read_bytes()
        output = self.root / 'review'
        run([path], self.config, output, local_review=True)
        local = read(output / 'NOI_BO' / 'REVIEW_CO_URL.csv')[0]
        self.assertEqual(local['source_url'], source_url)
        self.assertEqual(local['original_text'], 'Em ko muốn mất học bổng MEXT và em cần đi du học Nhật Bản ạ!!!')
        self.assertEqual(local['cleaned_text'], 'em không muốn mất học bổng mext và em cần đi du học nhật bản ạ')
        self.assertIn('học_bổng_mext', local['analysis_text'])
        self.assertNotIn('ạ', local['analysis_text'].split())
        self.assertNotIn('và', local['analysis_text'].split())
        for shared in output.iterdir():
            if shared.is_file():
                self.assertNotIn('private-token', shared.read_text(encoding='utf-8-sig'))
        self.assertEqual(path.read_bytes(), raw)

    def test_punctuation_only_copy_is_rejected_and_center_name_is_masked(self):
        path = self.write('copy.csv', [dict(original_text=RELEVANT),
                                       dict(original_text=RELEVANT.replace('.', '!!!')),
                                       dict(original_text='Em thấy Trung tâm Mẫu đăng ký ngay để nhận tư vấn du học Nhật.')])
        output = self.root / 'copy'
        run([path], self.config | {'advertiser_names': ['Trung tâm Mẫu']}, output)
        rows = self.rows_by_line(output)
        self.assertIn('DUP_NEAR_COPY_IN_SOURCE', rows[3]['reasons'])
        self.assertEqual(rows[3]['status'], 'DROP')
        self.assertIn('[ORG]', rows[4]['cleaned_text'])
        for item in (p for p in output.rglob('*') if p.is_file()):
            self.assertNotIn('trung tâm mẫu', item.read_text(encoding='utf-8-sig').casefold())

    def test_names_and_fillers_in_facebook_style_text(self):
        path = self.write('names.csv', [dict(
            original_text='Cảm ơn chia sẻ của Dũng. Dũng sẽ chia sẻ thêm nha! Chị lan đang tìm học bổng ạ.',
            search_keyword='chị lan đang hỏi'), dict(
            original_text='[USER] Em không muốn bỏ học bổng khi du học Nhật Bản ở Tokyo nhé.'),
            dict(original_text='Em xin review trường Tokyo Woman’s Medical University với ạ.')], keyword=True)
        output = self.root / 'names'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        for name in ('Dũng', 'lan'):
            for key in ('original_text', 'cleaned_text', 'analysis_text', 'search_keyword'):
                self.assertNotIn(name.casefold(), rows[2][key].casefold())
        self.assertEqual(rows[2]['cleaned_text'].count('[TEN]'), 3)
        self.assertIn('Đã che [TEN]', rows[2]['processing_notes'])
        self.assertNotIn('PII_REVIEW', rows[2]['reasons'])
        self.assertIn('nha', rows[2]['cleaned_text'])
        self.assertTrue({'ạ', 'nha'}.isdisjoint(rows[2]['analysis_text'].split()))
        analysis = rows[3]['analysis_text']
        self.assertIn('không muốn bỏ học_bổng', analysis)
        self.assertIn('du_học nhật_bản', analysis)
        self.assertTrue({'user', 'nhé'}.isdisjoint(analysis.split()))
        self.assertIn('tokyo woman s medical university', rows[4]['cleaned_text'])

    def test_facebook_icons_are_removed_from_exported_text(self):
        icons = '🥰 🙇\u200d♀️ 👍🏽 🇻🇳 1️⃣ ✅ • &#x1F601; <33'
        path = self.write('icons.csv', [
            dict(original_text='Em🥰 muốn du học Nhật Bản! ' + icons + ' Học phí 2.000 ¥.',
                 search_keyword='học bổng💗'),
            dict(original_text=icons),
        ], keyword=True)
        raw = path.read_bytes()
        output = self.root / 'icons'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(rows[2]['cleaned_text'], 'em muốn du học nhật bản học phí 2000 yên')
        self.assertIn('du_học nhật_bản', rows[2]['analysis_text'])
        self.assertEqual(rows[2]['search_keyword'].strip(), 'học bổng')
        for character in '🥰🙇\u200d♀️👍🏽🇻🇳\u20e3✅•😁💗':
            for key in ('original_text', 'cleaned_text', 'analysis_text', 'search_keyword'):
                self.assertNotIn(character, rows[2][key])
        self.assertEqual(rows[3]['status'], 'DROP')
        self.assertEqual(rows[3]['reasons'], 'EMPTY_OR_NO_WORDS')
        self.assertEqual(rows[3]['analysis_text'], '')

    def test_scoped_ids_optional_ids_and_mixed_headers(self):
        path1 = self.write('youtube.csv', [dict(source_id='shared'), dict(record_id='row-other',
                           parent_id='', original_text='Mình đang tìm trường tiếng ở Osaka để nộp đơn trong năm tới.')])
        path2 = self.write('other.csv', [
            dict(record_id='x1', source_id='shared', content_type='video', parent_id='',
                 search_keyword='học phí', original_text='Em đã tính học phí trường tiếng vì mình muốn du học Nhật.'),
            dict(record_id='x2', source_id='shared', platform='facebook', content_type='post',
                 parent_id='', source_url='https://facebook.com/posts/7',
                 original_text='Mình chưa tìm được học bổng ở Nhật và đang đợi kết quả xét tuyển.'),
            dict(record_id='x3', source_id='', parent_id='', platform='website', content_type='article',
                 source_url='https://school.example/info', original_text='Em đang tự tìm học bổng ở Tokyo để đỡ chi phí.')
        ], keyword=True)
        output = self.root / 'out'
        run([path1, path2], self.config, output)
        rows = {(r['input_index'], r['input_line']): r for r in read(output / 'chi_tiet/da_dat.csv')}
        self.assertEqual(len(rows), 5)
        first, second = rows['1', '2'], rows['1', '3']
        self.assertEqual(first['source_group'], second['source_group'])
        self.assertEqual((second['source_id'], second['parent_id'], second['search_keyword']), ('', '', ''))
        self.assertNotEqual(first['record_id'], first['source_id'])
        self.assertEqual(len({first['source_id'], rows['2', '2']['source_id'], rows['2', '3']['source_id']}), 3)
        self.assertEqual(rows['2', '2']['search_keyword'], 'học phí')
        self.assertEqual(rows['2', '4']['source_id'], '')

    def test_native_duplicates_and_conflicts(self):
        rows = [dict(source_id='one'), dict(source_id='one', content_type='reply'),
                dict(source_id='two', original_text='Em muốn tìm học bổng ở Tokyo vì nhà em ở xa.'),
                dict(source_id='two', original_text='Mình có học phí rồi nhưng đang xin học bổng ở Nhật.')]
        path = self.write('dup.csv', rows)
        output = self.root / 'out'
        run([path], self.config, output)
        result = self.rows_by_line(output)
        self.assertEqual(result[3]['reasons'], 'DUP_ENTITY_IN_SOURCE')
        self.assertEqual(result[3]['duplicate_of'], result[2]['row_ref'])
        for line in (4, 5):
            self.assertIn('ENTITY_TEXT_CONFLICT', result[line]['reasons'])
            self.assertEqual(result[line]['status'], 'REVIEW')

    def test_redaction_formats_and_collector_markers(self):
        cases = {'a.b [at] demo [dot] test': 'EMAIL', 'liên hệ ＋８４ ９０ ０００ ００００': 'SDT',
                 'sđt: 09\u200b00000000': 'SDT', '@fixture_handle': 'HANDLE',
                 'CCCD: 012 345 678 901': 'ID', 'STK: 1234567890': 'ACCOUNT',
                 'ngày sinh: 01/02/2003': 'DATE_OF_BIRTH', 'nhà số 12 đường Ví Dụ': 'ADDRESS',
                 '12 đường Ví Dụ, phường Mẫu': 'ADDRESS', 'Địa chỉ: chung cư Ví Dụ': 'ADDRESS',
                 'Nguyễn Mẫu Thử': 'TEN', 'https://site.example/q?token=private': 'LINK'}
        for text, kind in cases.items():
            with self.subTest(kind=kind):
                result, hits = redact(text)
                self.assertIn(f'[{kind}]', result)
                self.assertNotIn(text, result)
                self.assertIn(kind, hits)
        segment = Segmenter([], [])
        self.assertEqual(segment('đã che [SỐ ĐIỆN THOẠI] [TÀI KHOẢN] [EMAIL]'), 'đã che')

    def test_pii_limited_across_all_exports_and_input_unchanged(self):
        pii = ['pii.person@example.test', '099 999 9999', 'Nguyễn Mẫu Thử', 'demo_handle',
               'credit-raw-id', 'parent-raw-secret', 'raw-url-account', 'secret_classification',
               'secret_collector_tag', '123456789888', 'key-leak-token', 'leaked-extra-column']
        path = self.write('privacy-input.csv', [dict(
            original_text=f'{RELEVANT} Họ tên: {pii[2]}. {pii[0]}, {pii[1]}, @{pii[3]}. CCCD: {pii[9]}.',
            search_keyword=f'=từ khóa {pii[0]}', record_id=pii[4], source_id=pii[0], parent_id=pii[5],
            source_url=f'https://youtu.be/{pii[6]}?token={pii[10]}', source_type=pii[7],
            collector_id=pii[8]), dict(original_text='👋', published_at='2022-01-31')], keyword=True)
        with path.open('a', encoding='utf-8', newline='') as stream:
            stream.write('broken,' + pii[11] + '\n')
        raw = path.read_bytes()
        output = self.root / 'out'
        run([path], self.config, output)
        for item in (p for p in output.rglob('*') if p.is_file()):
            data = item.read_text(encoding='utf-8-sig')
            for secret in pii:
                self.assertNotIn(secret, data, item.name)
        self.assertEqual(path.read_bytes(), raw)
        row = read(output / 'chi_tiet/review_details.csv')[0]
        self.assertEqual(row['source_url'], '')
        self.assertEqual(row['source_type'], '')
        self.assertEqual(row['search_keyword'], "'=từ khóa [EMAIL]")
        self.assertNotIn('email', row['analysis_text'])
        self.assertIn('original_text', read(output / 'chi_tiet/review_details.csv')[0])
        self.assertIn('CSV_COLUMN_COUNT', {r['error_code'] for r in read(output / 'chi_tiet/errors.csv')})

    def test_url_validation_is_offline_and_review_only(self):
        examples = {'https://www.youtube.com/watch?v=DemoVid0001&lc=demo': 'URL_SYNTAX_OK',
                    'https://youtube.com.example/a': 'URL_PLATFORM_MISMATCH',
                    'https://u:s@youtube.com/a': 'URL_INVALID', 'https://youtube.com:65536/': 'URL_INVALID',
                    'https://youtube.com/a%QQ': 'URL_INVALID', 'file://youtube.com/a': 'URL_INVALID',
                    '': 'URL_MISSING'}
        with patch.object(socket, 'getaddrinfo', side_effect=AssertionError('network forbidden')):
            for value, expected in examples.items():
                self.assertEqual(inspect_url(value, 'youtube')[0], expected)
            self.assertEqual(inspect_url('https://trường.example/a', 'website')[0], 'URL_SYNTAX_OK')
            output = self.root / 'out'
            path = self.write('url.csv', [dict(source_url='https://facebook.com/a')])
            run([path], self.config, output)
        self.assertEqual(read(output / 'chi_tiet/review_details.csv')[0]['reasons'], 'URL_PLATFORM_MISMATCH')

    def test_sample_states_reasons_and_reproducible_outputs(self):
        sample = HERE / 'sample_input.csv'
        first, second = self.root / 'first', self.root / 'second'
        report = run([sample], self.config, first)
        run([sample], self.config, second)
        for item in first.rglob('*'):
            if item.is_file():
                self.assertEqual(item.read_bytes(), (second / item.relative_to(first)).read_bytes(), str(item.relative_to(first)))
        self.assertEqual(report, json.loads((first / 'chi_tiet/summary.json').read_text(encoding='utf-8')))
        self.assertEqual(report['status_counts'], {'PASS': 6, 'REVIEW': 7, 'DROP': 5})
        rows = self.rows_by_line(first)
        self.assertTrue({'facebook', 'tiktok', 'youtube', 'website'} <= {row['platform'] for row in rows.values()})
        for line, reason in {3: 'DUP_EXACT_IN_SOURCE', 4: 'DUP_EXACT_CROSS_SOURCE',
                             6: 'DUP_NEAR_IN_SOURCE', 16: 'OFF_TOPIC_CLEAR', 15: 'SPAM_CLEAR',
                             17: 'SPAM_POSSIBLE'}.items():
            self.assertIn(reason, rows[line]['reasons'])
        self.assertNotEqual(rows[12]['source_id'], rows[13]['source_id'])
        self.assertEqual(rows[2]['source_group'], rows[7]['source_group'])
        self.assertIn(rows[2]['row_ref'], rows[6]['near_matches'])
        checklist = read(first / 'chi_tiet/review_details.csv')
        refs = {row['row_ref'] for row in checklist}
        self.assertEqual(len(refs), len(checklist))
        self.assertTrue({r['row_ref'] for r in rows.values() if r['status'] == 'REVIEW'} <= refs)
        self.assertEqual({r['status'] for r in checklist}, {'REVIEW'})
        self.assertTrue(all(r['is_qa_sample'] == 'False' for r in checklist))
        qa = read(first / 'chi_tiet/mau_kiem_tra_qa.csv')
        self.assertEqual(len(qa), 6)
        self.assertTrue(all(r['status'] == 'PASS' and r['is_qa_sample'] == 'True' for r in qa))
        self.assertTrue(refs.isdisjoint(r['row_ref'] for r in qa))

        cross_source = self.write('near.csv', [dict(original_text=RELEVANT), dict(
            original_text=RELEVANT.replace('cho trường tiếng', 'cho trường Nhật ngữ'),
            platform='facebook', content_type='post', parent_id='', source_url='https://facebook.com/posts/7')])
        third = self.root / 'third'
        run([cross_source], self.config, third)
        for row in read(third / 'chi_tiet/review_details.csv'):
            self.assertIn('DUP_NEAR_CROSS_SOURCE', row['reasons'])
        self.assertEqual(len(read(third / 'chi_tiet/review_details.csv')), 2)

    def test_round_up_after_five_and_no_overwrite(self):
        path = self.write('sample.csv', [dict(original_text=f'{RELEVANT} {i}.') for i in range(6)])
        output = self.root / 'out'
        report = run([path], self.config, output)
        self.assertEqual(report['sampled_rows'], 0)
        self.assertEqual(read(output / 'chi_tiet/mau_kiem_tra_qa.csv'), [])
        with self.assertRaisesRegex(InputError, '^OUTPUT_ALREADY_EXISTS$'):
            run([path], self.config, output)

    def test_invalid_header_and_unreadable_csv_fail_without_export(self):
        path = self.root / 'bad.csv'
        output = self.root / 'out'
        path.write_text('private@example.test,bad,header\n', encoding='utf-8')
        with self.assertRaisesRegex(InputError, '^F001-L0000001 CSV_HEADER_INVALID$'):
            run([path], self.config, output)
        path.write_text(','.join(FIELDS) + '\n"private@example.test\n', encoding='utf-8')
        with self.assertRaisesRegex(InputError, '^F001-L0000002 CSV_PARSE_OR_ENCODING_ERROR$'):
            run([path], self.config, output)
        self.assertFalse(output.exists())

    def test_real_tiktok_negation_teencode_and_term_boundaries(self):
        path = self.write('real_patterns.csv', [
            dict(original_text='Ko biết nói như thế nào, nhưng em muốn du học Nhật.'),
            dict(original_text='Vs em có bằng N3 Nhật đi du học được k ạ, e nhỉ.'),
            dict(original_text='Múôn đi du hc Nhật để lm, ngta đki xog đy lun, xkld bth ạa.'),
        ])
        output = self.root / 'out'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertTrue(rows[2]['cleaned_text'].startswith('không biết'))
        self.assertTrue(rows[3]['cleaned_text'].startswith('với em'))
        self.assertNotIn('[TEN]', rows[2]['original_text'] + rows[3]['original_text'])
        self.assertIn('n3', rows[3]['analysis_text'].split())
        self.assertNotIn('nhỉ', rows[3]['analysis_text'].replace('_', ' ').split())
        self.assertIn('không ạ', rows[3]['cleaned_text'])
        self.assertIn('du học', rows[4]['cleaned_text'])
        self.assertIn('người ta đăng ký xong đi luôn', rows[4]['cleaned_text'])
        self.assertIn('xuất_khẩu_lao_động', rows[4]['analysis_text'])
        segment = Segmenter(self.config['phrases'], self.config['stopwords'])
        self.assertIn('hiện_tại', segment('hiện tại đầu vào khó'))
        self.assertIn('đầu_vào', segment('hiện tại đầu vào khó'))

    def test_numeric_values_and_units_survive_both_versions(self):
        text = 'Em muốn du học Nhật với 2,5 triệu và 20.000 yên, 3.500,75 ¥, 2.5 triệu, 20k.'
        path = self.write('numbers.csv', [dict(original_text=text)])
        output = self.root / 'out'
        run([path], self.config, output)
        row = self.rows_by_line(output)[2]
        for key in ('cleaned_text', 'analysis_text'):
            for value in ('2.5', '20000', '3500.75', 'yên', '20k'):
                self.assertIn(value, row[key].split())
        self.assertEqual(light_text('vitamin K và 20k', {}), 'vitamin k và 20k')
        self.assertEqual(light_text('vitamin K', {}), 'vitamin k')
        self.assertIn('qxnumber0zz', light_text('qxnumber0zz và 2,5 triệu', {}))

    def test_tiktok_container_ids_and_vietnamese_metadata(self):
        metadata = dict(platform='tiktok', source_id='123456789', parent_id='123456789',
                        source_url='https://www.tiktok.com/@demo/video/123456789',
                        collection_method='Thủ công có chọn lọc',
                        permission_basis='Dữ liệu công khai trên nền tảng', source_type='Mạng xã hội')
        path = self.write('tiktok.csv', [metadata, metadata | dict(original_text='Mình đang tìm việc làm tại Nhật Bản.')])
        output = self.root / 'out'
        report = run([path], self.config, output)
        self.assertEqual(report['errors'], 0)
        rows = list(self.rows_by_line(output).values())
        for row in rows:
            self.assertNotIn('ENTITY_TEXT_CONFLICT', row['reasons'])
            self.assertEqual((row['source_id'], row['source_id_role']), ('', 'container'))
            self.assertEqual((row['collection_method'], row['permission_basis'], row['source_type']),
                             ('manual', 'public_data', 'social_media'))
        self.assertEqual(rows[0]['source_group'], rows[1]['source_group'])
        # A real comment ID remains an item even on the same video URL.
        path2 = self.write('native.csv', [metadata | dict(source_id='comment1'),
                                       metadata | dict(source_id='comment1', original_text='Khác nội dung')])
        run([path2], self.config, self.root / 'native')
        self.assertIn('ENTITY_TEXT_CONFLICT', self.rows_by_line(self.root / 'native')[2]['reasons'])

    def test_noise_suffixes_and_exact_pii_duplicates(self):
        path = self.write('noise.csv', [dict(original_text=text) for text in (
            'Hay quá ạ', 'Cảm ơn ad nhiều nha', 'Chưa đủ tiền',
            RELEVANT + ' Liên hệ 0900000000.', RELEVANT + ' Liên hệ 0900000000.')])
        output = self.root / 'out'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        for line in (2, 3):
            self.assertIn('LOW_INFORMATION', rows[line]['reasons'])
            self.assertEqual(rows[line]['status'], 'DROP')
        self.assertNotEqual(rows[4]['status'], 'DROP')
        self.assertEqual(rows[5]['status'], 'PASS')
        self.assertEqual(rows[6]['status'], 'DROP')
        self.assertIn('DUP_EXACT', rows[6]['reasons'])

    def test_rounded_facebook_ids_recover_only_from_matching_url(self):
        data = dict(platform='facebook', source_id='1.32194E+15', parent_id='1.32159E+15')
        path = self.write('facebook.csv', [data | dict(source_url=
              f'https://facebook.com/groups/demo/posts/1321588955187010/?comment_id={comment}',
              original_text=RELEVANT + f' Kỳ {i}.') for i, comment in enumerate(
                  ('1321941234567890', '1321941234567891', '9876543210987654'))])
        output = self.root / 'out'
        run([path], self.config, output)
        rows = self.rows_by_line(output)
        self.assertNotEqual(rows[2]['source_id'], rows[3]['source_id'])
        self.assertEqual(rows[2]['parent_id'], rows[3]['parent_id'])
        self.assertIn('source_id_FROM_URL', rows[2]['identity_adjustment'])
        self.assertNotIn('ENTITY_TEXT_CONFLICT', rows[2]['reasons'])
        self.assertIn('ID_PRECISION_LOST', rows[4]['reasons'])
        self.assertEqual(rows[4]['source_id'], '')

    def test_review_decisions_regenerate_outputs_and_counts(self):
        path = self.write('review.csv', [dict(original_text=t) for t in
                          ('Chi phí sống ở Nhật như thế nào?', 'Em muốn học bổng để đi Nhật.', 'Chưa đủ tiền')])
        original = self.root / 'original'
        baseline = run([path], self.config, original, local_review=True)
        decisions = self.root / 'decisions.csv'
        rows = self.rows_by_line(original)
        write_csv(decisions, CHECK_FIELDS, [dict(row_ref=rows[i]['row_ref'], run_id=baseline['run_id'],
                  reviewer='Nam lê', decision=decision, notes='Xem test@example.test')
                  for i, decision in ((2, 'KEEP'), (3, 'DROP'), (4, 'ESCALATE'))])
        output = self.root / 'reviewed'
        report = run([path], self.config, output, decisions=decisions, local_review=True)
        result = self.rows_by_line(output)
        self.assertEqual([result[i]['status'] for i in (2, 3, 4)], ['PASS', 'DROP', 'REVIEW'])
        self.assertEqual(result[2]['automatic_status'], rows[2]['status'])
        self.assertTrue(all(result[i]['reviewer'] == 'Nam lê' for i in (2, 3, 4)))
        self.assertEqual(report['manual_decisions'], {'KEEP': 1, 'DROP': 1, 'ESCALATE': 1})
        self.assertEqual(len(read(output / 'clean_light.csv')), 1)
        self.assertEqual(len(read(output / 'clean_heavy.csv')), 1)
        counts = read(output / 'thong_ke.csv')
        self.assertEqual(sum(int(r['removed'] or 0) for r in counts), 1)
        self.assertEqual((counts[-1]['PASS'], counts[-1]['REVIEW']), ('1', '1'))
        for item in output.glob('*.csv'):
            self.assertNotIn('@example.test', item.read_text(encoding='utf-8-sig'))
        self.assertEqual(len(read(output / 'NOI_BO' / 'REVIEW_CO_URL.csv')), 3)
        # Incomplete review leaves other rows unchanged.
        write_csv(decisions, CHECK_FIELDS, [dict(row_ref=rows[2]['row_ref'], run_id=baseline['run_id'],
                  reviewer='TV2', decision='KEEP')])
        partial = self.root / 'partial'
        run([path], self.config, partial, decisions=decisions)
        self.assertEqual(self.rows_by_line(partial)[4]['status'], rows[4]['status'])

    def test_invalid_review_is_atomic_and_bound_to_input(self):
        path = self.write('review.csv', [{}])
        baseline = run([path], self.config, self.root / 'base')
        decisions = self.root / 'decisions.csv'
        good = dict(row_ref='F001-L0000002', run_id=baseline['run_id'], reviewer='TV1', decision='KEEP')
        for index, rows in enumerate(([good, good], [good | {'run_id': 'wrong'}],
                                     [good | {'decision': 'YES'}], [good | {'reviewer': ''}])):
            write_csv(decisions, CHECK_FIELDS, rows)
            output = self.root / f'bad{index}'
            with self.assertRaises(InputError):
                run([path], self.config, output, decisions=decisions)
            self.assertFalse(output.exists())
        write_csv(decisions, CHECK_FIELDS, [good])
        path = self.write('review.csv', [dict(original_text=RELEVANT + ' Thay đổi.')])
        with self.assertRaisesRegex(InputError, 'REVIEW_SOURCE_MISMATCH'):
            run([path], self.config, self.root / 'mismatch', decisions=decisions)

    def test_teencode_audit_and_review_are_exported(self):
        path = self.write('teencode.csv', [dict(original_text='Em muốn du học Nhật và xin hb, cbi hs.'),
                          dict(original_text='Em muốn tìm việc làm ở Nhật nhưng chưa rõ bt.')])
        original = path.read_bytes()
        output = self.root / 'out'
        report = run([path], self.config, output, local_review=True)
        rows = self.rows_by_line(output)
        self.assertIn('học bổng', rows[2]['cleaned_text'])
        self.assertIn('học_bổng', rows[2]['analysis_text'])
        self.assertIn('hb', rows[2]['original_text'])
        self.assertIn('hb → học bổng', rows[2]['teencode_changes'])
        self.assertEqual(rows[3]['status'], 'REVIEW')
        self.assertIn('TEENCODE_UNCERTAIN', rows[3]['reasons'])
        self.assertIn('bt', rows[3]['teencode_uncertain'])
        log = read(output / 'chi_tiet/teencode_log.csv')
        self.assertTrue(any(r['token'] == 'bt' and r['action'] == 'REVIEW' for r in log))
        self.assertEqual(report['teencode']['changed_rows'], 1)
        self.assertEqual(report['teencode']['uncertain_rows'], 1)
        self.assertEqual(path.read_bytes(), original)
        local = read(output / 'NOI_BO/REVIEW_CO_URL.csv')
        self.assertEqual(local[0]['teencode_changes'], rows[2]['teencode_changes'])

    def test_teencode_policy_change_invalidates_old_decisions(self):
        import copy
        path = self.write('input.csv', [{}])
        report = run([path], self.config, self.root / 'old')
        decisions = self.root / 'decisions.csv'
        write_csv(decisions, CHECK_FIELDS, [dict(row_ref='F001-L0000002', run_id=report['run_id'],
                  reviewer='TV1', decision='KEEP')])
        updated = copy.deepcopy(self.config)
        updated['teencode']['policy']['ignore_keys'].append('extra-policy-term')
        with self.assertRaisesRegex(InputError, 'REVIEW_SOURCE_MISMATCH'):
            run([path], updated, self.root / 'new', decisions=decisions)


if __name__ == '__main__':
    unittest.main()
