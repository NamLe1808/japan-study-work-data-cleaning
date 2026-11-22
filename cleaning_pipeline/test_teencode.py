import copy
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from clean import load_config
from teencode import TeencodeNormalizer, load_resources


class TeencodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(Path(__file__).with_name('config.json'))
        cls.normalizer = TeencodeNormalizer(cls.config['teencode'], cls.config['replacements'],
                                           cls.config['protected_names'])

    def test_offline_dictionary_and_domain_terms(self):
        with patch.object(socket, 'socket', side_effect=AssertionError('network forbidden')):
            text, events = self.normalizer('Em cbi hs, xin hb, đki ktx, muốn hc cntt.')
        self.assertEqual(text, 'Em chuẩn bị hồ sơ, xin học bổng, đăng ký ký túc xá, muốn học công nghệ thông tin.')
        self.assertEqual(len(events), 7)
        self.assertEqual(self.config['teencode']['source']['entries'], 3506)

    def test_context_distinguishes_multiple_meanings(self):
        text, events = self.normalizer('Em ko bt làm bt, vẫn bt. Giá bn tiền? Bh y tế. Bh mới đi? Bh em đi lm thêm, khó lm.')
        self.assertEqual(text, 'Em không biết làm bài tập, vẫn bình thường. Giá bao nhiêu tiền? bảo hiểm y tế. bao giờ mới đi? bây giờ em đi làm thêm, khó lắm.')
        self.assertTrue(all(e['action'] == 'REPLACE' for e in events))

    def test_unresolved_words_are_not_guessed(self):
        original = 'bt bn bh lm hk sv t nhiu vl'
        text, events = self.normalizer(original)
        self.assertEqual(text, original)
        self.assertEqual(len(events), len(original.split()))
        self.assertTrue(all(e['action'] == 'REVIEW' for e in events))

    def test_common_address_and_education_abbreviations(self):
        text, events = self.normalizer('A cho e hỏi học c3 GDTX có đi du học Nhật được không?')
        self.assertEqual(text, 'anh cho em hỏi học cấp 3 giáo dục thường xuyên có đi du học Nhật được không?')
        self.assertTrue(all(e['action'] == 'REPLACE' for e in events))
        self.assertEqual(self.normalizer('c3')[0], 'cấp 3')
        self.assertEqual(self.normalizer('GDTX')[0], 'giáo dục thường xuyên')
        text, events = self.normalizer('A/c cho e xin review trường Nhật. C cho em hỏi học phí.')
        self.assertEqual(text, 'anh chị cho em xin review trường Nhật. chị cho em hỏi học phí.')
        self.assertTrue(all(e['action'] == 'REPLACE' for e in events))

    def test_letter_codes_and_ambiguous_pronoun_are_preserved(self):
        original = 'vitamin A vitamin E vitamin C nhóm máu A hạng A đáp án C Citroen C3 lớp C3'
        text, events = self.normalizer(original)
        self.assertEqual(text, original)
        self.assertEqual(events, [])
        text, events = self.normalizer('a university; c')
        self.assertEqual(text, 'a university; c')
        self.assertTrue(all(e['action'] == 'REVIEW' for e in events))

    def test_suggestions_never_introduce_excluded_expansions(self):
        text, events = self.normalizer('c')
        self.assertEqual(text, 'c')
        self.assertEqual(events[0]['candidates'], 'cậu|chị|con')
        excluded = self.config['teencode']['policy']['excluded_suggestion_terms']
        # Also exercise an approved mapping elsewhere in the upstream dictionary.
        normalizer = TeencodeNormalizer(self.config['teencode'], {'zztest': excluded[0]}, [])
        text, events = normalizer('zztest')
        self.assertEqual(text, 'zztest')
        self.assertEqual(events[0]['action'], 'REVIEW')
        self.assertEqual(events[0]['candidates'], 'chưa có gợi ý phù hợp')
        for term in excluded:
            self.assertNotIn(term, str(events))

    def test_ambiguous_typo_is_preserved_despite_local_replacement(self):
        text, events = self.normalizer('em chỉ cần xin ít víe thôi ạ')
        self.assertIn('víe', text)
        event = next(e for e in events if e['token'] == 'víe')
        self.assertEqual(event['action'], 'REVIEW')
        self.assertIn('visa', event['candidates'])
        self.assertIn('vía', event['candidates'])

    def test_boundaries_protected_terms_numbers_and_english(self):
        original = "N1 N5 COE JLPT MEXT JASSO visa IT 20k 2,5 triệu 20.000 yên vitamin K 20 kg. Tokyo Woman’s Medical University. apply sempai"
        text, events = self.normalizer(original)
        self.assertEqual(text, original)
        self.assertEqual(events, [])
        text, events = self.normalizer('k [TEN] biết; lm. thêm; bn\ntiền [SDT] [LINK]')
        self.assertIn('k [TEN] biết', text)
        self.assertEqual([e['token'] for e in events], ['k', 'lm', 'bn'])
        self.assertTrue(all(e['action'] == 'REVIEW' for e in events))

    def test_standard_words_do_not_follow_bad_source_mappings(self):
        text = 'nghe nha chuyên ngành chiến tranh mà là gì của tôi nên tìm trường'
        result, events = self.normalizer(text)
        self.assertEqual(result, text)
        self.assertFalse(any(e['action'] == 'REPLACE' for e in events))

    def test_context_understands_neighboring_abbreviations(self):
        text, events = self.normalizer('học xog c3; làm đc k ạa; dc v em')
        self.assertEqual(text, 'học xong cấp 3; làm được không ạ; được vậy em')
        self.assertTrue(all(e['action'] == 'REPLACE' for e in events))

    def test_longest_phrase_and_non_recursive_replacement(self):
        text, events = self.normalizer('du hc; bt đâu; cbi')
        self.assertEqual(text, 'du học; biết đâu; chuẩn bị')
        self.assertEqual([e['token'] for e in events], ['du hc', 'bt đâu', 'cbi'])
        n = TeencodeNormalizer(self.config['teencode'], {'abcxyz': 'ko'}, [])
        self.assertEqual(n('abcxyz')[0], 'ko')
        text, events = self.normalizer('kooooo đủ tiền, khummmm đi')
        self.assertEqual(text, 'không đủ tiền, không đi')
        self.assertTrue(any(e['token'] == 'kooooo' and e['rule'] == 'elongation_before_lookup' for e in events))

    def test_source_integrity_and_policy_validation(self):
        with patch.object(Path, 'read_bytes', return_value=b'{}'):
            with self.assertRaisesRegex(ValueError, 'CHECKSUM_MISMATCH'):
                load_resources()
        resources = copy.deepcopy(self.config['teencode'])
        resources['policy']['auto_keys'].append('bt')
        with self.assertRaisesRegex(ValueError, 'NOT_UNAMBIGUOUS'):
            TeencodeNormalizer(resources, {}, [])


if __name__ == '__main__':
    unittest.main()
