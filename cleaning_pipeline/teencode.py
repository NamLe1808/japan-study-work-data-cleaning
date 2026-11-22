"""Offline, conservative use of the pinned vn-nsw-dictionary snapshot."""
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from text_rules import MARKER, PROTECTED_TERMS


DATA = Path(__file__).with_name('data')


def key(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().split())


def load_resources():
    raw = (DATA / 'vi-nsw-dict.json').read_bytes()
    source = json.loads((DATA / 'teencode_source.json').read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest() != source['sha256']:
        raise ValueError('TEENCODE_SNAPSHOT_CHECKSUM_MISMATCH')
    dictionary = json.loads(raw)
    policy = json.loads(DATA.with_name('teencode_policy.json').read_text(encoding='utf-8'))
    if not isinstance(dictionary, dict) or any(not isinstance(v, list) or not v or
            any(not isinstance(x, str) or not x.strip() for x in v) for v in dictionary.values()):
        raise ValueError('TEENCODE_DICTIONARY_INVALID')
    for field in ('auto_keys', 'review_keys', 'ignore_keys'):
        if not isinstance(policy.get(field), list) or any(not isinstance(x, str) for x in policy[field]):
            raise ValueError('TEENCODE_POLICY_INVALID')
    if not isinstance(policy.get('phrase_overrides'), dict) or any(
            not isinstance(k, str) or not isinstance(v, str) or not k.strip() or not v.strip()
            for k, v in policy['phrase_overrides'].items()):
        raise ValueError('TEENCODE_POLICY_INVALID')
    candidates = policy.get('candidate_overrides', {})
    if not isinstance(candidates, dict) or any(
            not isinstance(k, str) or not k.strip() or not isinstance(v, list) or not v or
            any(not isinstance(x, str) or not x.strip() for x in v)
            for k, v in candidates.items()):
        raise ValueError('TEENCODE_POLICY_INVALID')
    excluded = policy.get('excluded_suggestion_terms', [])
    if not isinstance(excluded, list) or any(not isinstance(x, str) or not x.strip() for x in excluded):
        raise ValueError('TEENCODE_POLICY_INVALID')
    return dict(dictionary=dictionary, policy=policy, source=source)


class TeencodeNormalizer:
    def __init__(self, resources, overrides, protected=()):
        self.source = resources['source']
        self.dictionary = {}
        for term, candidates in resources['dictionary'].items():
            normalized = key(term)
            if re.fullmatch(r'[^\W_]+(?: [^\W_]+)*', normalized):
                self.dictionary.setdefault(normalized, [])
                self.dictionary[normalized] = list(dict.fromkeys(self.dictionary[normalized] + [key(v) for v in candidates]))
        policy = resources['policy']
        for term, candidates in policy.get('candidate_overrides', {}).items():
            self.dictionary[key(term)] = list(dict.fromkeys(map(key, candidates)))
        excluded = [key(term) for term in policy.get('excluded_suggestion_terms', [])]
        self.excluded_suggestion = re.compile(r'(?<!\w)(?:' + '|'.join(map(re.escape, excluded)) + r')(?!\w)', re.I) if excluded else None
        self.review = set(policy['review_keys'])
        self.ignore = set(policy['ignore_keys'])
        self.review.update(term for term, candidates in self.dictionary.items() if len(candidates) > 1)
        self.review -= self.ignore
        self.auto = {}
        for term in policy['auto_keys']:
            candidates = self.dictionary.get(term, [])
            if len(candidates) != 1:
                raise ValueError('TEENCODE_AUTO_KEY_NOT_UNAMBIGUOUS: ' + term)
            self.auto[term] = candidates[0]
        # Only repetitions of the same accented word are inherently safe additions.
        collapse = lambda s: re.sub(r'(.)\1+', r'\1', s)
        for term, candidates in self.dictionary.items():
            if (len(candidates) == 1 and term != candidates[0] and term.isalpha()
                    and any(ord(c) > 127 for c in candidates[0])
                    and collapse(term) == collapse(candidates[0])):
                self.auto.setdefault(term, candidates[0])
        for term, value in overrides.items():
            if term not in self.review:
                self.auto[term] = value
        self.auto.update(policy.get('phrase_overrides', {}))
        # Preserve all possible interpretations even when the project has a preferred spelling.
        for term in self.review:
            if term in overrides:
                self.dictionary.setdefault(term, [])
                self.dictionary[term] = list(dict.fromkeys(self.dictionary[term] + [overrides[term]]))
        self.auto = {k: v for k, v in self.auto.items() if k not in self.ignore | self.review}
        self.protected = {key(p) for p in protected} | PROTECTED_TERMS | {'it', 'thpt', 'thcs', 'tokutei', 'senpai', 'sempai', 'apply', 'vitamin a', 'vitamin k', 'vitamin e', 'vitamin c', 'vitamin b'}
        self.protected_pattern = re.compile(r'(?<!\w)(?:' + '|'.join(
            re.escape(p).replace(r'\ ', r'[ \t]+') for p in sorted(self.protected, key=lambda p: (-len(p), p))) + r')(?!\w)', re.I)
        terms = (set(self.dictionary) | set(self.auto) | self.review) - self.ignore
        self.pattern = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(p).replace(r'\ ', r'[ \t]+')
                                 for p in sorted(terms, key=lambda p: (-len(p), p))) + r')(?!\w)', re.I)

    @property
    def name_protections(self):
        # Do not exempt every dictionary entry from NER: many are ordinary words/names.
        return [p for p in set(self.auto) | self.review if len(p.split()) == 1]

    @staticmethod
    def contextual(term, before, after):
        left, right = key(before[-70:]), key(after[:70])
        if term == 'a':
            if re.match(r'^(?:cho em|ơi|giúp|chỉ|tư vấn|học|đang|đã|sẽ|muốn|cần|có|làm|ở|đi|chia sẻ)\b', right) or re.search(r'\b(?:cảm ơn|nhờ|hỏi|của)\s*$', left):
                return 'anh'
        if term == 'c':
            if re.match(r'^(?:cho em|giúp em|chỉ em|tư vấn cho em)\b', right) or (re.match(r'^(?:làm|ở|đi)\b', right) and re.search(r'\b(?:khuyên|bảo|nói với) em\b', right)):
                return 'chị'
        if term == 'bt':
            if re.search(r'\b(?:làm|nộp|giải)\s*$', left):
                return 'bài tập'
            if re.search(r'\b(?:không|ko|chưa|muốn|đã)\s*$', left) or re.match(r'^(?:là|rằng|cách|nói)\b', right):
                return 'biết'
            if re.search(r'\b(?:vẫn|rất|khá)\s*$', left):
                return 'bình thường'
        if term == 'bn':
            if re.search(r'\b(?:giá|phí|tốn|hết|khoảng)\s*$', left) or re.match(r'^(?:tiền|tuổi|năm|tháng|yên)\b', right):
                return 'bao nhiêu'
            if re.match(r'^(?:muốn|cần|có|đang|đã|ơi)\b', right):
                return 'bạn'
        if term == 'bh':
            if re.match(r'^(?:y tế|xã hội|thất nghiệp)\b', right):
                return 'bảo hiểm'
            if re.match(r'^(?:mới|thì)\b', right):
                return 'bao giờ'
            if re.match(r'^(?:em|mình|tôi|đang|đã)\b', right):
                return 'bây giờ'
        if term == 'lm':
            if re.search(r'\b(?:khó|dễ|đẹp|vui|buồn|mệt|nản|sợ|thích|nhiều)\s*$', left):
                return 'lắm'
            if re.match(r'^(?:việc|thêm|hồ sơ|gì|thế|như|thực tế|chung|được)\b', right) or re.search(r'\b(?:đi|đang|muốn|phải|vào)\s*$', left):
                return 'làm'
        if term in {'k', 'hk'}:
            if re.match(r'^(?:biết|đủ|có|được|muốn|thể|nên|bị|ạ|nhỉ|vậy)\b', right) or (not right.strip(' .!?') and re.search(r'\b(?:học|đi|được|nhật|khó)\s*$', left)):
                return 'không'
        if term == 'sv' and (re.search(r'\b(?:là|các|cho|của|tuyển)\s*$', left) or re.match(r'^(?:năm|trường|đại học)\b', right)):
            return 'sinh viên'
        if term == 'hs' and re.search(r'\b(?:nộp|chuẩn bị|làm|xét)\s*$', left):
            return 'hồ sơ'
        if term == 'mk':
            if re.search(r'\b(?:đổi|quên|nhập|đặt|mất)\s*$', left):
                return 'mật khẩu'
            if re.match(r'^(?:muốn|cần|có|đang|đã|chưa|không|đi|học)\b', right):
                return 'mình'
        if term == 'b' and re.match(r'^nào\b', right):
            return 'bạn'
        if term == 'bm' and re.match(r'^chăm\b', right):
            return 'bố mẹ'
        if term == 'ak' and not right.strip(' .!?'):
            return 'ạ'
        if term == 's' and re.search(r'\b(?:thì|là|vì|tại)\s*$', left):
            return 'sao'
        if term == 'v' and re.search(r'\b(?:sao|nào|gì|được)\s*$', left):
            return 'vậy'
        if term == 'r' and re.match(r'^(?:sẽ|thì)\b', right):
            return 'rồi'
        return None

    def __call__(self, text):
        text = unicodedata.normalize('NFC', text)
        events = []
        stretchable = (set(self.auto) | self.review) - self.protected
        def unstretch(match):
            term = key(match[0])
            decomposed = unicodedata.normalize('NFD', term)
            shorter = unicodedata.normalize('NFC', re.sub(
                r'([^\W\d_])([\u0300-\u036f]*)\1{2,}', r'\1\2', decomposed))
            if shorter != term and shorter in stretchable:
                events.append(dict(token=term, replacement=shorter, candidates=shorter,
                                   action='REPLACE', rule='elongation_before_lookup'))
                return shorter
            return match[0]
        text = re.sub(r'[^\W_]+', unstretch, text)
        blocked = [m.span() for m in MARKER.finditer(text)]
        blocked += [m.span() for m in self.protected_pattern.finditer(text)]
        # Numbers, prices, model identifiers and literal single-letter dimensions.
        blocked += [m.span() for m in re.finditer(r'\b\d+(?:[.,]\d+)*(?:\s*(?:k|tr|kg|g|m|h|s))?\b', text, re.I)]
        blocked += [m.span() for m in re.finditer(r"\b[a-zA-Z]+['’]s\b", text)]
        blocked += [m.span() for m in re.finditer(
            r'\b(?:(?:vitamin|nhóm máu|hạng|loại|đáp án|phương án|ký hiệu)\s+[ace]|(?:citro[eë]n|mã|model|ô|cột|lớp)\s+c3)\b', text, re.I)]
        def replace(match):
            if any(match.start() < end and match.end() > start for start, end in blocked):
                return match[0]
            term = key(match[0])
            # Context never crosses sentence punctuation, newline or a redaction marker.
            before = re.split(r'[.!?;\n\r\[\]]', text[:match.start()])[-1]
            after = re.split(r'[.!?;\n\r\[\]]', text[match.end():])[0]
            before = re.sub(r'[^\W_]+', lambda m: self.auto.get(key(m[0]), m[0]), before)
            after = re.sub(r'[^\W_]+', lambda m: self.auto.get(key(m[0]), m[0]), after)
            target = self.contextual(term, before, after) if term in self.review else self.auto.get(term)
            original_candidates = self.dictionary.get(term, [self.auto.get(term, term)])
            candidates = [c for c in original_candidates if not self.excluded_suggestion or not self.excluded_suggestion.search(c)]
            display_candidates = '|'.join(candidates) or 'chưa có gợi ý phù hợp'
            blocked_target = bool(target and self.excluded_suggestion and self.excluded_suggestion.search(target))
            if blocked_target:
                target = None
            if target:
                if target != term:
                    events.append(dict(token=term, replacement=target, candidates=display_candidates,
                                       action='REPLACE', rule='context' if term in self.review else 'approved_dictionary'))
                return target
            if term not in candidates:
                events.append(dict(token=term, replacement='', candidates=display_candidates,
                                   action='REVIEW' if term in self.review or blocked_target else 'SUGGEST', rule='unresolved' if term in self.review or blocked_target else 'not_approved'))
            return match[0]
        return self.pattern.sub(replace, text), events
