"""Clean grouped Vietnamese research CSVs locally with Python 3.10+."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from difflib import SequenceMatcher
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import sys
import time
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from text_rules import MARKER, PersonRedactor, Segmenter, clean_characters, contains_phrase, language, light_text, normalize, redact, words, early_noise
from teencode import TeencodeNormalizer, load_resources


FIELDS = ('record_id', 'platform', 'content_type', 'source_id', 'parent_id', 'source_url',
          'published_at', 'collected_at', 'original_text', 'collection_method',
          'permission_basis', 'source_type', 'collector_id')
PLATFORMS = {'facebook', 'tiktok', 'youtube', 'website'}
CONTENT_TYPES = {'post', 'comment', 'reply', 'video', 'article', 'page', 'caption', 'review'}
METADATA = {
    'collection_method': {'api', 'manual', 'scraping', 'crawl', 'web', 'export', 'public_web', 'apify_scraper'},
    'permission_basis': {'official_api', 'public', 'public_data', 'public_content', 'public_post',
                         'public_page', 'consent', 'explicit_consent', 'open_license', 'unknown'},
    'source_type': {'unknown', 'personal', 'community', 'official', 'institution', 'news',
                    'education', 'agency', 'public_group', 'public_page', 'forum', 'blog',
                    'student', 'university', 'government', 'individual', 'media', 'social_media'},
}
METADATA_ALIASES = {
    'collection_method': {'thủ công có chọn lọc': 'manual', 'thủ công': 'manual'},
    'permission_basis': {'dữ liệu công khai trên nền tảng': 'public_data', 'dữ liệu công khai': 'public_data'},
    'source_type': {'mạng xã hội': 'social_media'},
}
HOSTS = {'facebook': {'facebook.com', 'fb.watch', 'fb.com'}, 'tiktok': {'tiktok.com'},
         'youtube': {'youtube.com', 'youtu.be', 'youtube-nocookie.com'}}
VN_TIME = timezone(timedelta(hours=7))
STATUSES = ('PASS', 'REVIEW', 'DROP')
STATUS_FILES = {'PASS': 'chi_tiet/da_dat.csv', 'REVIEW': 'chi_tiet/review_details.csv', 'DROP': 'chi_tiet/da_loai.csv'}
EXTRA_FIELDS = ('row_ref', 'input_index', 'input_line', 'source_group', 'url_status', 'language',
                'cleaned_text', 'analysis_text', 'pii_types', 'status', 'reasons',
                'duplicate_of', 'near_matches', 'source_id_role', 'automatic_status', 'automatic_reasons',
                'review_decision', 'reviewer', 'review_notes', 'run_id', 'identity_adjustment',
                'teencode_changes', 'teencode_uncertain', 'processing_notes', 'is_qa_sample', 'drop_reason', 'drop_reason_codes', 'review_reason', 'input_record_id')
TEENCODE_FIELDS = ('row_ref', 'field', 'token', 'replacement', 'candidates', 'action', 'rule')
ERROR_FIELDS = ('row_ref', 'input_index', 'input_line', 'field', 'error_code')
CHECK_FIELDS = ('row_ref', 'input_index', 'input_line', 'platform', 'source_group', 'status',
                'reasons', 'duplicate_of', 'near_matches', 'sampled', 'flagged_for_review',
                'reviewer', 'decision', 'notes', 'run_id')


LIGHT_FIELDS = ('record_id', 'platform', 'content_type', 'published_at', 'original_text', 'cleaned_text', 'status')
HEAVY_FIELDS = ('record_id', 'platform', 'content_type', 'published_at', 'original_text', 'analysis_text', 'status')
REVIEW_FIELDS = LIGHT_FIELDS + ('review_reason', 'decision', 'reviewer', 'notes')


REASON_MESSAGES = {
    'BEFORE_CUTOFF': 'Ngày đăng trước mốc thời gian được phép thu thập.',
    'EMPTY_OR_NO_WORDS': 'Dòng rỗng hoặc chỉ có emoji/ký hiệu, không có nội dung để phân tích.',
    'LOW_INFORMATION': 'Chỉ có lời cảm thán/tương tác, không cung cấp thông tin nghiên cứu.',
    'LANG_ENGLISH_DOMINANT': 'Nội dung chủ yếu bằng tiếng Anh, không đáp ứng yêu cầu tiếng Việt.',
    'LANG_NON_VI': 'Nội dung được nhận diện là ngôn ngữ khác, không đáp ứng yêu cầu tiếng Việt.',
    'OUTSIDE_JAPAN': 'Nội dung nói về học tập/làm việc ở nước khác, không có dấu hiệu thuộc phạm vi Nhật.',
    'OFF_TOPIC_CLEAR': 'Nội dung ngoài phạm vi du học hoặc làm việc ở Nhật.',
    'SPAM_CLEAR': 'Có dấu hiệu spam/quảng cáo rõ ràng theo quy tắc lọc.',
    'CSV_COLUMN_COUNT': 'Số cột của dòng CSV không đúng cấu trúc nên không thể xác định dữ liệu an toàn.',
    'RELEVANCE_UNCERTAIN': 'Chưa đủ ngữ cảnh xác nhận liên quan du học/làm việc ở Nhật. Cần đối chiếu bài hoặc bình luận gốc.',
    'TEENCODE_UNCERTAIN': 'Có từ viết tắt nhiều nghĩa chưa xác định được. Cần đọc ngữ cảnh trước khi giữ.',
    'PII_UNCERTAIN': 'Nghi còn thông tin cá nhân hoặc nhận nhầm tên. Cần đối chiếu phần đã che với bản gốc nội bộ.',
    'LANG_SHORT': 'Câu quá ngắn để xác định ngôn ngữ. Cần đọc thêm ngữ cảnh.',
    'LANG_LOW_EVIDENCE': 'Chưa đủ dấu hiệu xác nhận tiếng Việt. Cần kiểm tra nội dung.',
    'LANG_UNACCENTED': 'Câu không dấu nên chưa xác định chắc ngôn ngữ. Cần kiểm tra cách đọc.',
    'LANG_MIXED': 'Câu trộn nhiều ngôn ngữ. Cần xác nhận tiếng Việt vẫn là ngôn ngữ chính.',
    'LANG_LIKELY_NON_VI': 'Nghi nội dung chủ yếu bằng ngôn ngữ khác. Cần kiểm tra trước khi giữ/loại.',
    'SPAM_POSSIBLE': 'Có dấu hiệu quảng cáo nhưng chưa chắc. Cần phân biệt lời quảng cáo với câu hỏi hoặc trích dẫn.',
    'PUBLISHED_AT_MISSING': 'Thiếu ngày đăng nên chưa kiểm tra được mốc thời gian. Cần bổ sung ngày có căn cứ vào bản sao CSV.',
    'PUBLISHED_AT_INVALID': 'Ngày đăng sai định dạng hoặc không tồn tại. Cần sửa ngày trong bản sao CSV rồi chạy lại.',
    'COLLECTED_AT_MISSING': 'Thiếu ngày thu thập. Cần bổ sung thông tin nguồn trong bản sao CSV.',
    'COLLECTED_AT_INVALID': 'Ngày thu thập không hợp lệ. Cần sửa trong bản sao CSV rồi chạy lại.',
    'COLLECTED_BEFORE_PUBLICATION': 'Ngày thu thập sớm hơn ngày đăng. Cần kiểm tra lại hai mốc ngày.',
    'URL_MISSING': 'Thiếu đường dẫn nguồn. Cần bổ sung để đối chiếu nội dung.',
    'URL_INVALID': 'Đường dẫn nguồn không hợp lệ. Cần sửa đường dẫn trong bản sao CSV.',
    'URL_PLATFORM_MISMATCH': 'Tên miền của đường dẫn không khớp nền tảng khai báo. Cần kiểm tra nguồn.',
    'PLATFORM_UNKNOWN': 'Nền tảng chưa được nhận diện. Cần sửa giá trị platform theo định dạng quy định.',
    'CONTENT_TYPE_UNKNOWN': 'Loại nội dung chưa được nhận diện. Cần sửa giá trị content_type.',
    'RECORD_ID_MISSING': 'Thiếu mã bản ghi ở đầu vào. Cần bổ sung mã để truy vết dữ liệu.',
    'RECORD_ID_CONFLICT': 'Một mã bản ghi đầu vào được dùng cho các nội dung khác nhau. Cần sửa mã bị trùng.',
    'ENTITY_TEXT_CONFLICT': 'Một mã nội dung gốc có nhiều phiên bản văn bản. Cần đối chiếu nguồn để chọn bản đúng.',
    'ID_PRECISION_LOST': 'Mã nguồn bị làm tròn hoặc mất chữ số. Cần đối chiếu mã gốc, không tự đoán lại.',
    'METADATA_WITHHELD': 'Thông tin thu thập/nguồn chưa đúng giá trị quy định. Cần kiểm tra metadata đầu vào.',
    'MANUAL_ESCALATE': 'Người duyệt chọn Để sau; chưa có quyết định cuối cùng.',
    'MANUAL_DROP': 'Người duyệt đã chọn Loại.',
}


def describe_reasons(codes, row=None, cutoff=None):
    """Readable explanations, separate from the machine codes used for processing."""
    row = row or {}
    messages = []
    for code in dict.fromkeys(codes.split('|')):
        if not code or code == 'PASS':
            continue
        if code == 'BEFORE_CUTOFF' and cutoff:
            message = f"Ngày đăng {row.get('published_at', '')} trước mốc {cutoff}; không đủ điều kiện thời gian."
        elif code.startswith('DUP_EXACT_POSSIBLE'):
            message = 'Nghi trùng nội dung nhưng thông tin nguồn chưa đủ hợp lệ. Cần kiểm tra bản đối chiếu.'
        elif code.startswith(('DUP_EXACT_', 'DUP_ENTITY_', 'DUP_NEAR_COPY_')):
            message = 'Bản sao của nội dung khác đã được giữ làm đại diện; loại để tránh đếm lặp.'
        elif code.startswith('DUP_NEAR_'):
            message = 'Nội dung gần giống dòng khác. Cần kiểm tra phủ định, số liệu và ý chính trước khi quyết định.'
        else:
            message = REASON_MESSAGES.get(code, 'Cần kiểm tra điều kiện dữ liệu chưa được nhận diện: ' + code)
        if code == 'TEENCODE_UNCERTAIN' and row.get('teencode_uncertain'):
            message += ' Từ cần kiểm tra: ' + row['teencode_uncertain'] + '.'
        if code.startswith('DUP_'):
            reference = row.get('duplicate_of') or row.get('near_matches')
            if reference:
                message += ' Tham chiếu trong bản chi tiết: ' + reference + '.'
        if code in {'MANUAL_DROP', 'MANUAL_ESCALATE'} and row.get('review_notes'):
            message += ' Ghi chú người duyệt: ' + row['review_notes']
        messages.append(message)
    return ' | '.join(messages)


class InputError(Exception):
    """An error with a fixed code safe to display."""


@dataclass
class Entry:
    raw: dict
    input_index: int
    line: int
    shared: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    reject: list = field(default_factory=list)
    review: list = field(default_factory=list)
    duplicates: list = field(default_factory=list)
    near: list = field(default_factory=list)
    entity: tuple = ()
    group: tuple = ()
    fingerprint: str = ''
    normalized_text: str = ''
    manual_review: dict = field(default_factory=dict)
    teencode_events: list = field(default_factory=list)

    @property
    def ref(self):
        return f'F{self.input_index:03d}-L{self.line:07d}'

    @property
    def status(self):
        if self.reject:
            return 'DROP'
        if self.review:
            return 'REVIEW'
        return 'PASS'

    def issue(self, column, code, *, hard=False):
        self.errors.append((column, code))
        (self.reject if hard else self.review).append(code)


class Aliases:
    def __init__(self):
        self.values = defaultdict(dict)

    def __call__(self, prefix, key):
        if not key:
            return ''
        values = self.values[prefix]
        return values.setdefault(key, f'{prefix}{len(values) + 1:06d}')


def parse_date(value):
    value = value.strip()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return date.fromisoformat(value)
    if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}', value):
        return datetime.strptime(value, '%d/%m/%Y').date()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?', value):
        timestamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return timestamp.astimezone(VN_TIME).date() if timestamp.tzinfo else timestamp.date()
    raise ValueError('INVALID_DATE')


def inspect_url(value, platform):
    if not value:
        return 'URL_MISSING', None
    if re.search(r'[\s\\<>"{}|^`\x00-\x1f\x7f]|%(?![a-fA-F0-9]{2})', value):
        return 'URL_INVALID', None
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or '').rstrip('.').encode('idna').decode('ascii')
        port = parsed.port
    except (ValueError, UnicodeError):
        return 'URL_INVALID', None
    labels = host.split('.')
    valid_host = len(labels) > 1 and all(
        re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels
    ) and any(char.isalpha() for char in labels[-1])
    if (parsed.scheme not in {'http', 'https'} or not valid_host or len(host) > 253
            or port == 0 or parsed.username is not None or parsed.password is not None):
        return 'URL_INVALID', None
    if platform in HOSTS and not any(host == root or host.endswith('.' + root) for root in HOSTS[platform]):
        return 'URL_PLATFORM_MISMATCH', None
    return 'URL_SYNTAX_OK', (host, parsed)


def identify(raw, platform, kind, url_info, input_index):
    """Return scoped identity of the item, optional parent and sampling source."""
    host, parsed = url_info or ('', None)
    site = host.removeprefix('www.')
    item_id = raw['source_id'].strip()
    parent_id = raw['parent_id'].strip()
    kind_key = 'comment' if kind in {'comment', 'reply'} else kind
    if container_id(raw, platform, kind, url_info):
        item_id = ''  # The collector supplied the video ID, not a native comment ID.
    scope = ((platform, site) if site else (platform, 'file', input_index)) if platform == 'website' else (platform,)
    entity = (*scope, kind_key, item_id) if item_id else ()
    parent_kind = {'youtube': 'video', 'facebook': 'post', 'tiktok': 'video', 'website': 'article'}
    parent = (*scope, parent_kind[platform], parent_id) if platform in parent_kind and parent_id else ()
    if platform == 'youtube' and kind_key == 'comment' and not parent and parsed:
        query = parse_qs(parsed.query)
        video_id = (query.get('v', [''])[0] if parsed.path == '/watch' else '')
        if not video_id and (host == 'youtu.be' or parsed.path.startswith(('/shorts/', '/embed/', '/live/'))):
            video_id = parsed.path.rstrip('/').rsplit('/', 1)[-1]
        if re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            return entity, parent, ('youtube', 'video', video_id)
    if platform == 'website' and site:
        return entity, parent, ('website', site)
    if kind_key == 'comment' and parent:
        return entity, parent, parent
    if entity and kind_key in {'post', 'video', 'article', 'page'}:
        return entity, parent, entity
    if parsed:
        # Query and fragment can contain tracking and comment IDs. Preserve FB permalink IDs internally.
        params = parse_qs(parsed.query)
        post_key = ()
        if platform == 'facebook' and parsed.path.rstrip('/') in {'/story.php', '/permalink.php'}:
            post_key = tuple(params.get(key, [''])[0] for key in ('id', 'story_fbid'))
        return entity, parent, (platform, 'url', site, parsed.path.rstrip('/'), post_key)
    return entity, parent, (platform, 'unresolved', input_index)


def container_id(raw, platform, kind, url_info):
    if platform != 'tiktok' or kind not in {'comment', 'reply'} or not url_info:
        return False
    match = re.fullmatch(r'/@[^/]+/video/(\d+)/?', url_info[1].path)
    return bool(match and raw['source_id'].strip() == raw['parent_id'].strip() == match[1])


def repair_rounded_ids(entry, platform, kind, url_info):
    """Recover rounded numeric IDs only from an explicit matching URL component."""
    raw = entry.raw.copy()
    candidates = {}
    if platform == 'facebook' and kind in {'comment', 'reply'} and url_info:
        parsed = url_info[1]
        params = parse_qs(parsed.query)
        candidates['source_id'] = params.get('reply_comment_id', params.get('comment_id', ['']))[0]
        post = re.search(r'/(?:posts|videos)/(\d+)/?$', parsed.path)
        candidates['parent_id'] = post[1] if post else params.get('story_fbid', [''])[0]
    adjustments = []
    for key in ('source_id', 'parent_id'):
        value = raw[key].strip()
        if not re.fullmatch(r'\d+(?:\.\d+)?[eE]\+?\d{1,3}', value):
            continue
        candidate = candidates.get(key, '')
        rounded = Decimal(value)
        tolerance = Decimal(10) ** rounded.as_tuple().exponent / 2
        if re.fullmatch(r'\d{1,30}', candidate) and abs(Decimal(candidate) - rounded) <= tolerance:
            raw[key] = candidate
            adjustments.append(key + '_FROM_URL')
        else:
            raw[key] = ''
            entry.issue(key, 'ID_PRECISION_LOST')
            adjustments.append(key + '_WITHHELD')
    entry.shared['identity_adjustment'] = '|'.join(adjustments)
    return raw


def read_inputs(paths):
    entries, has_keyword = [], False
    for index, path in enumerate(paths, 1):
        line = 1
        try:
            with path.open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.reader(stream, strict=True)
                header = next(reader, [])
                if tuple(header[:len(FIELDS)]) != FIELDS or len(header) != len(set(header)):
                    raise InputError(f'F{index:03d}-L0000001 CSV_HEADER_INVALID')
                has_keyword |= 'search_keyword' in header
                while True:
                    line = reader.line_num + 1
                    row = next(reader, None)
                    if row is None:
                        break
                    if not row:
                        continue
                    if len(row) != len(header):
                        entry = Entry(dict.fromkeys(header, ''), index, line)
                        entry.issue('csv', 'CSV_COLUMN_COUNT', hard=True)
                    else:
                        entry = Entry(dict(zip(header, row)), index, line)
                    entries.append(entry)
        except (csv.Error, UnicodeError) as exc:
            raise InputError(f'F{index:03d}-L{line:07d} CSV_PARSE_OR_ENCODING_ERROR') from exc
        except OSError as exc:
            raise InputError(f'F{index:03d} CSV_READ_FAILED') from exc
    return entries, has_keyword


def prepare(entry, config, redact_names, aliases, teencode):
    r = entry.raw
    out = entry.shared
    if entry.reject:  # An ill-shaped CSV row has no defensible field mapping.
        entry.group = ('unknown', 'unresolved', entry.input_index)
        out.update(platform='unknown', source_group=aliases('SRC', entry.group))
        return

    noise_reason = early_noise(r['original_text'], config['noise_phrases'])
    if noise_reason:
        entry.reject.append(noise_reason)
        entry.group = ('noise', entry.input_index)
        out.update(original_text='', cleaned_text='', analysis_text='',
                   processing_notes='Loại nội dung rỗng/chỉ tương tác trước bước làm sạch.')
        return

    platform = r['platform'].strip().casefold()
    kind = r['content_type'].strip().casefold()
    if platform not in PLATFORMS:
        platform = 'unknown'
        entry.issue('platform', 'PLATFORM_UNKNOWN')
    if kind not in CONTENT_TYPES:
        kind = 'unknown'
        entry.issue('content_type', 'CONTENT_TYPE_UNKNOWN')
    record_id = r['record_id'].strip()
    if not record_id:
        entry.issue('record_id', 'RECORD_ID_MISSING')
    url_status, url_info = inspect_url(r['source_url'].strip(), platform)
    if url_status != 'URL_SYNTAX_OK':
        entry.issue('source_url', url_status)
    identity = repair_rounded_ids(entry, platform, kind, url_info)
    entry.entity, parent, entry.group = identify(identity, platform, kind, url_info, entry.input_index)
    out.update(platform=platform, content_type=kind, record_id=aliases('REC', record_id),
               source_id=aliases('ENT', entry.entity), parent_id=aliases('ENT', parent),
               source_url='', url_status=url_status, source_group=aliases('SRC', entry.group),
               source_id_role='container' if container_id(r, platform, kind, url_info) else ('item' if entry.entity else 'missing'),
               collector_id=aliases('TV', r['collector_id'].strip()))
    for key, allowed in METADATA.items():
        value = r[key].strip().casefold()
        value = METADATA_ALIASES.get(key, {}).get(value, value)
        out[key] = value if value in allowed else ''
        if value and value not in allowed:
            entry.issue(key, 'METADATA_WITHHELD')

    for key in ('published_at', 'collected_at'):
        try:
            parsed = parse_date(r[key])
        except (ValueError, OverflowError):
            entry.issue(key, f'{key.upper()}_{"INVALID" if r[key].strip() else "MISSING"}')
            continue
        out[key] = parsed.isoformat()
        if key == 'published_at' and parsed < config['min_published_date']:
            entry.reject.append('BEFORE_CUTOFF')
    if out.get('collected_at', '') and out.get('published_at', '') > out['collected_at']:
        entry.issue('collected_at', 'COLLECTED_BEFORE_PUBLICATION')

    original, pii = redact(r['original_text'], redact_names, config['advertiser_names'])
    keyword, keyword_pii = redact(r.get('search_keyword', ''), redact_names, config['advertiser_names'])
    normalized, events = teencode(original)
    entry.teencode_events = [dict(field='original_text', **event) for event in events]
    cleaned = light_text(normalized, {})
    linguistic_text = clean_characters(normalized, {})
    out['teencode_changes'] = ' | '.join(dict.fromkeys(
        e['token'] + ' → ' + e['replacement'] for e in events if e['action'] == 'REPLACE'))
    out['teencode_uncertain'] = ' | '.join(dict.fromkeys(
        e['token'] + ' (' + e['candidates'] + ')' for e in events if e['action'] == 'REVIEW'))
    if out['teencode_uncertain']:
        entry.review.append('TEENCODE_UNCERTAIN')
    entry.normalized_text = linguistic_text
    tokens = words(linguistic_text)
    raw_normalized = normalize(r['original_text'])
    entry.fingerprint = ' '.join(raw_normalized.casefold().split())
    out.update(original_text=original, cleaned_text=cleaned,
               search_keyword=keyword, pii_types='|'.join(sorted(set(pii + keyword_pii))))
    all_pii = sorted(set(pii + keyword_pii))
    if 'PII_UNCERTAIN' in all_pii:
        entry.review.append('PII_UNCERTAIN')
    actions = [f'Đã che [{kind}]' for kind in all_pii if kind != 'PII_UNCERTAIN']
    if out['teencode_changes']:
        actions.append(out['teencode_changes'])
    out['processing_notes'] = ' | '.join(actions)
    if not tokens:
        return

    lang, lang_reason = language(linguistic_text, config['min_language_words'], config.get('academic_names', []))
    out['language'] = lang
    if lang in {'en', 'other'}:
        entry.reject.append(lang_reason)
    elif lang_reason:
        entry.review.append(lang_reason)


def classify_topic(entry, config):
    tokens = words(entry.normalized_text)
    if not tokens:
        return
    study = contains_phrase(tokens, config['study_terms'])
    japan = contains_phrase(tokens, config['japan_terms'])
    context = contains_phrase(tokens, config['context_terms'])
    strong_spam = contains_phrase(tokens, config['spam_strong_terms'])
    spam_cue = contains_phrase(tokens, config['spam_suspect_terms'])
    academic_name = contains_phrase(tokens, config.get('academic_names', []))
    school_request = contains_phrase(tokens, ('xin review', 'xin tí review', 'xin ít review',
                                              'ai review', 'hỏi về trường', 'review trường'))
    admission_question = (contains_phrase(tokens, ('trường', 'đại học')) and
                          contains_phrase(tokens, ('tuyển sinh', 'thi đầu vào', 'điều kiện')) and
                          contains_phrase(tokens, ('cho em hỏi', 'cho mình hỏi', 'có yêu cầu', 'có bắt buộc', 'bao nhiêu', 'được không')))
    if school_request and (academic_name or (japan and contains_phrase(tokens, ('trường', 'đại học')))):
        study = japan = True
    if admission_question and japan:
        study = True
        # A genuine admissions question is not advertising just because it says tuyển sinh.
        spam_cue = contains_phrase(tokens, [p for p in config['spam_suspect_terms'] if p != 'tuyển sinh'])
    contextual_cue = contains_phrase(tokens, ('cảnh báo', 'lừa đảo', 'không bấm', 'không phải',
                                                'đừng', 'quảng cáo', 'họ nói'))
    # Advertising cues can be quoted or negated in genuine accounts of studying abroad.
    if strong_spam and not contextual_cue and not (study and japan):
        entry.reject.append('SPAM_CLEAR')
    elif strong_spam or spam_cue:
        entry.review.append('SPAM_POSSIBLE')
    if not (study and japan):
        if study and not japan and contains_phrase(tokens, config.get('other_destinations', [])):
            entry.reject.append('OUTSIDE_JAPAN')
        elif not (study or japan or context or contextual_cue) and contains_phrase(tokens, config['off_topic_terms']):
            entry.reject.append('OFF_TOPIC_CLEAR')
        else:
            entry.review.append('RELEVANCE_UNCERTAIN')


def scope_reason(first, second):
    return 'IN_SOURCE' if first.group == second.group else 'CROSS_SOURCE'


def find_duplicates(entries, config):
    records, entities, exact = defaultdict(list), defaultdict(list), defaultdict(list)
    for entry in entries:
        if entry.shared.get('record_id'):
            records[entry.shared['record_id']].append(entry)
        if entry.entity and entry.shared['platform'] != 'unknown' and entry.shared['content_type'] != 'unknown':
            entities[entry.entity].append(entry)
        if entry.fingerprint and not entry.reject:
            exact[entry.fingerprint].append(entry)

    for group in records.values():
        if len(group) > 1 and len({(e.entity, e.fingerprint) for e in group}) > 1:
            for entry in group:
                entry.issue('record_id', 'RECORD_ID_CONFLICT')

    # A different text for the same native ID can be an edit or an identity conflict.
    for group in entities.values():
        if len({entry.fingerprint for entry in group}) > 1:
            for entry in group:
                entry.review.append('ENTITY_TEXT_CONFLICT')
                entry.duplicates.extend(other.ref for other in group if other is not entry)
        versions = defaultdict(list)
        for entry in group:
            if entry.fingerprint and not entry.reject:
                versions[entry.fingerprint].append(entry)
        for version in versions.values():
            reject_copies(version, 'DUP_ENTITY')

    for fingerprint, group in exact.items():
        remaining = [entry for entry in group if not entry.reject]
        if len(remaining) < 2:
            continue
        # Exact copies do not depend on sentence length. Invalid metadata cannot
        # establish which copy is eligible for the final dataset.
        eligible = [entry for entry in remaining if not entry.errors]
        reject_copies(eligible, 'DUP_EXACT')
        for entry in remaining:
            if entry.reject or not entry.errors:
                continue
            other = remaining[int(remaining[0] is entry)]
            entry.review.append('DUP_EXACT_POSSIBLE_' + scope_reason(entry, other))
            entry.duplicates.append(other.ref)

    # An inverted index bounds comparisons to pairs sharing a consecutive two-word sequence.
    index = defaultdict(list)
    for entry in entries:
        if entry.reject:
            continue
        tokens = words(entry.fingerprint)
        if len(tokens) < config['min_near_words']:
            continue
        bigrams = set(zip(tokens, tokens[1:]))
        candidates = {other.ref: (other, terms) for bigram in bigrams for other, terms in index[bigram]}
        for other, terms in sorted(candidates.values(), key=lambda pair: pair[0].ref):
            if entry.fingerprint == other.fingerprint:
                continue
            matcher = SequenceMatcher(None, terms, tokens, autojunk=False)
            if matcher.real_quick_ratio() < config['near_similarity']:
                continue
            score = matcher.ratio()
            if score >= config['near_similarity']:
                reason = 'DUP_NEAR_' + scope_reason(entry, other)
                if tokens == terms and not entry.review and not other.review:
                    entry.reject.append('DUP_NEAR_COPY_' + scope_reason(entry, other))
                    entry.duplicates.append(other.ref)
                    break
                entry.review.append(reason)
                other.review.append(reason)
                entry.near.append(f'{other.ref}={score:.3f}')
                other.near.append(f'{entry.ref}={score:.3f}')
        if not entry.reject:
            for bigram in bigrams:
                index[bigram].append((entry, tokens))


def reject_copies(entries, reason):
    ordered = sorted(entries, key=lambda entry: (len(entry.review), entry.input_index, entry.line))
    for entry in ordered[1:]:
        entry.reject.append(reason + '_' + scope_reason(entry, ordered[0]))
        entry.duplicates.append(ordered[0].ref)


def write_csv(path, columns, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            # Encode formula-like user strings as literal text for spreadsheet import.
            safe = {key: "'" + value if isinstance(value, str) and value.lstrip().startswith(
                ('=', '+', '-', '@')) else value for key, value in row.items()}
            writer.writerow(safe)


def publish(directory, output):
    for attempt in range(4):
        try:
            directory.rename(output)
            return
        except PermissionError:
            if attempt == 3 or output.exists():
                raise
            time.sleep(0.15 * (attempt + 1))



def read_review_rows(path):
    """Resolve the compact review sheet against its run-bound internal manifest."""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or ())
        incoming = list(reader)
    if {'row_ref', 'run_id', 'decision', 'reviewer', 'notes'} <= fields:
        return incoming  # Existing internal decision ledgers remain supported.
    if not set(REVIEW_FIELDS) <= fields:
        raise InputError('REVIEW_HEADER_INVALID')
    detail_path = path.parent / 'chi_tiet' / 'review_details.csv'
    if not detail_path.is_file():
        raise InputError('REVIEW_DETAILS_MISSING')
    with detail_path.open(encoding='utf-8-sig', newline='') as stream:
        canonical = {r['record_id']: r for r in csv.DictReader(stream)}
    result, seen = [], set()
    for row in incoming:
        record_id = row.get('record_id')
        if record_id in seen or record_id not in canonical:
            raise InputError('REVIEW_SOURCE_MISMATCH_OR_DUPLICATE')
        seen.add(record_id)
        original = canonical[record_id]
        # Decisions are editable; the displayed source/text fields must stay intact.
        if any(row.get(k, '') != original.get(k, '') for k in LIGHT_FIELDS):
            raise InputError('REVIEW_SOURCE_MISMATCH_OR_DUPLICATE')
        result.append(original | {k: row.get(k, '') for k in ('decision', 'reviewer', 'notes')})
    return result

def apply_reviews(entries, path, run_id, redact_names, config):
    """Apply only decisions bound to this exact input, configuration and rule version."""
    if path is None:
        return
    by_ref = {entry.ref: entry for entry in entries}
    seen = set()
    incoming = read_review_rows(path)
    ledger = path.parent / 'chi_tiet' / 'lich_su_duyet.csv'
    carried = []
    if ledger.is_file():
        incoming_refs = {r.get('row_ref') for r in incoming}
        with ledger.open(encoding='utf-8-sig', newline='') as history:
            carried = [r for r in csv.DictReader(history) if r.get('row_ref') not in incoming_refs]
    for row in carried + incoming:
        ref = row.get('row_ref')
        if ref in seen or ref not in by_ref or row.get('run_id') != run_id:
            raise InputError('REVIEW_SOURCE_MISMATCH_OR_DUPLICATE')
        seen.add(ref)
        decision = (row.get('decision') or '').strip().upper()
        if not decision:
            continue
        if decision not in {'KEEP', 'DROP', 'ESCALATE'} or not (row.get('reviewer') or '').strip():
            raise InputError('REVIEW_DECISION_OR_REVIEWER_INVALID')
        entry = by_ref[ref]
        if decision == 'KEEP' and (entry.reject or entry.errors or not entry.shared.get('analysis_text')):
            raise InputError('REVIEW_KEEP_REQUIRES_VALID_NONDROP_ROW')
        notes, _ = redact(row.get('notes') or '', redact_names, config['advertiser_names'])
        entry.manual_review = dict(review_decision=decision, reviewer=row['reviewer'].strip(),
                                   review_notes=notes, review_order=len(seen))
        if decision == 'KEEP':
            entry.review.clear()
        elif decision == 'DROP':
            entry.reject.append('MANUAL_DROP')
        else:
            entry.review.append('MANUAL_ESCALATE')


def run(inputs, config, output, *, local_review=False, decisions=None, progress=None):
    def notify(stage, done=0, total=0):
        if progress is not None:
            progress(stage, done, total)
    notify('Đọc dữ liệu và tải bộ xử lý')
    if output.exists():
        raise InputError('OUTPUT_ALREADY_EXISTS')
    try:
        teencode = TeencodeNormalizer(config['teencode'], config['replacements'], config['protected_names'])
    except (KeyError, TypeError, ValueError) as exc:
        raise InputError('CONFIG_TEENCODE_INVALID') from exc
    try:
        segmenter = Segmenter(config['phrases'], config['stopwords'])
        redact_names = PersonRedactor([*config.get('protected_names', []), *config['stopwords'],
                                      *config['replacements'], *teencode.name_protections],
                                     entity_names=[*config['protected_names'], *config['academic_names']])
    except ValueError as exc:
        raise InputError('CONFIG_STOPWORDS_INVALID') from exc
    except ImportError as exc:
        raise InputError('UNDERTHESEA_LOAD_FAILED. Use the project Python in .venv and install cleaning_pipeline/requirements.txt.') from exc
    entries, has_keyword = read_inputs(inputs)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode())
    digest.update(version('underthesea').encode())
    for filename in ('clean.py', 'text_rules.py', 'teencode.py', 'fast_ner.py'):
        digest.update(Path(__file__).with_name(filename).read_bytes())
    for entry in entries:
        digest.update(json.dumps([entry.ref, entry.raw], sort_keys=True).encode())
    run_id = digest.hexdigest()
    # BEGIN reviewer-name compatibility
    if decisions is not None:
        from review_compat import compatible_review_run_id
        run_id = compatible_review_run_id(inputs, config, entries, decisions, run_id)
    # END reviewer-name compatibility
    stages = []
    remaining = len(entries)
    counted_rejections = set()

    def record_stage(name, codes=None):
        nonlocal remaining
        new = [entry for entry in entries if entry.reject and entry.ref not in counted_rejections
               and (codes is None or entry.reject[0] in codes)]
        counted_rejections.update(entry.ref for entry in new)
        causes = Counter(entry.reject[0] for entry in new)
        stages.append(dict(step=name, entries_before=remaining, removed=len(new),
                           entries_after=remaining - len(new),
                           reasons='|'.join(f'{code}={count}' for code, count in sorted(causes.items()))))
        remaining -= len(new)

    record_stage('read_csv')
    aliases = Aliases()
    for index, entry in enumerate(entries):
        notify('Làm sạch và ẩn danh', index, len(entries))
        prepare(entry, config, redact_names, aliases, teencode)
    notify('Làm sạch và ẩn danh', len(entries), len(entries))
    # Attribute overlapping rules to the earliest filter in the requested sequence.
    record_stage('empty_or_low_information', {'EMPTY_OR_NO_WORDS', 'LOW_INFORMATION'})
    record_stage('published_date', {'BEFORE_CUTOFF'})
    record_stage('language', {'LANG_ENGLISH_DOMINANT', 'LANG_NON_VI'})
    for entry in entries:
        classify_topic(entry, config)
    record_stage('relevance_and_spam')
    notify('Kiểm tra trùng lặp')
    find_duplicates(entries, config)
    record_stage('duplicates')
    record_stage('anonymize_and_normalize')
    for index, entry in enumerate(entries):
        notify('Tách từ và bỏ từ dừng', index, len(entries))
        if 'CSV_COLUMN_COUNT' not in entry.reject:
            entry.shared['analysis_text'] = segmenter(entry.normalized_text)
    notify('Tách từ và bỏ từ dừng', len(entries), len(entries))
    record_stage('segment_compounds_stopwords')
    for entry in entries:
        entry.shared.update(automatic_status=entry.status,
                            automatic_reasons='|'.join(dict.fromkeys(entry.reject + entry.review)) or 'PASS', run_id=run_id)
    apply_reviews(entries, decisions, run_id, redact_names, config)
    record_stage('manual_review')
    eligible_qa = [e for e in entries if e.status == 'PASS']
    ranked_qa = sorted(eligible_qa, key=lambda e: hashlib.sha256(
        f"{config['sample_seed']}:qa:{e.ref}".encode()).digest())
    sampled = {e.ref for e in ranked_qa[:config['quality_sample_size']]}
    source_totals = []
    for group in dict.fromkeys(e.group for e in entries):
        group_entries = [e for e in entries if e.group == group]
        source_totals.append(dict(source_group=group_entries[0].shared.get('source_group', ''),
                                 population=len(group_entries), sampled=sum(e.ref in sampled for e in group_entries)))
    rows, errors, check = defaultdict(list), [], []
    local_rows = []
    for entry in entries:
        location = dict(row_ref=entry.ref, input_index=entry.input_index, input_line=entry.line)
        entry.shared['input_record_id'] = entry.shared.get('record_id', '')
        entry.shared['record_id'] = 'R' + hashlib.sha256(f'{run_id}:{entry.ref}'.encode()).hexdigest()[:16]
        entry.shared['is_qa_sample'] = entry.ref in sampled
        entry.shared['drop_reason_codes'] = '|'.join(dict.fromkeys(entry.reject)) if entry.status == 'DROP' else ''
        reason_context = entry.shared | entry.manual_review | dict(duplicate_of='|'.join(entry.duplicates), near_matches='|'.join(entry.near))
        entry.shared['drop_reason'] = describe_reasons(entry.shared['drop_reason_codes'], reason_context, config['min_published_date'])
        entry.shared['review_reason'] = describe_reasons('|'.join(entry.review), reason_context) if entry.status == 'REVIEW' else ''
        details = dict(status=entry.status, reasons='|'.join(dict.fromkeys(entry.reject + entry.review)) or 'PASS',
                       duplicate_of='|'.join(dict.fromkeys(entry.duplicates)),
                       near_matches='|'.join(entry.near))
        rows[entry.status].append(entry.shared | location | details | entry.manual_review)
        if local_review:
            local_rows.append(entry.shared | location | details | dict(source_url=entry.raw.get('source_url', '')))
        errors.extend(location | dict(field=key, error_code=code) for key, code in entry.errors)
        if entry.status == 'REVIEW' or entry.manual_review:
            check.append(location | details | dict(platform=entry.shared.get('platform', ''),
                         source_group=entry.shared['source_group'], sampled=int(entry.ref in sampled),
                         flagged_for_review=int(bool(entry.review)), run_id=run_id,
                         reviewer=entry.manual_review.get('reviewer', ''),
                         decision=entry.manual_review.get('review_decision', ''),
                         notes=entry.manual_review.get('review_notes', '')))
    summary = dict(inputs=len(inputs), rows=len(entries), status_counts={s: len(rows[s]) for s in STATUSES},
                   errors=len(errors), review_list_rows=len(check), sampled_rows=len(sampled),
                   review_flagged_rows=sum(bool(e.review) for e in entries),
                   min_published_date=config['min_published_date'].isoformat(),
                   sample_seed=config['sample_seed'],
                   segmenter='underthesea', segmenter_version=version('underthesea'),
                   sources=source_totals,
                   reason_counts=dict(sorted(Counter(code for e in entries for code in set(e.reject + e.review)).items())))
    accepted = rows['PASS']
    stages.append(dict(step='accepted_for_analysis', entries_before=remaining,
                       removed=0, entries_after=remaining, accepted=len(accepted), pending=len(rows['REVIEW']),
                       reasons=f'PENDING_REVIEW={len(rows["REVIEW"])}'))
    accepted.sort(key=lambda row: (row.get('review_decision') == 'KEEP', row.get('review_order', 0)))
    quality = [row for row in accepted if row['is_qa_sample']]
    examples = [row for row in quality if row.get('analysis_text')][:config['example_count']]
    export_fields = ('record_id', 'row_ref', 'platform', 'content_type', 'published_at', 'language', 'source_group')
    quality_fields = export_fields + ('status', 'reasons', 'cleaned_text', 'analysis_text')
    summary.update(final_entries=len(accepted), pending_entries=len(rows['REVIEW']),
                   target_entries=config['min_final_entries'], meets_target=len(accepted) >= config['min_final_entries'],
                   quality_sample_rows=len(quality), example_rows=len(examples), preprocessing_steps=stages,
                   missing_entries=max(0, config['min_final_entries'] - len(accepted)))
    summary['warning'] = (f"Thiếu {summary['missing_entries']} dòng PASS để đạt {config['min_final_entries']} dòng."
                          if summary['missing_entries'] else '')
    summary['local_review'] = local_review
    summary['teencode'] = dict(source=teencode.source, auto_entries=len(teencode.auto),
                              context_entries=len(teencode.review),
                              changed_rows=sum(bool(e.shared.get('teencode_changes')) for e in entries),
                              uncertain_rows=sum(bool(e.shared.get('teencode_uncertain')) for e in entries),
                              actions=dict(Counter(event['action'] for e in entries for event in e.teencode_events)))
    summary.update(run_id=run_id, manual_decisions=dict(Counter(e.manual_review.get('review_decision')
                   for e in entries if e.manual_review)))
    fields = FIELDS + (('search_keyword',) if has_keyword else ()) + EXTRA_FIELDS
    notify('Ghi kết quả và thống kê')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.clean-', dir=output.parent) as stage:
        directory = Path(stage) / 'result'
        directory.mkdir()
        detail = directory / 'chi_tiet'
        detail.mkdir()
        decision_map = {r['row_ref']: r for r in check}
        for status in STATUSES:
            content = [row | {k: decision_map.get(row['row_ref'], {}).get(k, '')
                              for k in ('reviewer', 'decision', 'notes')} for row in rows[status]]
            write_csv(directory / STATUS_FILES[status], tuple(dict.fromkeys(fields + ('decision', 'notes'))), content)
        write_csv(directory / 'can_duyet.csv', REVIEW_FIELDS,
                  [row | dict(**{k: decision_map.get(row['row_ref'], {}).get(k, '')
                                 for k in ('decision', 'reviewer', 'notes')}) for row in rows['REVIEW']])
        write_csv(detail / 'errors.csv', ERROR_FIELDS, errors)
        write_csv(detail / 'teencode_log.csv', TEENCODE_FIELDS,
                  [dict(row_ref=e.ref, **event) for e in entries for event in e.teencode_events])
        write_csv(detail / 'lich_su_duyet.csv', CHECK_FIELDS, [r for r in check if r['decision']])
        count_fields = ('step', 'entries_before', 'removed', 'entries_after', 'accepted', 'pending',
                        'reasons', 'PASS', 'REVIEW', 'DROP', 'target', 'missing_entries', 'warning')
        statistics = list(stages) + [dict(step='tong_ket', **summary['status_counts'],
            target=summary['target_entries'], missing_entries=summary['missing_entries'], warning=summary['warning'])]
        write_csv(directory / 'thong_ke.csv', count_fields, statistics)
        write_csv(directory / 'clean_light.csv', LIGHT_FIELDS, accepted)
        write_csv(directory / 'clean_heavy.csv', HEAVY_FIELDS, accepted)
        write_csv(detail / 'mau_kiem_tra_qa.csv', quality_fields + ('is_qa_sample', 'original_text'), quality)
        write_csv(detail / 'before_after.csv', quality_fields + ('original_text',), examples)
        if local_review:
            local = directory / 'NOI_BO'
            local.mkdir()
            write_csv(local / 'REVIEW_CO_URL.csv',
                      ('record_id', 'row_ref', 'input_index', 'input_line', 'status', 'reasons', 'source_url', 'url_status',
                       'original_text', 'cleaned_text', 'analysis_text', 'duplicate_of', 'near_matches',
                       'teencode_changes', 'teencode_uncertain'), local_rows)
        (directory / 'chi_tiet' / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        publish(directory, output)
    return summary



def apply_batch_review(inputs, config, previous, output, choices, reviewer, notes='', *, progress=None):
    """Replay the complete review ledger, then publish all outputs as one new snapshot."""
    if not choices or not reviewer.strip() or any(v not in {'KEEP', 'DROP', 'ESCALATE'} for v in choices.values()):
        raise InputError('REVIEW_DECISION_OR_REVIEWER_INVALID')
    pending = {row['row_ref']: row for row in read_review_rows(previous / 'can_duyet.csv')}
    if not set(choices) <= pending.keys():
        raise InputError('REVIEW_SOURCE_MISMATCH_OR_DUPLICATE')
    with (previous / 'chi_tiet' / 'lich_su_duyet.csv').open(encoding='utf-8-sig', newline='') as stream:
        history = {row['row_ref']: row for row in csv.DictReader(stream)}
    for ref, decision in choices.items():
        row = pending[ref]
        history.pop(ref, None)  # A newly resolved defer is appended after earlier KEEP decisions.
        history[ref] = dict(row_ref=ref, run_id=row['run_id'], decision=decision, reviewer=reviewer, notes=notes)
    with TemporaryDirectory(prefix='review-') as temp:
        path = Path(temp) / 'decisions.csv'
        write_csv(path, CHECK_FIELDS, history.values())
        return run(inputs, config, output, decisions=path, local_review=(previous / 'NOI_BO').is_dir(), progress=progress)

def load_config(path):
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    config['teencode'] = load_resources()
    for key in ('protected_names', 'advertiser_names', 'noise_phrases', 'academic_names', 'other_destinations'):
        config.setdefault(key, [])
    for key, default in (('min_final_entries', 500), ('quality_sample_size', 40), ('example_count', 8)):
        config.setdefault(key, default)
    replacements = path.with_name('replacements.json')
    if not replacements.is_file():
        replacements = Path(__file__).with_name('replacements.json')
    config['replacements'] = json.loads(replacements.read_text(encoding='utf-8-sig'))
    if not isinstance(config['replacements'], dict) or any(
        words(key) != (key,) or not isinstance(value, str) or not words(value)
        for key, value in config['replacements'].items()
    ):
        raise ValueError('INVALID_REPLACEMENTS')
    config['min_published_date'] = date.fromisoformat(config['min_published_date'])
    for key in ('near_similarity',):
        upper = 1
        if type(config[key]) not in {float, int} or not 0 < config[key] <= upper:
            raise ValueError('INVALID_CONFIG_RANGE')
    for key in ('min_language_words', 'min_near_words', 'sample_seed',
                'min_final_entries', 'quality_sample_size', 'example_count'):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError('INVALID_CONFIG_INTEGER')
    if config['min_final_entries'] != 500 or not 30 <= config['quality_sample_size'] <= 50:
        raise ValueError('INVALID_CONFIG_QA_OR_TARGET')
    for key in ('stopwords', 'phrases', 'protected_names', 'advertiser_names', 'noise_phrases', 'academic_names', 'other_destinations', 'study_terms', 'japan_terms', 'context_terms',
                'off_topic_terms', 'spam_suspect_terms', 'spam_strong_terms'):
        if not isinstance(config[key], list) or any(not isinstance(value, str) or not words(value) for value in config[key]):
            raise ValueError('INVALID_CONFIG_TERMS')
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, nargs='+', type=Path, help='UTF-8 CSVs in traceability order')
    parser.add_argument('--config', default=Path(__file__).with_name('config.json'), type=Path)
    parser.add_argument('--output', required=True, type=Path, help='New directory for redacted outputs')
    parser.add_argument('--local-review', action='store_true', help='Also export NOI_BO/REVIEW_CO_URL.csv with original source URLs for internal review')
    parser.add_argument('--decisions', type=Path, help='Completed review_list.csv from the same inputs/config/rules')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
    except (KeyError, TypeError, ValueError, OSError):
        print('CONFIG_INVALID', file=sys.stderr)
        return 2
    try:
        summary = run(args.input, config, args.output.resolve(), local_review=args.local_review, decisions=args.decisions)
    except InputError as exc:
        print(exc, file=sys.stderr)
        return 2
    except ValueError:
        print('PROCESSING_VALUE_ERROR', file=sys.stderr)
        return 2
    except OSError:
        print('OUTPUT_WRITE_FAILED', file=sys.stderr)
        return 2
    print(json.dumps({key: summary[key] for key in ('rows', 'status_counts', 'errors', 'review_list_rows')}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
