from contextlib import nullcontext
import unittest
from unittest.mock import Mock, patch

from text_classification.classifier import SCORE_FIELDS, decide, predict
from text_classification.context_ai import AI_VERSION, ContextError, LocalModel, parse_scores, review_with_ai, supported_choice_quote


def assessments(logits, truncated=False):
    results = []
    for odds in logits:
        options = [{'token': 'yes', 'logprob': min(0, odds)}, {'token': 'no', 'logprob': min(0, -odds)}]
        chosen = options[0] if odds > 0 else options[1]
        results.append(dict(content=chosen['token'], truncated=truncated,
                            completion_probabilities=[dict(chosen, top_logprobs=options)]))
    return results


class ContextTests(unittest.TestCase):
    def test_high_purpose_score_needs_a_goal_in_the_comment(self):
        model = LocalModel(1, 'unused')
        for text in ('Mình đã tốt nghiệp và làm việc được ba năm rồi.',
                     'Em muốn kiếm tiền hay em muốn làm kỹ sư?'):
            prediction = parse_scores(assessments([-14, 17, -12, -13]))
            model.attach_evidence([text], [prediction])
            self.assertEqual(prediction['review_status'], 'needs_review')
            self.assertFalse(prediction['label'])
        prediction = parse_scores(assessments([-14, 17, -12, -13]))
        model.attach_evidence(['Tôi muốn trở thành kỹ sư cơ khí.'], [prediction])
        self.assertEqual(prediction['label'], 'Purpose')
        self.assertIn('muốn trở thành', prediction['evidence'])

    def test_outside_score_and_review_reason_have_the_same_basis(self):
        outside = parse_scores(assessments([-3, -6, -5, 13]))
        self.assertEqual(outside['review_status'], 'needs_review')
        self.assertFalse(outside['label'])
        self.assertIn('Ngoài phạm vi', outside['reason'])
        self.assertIn('xác nhận trước khi bỏ dòng', outside['reason'])

        weak = parse_scores(assessments([8, -1, -3, 2]))
        self.assertEqual(weak['review_status'], 'needs_review')
        self.assertIn('78%', weak['reason'])

    def test_asks_the_same_yes_no_choices_for_each_semantic_criterion(self):
        model = LocalModel(1, 'unused')
        model.answer_bias = [[10, 25], [11, 25]]
        statements = assessments([16, -14, -13, -15])
        with patch.object(model, 'request', return_value=statements) as request:
            predictions = model.classify(['Gia đình khuyên em chọn Nhật'])
        payload = request.call_args.args[1]
        self.assertEqual(len(payload['prompt']), 4)
        self.assertEqual(payload['grammar'], 'root ::= "yes" | "no"')
        self.assertTrue(all(prompt.count('Candidate statement:') == 1 for prompt in payload['prompt']))
        self.assertEqual(predictions[0]['label'], 'Motivation')

    def test_ai_needs_positive_support_and_a_clear_lead(self):
        prediction = parse_scores(assessments([-13, 16, -14, -15]))
        self.assertEqual(prediction['label'], 'Purpose')
        self.assertAlmostEqual(sum(float(prediction[field]) for field in SCORE_FIELDS), 100)
        for response in [assessments([-15, -10, -7, 16]), assessments([15, 16, -14, -15]),
                         assessments([1, -18, -18, -18]), assessments([1, 1, 1, 1]),
                         assessments([-15, 14, -16, -17], truncated=True)]:
            with self.subTest(response=response):
                row = parse_scores(response)
                self.assertEqual(row['review_status'], 'needs_review')
                self.assertFalse(row['label'])
        with self.assertRaises(ContextError):
            parse_scores([{'content': '1', 'completion_probabilities': []}])

    def test_omitted_answer_uses_only_the_minimum_lead_supported_by_top_tokens(self):
        responses = assessments([4, -12, -15, -16])
        token = responses[0]['completion_probabilities'][0]
        token['top_logprobs'] = [{'token': 'yes', 'logprob': 0},
                                 {'token': '.', 'logprob': -0.2}]
        prediction = parse_scores(responses)
        self.assertEqual(prediction['review_status'], 'needs_review')
        self.assertIn('chưa tìm thấy căn cứ đủ rõ', prediction['reason'])
        self.assertAlmostEqual(sum(float(prediction[field]) for field in SCORE_FIELDS), 100)

    def test_explanation_uses_a_source_excerpt(self):
        text = 'Em thích văn hóa Nhật nên quyết định sang học.'
        model = LocalModel(1, 'unused')
        model.answer_bias = [[10, 25], [11, 25]]
        with patch.object(model, 'request', return_value=assessments([15, -10, -11, -15])):
            prediction = model.classify([text])[0]
        self.assertIn('Motivation dẫn đầu', prediction['reason'])
        self.assertIn('thích văn hóa nhật', prediction['evidence'])

    def test_ai_does_not_assign_motivation_without_a_grounded_reason(self):
        model = LocalModel(1, 'unused')
        model.answer_bias = [[10, 25], [11, 25]]
        with patch.object(model, 'request', side_effect=[assessments([16, -14, -13, -15]), [{'content': '0'}]]):
            row = model.classify(['Giao tiếp N4 sẽ hỗ trợ em rất nhiều trong việc làm thêm và cuộc sống bên Nhật'])[0]
        self.assertEqual(row['predicted_label'], 'Preparation')
        self.assertEqual(row['label'], '')
        self.assertEqual(row['review_status'], 'needs_review')
        self.assertLess(float(row['motivation_pct']), float(row['preparation_pct']))
        self.assertIn('Điểm Motivation đã giảm', row['reason'])

    def test_verified_motive_can_use_a_new_expression(self):
        text = 'Hoàn cảnh đó đã đưa đẩy mình sang Nhật học nghề'
        model = LocalModel(1, 'unused')
        model.answer_bias = [[10, 25], [11, 25]]
        with patch.object(model, 'request', side_effect=[assessments([16, -14, -13, -15]), [{'content': text}]]):
            row = model.classify([text])[0]
        self.assertEqual(row['label'], 'Motivation')
        self.assertIn('đưa đẩy', row['evidence'])

    def test_a_quote_must_be_in_the_comment_and_keep_its_context(self):
        for text, quote in (
            ('Theo anh, em nên chọn Nhật vì học phí thấp.', 'chọn nhật vì học phí thấp'),
            ('Tôi không chọn Nhật vì chi phí quá cao.', 'chọn nhật vì chi phí quá cao'),
            ('Mình chọn trường rồi.', 'gia đình thúc đẩy mình chọn nhật'),
            ('Mình từng sang Nhật tham quan trường.', 'mình từng sang nhật tham quan trường'),
        ):
            self.assertFalse(supported_choice_quote(text, quote), text)

    def test_only_pending_rows_go_to_ai_and_failure_keeps_completed_batches(self):
        sentences = ['ý thiếu rõ ' + str(index) for index in range(3)]
        rows = [dict(cleaned_text=text, **predict('')) for text in sentences]
        decide(rows[-1], 'Preparation')
        rows.append(dict(rows[0]))
        local = Mock()
        local.classify.side_effect = [[parse_scores(assessments([-13, 16, -14, -15]))],
                                      ContextError('Mất kết nối')]
        with patch('text_classification.context_ai.local_model', return_value=nullcontext(local)), \
             patch('text_classification.context_ai.BATCH_LIMIT', 1):
            updated, count, warning = review_with_ai(rows)
        self.assertEqual(count, 2)
        self.assertEqual(warning, 'Mất kết nối')
        self.assertEqual(updated[0], updated[-1])
        self.assertEqual(updated[0]['rule_version'], AI_VERSION)
        self.assertEqual(updated[1:3], rows[1:3])
        self.assertEqual(rows[0]['review_status'], 'needs_review')
        self.assertEqual([call.args[0] for call in local.classify.call_args_list], [[sentences[0]], [sentences[1]]])
