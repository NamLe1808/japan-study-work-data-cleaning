"""Offline Vietnamese text preparation and pattern-based privacy screening."""

import html
import re
import unicodedata


WORD = re.compile(r"[^\W_]+", re.UNICODE)
FULL_WIDTH_ASCII = str.maketrans({point: point - 0xFEE0 for point in range(0xFF01, 0xFF5F)})
# Match keycaps and emoji presentation sequences before NFKC can turn some icons into letters.
ICONS = re.compile(
    r'[#*0-9]\ufe0f?\u20e3'
    r'|<3+(?!\d)'
    r'|[\u00A9\u00AE\u203C\u2049\u2122\u2139]\ufe0f'
    r'|[\U0001F000-\U0001FAFF\U000E0020-\U000E007F'
    r'\u2600-\u26FF\u2700-\u27BF\uFE0E\uFE0F'
    r'\u2194-\u2199\u21A9\u21AA\u231A\u231B\u2328\u23CF\u23E9-\u23FA\u24C2'
    r'\u25AA\u25AB\u25B6\u25C0\u25CF\u25FB-\u25FE\u2934\u2935'
    r'\u2B05-\u2B07\u2B1B\u2B1C\u2B50\u2B55\u3030\u303D\u3297\u3299\u2022]+'
)
HTML_TAG = re.compile(r'<!--[^>]*-->|</?[a-zA-Z][a-zA-Z0-9:-]*(?:\s+[^<>]*)?/?>')
SCHOLARSHIP_RESULT = re.compile(r'\bđỗ\s+(?:hb|học\s+bổng)\s+(?:mext|jasso)\b', re.I)
MARKER = re.compile(
    r"\[(?:LINK|EMAIL|PHONE|SDT|TEN|HANDLE|USER|ADDRESS|NAME|ORG|ID|DATE_OF_BIRTH|ACCOUNT|SỐ ĐIỆN THOẠI|TÀI KHOẢN)\]", re.I
)
HONORIFIC_NAME = re.compile(
    r'(?i:\b(?:anh|chị|cô|chú|bác|thầy|bạn)[ \t]+)'
    r'(?P<name>lan|mai|linh|hương|trang|thảo|dũng|hùng|tuấn|minh|nam|tùng|phúc|huy|đạt|quân)\b'
    r'(?=[ \t]+(?:ơi|đẹp|đang|đã|sẽ|vừa|cũng|nói|chia sẻ|học|cho biết)\b)', re.I
)
INSTITUTION_WORDS = re.compile(r'\b(?:university|college|institute|academy|đại học|học viện|viện công nghệ)\b', re.I)
NEGATION = set("không chưa chẳng chả chớ đừng đâu hề bất vô phi khó cấm miễn ko k hok kg hem hông hong chua khong".split())
MEANING_TERMS = set('không chưa đừng được muốn cần phải vì nên đang sẽ'.split())
PROTECTED_TERMS = MEANING_TERMS | set('jlpt n1 n2 n3 n4 n5 coe visa jasso mext eju tokutei'.split())
TECHNICAL_TERMS = PROTECTED_TERMS - MEANING_TERMS - {'visa'}
DISCOURSE_FILLERS = set('ạ à dạ vâng nha nhé nhá nè ơi nhỉ'.split())
# Vietnamese numeric notation: commas are decimals, dotted groups are thousands.
NUMBER = re.compile(r'(?<!\w)\d+(?:[.,]\d+)+(?!\w)')
VI_CLUES = set("mình em tôi bạn con cháu các đã được đang muốn nên học để đi ở này những thì của với cũng vào cho rất có là vì một không chưa nhà năm nước trường cần nếu hỏi xin cảm ơn".split())
VI_CLUES.update('chị anh khi mới vừa đến kiếm việc thế nào vậy chi phí tiền du'.split())
EN_CLUES = set("the and with from for would should could about have they this that your want studying study because please what where how is are you my in of to".split())

PHONE = r"(?:\+\s*84|0084|84|0)[ .()\-]*(?:[35789](?:[ .()\-]*\d){8}|2(?:[ .()\-]*\d){9})"
PII_PATTERNS = (
    ("LINK", r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>]+"),
    ("EMAIL", r"(?i)[\w.%+\-]+\s*(?:\[\s*at\s*\]|\(\s*at\s*\)|@)\s*[\w\-]+(?:\s*(?:\.|\[\s*dot\s*\]|\(\s*dot\s*\))\s*[\w\-]+)+"),
    ("LINK", r"(?i)\b(?:[a-z0-9-]+\.)+(?:com|vn|org|net|edu|jp|me|io|info|co|app|link|xyz|be)\b[^\s<>\[\]]*"),
    ("PHONE", rf"(?<![\w\d])(?:\(\s*)?{PHONE}(?![ .()\-]*\d)"),
    ("PHONE", r"(?i)\b(?:zalo|sđt|sdt|điện thoại|hotline|số điện thoại|phone)\s*[:=]?\s*\+?\d(?:[ .()\-]*\d){7,14}\b"),
    ("ID", r"(?i)\b(?:cccd|cmnd|căn cước(?: công dân)?|mã số định danh|số hộ chiếu|hộ chiếu|passport|mã số sinh viên|mssv|mã số thuế|mst|số bhxh)\s*[:=#]?\s*(?:[a-z]{0,4}[ -]?)?\d(?:[ .\-]*\d){4,17}\b"),
    ("ID", r"(?<![\w\d])\d(?:[ .\-]*\d){11}(?![ .\-]*\d)"),
    ("ACCOUNT", r"(?i)\b(?:stk|số (?:tài khoản|thẻ)|tài khoản ngân hàng|iban)\s*[:=#]?\s*[a-z]{0,4}\d(?:[ .\-]*\d){5,24}\b"),
    ("DATE_OF_BIRTH", r"(?i)\b(?:ngày sinh|sinh ngày|dob)\s*[:=]?\s*\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}\b"),
    ("ADDRESS", r"(?i)\b(?:địa chỉ|đ/c|nơi ở|thường trú|tạm trú)\s*[:=]\s*[^.!?;\n\[\]]+"),
    ("ADDRESS", r"(?i)\b(?:địa chỉ|đ/c|nơi ở|thường trú|tạm trú|nhà\s+(?:ở\s+)?số|ở\s+số|số(?=\s*\d[\w/-]*\s+(?:đường|phố|ngõ|hẻm|ngách)\b))\s*[:=]?\s*(?:số\s*)?\d[^.!?;\n\[\]]+"),
    ("ADDRESS", r"(?i)\b\d{1,5}(?:[/.-]\d{1,5})?\s+(?:đường|phố|ngõ|hẻm|ngách)\s+[^.!?;\n\[\]]+"),
    ("HANDLE", r"(?i)\b(?:zalo|facebook|tiktok|telegram|instagram|username|tên tài khoản)\s*[:=]\s*@?[\w.\-]+|(?<!\w)@[\w][\w.\-]*"),
    ("NAME", r"(?i:\b(?:họ (?:và )?tên|tên đầy đủ|tôi tên|em tên|mình tên|tên thật|tên là)\s*(?:là\s+)?[:=]?\s*)[A-ZÀ-ỸĐ][^\W\d_]*(?:[ \t]+[A-ZÀ-ỸĐ][^\W\d_]*){0,5}"),
    ("NAME", r"(?i)\b(?:họ (?:và )?tên|tên đầy đủ|tên thật|tôi tên|em tên|mình tên|tên là)\s*(?:là\s+|[:=]\s*)[^,;.!?\n\[\]]+"),
    ("NAME", r"\b(?:Nguyễn|Trần|Lê|Phạm|Huỳnh|Hoàng|Phan|Vũ|Võ|Đặng|Bùi|Đỗ|Hồ|Ngô|Dương|Lý|Đinh|Trương)\s+[A-ZÀ-ỸĐ][^\W\d_]*(?:[ \t]+[A-ZÀ-ỸĐ][^\W\d_]*){1,3}"),
)
PII_PATTERNS = tuple((kind, re.compile(pattern)) for kind, pattern in PII_PATTERNS)


def normalize(text, *, remove_icons=False, form='NFKC'):
    """Unify compatibility forms and drop invisible control characters used to split identifiers."""
    text = html.unescape(text)
    if remove_icons:
        # A separator keeps words on either side from being joined together.
        text = ICONS.sub(' ', HTML_TAG.sub(' ', text))
    return ''.join(
        char for char in unicodedata.normalize(form, text)
        if char in '\t\n\r' or unicodedata.category(char) not in {'Cc', 'Cf'}
    )


def early_noise(text, noise_phrases):
    """Inspect a disposable view; never alter the raw text before this decision."""
    visible = html.unescape(HTML_TAG.sub(' ', text))
    tokens = words(unicodedata.normalize('NFC', visible))
    if not tokens or not words(ICONS.sub(' ', visible)):
        return 'EMPTY_OR_NO_WORDS'
    noise = {words(p) for p in noise_phrases}
    stripped = tuple(t for t in tokens if t not in DISCOURSE_FILLERS | {'nhiều'})
    if tokens in noise or stripped in noise:
        return 'LOW_INFORMATION'
    return ''


def redact(text, redact_names=None, advertiser_names=()):
    # Contact regex runs before case folding/cleanup. Only decode disguised contact syntax.
    text = html.unescape(text).translate(FULL_WIDTH_ASCII)
    text = ''.join(c for c in text if c in '\n\r\t' or unicodedata.category(c) not in {'Cc', 'Cf'})
    hits = set()
    def apply_pattern(kind, pattern):
        nonlocal text
        marker = {'NAME': 'TEN', 'PHONE': 'SDT'}.get(kind, kind)
        text, count = pattern.subn(f'[{marker}]', text)
        if count:
            hits.add(marker)
    for kind, pattern in PII_PATTERNS:
        if kind != 'NAME':
            apply_pattern(kind, pattern)

    # Lock complete domain entities BEFORE either regex or model-based person detection.
    entities = list(getattr(redact_names, 'entity_names', ())) + list(TECHNICAL_TERMS) + ['visa']
    protected = {}
    prefix = 'qzlockedentity'
    while prefix in text.casefold():
        prefix += 'q'
    def lock(match):
        token = f'{prefix}{len(protected)}zz'
        protected[token] = match[0]
        return token
    text = SCHOLARSHIP_RESULT.sub(lock, text)
    for entity in sorted(set(entities), key=len, reverse=True):
        variants = {unicodedata.normalize(form, entity) for form in ('NFC', 'NFD')}
        pattern = r'(?<!\w)(?:' + '|'.join(re.escape(v) for v in variants) + r')(?!\w)'
        text = re.sub(pattern, lock, text, flags=re.I)
    for name in advertiser_names:
        pattern = re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, name.split())) + r'(?!\w)', re.I)
        apply_pattern('ORG', pattern)
    for kind, pattern in PII_PATTERNS:
        if kind == 'NAME':
            # Do not let an explicit-name phrase consume a locked institution.
            def mask_name(match):
                if prefix in match[0]:
                    hits.add('PII_UNCERTAIN')
                    parts = re.split('(' + re.escape(prefix) + r'\d+zz)', match[0])
                    return ' '.join(part if part.startswith(prefix) else '[TEN]' for part in parts if part.strip())
                hits.add('TEN')
                return '[TEN]'
            text = pattern.sub(mask_name, text)
    if redact_names:
        text, count = redact_names(text)
        if count:
            hits.add('TEN')
        if getattr(redact_names, 'uncertain', False):
            hits.add('PII_UNCERTAIN')
    for token, entity in protected.items():
        text = text.replace(token, entity)
    text = normalize(text, remove_icons=True, form='NFC')
    # Catch recognizable residual identifiers (e.g. decomposed names) for review and mask.
    for kind, pattern in PII_PATTERNS:
        if kind == 'NAME':
            continue
        if pattern.search(MARKER.sub(' ', text)):
            hits.add('PII_UNCERTAIN')
            apply_pattern(kind, pattern)
    return text, sorted(hits)


def words(text):
    return tuple(WORD.findall(text.casefold()))


def clean_characters(text, replacements):
    """Return lowercase text for segmentation, keeping redactions as boundaries."""
    def replace_word(match):
        token = unicodedata.normalize('NFD', match[0].lower())
        token = re.sub(r'([^\W\d_])([\u0300-\u036f]*)\1{2,}', r'\1\2', token)
        token = unicodedata.normalize('NFC', token)
        return replacements.get(token, token)
    numbers = []
    text = text.translate(str.maketrans({'¥': ' yên ', '₫': ' đồng ', '$': ' đô la ', '€': ' euro '}))
    prefix = 'qxnumberq'
    while prefix in text.casefold():
        prefix = 'qx' + prefix
    def protect_number(match):
        value = match[0]
        if re.fullmatch(r'\d{1,3}(?:\.\d{3})+(?:,\d+)?', value):
            value = value.replace('.', '')
        value = value.replace(',', '.')
        numbers.append(value)
        return f'{prefix}{len(numbers) - 1}zz'
    text = NUMBER.sub(protect_number, text)
    # Newlines preserve sentence and redaction boundaries during segmentation.
    result = '\n'.join(' '.join(WORD.sub(replace_word, span).split())
                     for span in re.split(r'[^\w \t]+', MARKER.sub('\n', text.replace('#', ' ').replace('_', ' ')))
                     if span.strip())
    return re.sub(prefix + r'(\d+)zz', lambda m: numbers[int(m[1])], result)


def light_text(text, replacements):
    """Normalize readable text while keeping explicit redaction placeholders."""
    parts = re.split(f'({MARKER.pattern})', text, flags=re.I)
    return ' '.join(' '.join(
        part.upper() if MARKER.fullmatch(part) else clean_characters(part, replacements)
        for part in parts
    ).split())


def language(text, minimum, foreign_names=()):
    # Exclude configured entity names only when judging language, never from exports.
    for name in sorted(foreign_names, key=len, reverse=True):
        pattern = r'(?<!\w)' + r'\s+'.join(map(re.escape, words(name))) + r'(?!\w)'
        text = re.sub(pattern, ' ', text, flags=re.I)
    tokens = words(text)
    if text.strip() and not (set(tokens) & VI_CLUES) and any(c.isalpha() for c in text) and all(
            not c.isalpha() or 'LATIN' not in unicodedata.name(c, '') for c in text):
        return 'other', 'LANG_NON_VI'
    if len(tokens) < minimum:
        return 'uncertain', 'LANG_SHORT'
    vi_hits = set(tokens) & VI_CLUES
    en_hits = set(tokens) & EN_CLUES
    if len(en_hits) >= 4 and len(en_hits) >= 3 * len(vi_hits) and len(en_hits) * 5 >= len(tokens):
        return 'en', 'LANG_ENGLISH_DOMINANT'
    other_script = any(
        char.isalpha() and 'LATIN' not in unicodedata.name(char, '') for char in text
    )
    foreign_chars = sum(c.isalpha() and 'LATIN' not in unicodedata.name(c, '') for c in text)
    latin_chars = sum(c.isalpha() and 'LATIN' in unicodedata.name(c, '') for c in text)
    if len(vi_hits) >= 2 and (len(en_hits) >= max(2, len(vi_hits)) or foreign_chars > latin_chars * 0.6):
        return 'mixed', 'LANG_MIXED'
    if not any(ord(char) > 127 and char.isalpha() for char in text) and len(en_hits) < 3:
        return 'uncertain', 'LANG_UNACCENTED'
    if len(vi_hits) >= 2:
        return 'vi', ''
    if other_script and not vi_hits and not en_hits:
        return 'other', 'LANG_NON_VI'
    if len(en_hits) >= 3:
        return 'uncertain', 'LANG_LIKELY_NON_VI'
    return 'uncertain', 'LANG_LOW_EVIDENCE'


def contains_phrase(tokens, phrases):
    padded = f' {" ".join(tokens)} '
    return any(f' {" ".join(words(phrase))} ' in padded for phrase in phrases)


class PersonRedactor:
    """Mask local PER detections and honorifics followed by common given names."""

    def __init__(self, protected_names, entity_names=None):
        from underthesea import ner

        self.ner = ner
        self.entity_names = tuple(protected_names if entity_names is None else entity_names)
        self.uncertain = False
        self.protected = {words(name) for name in protected_names} | {(w,) for w in NEGATION | PROTECTED_TERMS}

    def __call__(self, text):
        self.uncertain = False
        # Detection-only shadow: skip markup/icons while retaining original offsets.
        scan = MARKER.sub(lambda match: ' ' * len(match[0]), text)
        scan = SCHOLARSHIP_RESULT.sub(lambda match: ' ' * len(match[0]), scan)
        scan = HTML_TAG.sub(lambda match: ' ' * len(match[0]), scan)
        scan = ICONS.sub(lambda match: ' ' * len(match[0]), scan)
        # Canonical detection shadow with offsets back to the unmodified text.
        positions, canonical = [], []
        for cluster in re.finditer(r'.[\u0300-\u036f]*', scan, re.S):
            value = unicodedata.normalize('NFC', cluster[0])
            canonical.append(value)
            positions.extend([cluster.span()] * len(value))
        scan = ''.join(canonical)
        spans = []
        for match in HONORIFIC_NAME.finditer(scan):
            if not self.is_protected(match['name']):
                spans.append(match.span('name'))

        cursor = 0
        current = None
        for token, _, _, tag in self.ner(scan) if scan.strip() else ():
            # Underthesea emits words but no offsets in CRF mode. Anchor on tokens in order.
            pattern = r'\s*'.join(map(re.escape, token.split()))
            match = re.match(r'\s*(' + pattern + ')', scan[cursor:]) if pattern else None
            if not match:
                # Do not let a failed match turn an unfinished multi-token name into a partial redaction.
                if tag == 'I-PER':
                    current = None
                self.uncertain = True
                break
            start, end = cursor + match.start(1), cursor + match.end(1)
            cursor = end
            if tag == 'I-PER' and current is not None:
                current = (current[0], end)
                continue
            if current is not None:
                spans.append(current)
            current = (start, end) if tag == 'B-PER' and token[:1].isupper() else None
        if current is not None:
            spans.append(current)

        selected = []
        for start, end in sorted(spans, key=lambda span: (span[0], -span[1])):
            candidate = scan[start:end]
            if self.is_protected(candidate):
                continue
            # A model-only, single Latin name without a person cue may be a school.
            if len(words(candidate)) == 1 and candidate.isascii() and not re.search(
                    r'\b(?:anh|chị|bạn|thầy|cô|tên)\s*$', scan[max(0, start-20):start], re.I):
                self.uncertain = True
            start, end = positions[start][0], positions[end - 1][1]
            if MARKER.search(text[start:end]):
                continue
            if not selected or start >= selected[-1][1]:
                selected.append((start, end))
            else:
                selected[-1] = (selected[-1][0], max(selected[-1][1], end))
        for start, end in reversed(selected):
            text = text[:start] + '[TEN]' + text[end:]
        return text, len(selected)

    def is_protected(self, name):
        tokens = words(name)
        return (not tokens or not all(token.isalpha() for token in tokens)
                or (len(tokens) == 1 and name.isupper()) or INSTITUTION_WORDS.search(name)
                or any(tokens[i:j] in self.protected for i in range(len(tokens))
                       for j in range(i + 1, len(tokens) + 1)))


class Segmenter:
    """Segment Vietnamese text locally while protecting the project vocabulary."""

    def __init__(self, phrases, stopwords):
        self.phrases = sorted({words(normalize(phrase)) for phrase in phrases}, key=lambda phrase: (-len(phrase), phrase))
        requested = {words(normalize(term)) for term in stopwords}
        self.stopwords = {
            term[0] for term in requested if len(term) == 1 and term[0] not in NEGATION | PROTECTED_TERMS
        }
        if len(self.stopwords) != len(requested):
            raise ValueError('STOPWORDS_REQUIRE_UNPROTECTED_SINGLE_WORDS')
        from underthesea import word_tokenize

        self.word_tokenize = word_tokenize

    def __call__(self, text):
        result = []
        # Keep numeric values intact and separate from adjacent model compounds.
        for part in re.split(r'(\b\d+(?:\.\d+)?(?:k|tr)?\b)', MARKER.sub(';', text)):
            if re.fullmatch(r'\d+(?:\.\d+)?(?:k|tr)?', part):
                result.append(part)
                continue
            for span in re.findall(r'[^\W_]+(?:[^\S\n\r]+[^\W_]+)*', part):
                segmented = self.word_tokenize(' '.join(words(span)), format='text', use_token_normalize=False)
                tokens = [token.replace('_', ' ') for token in segmented.split()]
                tokens = self.merge_phrases(tokens)
                result.extend('_'.join(token.split()) for token in tokens if token not in self.stopwords)
        return ' '.join(result)

    def merge_phrases(self, tokens):
        syllables = tuple(part for token in tokens for part in token.split())
        ends = {}
        offset = 0
        for token in tokens:
            end = offset + len(token.split())
            ends[offset] = end
            offset = end

        offset = 0
        while offset < len(syllables):
            phrase = next((p for p in self.phrases if syllables[offset:offset + len(p)] == p), ())
            end = offset + len(phrase) if phrase else ends.get(offset, offset + 1)
            # Leave room for a configured phrase starting inside a model token.
            if not phrase:
                split_terms = (self.stopwords & DISCOURSE_FILLERS) | TECHNICAL_TERMS
                if syllables[offset] in split_terms:
                    end = offset + 1
                for index in range(offset + 1, end):
                    if (syllables[index] in split_terms
                            or any(syllables[index:index + len(p)] == p for p in self.phrases)):
                        end = index
                        break
            yield ' '.join(syllables[offset:end])
            offset = end
