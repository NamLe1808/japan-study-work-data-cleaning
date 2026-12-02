import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from text_classification.classifier import (FIVE_SCORE_FIELDS, InputError, LABELS, LEGACY_FIELDS, LIGHT_FIELDS, PREDICTION_FIELDS,
    SCORE_FIELDS, train_from_reviews, reclassify, score_percentages,
    classify_file, decide, join_heavy, load_light, load_predictions, predict, save_snapshot,
    write_csv)


def entry(rid='FAKE_1', text='tôi đang học tiếng nhật', **extra):
    return dict(dict(zip(LIGHT_FIELDS, [rid, 'youtube', 'comment', '2026-11-01', text, text, 'PASS'])), **extra)


class ClassificationTests(unittest.TestCase):
    def test_cost_and_advice_do_not_imply_a_personal_choice(self):
        from text_classification.classifier import motivation_evidence
        self.assertFalse(motivation_evidence('Em nên chọn Nhật vì học phí thấp.'))
        self.assertFalse(motivation_evidence('Tại sao em chọn Nhật?'))
        for text in ('Em chọn Nhật vì ở gần anh trai.',
                     'Vì có học bổng nên mình chọn Nhật.'):
            self.assertEqual(predict(text)['label'], 'Motivation')
        for text in ('Học phí một năm khoảng 82 man, còn phải tính tiền trọ.',
                     'Em học chuyên ngành thiết kế thì nên chọn trường nào ạ?',
                     'Thẻ cư trú sắp hết hạn thì em cần có giấy xác nhận của trường.',
                     'Muốn bảo lãnh theo visa gia đình cần có giấy kết hôn.'):
            self.assertEqual(predict(text)['label'], 'Preparation', text)

    def test_distinguishes_practical_advice_and_sales_from_goals(self):
        for text in ('Em nên học dự bị đại học rồi hãy lên chuyên ngành',
                     'Công ty tiếp nhận thường yêu cầu N2 và kinh nghiệm',
                     'Em cần báo cáo trường lịch khởi hành',
                     'Cho mình xin review về đại học Osaka'):
            self.assertEqual(predict(text)['label'], 'Preparation', text)
        sales = predict('Trung tâm miễn phí hồ sơ, em inbox chị nhé')
        self.assertGreater(float(sales['outside_scope_pct']), 50)
        self.assertEqual(sales['review_status'], 'needs_review')
        self.assertNotEqual(predict('Em đã tốt nghiệp đại học và đi làm nhiều năm')['label'], 'Purpose')
        self.assertEqual(predict('Trung tâm có thể tư vấn, hồ sơ cần có N2')['label'], 'Preparation')

    def test_provider_with_specific_requirement_and_accounts_of_past_study(self):
        practical = predict('Bên chị tuyển kỹ sư, yêu cầu tiếng khá cao. Em inbox chị để biết lịch.')
        self.assertEqual(practical['label'], 'Preparation')
        past = predict('Mình đã tốt nghiệp rồi, đó là một hành trình đáng nhớ.')
        self.assertFalse(past['label'])
        self.assertGreater(float(past['outside_scope_pct']), 50)
        future = predict('Mình đã tốt nghiệp rồi, mình muốn trở thành kỹ sư ở Nhật.')
        self.assertLess(float(future['outside_scope_pct']), 50)
        self.assertFalse(predict('Em muốn làm kỹ sư hay em muốn nâng cao năng lực?')['label'])

    def test_practical_language_and_financial_advice_are_preparation(self):
        for text, cue in (
            ('giao tiếp n4 sẽ hỗ trợ em rất nhiều trong việc làm thêm cũng như cuộc sống bên nhật', 'giao tiếp n4'),
            ('em cần cân nhắc kỹ vì tokyo có chi phí sinh hoạt và học phí khá cao làm thêm chỉ nên là nguồn hỗ trợ nếu tài chính gia đình hạn chế em nên cân nhắc học ở khu vực chi phí thấp hơn săn học bổng và chuẩn bị quỹ dự phòng trước khi đi', 'chuẩn bị quỹ dự phòng'),
            ('Trình độ tiếng Nhật ở mức N3 giúp sinh hoạt dễ hơn tại Nhật', 'trình độ tiếng nhật ở mức n3'),
        ):
            with self.subTest(text=text):
                result = predict(text)
                self.assertEqual(result['label'], 'Preparation')
                self.assertIn(cue, result['evidence'])
        for text in ('Tôi chọn Nhật vì chi phí thấp', 'Vì chi phí ở đó thấp nên em chọn du học Nhật'):
            with self.subTest(text=text):
                result = predict(text)
                self.assertEqual(result['label'], 'Motivation')
                self.assertIn('chọn', result['evidence'])
        self.assertNotEqual(predict('Cần cân nhắc vì Tokyo có chi phí cao')['label'], 'Motivation')

    def test_scholarship_procedure_is_preparation_even_with_an_academic_goal(self):
        examples = (
            'Muốn xin học bổng thạc sĩ ngành dược thì làm cách nào ạ?',
            'Em muốn học kinh doanh thì lúc xin học bổng thi khối nào?',
            'Học bổng MEXT hệ thạc sĩ có bắt buộc phải có kinh nghiệm làm việc không?',
            'Em nhận học bổng rồi thì còn cần thi đầu vào không anh?',
            'Em muốn apply học bổng ngành dược có được không ạ?',
            'Ghi học bổng toàn phần nhưng học phí vẫn tự đóng có đúng không ạ?',
            'Em muốn du học thạc sĩ hệ tiếng Anh thì có loại học bổng nào ạ?',
        )
        for text in examples:
            with self.subTest(text=text):
                row = predict(text)
                self.assertEqual(row['label'], 'Preparation')
                self.assertIn('học bổng', row['reason'])
                self.assertTrue(row['evidence'])
        self.assertEqual(predict('Vì có học bổng nên em chọn du học Nhật')['label'], 'Motivation')
        self.assertEqual(predict('Em có học bổng và muốn lấy bằng kỹ sư')['label'], 'Purpose')
        self.assertFalse(predict('Cho em hỏi cách xin học bổng Canada')['label'])

    def test_negating_interest_does_not_cancel_an_explicit_family_motive(self):
        row = predict('Em đi du học Nhật do quyết định của gia đình chứ không phải vì yêu thích văn hóa Nhật')
        self.assertEqual(row['label'], 'Motivation')
        self.assertIn('phủ định một lý do khác', row['reason'])
        self.assertIn('do quyết định của gia đình', row['evidence'])

    def test_four_scores_total_exactly_100_even_after_rounding(self):
        for weights in ([1, 1, 1, 0], [1e-30, 600, 20, 2], [5, 5, 5, 5]):
            scores = score_percentages(weights)
            self.assertEqual(tuple(scores), SCORE_FIELDS)
            self.assertEqual(sum(map(Decimal, scores.values())), Decimal('100.0'))

    def test_each_row_shows_three_scores_and_auto_selects_the_highest(self):
        for text in ('sang nhật làm điều dưỡng sau tốt nghiệp là hướng em chọn',
                     'em đã có n4 rồi', 'nhật bản', 'tôi không muốn định cư ở nhật',
                     'tôi sang nhật để lấy bằng rồi làm việc và đang học tiếng nhật'):
            with self.subTest(text=text):
                result = predict(text)
                scores = [float(result[field]) for field in SCORE_FIELDS]
                self.assertAlmostEqual(sum(scores), 100, delta=0.11)
                self.assertTrue(all(0 <= score <= 100 for score in scores))
                if result['label']:
                    self.assertEqual(result['label'], LABELS[scores.index(max(scores))])
        self.assertEqual(predict('em đã có n4 rồi')['label'], 'Preparation')
        self.assertEqual(predict('tôi sang nhật để lấy bằng rồi làm việc và đang học tiếng nhật')['label'], 'Purpose')

    def test_learning_uses_only_human_decisions_and_preserves_them(self):
        rows = [dict(entry('FAKE_1', 'ngành robot công nghiệp và tự động hóa'), **predict('ngành robot công nghiệp và tự động hóa')),
                dict(entry('FAKE_2'), **predict('tôi đang học tiếng nhật')),
                dict(entry('FAKE_3', 'xin chào bạn tôi'), **predict('xin chào bạn tôi'))]
        decide(rows[0], 'Purpose')
        decide(rows[2], 'outside_taxonomy')
        model = train_from_reviews(rows)
        self.assertEqual(model.human_counts, {'Motivation': 0, 'Purpose': 1, 'Preparation': 0, 'outside_taxonomy': 1})
        novel = 'sau này robot công nghiệp'
        self.assertGreater(float(predict(novel, model)['purpose_pct']), float(predict(novel)['purpose_pct']))
        revised = reclassify(rows, model)
        self.assertEqual(revised[0]['label'], 'Purpose')
        self.assertEqual(revised[0]['review_status'], 'confirmed')
        self.assertEqual(revised[2]['review_status'], 'outside_taxonomy')
        self.assertEqual(revised[2]['label'], '')

    def test_explicit_reason_goal_and_preparation(self):
        cases = {
            'Motivation': ['vì thích văn hóa nhật nên tôi chọn đi du học',
                           'gia đình khuyên tôi đi nhật',
                           'vì có học bổng nên tôi chọn nhật',
                           'tôi chọn nhật vì chất lượng giáo dục tốt'],
            'Purpose': ['tôi muốn lấy bằng rồi làm việc ở nhật',
                        'mục tiêu của tôi là định cư tại nhật',
                        'sau khi tốt nghiệp tôi sẽ về nước khởi nghiệp',
                        'tôi mong ổn định cuộc sống'],
            'Preparation': ['em đang học tiếng nhật và chuẩn bị hồ sơ',
                            'em cần chuẩn bị những gì',
                            'em đang tìm hiểu điều kiện học bổng',
                            'mình dự định ôn thi jlpt n3',
                            'cần đạt n3 để nộp hồ sơ',
                            'em đang tiết kiệm tiền đi nhật'],
        }
        for label, texts in cases.items():
            for text in texts:
                with self.subTest(text=text):
                    result = predict(text)
                    self.assertEqual(result['label'], label)
                    self.assertEqual(result['review_status'], 'unconfirmed')
                    self.assertTrue(result['evidence'])

    def test_abstains_on_mixed_intents_missing_context_and_negation(self):
        for text in ['nhật bản', 'N3', 'học bổng', 'cảm ơn bạn',
                     'tôi không muốn định cư ở nhật',
                     'tôi không hề thích văn hóa nhật',
                     'gia đình khuyên tôi không đi nhật',
                     'gia đình không khuyên đi nhật',
                     'tôi muốn không định cư ở nhật',
                     'tôi thích văn hóa hàn quốc',
                     'tôi chưa chuẩn bị hồ sơ',
                     'tôi muốn lấy bằng và đang học tiếng nhật']:
            with self.subTest(text=text):
                result = predict(text)
                self.assertEqual(result['label'], '')
                self.assertEqual(result['review_status'], 'needs_review')

    def test_comments_with_indirect_and_overlapping_intents(self):
        cases = {'Motivation': 'Một năm làm bên Nhật kiếm bằng mấy năm ở quê',
                 'Purpose': 'Mình nên học gì để có việc ổn định?',
                 '': 'Tôi thích văn hóa Nhật và muốn định cư ở đó'}
        for label, text in cases.items():
            with self.subTest(text=text):
                row = dict(entry(text=text), **predict(text))
                self.assertEqual(row['label'], label)
                self.assertTrue(row['evidence'])
                with self.assertRaises(InputError):
                    decide(row, 'Motivation + Purpose')
                decide(row, 'Purpose')
                model = train_from_reviews([row])
                self.assertEqual(model.human_counts['Motivation'], 0)
                self.assertEqual(model.human_counts['Purpose'], 1)
                with TemporaryDirectory() as temp:
                    saved = save_snapshot([row], temp)
                    self.assertEqual(load_predictions(saved/'predictions.csv')[0]['label'], 'Purpose')

    def test_unicode_case_and_whitespace_do_not_change_decision(self):
        import unicodedata
        text = 'TÔI  ĐANG HỌC TIẾNG NHẬT'
        self.assertEqual(predict(unicodedata.normalize('NFD', text))['label'], 'Preparation')
        self.assertEqual(predict('tôi muốn lấy bằng') ['label'], 'Purpose')
        # Do not match a word fragment as an actual action.
        self.assertEqual(predict('trường đại học tiếng nhật này có uy tín không')['label'], '')

    def test_human_decisions_preserve_original_prediction(self):
        row = dict(entry(), **predict('tôi đang học tiếng nhật'))
        decide(row, 'Purpose')
        self.assertEqual(row['predicted_label'], 'Preparation')
        self.assertEqual(row['label'], 'Purpose')
        self.assertEqual(row['label_source'], 'human')
        self.assertEqual(row['review_status'], 'confirmed')
        decide(row, 'outside_taxonomy')
        self.assertEqual(row['label'], '')
        self.assertEqual(row['review_status'], 'outside_taxonomy')
        decide(row, '')
        self.assertEqual(row['review_status'], 'needs_review')


class FileContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.light = self.folder / 'clean_light.csv'
        self.source = [entry('FAKE_1'), entry('FAKE_2', 'tôi muốn lấy bằng'), entry('FAKE_3', 'nhật bản')]
        write_csv(self.light, LIGHT_FIELDS, self.source)

    def test_light_roundtrip_keeps_multiline_quotes_and_source_unchanged(self):
        self.light.unlink()
        text = 'tôi đang học tiếng nhật, "N3"\nvà chuẩn bị hồ sơ'
        write_csv(self.light, LIGHT_FIELDS, [entry(text=text)])
        original = self.light.read_bytes()
        rows, digest = classify_file(self.light)
        self.assertEqual(rows[0]['cleaned_text'], text)
        self.assertEqual(rows[0]['label'], 'Preparation')
        self.assertEqual(digest, hashlib.sha256(original).hexdigest())
        self.assertEqual(self.light.read_bytes(), original)

    def test_semicolon_utf8_supported(self):
        p = self.folder / 'semicolon.csv'
        with p.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, LIGHT_FIELDS, delimiter=';')
            writer.writeheader()
            writer.writerows(self.source)
        self.assertEqual(len(load_light(p)[0]), 3)

    def test_review_duplicate_blank_text_empty_and_malformed_are_rejected(self):
        cases = [[dict(entry(), status='REVIEW')], [entry(), entry()],
                 [entry(text=' ')], [entry(' ')], []]
        for i, records in enumerate(cases):
            p = self.folder / f'bad_{i}.csv'
            write_csv(p, LIGHT_FIELDS, records)
            with self.subTest(i=i), self.assertRaises(InputError):
                load_light(p)
        p = self.folder / 'broken.csv'
        p.write_text(','.join(LIGHT_FIELDS) + '\nx,y,z\n', encoding='utf-8')
        with self.assertRaises(InputError):
            load_light(p)

    def test_heavy_is_rejected_as_labeling_input(self):
        p = self.folder / 'clean_heavy.csv'
        fields = tuple('analysis_text' if c == 'cleaned_text' else c for c in LIGHT_FIELDS)
        write_csv(p, fields, [])
        with self.assertRaisesRegex(InputError, 'bản nặng'):
            classify_file(p)

    def test_save_resume_and_confirmed_labels_remain_distinct(self):
        rows, digest = classify_file(self.light)
        decide(rows[1], 'Purpose')
        output = save_snapshot(rows, self.folder / 'results', self.light, digest)
        resumed = load_predictions(output / 'predictions.csv')
        self.assertEqual(resumed, rows)
        with (output / 'labeled_data.csv').open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames, ['record_id', 'label'])
            self.assertEqual(len(list(reader)), 2)
        with (output / 'verified_labels.csv').open(encoding='utf-8-sig', newline='') as f:
            self.assertEqual(list(csv.DictReader(f)), [{'record_id': 'FAKE_2', 'label': 'Purpose'}])
        with (output / 'can_xem_lai.csv').open(encoding='utf-8-sig', newline='') as f:
            self.assertEqual([r['record_id'] for r in csv.DictReader(f)], ['FAKE_3'])
        summary = json.loads((output / 'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['review_counts'], {'unconfirmed': 1, 'confirmed': 1, 'needs_review': 1})
        self.assertEqual(summary['source_sha256'], digest)
        self.assertNotIn('accuracy', summary)

    def test_legacy_snapshot_gains_scores_and_keeps_human_choices(self):
        rows, _ = classify_file(self.light)
        decide(rows[0], 'Motivation')
        decide(rows[2], 'outside_taxonomy')
        legacy = self.folder / 'legacy_predictions.csv'
        write_csv(legacy, LEGACY_FIELDS, rows)
        resumed = load_predictions(legacy)
        self.assertEqual(resumed[0]['label'], 'Motivation')
        self.assertEqual(resumed[2]['review_status'], 'outside_taxonomy')
        self.assertTrue(all(row[field] for row in resumed for field in SCORE_FIELDS))

    def test_five_score_snapshot_opens_with_four_scores_and_keeps_human_label(self):
        rows, _ = classify_file(self.light)
        decide(rows[0], 'Purpose')
        legacy = self.folder / 'previous_predictions.csv'
        write_csv(legacy, FIVE_SCORE_FIELDS, rows)
        resumed = load_predictions(legacy)
        self.assertEqual(resumed[0]['label'], 'Purpose')
        self.assertNotIn('unclear_pct', resumed[0])
        self.assertEqual(sum(Decimal(resumed[0][f]) for f in SCORE_FIELDS), Decimal('100.0'))
        self.assertEqual(resumed[2]['review_status'], 'needs_review')

    def test_repeated_saves_never_overwrite_old_results_or_inputs(self):
        rows, digest = classify_file(self.light)
        old_input = self.light.read_bytes()
        output1 = save_snapshot(rows, self.folder / 'results')
        old_output = (output1 / 'predictions.csv').read_bytes()
        decide(rows[0], 'Purpose')
        output2 = save_snapshot(rows, self.folder / 'results')
        self.assertNotEqual(output1, output2)
        self.assertEqual((output1 / 'predictions.csv').read_bytes(), old_output)
        self.assertEqual(self.light.read_bytes(), old_input)

    def test_failed_write_publishes_no_incomplete_directory(self):
        rows, _ = classify_file(self.light)
        parent = self.folder / 'failed'
        with patch('text_classification.classifier.write_csv', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                save_snapshot(rows, parent)
        self.assertEqual(list(parent.iterdir()), [])

    def test_resume_rejects_inconsistent_or_forged_labels(self):
        rows, _ = classify_file(self.light)
        for i, change in enumerate([{'label': 'Other'}, {'review_status': 'confirmed'},
                                     {'label_source': 'human'}, {'predicted_label': 'Purpose'}]):
            altered = [dict(row) for row in rows]
            altered[0].update(change)
            p = self.folder / f'forged_{i}.csv'
            write_csv(p, PREDICTION_FIELDS, altered)
            with self.subTest(change=change), self.assertRaises(InputError):
                load_predictions(p)

    def test_join_heavy_uses_ids_not_order_and_rejects_mismatches(self):
        rows, _ = classify_file(self.light)
        fields = tuple('analysis_text' if c == 'cleaned_text' else c for c in LIGHT_FIELDS)
        heavy = [dict({c: r[c] for c in LIGHT_FIELDS if c != 'cleaned_text'}, analysis_text='tokens_' + r['record_id'])
                 for r in reversed(self.source)]
        p = self.folder / 'heavy.csv'
        write_csv(p, fields, heavy)
        joined, _ = join_heavy(rows, p)
        self.assertEqual([r['analysis_text'] for r in joined], ['tokens_FAKE_1', 'tokens_FAKE_2'])
        for i, altered in enumerate([heavy[:-1], heavy + [heavy[0]],
                                     [dict(heavy[0], original_text='different')] + heavy[1:]]):
            bad = self.folder / f'mismatch_{i}.csv'
            write_csv(bad, fields, altered)
            with self.subTest(i=i), self.assertRaises(InputError):
                save_snapshot(rows, self.folder / f'bad_result_{i}', heavy_path=bad)
            self.assertFalse((self.folder / f'bad_result_{i}').exists())


if __name__ == '__main__':
    unittest.main()
