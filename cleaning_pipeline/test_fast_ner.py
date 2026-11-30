"""Compare optimized features and actual inference against pinned upstream code."""
import random
import unittest
from importlib import import_module
from fast_ner import ner, sentence_features, stages


class FastNerTest(unittest.TestCase):
    def test_feature_equivalence_all_model_templates_and_boundaries(self):
        rng = random.Random(124)
        vocabulary = ['Nguyễn', 'Văn An', 'MEXT', '東京', 'đại học', '', '12', '.', '[TEN]', 'a']
        for name, (model, function) in zip(('pos_tag', 'chunking', 'ner'), stages()):
            module = import_module(f'underthesea.pipeline.{name}.tagged_feature')
            for length in (0, 1, 2, 3, 5, 30, 150):
                sentence = [tuple(rng.choice(vocabulary) for _ in range(4)) for _ in range(length)]
                expected = [module.word2features(sentence, i, model.transformer.template) for i in range(length)]
                self.assertEqual(sentence_features(sentence, model.transformer.template, function), expected)

    def test_actual_entities_preserve_full_context(self):
        from underthesea import ner as upstream
        examples = ['Anh Nguyễn Văn An muốn học tại Đại học Tokyo và xin học bổng MEXT.',
                    'Chị Trần Thị Mai đang học N2. Tôi chưa đủ tiền, không muốn bỏ học.',
                    'Email [EMAIL], gọi [SDT]. こんにちは. Em muốn apply visa đi Nhật.',
                    'Đỗ học bổng MEXT và JASSO. JLPT N1, N2, COE, EJU.',
                    ('Bạn Nguyễn Văn An học ở Tokyo. Chị Mai chưa đủ tiền.\n' * 20)]
        for text in examples:
            self.assertEqual(ner(text), upstream(text))


if __name__ == '__main__':
    unittest.main()
