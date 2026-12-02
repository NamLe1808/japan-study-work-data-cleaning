"""Local classifier combining learned text features and language rules."""

import argparse
from collections import Counter
import csv
from datetime import datetime
import hashlib
import io
import json
from math import exp, isfinite
import os
from pathlib import Path
import re
import tempfile
from time import perf_counter
import unicodedata
from uuid import uuid4

if __package__:
    from .model import TextModel
    from .comment_intent import BOTH, OPEN_QUESTION, OUT_OF_SCOPE, comment_cues, first_cue
else:
    from model import TextModel
    from comment_intent import BOTH, OPEN_QUESTION, OUT_OF_SCOPE, comment_cues, first_cue

LABELS = ('Motivation', 'Purpose', 'Preparation')
OUTSIDE = 'outside_taxonomy'
SCORE_KEYS = LABELS + (OUTSIDE,)
SCORE_LABELS = LABELS + ('Ngoài phạm vi',)
SCORE_FIELDS = ('motivation_pct', 'purpose_pct', 'preparation_pct', 'outside_scope_pct')
LABEL_CUES = ('động lực hoặc sức hấp dẫn được bàn trong bình luận', 'kết quả học tập hoặc nghề nghiệp được hướng tới',
              'việc chuẩn bị hoặc thông tin cần tìm', 'nội dung thiếu liên hệ với ba nhóm nghiên cứu')
VERSION = 'hybrid-4.1'
BASE_MODEL = TextModel()
OTHER_COUNTRY = re.compile(r'\b(?:hàn quốc|seoul|đài loan|trung quốc|singapore|đức|canada|úc|mỹ)\b')
JAPAN_CONTEXT = re.compile(r'\b(?:nhật|japan|jlpt|mext|eju)\b')
MAIN_INTENT = re.compile(r'\b(?:lý do chính|mục đích chính|mục tiêu chính|chủ yếu|sang nhật để|đi nhật để)\b')
CHOICE_ACTION = (
    r'(?:chọn (?:đi |sang |du học (?:(?:ở|tại) )?)?nhật(?: bản)?'
    r'|quyết định (?:du học (?:ở |tại )?|đi |sang |qua )nhật(?: bản)?)'
)
CAUSE_WORD = r'(?:vì|bởi vì|do|nhờ)'
CHOICE_CAUSE = re.compile(
    fr'\b(?:{CHOICE_ACTION} (?:chủ yếu |chính |một phần )?{CAUSE_WORD}(?: [^.!?;\n ]+){{1,12}}'
    fr'|{CAUSE_WORD}(?: [^.!?;\n ]+){{1,14}}? nên(?: [^.!?;\n ]+){{0,4}} {CHOICE_ACTION})\b'
)
NEGATED_PREFIX = re.compile(r'(?<!\w)(?:không|chẳng|chả|chưa|đừng|kh|k)(?:\s+\w+){0,2}\s*$')
NEGATED_CUE = re.compile(r'(?<!\w)(?:không|chẳng|chả|chưa|đừng|kh|k)(?!\w)')
LANGUAGE_LEVEL = re.compile(
    r'\b(?:(?:giao tiếp|tiếng nhật|trình độ(?: tiếng nhật)?|jlpt) (?:ở mức |mức |tầm )?n[1-5]'
    r'|n[1-5] (?:giao tiếp|tiếng nhật))\b'
)
LANGUAGE_USE = re.compile(r'\b(?:làm thêm|sinh hoạt|cuộc sống|xin việc|phỏng vấn|đi làm)\b')
LANGUAGE_BENEFIT = re.compile(r'\b(?:hỗ trợ|giúp|hữu ích|có lợi|đủ|cần|quan trọng)\b')
FINANCIAL_PLAN = re.compile(
    r'\b(?:(?:(?:chuẩn bị|lập|dành|để dành) (?:[^.!?;\n ]+ ){0,3}(?:quỹ dự phòng|ngân sách dự phòng))'
    r'|(?:dự trù|tính trước|lập ngân sách cho) (?:[^.!?;\n ]+ ){0,4}(?:học phí|chi phí|sinh hoạt phí))\b'
)
FINANCIAL_CONTEXT = re.compile(r'\b(?:học phí|sinh hoạt phí|chi phí sinh hoạt|du học|trước khi (?:đi|sang nhật))\b')
# Require both a practical subject and information about how to act on it.
# Paired cues can be separated in a conversational answer.
PRACTICAL_PAIRS = (
    ('Câu ước tính ngân sách hoặc đánh giá khả năng chi trả khi du học.',
     r'học phí|hp (?:trg|trường) tiếng|tiền nhà|tiền thuê nhà|tiền làm thêm|đi làm thêm|chi phí sinh hoạt|tiền đóng học|làm thêm và tiết kiệm',
     r'\d[\d., ]*\s*(?:man|triệu|tr|m|yên)\b|trang trải|chi tiêu|gia đình hỗ trợ|gđ hỗ trợ|đi vay|hoà vốn|hòa vốn|khả năng tài chính'),
    ('Nội dung hướng dẫn đóng tiền hoặc chuẩn bị chứng từ liên quan đến du học.',
     r'\bcoe\b|xin visa|ra visa|cho trường|đến nhật',
     r'ngân hàng|tờ khai|chuyển khoản|ck cho trường|tự đóng|đóng bằng tk'),
    ('Nội dung đề cập điều kiện chuyên cần hoặc giới hạn làm thêm.',
     r'phải đạt|phạm luật|đóng thuế|xét visa|cho phép',
     r'tỉ lệ lên lớp|tỷ lệ lên lớp|làm quá (?:giờ|tiếng|\d+)|số giờ làm'),
    ('Người viết hướng dẫn chọn lộ trình hoặc thời điểm bắt đầu chuẩn bị.',
     r'\b(?:nên|có thể|bắt đầu|tốt nhất|khuyên|mong.{1,20}chia sẻ)\b',
     r'thi theo hệ tiếng|đi diện thực tập sinh|lộ trình chuẩn bị|tìm khu vực|học online từ|học tiếng ở nhà|hành trình (?:xin|đỗ) học bổng'),
    ('Câu xem xét nguồn tài trợ hoặc thu nhập có đủ cho việc đi học.',
     r'\b(?:làm thêm|học bổng|học phí|chi tiêu|kinh phí)\b',
     r'tỷ giá|đồng yên|hỗ trợ của gia đình|nhà có điều kiện|điều kiện nhà|kinh tế khó khăn|\d+\s*tr mỗi (?:tháng|năm)|\d+\s*(?:tiếng|tieng|giờ)\s*(?:mỗi tuần|tuần|đóng học phí)'),
    ('Câu hỏi hoặc lời khuyên tập trung vào cách chọn trường hay nơi đến.',
     r'chuyên ngành|công lập|du học|học phí|tiền gửi về',
     r'(?:học|chọn|đi) trường nào (?:ạ|vậy|cho)|(?:khuyên (?:em|bạn)|cứ (?:tự tin )?(?:mà )?chọn) (?:tokyo|osaka|kyoto|saitama)'),
    ('Câu nêu điều kiện bảo lãnh hoặc xin tư cách lưu trú.',
     r'visa gia đình|visa phụ thuộc|tư cách lưu trú',
     r'đăng ký kết hôn|giấy kết hôn|đủ điều kiện bảo lãnh'),
    ('Câu hướng dẫn về giấy tờ, thời hạn lưu trú hoặc rủi ro khi xét hồ sơ.',
     r'hết hạn thẻ|thẻ cư trú|thẻ ngoại kiều|thẻ hs|xét (?:duyệt )?visa',
     r'(?:cần|phải) có giấy|giấy tiếp nhận|gia hạn|(?:khuyên|cân nhắc|rủi ro|mạo hiểm)'),
)
PRACTICAL_PAIRS = tuple((reason, re.compile(topic), re.compile(action))
                        for reason, topic, action in PRACTICAL_PAIRS)
PRACTICAL_CUES = (
    ('Người viết đang tìm thông tin để chọn trường.', re.compile(
        r'\b(?:xin (?:ít |tí |một (?:ít|chút) )?review|(?:ai|anh chị nào) review)\s+(?:về )?(?:(?:trường|đại học)\b|[一-鿿]+|tokyo tech\b)')),
    ('Câu nêu bước nộp đơn hoặc điều kiện, lộ trình học và làm việc.', re.compile(
        r'\b(?:đang (?:apply|nộp đơn) vào|(?:nên|cần) học (?:qua )?dự bị đại học'
        r'|(?:cần|yêu cầu|ít nhất (?:phải có|lấy được)) (?:tiếng nhật )?n[1-5]|yêu cầu (?:ngoại ngữ|tiếng(?: nhật)?) (?:khá |rất )?cao'
        r'|(?:có thể|được) nộp trực tiếp từ|(?:cần|bắt buộc) (?:phải )?thi (?:các )?(?:bài thi )?đầu vào)\b')),
    ('Câu hướng dẫn thủ tục với nhà trường hoặc cơ quan quản lý.', re.compile(
        r'\b(?:(?:cần|phải) (?:xin phép trường|báo cáo (?:cho )?trường)|(?:nộp|bổ sung|nhận) coe (?:gốc|full)'
        r'|trình cục trước (?:\d+ ){1,2}tháng)\b')),
    ('Câu giải thích các diện học bổng có thể lựa chọn.', re.compile(
        r'\bcó (?:hai|ba|nhiều|\d+) (?:diện|loại|nhóm) học bổng\b')),
    ('Câu bàn về khả năng trang trải chi phí khi đi học.', re.compile(
        r'\b(?:(?:trả nổi|đủ (?:lo|đóng|trả)|không đủ (?:lo|đóng|trả)) (?:tiền )?học phí'
        r'|(?:làm thêm|vừa học vừa làm).{0,70}?(?:tự trang trải|đủ (?:tất cả )?chi phí|cày học phí sinh hoạt phí))\b')),
)
PROVIDER = re.compile(r'\b(?:trung tâm|bên (?:mình|chị|anh|em)|du học nhật bản [^ ]+|nhân viên tại trường|trường anh)\b')
INVITATION = re.compile(r'\b(?:in ?box|ib|in box|nhắn (?:cho )?(?:anh|chị|cô|tokyo)|(?:hỗ trợ|hỗ trợ mình|sẽ) (?:tư vấn|tv)|tham khảo du học nhật bản|miễn phí hồ sơ|hồ sơ 0đ)\b')
SPECIFIC_ADVICE = re.compile(r'\b(?:n[1-5]|ielts|eju|cần (?:có (?!thể\b)\w+|nộp|học|đạt)|nên (?:học|thi|chuẩn bị)'
                             r'|(?:nộp|chuẩn bị) (?:học bạ|bảng điểm)|tốt nghiệp (?:đại học|cấp 3))\b')
GOAL_PLAN = re.compile(r'\b(?:muốn|mong|dự định|mục tiêu|mục đích|sẽ|định|để|hướng tới|ước mơ)'
                       r'(?: [\w]+){0,5}? (?:trở thành|học tiếp|làm kỹ sư|làm nghề|làm phiên dịch|học chuyên sâu'
                       r'|có (?:công việc|việc)|tìm được công việc|nâng cao (?:tay nghề|năng lực)|khởi nghiệp|mở (?:công ty|xưởng))\b')
SCHOLARSHIP = re.compile(r'\b(?:học bổng|mext|jasso)\b')
SCHOLARSHIP_PROCEDURE = re.compile(
    r'\b(?:làm thế nào|làm sao|làm cách nào|bằng cách nào|cách (?:xin|ứng tuyển|đăng [k][ýí]|nộp|săn|apply)'
    r'|thi (?:khối|môn|đầu vào)(?: nào)?|(?:cần|phải|bắt buộc) (?:có |phải )?(?:kinh nghiệm|thi|phỏng vấn|nộp)'
    r'|(?:điều kiện|yêu cầu) (?:đăng [k][ýí]|ứng tuyển|xin|xét|về kinh nghiệm)'
    r'|(?:khi nào|ở đâu) (?:nộp|đăng [k][ýí]|xin|apply)'
    r'|(?:nộp|đăng k[ýí]|xin|apply)(?: \S+){0,8} (?:cần gì|khi nào|thế nào|ở đâu|được không|được chưa)'
    r'|(?:học phí|chi phí)(?: \S+){0,12} (?:phải đóng|tự đóng|bao nhiêu|đúng không)'
    r'|có (?:loại |chương trình )?học bổng nào'
    r'|(?:hạn|hạn cuối) (?:nộp|đăng [k][ýí]|ứng tuyển))\b'
)
LIGHT_FIELDS = ('record_id', 'platform', 'content_type', 'published_at',
                'original_text', 'cleaned_text', 'status')
LEGACY_FIELDS = LIGHT_FIELDS + ('predicted_label', 'label', 'label_source',
                                'review_status', 'reason', 'evidence', 'rule_version')
THREE_SCORE_FIELDS = LEGACY_FIELDS + SCORE_FIELDS[:3]
FIVE_SCORE_FIELDS = THREE_SCORE_FIELDS + ('motivation_all_pct', 'purpose_all_pct', 'preparation_all_pct',
                                         'outside_scope_pct', 'unclear_pct')
PREDICTION_FIELDS = LEGACY_FIELDS + SCORE_FIELDS
REVIEW_STATES = ('unconfirmed', 'needs_review', 'confirmed', 'outside_taxonomy')


class InputError(ValueError):
    """An input is incompatible, incomplete, or from a different dataset."""


def normalize(text):
    return ' '.join(unicodedata.normalize('NFC', text).lower().split())


def score_percentages(weights):
    """Round to tenths with a total of exactly 100.0%."""
    total = sum(weights)
    raw = [1000 * weight / total for weight in weights]
    tenths = [int(value) for value in raw]
    order = sorted(range(len(raw)), key=lambda index: (raw[index] - tenths[index], raw[index]), reverse=True)
    for index in order[:1000 - sum(tenths)]:
        tenths[index] += 1
    return {field: f'{value / 10:.1f}' for field, value in zip(SCORE_FIELDS, tenths)}


def rule(name, pattern, weight=3):
    return name, re.compile(r'(?<!\w)(?:' + pattern + r')(?!\w)'), weight


# Each rule is an expression of a reason, desired outcome, or preparation action.
# A bare noun (e.g. "học bổng", "N3", "Nhật Bản") is not enough.
RULES = {
    'Motivation': (
        rule('interest', r'(?:thích|yêu thích|đam mê|hứng thú|ngưỡng mộ) (?:[^.!?;\n ]+ ){0,5}(?:văn hóa nhật|con người nhật|đất nước nhật|nhật bản|nước nhật|tiếng nhật)'),
        rule('family_advice', r'(?:gia đình|bố mẹ|ba mẹ|cha mẹ|bố|mẹ|anh chị|người thân) (?:[^.!?;\n ]+ ){0,4}(?:khuyên|định hướng|động viên|ủng hộ) (?:[^.!?;\n ]+ ){0,6}(?:nhật|du học|đi học)'),
        rule('family_decision', r'(?:do|vì|theo) (?:sắp đặt|sắp xếp|quyết định) (?:của )?gia đình'),
        rule('reason_economic', r'(?:vì|bởi vì|do|nhờ) (?:[^.!?;\n ]+ ){0,6}(?:học bổng|lương|thu nhập|kinh tế|chi phí|cơ hội việc làm|cơ hội nghề nghiệp|cơ hội làm việc)'),
        rule('explicit_reason', r'(?:lý do|động lực) (?:[^.!?;\n ]+ ){0,6}(?:chọn nhật|đi nhật|sang nhật|du học)'),
        rule('reason_education', r'(?:vì|bởi vì|do) (?:[^.!?;\n ]+ ){0,6}(?:chất lượng giáo dục|nền giáo dục|môi trường học tập|nền khoa học|công nghệ tiên tiến)'),
    ),
    'Purpose': (
        rule('preferred_school', r'(?:trường|ngành) (?:mà )?(?:em|tôi|mình) (?:luôn )?mơ ước'),
        rule('explicit_goal', r'(?:mục tiêu|mục đích) (?:[^.!?;\n ]+ ){0,8}(?:bằng|tốt nghiệp|làm việc|việc làm|nghề nghiệp|sự nghiệp|định cư|ổn định|kiến thức|kinh nghiệm|nghiên cứu)'),
        rule('desired_outcome', r'(?:muốn|mong muốn|mong|hy vọng|hi vọng|dự định|ước mơ|hướng tới|để) (?:[^.!?;\n ]+ ){0,5}(?:lấy bằng|có bằng|nhận bằng|lấy được bằng|tốt nghiệp|làm việc|tìm việc|kiếm việc|định cư|ở lại nhật|phát triển sự nghiệp|phát triển nghề nghiệp|thăng tiến|ổn định cuộc sống|kiếm tiền|tăng thu nhập|tích lũy kinh nghiệm|nâng cao kiến thức|học hỏi công nghệ)'),
        rule('after_graduation', r'sau khi tốt nghiệp (?:[^.!?;\n ]+ ){0,5}(?:làm việc|ở lại|định cư|về nước|khởi nghiệp|tìm việc)'),
        rule('career_plan', r'(?:học xong|ra trường|tốt nghiệp xong) (?:[^.!?;\n ]+ ){0,5}(?:xin việc|đi làm|ở lại|về việt nam|về nước|khởi nghiệp|mở công ty)'),
    ),
    'Preparation': (
        rule('language_action', r'(?<!đại )(?<!trường )(?:học|ôn|ôn thi|luyện thi|thi|luyện|tự học|đăng ký học|đăng kí học) (?:[^.!?;\n ]+ ){0,2}(?:tiếng nhật|jlpt|n[1-5]|eju)'),
        rule('prepare_action', r'(?:chuẩn bị|hoàn thiện|hoàn thành|nộp|làm|xin|dịch|bổ sung|chứng minh|luyện|tập) (?:[^.!?;\n ]+ ){0,3}(?:hồ sơ|giấy tờ|visa|coe|tài chính|phỏng vấn|kế hoạch học tập|bài luận|sơ yếu lý lịch|chứng chỉ)'),
        rule('information_search', r'(?:tìm hiểu|tìm kiếm|tra cứu|tìm|tham khảo|hỏi về|tư vấn về) (?:[^.!?;\n ]+ ){0,4}(?:thông tin|điều kiện|thủ tục|trường|học bổng|hồ sơ|du học|chi phí|học phí|visa)'),
        rule('preparation_question', r'(?:cần|phải|nên) (?:[^.!?;\n ]+ ){0,2}chuẩn bị (?:[^.!?;\n ]+ ){0,3}(?:gì|những gì|như thế nào|ra sao|bao nhiêu)'),
        rule('finance_action', r'(?:tiết kiệm|dành dụm|tích góp|vay|dự trù|lập kế hoạch) (?:[^.!?;\n ]+ ){0,3}(?:tiền|chi phí|tài chính|ngân sách)'),
        rule('requirement_question', r'(?:cần|phải|yêu cầu) (?:[^.!?;\n ]+ ){0,3}(?:đạt|có|thi) (?:[^.!?;\n ]+ ){0,2}(?:n[1-5]|jlpt|eju|chứng chỉ)'),
        rule('practical_question', r'(?:cho (?:em|mình|tôi) hỏi|cần bao nhiêu|khi nào|bao giờ|làm sao) (?:[^.!?;\n ]+ ){0,8}(?:visa|coe|học phí|hồ sơ|n[1-5]|jlpt|điều kiện|thủ tục|kỳ tuyển sinh)', 2),
    ),
}


def find_rule_match(text, name, pattern, choice_links):
    if name not in ('reason_economic', 'reason_education'):
        return pattern.search(text)
    # A cause is evidence of Motivation only if it explains the decision
    # to go to Japan, rather than a recommendation or a cost fact.
    return next((match for match in pattern.finditer(text)
                 if any(start <= match.start() and match.end() <= end for start, end in choice_links)), None)


def is_negated(text, match):
    prefix = text[max(0, match.start() - 55):match.start()]
    return NEGATED_PREFIX.search(prefix) or NEGATED_CUE.search(match.group())


def stated_choice_links(text):
    links = []
    for match in CHOICE_CAUSE.finditer(text):
        prefix = text[max(0, match.start() - 50):match.start()]
        if not re.search(r'(?:\b(?:tại sao|vì sao|nên|hãy|đừng|khuyên)(?: (?:bạn|em|mình))?\s*)$', prefix):
            links.append(match.span())
    return links


def motivation_evidence(text):
    text = normalize(text)
    links = stated_choice_links(text)
    for name, pattern, _ in RULES['Motivation']:
        match = find_rule_match(text, name, pattern, links)
        if match and not is_negated(text, match):
            if name in ('reason_economic', 'reason_education'):
                return next(text[start:end] for start, end in links if start <= match.start() and match.end() <= end)
            return match.group()
    # The stated reason need not be on a list of economic or cultural motives.
    for start, end in links:
        if not NEGATED_PREFIX.search(text[max(0, start - 55):start]) and not NEGATED_CUE.search(text[start:end]):
            return text[start:end]
    return ''


def preparation_advice(text):
    skill, use = LANGUAGE_LEVEL.search(text), LANGUAGE_USE.search(text)
    if skill and use and LANGUAGE_BENEFIT.search(text):
        return 'Lời khuyên về năng lực ngoại ngữ phục vụ làm thêm hoặc sinh hoạt.', [skill.group(), use.group()]
    finance = FINANCIAL_PLAN.search(text)
    if finance and FINANCIAL_CONTEXT.search(text):
        return 'Lời khuyên lập kế hoạch tài chính hoặc để dành quỹ trước khi du học.', [finance.group()]
    for reason, pattern in PRACTICAL_CUES:
        match = pattern.search(text)
        if match:
            return reason, [match.group()]
    if 'chi phí' in text and 'trường' in text:
        area = re.search(r'\b(?:nên|khuyên (?:em|bạn)) (?:chọn|sang|học ở) (?:saitama|tokyo|osaka|kyoto|fukuoka|khu vực|vùng|tỉnh)\b', text)
        if area:
            return 'Khuyên chọn địa điểm học dựa trên chi phí và lựa chọn trường.', [area.group()]
    for reason, topic, action in PRACTICAL_PAIRS:
        subject, detail = topic.search(text), action.search(text)
        if subject and detail:
            return reason, [subject.group(), detail.group()]
    return '', []


def missing_context(text):
    if first_cue(OPEN_QUESTION, text.rstrip(' .?!')):
        return 'Câu hỏi nhắc tới mục đích nhưng chưa nêu mục tiêu cụ thể.'
    if (re.search(r'\bđang học tiếng\b', text) and 'học bổng' in text and
            re.search(r'\b(?:đã|sắp|nữa là) bay\b', text) and not any(comment_cues(text))):
        return 'Câu kể tiến độ chuẩn bị và nhắc học bổng, chưa rõ vai trò của học bổng hoặc mục tiêu muốn đạt.'
    if len(text.split()) <= 16 and re.search(r'\b(?:em|bạn) (?:đã )?học tiếng chưa\b', text):
        return 'Người viết chỉ hỏi lại trình độ của người khác.'
    if re.search(r'\b(?:em|bạn) muốn\b.{1,100}\bhay (?:là )?(?:em|bạn) muốn\b', text):
        return 'Người tư vấn đưa ra hai lựa chọn nhưng người học chưa chọn mục tiêu.'
    if re.search(r'\bhọc trước\b.{1,100}\bhọc xong\b.{0,30}\bthì đi làm\b', text):
        return 'Có cả bước chuẩn bị và viễn cảnh đi làm, chưa rõ ý chính.'
    return ''


def purpose_evidence(text):
    text = normalize(text)
    for pattern in [p for _, p, _ in RULES['Purpose']] + [GOAL_PLAN]:
        for match in pattern.finditer(text):
            if not is_negated(text, match):
                return match.group()
    return ''


def promotion_evidence(text):
    invitation = INVITATION.search(text)
    if invitation and PROVIDER.search(text) and not SPECIFIC_ADVICE.search(text) and not preparation_advice(text)[0]:
        return invitation.group()
    return ''


def outside_context(text):
    invitation = promotion_evidence(text)
    if invitation:
        return 'Ý chính là giới thiệu dịch vụ hoặc mời liên hệ.', invitation
    call = re.search(r'\b(?:nhắn|liên hệ|inbox|ib) (?:với )?(?:anh|chị|a|c|mình)\b', text)
    service = re.search(r'\btư v[ấâ]n (?:cụ thể|chi tiết|riêng)\b', text)
    if call and service and not (SPECIFIC_ADVICE.search(text) or preparation_advice(text)[0]):
        return 'Người viết mời liên hệ riêng để tư vấn.', call.group() + ' … ' + service.group()
    # A compliment or description can mention scholarships and universities
    # without giving admission information or expressing a personal goal.
    social = re.search(r'\b(?:quá (?:đỉnh|xuất sắc|giỏi)|không có gì để chê|cuộc sống màu hồng)\b', text)
    if social and not (purpose_evidence(text) or motivation_evidence(text) or preparation_advice(text)[0]
                       or re.search(r'\b(?:cho (?:em|mình) hỏi|làm sao|điều kiện|cách (?:xin|thi)|cần phải|nên (?:học|thi))\b', text)):
        return 'Ý chính là lời khen hoặc nhận xét chung về trải nghiệm.', social.group()
    completed = re.search(r'\bđã (?:từng )?(?:tốt nghiệp|ra trường)\b', text)
    reflection = re.search(r'\b(?:kỷ niệm|kỉ niệm|(?:hành trình|trải nghiệm) (?:khá |rất )?đáng nhớ)\b', text)
    if completed and reflection and not (purpose_evidence(text) or motivation_evidence(text) or preparation_advice(text)[0]
                                         or re.search(r'\b(?:nên|cần|khuyên|sắp|sẽ|dự định)\b', text)):
        return 'Người viết nhìn lại việc đã hoàn thành và kể kỷ niệm.', completed.group() + ' … ' + reflection.group()
    return '', ''


def predict(text, model=BASE_MODEL):
    """Return relative scores and optionally assign the strongest label."""
    text = normalize(text)
    matches = {}
    rule_scores = {}
    negated_cue = ''
    negated_rules = set()
    family_cause = ''
    explicit_goal = False
    choice_links = stated_choice_links(text)
    for label, rules in RULES.items():
        for rule_name, pattern, weight in rules:
            match = find_rule_match(text, rule_name, pattern, choice_links)
            if not match:
                continue
            # Never turn a negated reason/goal into a positive personal intent.
            # Conservatively defer even if the rest of the record has another cue.
            if is_negated(text, match):
                negated_cue = match.group(0)
                negated_rules.add(rule_name)
                continue
            if rule_name == 'family_decision':
                family_cause = match.group(0)
            if rule_name == 'explicit_goal':
                explicit_goal = True
            matches.setdefault(label, []).append(match.group(0))
            rule_scores[label] = rule_scores.get(label, 0) + weight
    scores, known = model.score(text)
    for label, strength in rule_scores.items():
        scores[label] += 0.85 * min(strength, 5)
    other_country = OTHER_COUNTRY.search(text)
    foreign_only = other_country and not JAPAN_CONTEXT.search(text)
    scholarship = SCHOLARSHIP.search(text)
    procedure = SCHOLARSHIP_PROCEDURE.search(text) if scholarship and not foreign_only else None
    advice_reason, advice_evidence = preparation_advice(text)
    if not matches.get('Motivation') and (cue := motivation_evidence(text)):
        matches['Motivation'] = [cue]
        scores['Motivation'] += 2.55
    clear_advice = bool(advice_reason) and not (procedure or foreign_only or matches.get('Motivation') or explicit_goal
                                                 or (purpose_evidence(text) and re.search(r'\b(?:tôi|em|mình) (?:muốn|mong|định|sẽ)\b', text)))
    outside_reason, outside_cue = ('', '') if (clear_advice or procedure or explicit_goal or matches.get('Motivation')) else outside_context(text)
    scope_cue = first_cue(OUT_OF_SCOPE, text)
    if scope_cue:
        outside_cue = scope_cue
        outside_reason = 'Ý chính là rào cản, quan điểm phản đối hoặc lộ trình ngoài phạm vi du học đang xét.'
        clear_advice = procedure = False
    benefit, outcome = comment_cues(text)
    if not (scope_cue or foreign_only or procedure or missing_context(text)):
        motive = benefit or motivation_evidence(text)
        goal = outcome or purpose_evidence(text)
        # Distinguish desired outcomes from secondary career benefits in long
        # advisory replies unless the comment actually frames a desired end.
        if (benefit or outcome or (motive and goal)) and not (clear_advice and not outcome and not benefit):
            cues = {name: cue for name, cue in [('Motivation', motive), ('Purpose', goal)] if cue}
            if cues:
                peak = max(scores.values())
                for name in cues:
                    scores[name] = peak + 2.8
                label = next(iter(cues))
                reason = 'Bình luận nêu ' + ('lợi ích hoặc động lực được bàn luận.' if label == 'Motivation' else 'kết quả muốn đạt.')
                if len(cues) == 2:
                    label = ''
                    if re.search(r'\b(?:mục đích|mục tiêu) (?:chính |vẫn |của (?:em|mình|tôi) )?là\b', text):
                        label = 'Purpose'
                    elif re.search(r'\b(?:lý do|động lực) (?:chính|lớn nhất)\b', text):
                        label = 'Motivation'
                    if label:
                        scores[label] += 2
                        reason = f'Câu có hai ý và nhấn mạnh {label} là ý chính.'
                    else:
                        reason = 'Có căn cứ cho cả động lực và mục tiêu. Cần chọn một nhãn chính: Motivation hoặc Purpose.'
                high = max(scores.values())
                formatted = score_percentages([exp(scores[key]-high) for key in SCORE_KEYS])
                return dict(predicted_label=label, label=label, label_source='automatic' if label else '',
                            review_status='unconfirmed' if label else 'needs_review',
                            reason=reason, evidence=' · '.join(f'{k}: “{v}”' for k,v in cues.items()),
                            rule_version=VERSION, **formatted)
    if foreign_only:
        scores[OUTSIDE] += 3
    if outside_cue:
        scores[OUTSIDE] = max(scores.values()) + 2.8
        matches[OUTSIDE] = [outside_cue]
    elif clear_advice:
        scores['Preparation'] = max(scores.values()) + 2.8
        matches['Preparation'] = advice_evidence
    elif procedure:
        scores['Preparation'] = max(scores.values()) + 2.8
        matches['Preparation'] = [procedure.group(), scholarship.group()]
    offset = max(scores.values())
    weights = {label: exp(scores[label] - offset) for label in SCORE_KEYS}
    total = sum(weights.values())
    shares = {label: weights[label] / total for label in SCORE_KEYS}
    first, second, *_ = sorted(SCORE_KEYS, key=shares.get, reverse=True)
    first_index = SCORE_KEYS.index(first)
    first_name = SCORE_LABELS[first_index]
    second_name = SCORE_LABELS[SCORE_KEYS.index(second)]
    margin = shares[first] - shares[second]
    recommendation = first if first in LABELS and margin >= 0.001 else ''
    decision = ''
    min_margin = 0.33 if len(matches) > 1 else 0.16
    separate_family_cause = (first == 'Motivation' and family_cause and negated_rules == {'interest'})
    context_gap = missing_context(text)
    if context_gap:
        review_reason = context_gap
    elif clear_advice or procedure:
        decision = 'Preparation'
        review_reason = ''
    elif foreign_only:
        review_reason = f'Câu nhắc “{other_country.group()}” và thiếu dấu hiệu liên quan đến Nhật.'
    elif negated_cue and not separate_family_cause:
        review_reason = f'Có phủ định ở gần cụm “{negated_cue}”.'
    elif known < 3 and not matches:
        review_reason = 'Quá ít dấu hiệu để tự chọn nhãn.'
    elif first == OUTSIDE:
        review_reason = 'Hãy xác nhận trước khi bỏ dòng.'
    elif first == 'Motivation' and not matches.get(first):
        review_reason = 'Chưa thấy lý do cụ thể khiến người viết chọn Nhật.'
    elif first == 'Purpose' and not purpose_evidence(text):
        review_reason = 'Chưa tìm thấy mục tiêu tương lai cụ thể của người đi học hoặc đi làm.'
    elif not matches and len(text.split()) < 3:
        review_reason = 'Câu quá ngắn để xác định ý chính.'
    elif (second in LABELS and len(rule_scores) > 1 and rule_scores.get(first) == rule_scores.get(second)
          and not MAIN_INTENT.search(text)):
        review_reason = f'Câu có dấu hiệu rõ của hai nhóm {first_name} và {second_name}, nhưng chưa rõ ý nào là chính.'
    elif shares[first] < 0.54:
        review_reason = 'Điểm dẫn đầu chưa đạt ngưỡng tự gán 54%.'
    elif margin < min_margin:
        review_reason = (f'{first_name} chỉ hơn {second_name} {margin * 100:.1f} điểm phần trăm. '
                         f'Mức chênh tối thiểu để tự gán là {min_margin * 100:.0f} điểm.')
    else:
        decision = first
        review_reason = ''
    evidence = matches.get(first, [])[:3]
    if first == 'Motivation':
        evidence = [cue] if (cue := motivation_evidence(text)) else []
    elif first == 'Purpose' and purpose_evidence(text):
        evidence = [purpose_evidence(text)]
    elif not evidence:
        evidence = model.strongest_cues(text, first, second)
    if first == OUTSIDE and foreign_only:
        evidence = [other_country.group()]
    formatted = score_percentages(list(weights.values()))
    if outside_cue:
        reason = f'Ngoài phạm vi dẫn đầu ({formatted["outside_scope_pct"]}%). {outside_reason}'
    elif clear_advice:
        reason = f'Preparation dẫn đầu ({formatted["preparation_pct"]}%). {advice_reason}'
    elif procedure:
        reason = (f'Preparation dẫn đầu ({formatted["preparation_pct"]}%). '
                  'Ý chính là tìm thông tin về học bổng, cách xin hoặc điều kiện ứng tuyển.')
    elif separate_family_cause:
        reason = (f'Motivation dẫn đầu ({formatted["motivation_pct"]}%). '
                  f'Câu nêu “{family_cause}” là lý do đi học và phủ định một lý do khác.')
    elif margin < 0.001:
        reason = f'Điểm của {first_name} và {second_name} gần như ngang nhau.'
    else:
        reason = (f'{first_name} dẫn đầu ({formatted[SCORE_FIELDS[first_index]]}%). '
                  f'Bộ phân loại nhanh so dấu hiệu về {LABEL_CUES[first_index]}.')
    if review_reason:
        reason += f' Cần xem lại. {review_reason}'
    result = dict(predicted_label=recommendation, label=decision,
                  label_source='automatic' if decision else '',
                  review_status='unconfirmed' if decision else 'needs_review',
                  reason=reason, evidence=', '.join(f'“{term}”' for term in evidence),
                  rule_version=VERSION + ('+review' if model.has_reviews else ''))
    result.update(formatted)
    return result


def read_csv(path):
    try:
        raw = Path(path).read_bytes()
        text = raw.decode('utf-8-sig')
        # Excel sometimes saves semicolon-separated CSVs; inspect the header,
        # not the body (which may contain arbitrary punctuation).
        header = text.splitlines()[0] if text else ''
        delimiter = ';' if header.count(';') > header.count(',') else ','
        reader = csv.DictReader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True)
        fields = tuple(reader.fieldnames or ())
        if len(fields) != len(set(fields)):
            raise InputError('CSV có tên cột trùng nhau.')
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise InputError('CSV có dòng thừa hoặc thiếu ô. Hãy kiểm tra định dạng CSV.')
        return fields, rows, hashlib.sha256(raw).hexdigest()
    except (OSError, UnicodeError, csv.Error) as exc:
        raise InputError('Không đọc được CSV UTF-8: ' + str(exc)) from exc


def validate_source(rows):
    seen = set()
    for number, row in enumerate(rows, 2):
        rid = row['record_id']
        if not rid.strip() or rid != rid.strip() or rid in seen:
            raise InputError(f'Dòng {number}: record_id rỗng, có khoảng trắng ngoài hoặc bị trùng.')
        seen.add(rid)
        if row['status'] != 'PASS':
            raise InputError(f'Dòng {number}: chỉ nhận PASS. Hãy chốt REVIEW trong bộ lọc trước.')
        if not row['cleaned_text'].strip():
            raise InputError(f'Dòng {number}: cleaned_text rỗng.')
    if not rows:
        raise InputError('CSV chưa có dòng PASS để phân loại.')


def load_light(path):
    fields, rows, digest = read_csv(path)
    if fields != LIGHT_FIELDS:
        if 'analysis_text' in fields:
            raise InputError('Đây là bản nặng. Hãy chọn clean_light.csv có cột cleaned_text cùng lượt chạy.')
        raise InputError('Hãy chọn bản nhẹ clean_light.csv có đúng 7 cột, không chọn CSV gốc hoặc phiếu duyệt.')
    validate_source(rows)
    return rows, digest


def classify_file(path, model=BASE_MODEL):
    rows, digest = load_light(path)
    return [dict(row, **predict(row['cleaned_text'], model)) for row in rows], digest


def train_from_reviews(rows):
    candidates = {}
    for row in rows:
        state = row['review_status']
        if state not in ('confirmed', 'outside_taxonomy'):
            continue
        target = row['label'] if state == 'confirmed' else state
        candidates.setdefault(normalize(row['cleaned_text']), set()).add(target)
    examples = [(sentence, next(iter(targets))) for sentence, targets in candidates.items() if len(targets) == 1]
    return TextModel(examples)


def reclassify(rows, model):
    updated = []
    for row in rows:
        prediction = predict(row['cleaned_text'], model)
        if row['review_status'] in ('confirmed', 'outside_taxonomy'):
            for field in ('label', 'label_source', 'review_status'):
                prediction[field] = row[field]
        updated.append(dict(row, **prediction))
    return updated


def decide(row, label):
    if label not in LABELS and label not in ('', 'outside_taxonomy'):
        raise InputError('Nhãn không hợp lệ.')
    deferred = ' Người duyệt đưa dòng này về Cần xem lại để quyết định sau.'
    if not label and row['review_status'] != 'needs_review' and deferred not in row['reason']:
        row['reason'] += deferred
    row['label'] = label if label in LABELS else ''
    row['label_source'] = 'human' if label else ''
    row['review_status'] = ('outside_taxonomy' if label == 'outside_taxonomy' else
                            'confirmed' if label else 'needs_review')


def validate_predictions(rows, legacy=False, *, allow_old_pair=False):
    validate_source(rows)
    allowed = ('',) + LABELS + ((BOTH,) if allow_old_pair else ())
    for row in rows:
        label, source, state = row['label'], row['label_source'], row['review_status']
        if row['predicted_label'] not in allowed or label not in allowed:
            raise InputError('Tệp kết quả có nhãn không hợp lệ.')
        if state not in REVIEW_STATES or source not in ('', 'human', 'automatic'):
            raise InputError('Tệp kết quả có trạng thái không hợp lệ.')
        if ((state == 'confirmed' and (not label or source != 'human')) or
            (state == 'unconfirmed' and (not label or source != 'automatic' or label != row['predicted_label'])) or
            (state == 'needs_review' and (label or source)) or
            (state == 'outside_taxonomy' and (label or source != 'human'))):
            raise InputError('Nhãn và trạng thái duyệt không nhất quán.')
        if not legacy:
            try:
                scores = [float(row[field]) for field in SCORE_FIELDS]
            except (ValueError, TypeError, KeyError) as exc:
                raise InputError('Điểm phần trăm không hợp lệ.') from exc
            if any(not isfinite(score) or not 0 <= score <= 100 for score in scores) or abs(sum(scores) - 100) > 1e-8:
                raise InputError('Điểm phần trăm không hợp lệ.')
            proposed = row['predicted_label']
            if proposed == BOTH and min(scores[:2]) < max(scores[2:]):
                raise InputError('Hai nhãn gợi ý phải là hai nhóm dẫn đầu.')
            if proposed in LABELS and scores[LABELS.index(proposed)] != max(scores):
                raise InputError('Nhãn gợi ý không khớp với điểm cao nhất.')


def load_predictions(path):
    fields, rows, _ = read_csv(path)
    if fields not in (LEGACY_FIELDS, THREE_SCORE_FIELDS, FIVE_SCORE_FIELDS, PREDICTION_FIELDS):
        raise InputError('Để tiếp tục, hãy chọn predictions.csv đã lưu bởi công cụ phân loại.')
    legacy = fields != PREDICTION_FIELDS
    validate_predictions(rows, legacy, allow_old_pair=True)
    for row in rows:
        if BOTH in (row['predicted_label'], row['label']):
            row['predicted_label'] = ''
            if row['label'] == BOTH:
                row.update(label='', label_source='', review_status='needs_review')
            row['reason'] += ' Phiên cũ có hai nhãn; hãy kiểm tra nhãn chính.'
    if legacy:
        converted = reclassify(rows, BASE_MODEL)
        for old, new in zip(rows, converted):
            if old['review_status'] == 'needs_review' and new['label']:
                new.update(label='', label_source='', review_status='needs_review')
                new['reason'] += ' Dòng này đang chờ duyệt trong tệp cũ.'
        rows = [{field: row[field] for field in PREDICTION_FIELDS} for row in converted]
    return rows


def join_heavy(rows, path):
    fields, heavy, digest = read_csv(path)
    expected = tuple('analysis_text' if c == 'cleaned_text' else c for c in LIGHT_FIELDS)
    if fields != expected:
        raise InputError('Bản nặng phải có đúng 7 cột và cột analysis_text.')
    mapping = {r['record_id']: r for r in heavy}
    if len(mapping) != len(heavy) or set(mapping) != {r['record_id'] for r in rows}:
        raise InputError('Hai bản nhẹ/nặng không cùng tập record_id. Không ghép hai lượt khác nhau.')
    common = tuple(c for c in LIGHT_FIELDS if c != 'cleaned_text')
    for row in rows:
        if any(row[c] != mapping[row['record_id']][c] for c in common):
            raise InputError('Nội dung hoặc metadata hai bản không khớp theo record_id.')
    joined = [dict(record_id=r['record_id'], analysis_text=mapping[r['record_id']]['analysis_text'],
                   label=r['label'], label_source=r['label_source'], review_status=r['review_status'])
              for r in rows if r['label']]
    return joined, digest


def write_csv(path, fields, rows):
    with Path(path).open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def save_snapshot(rows, output_parent, source_path=None, source_sha256=None, heavy_path=None,
                  *, processing_seconds=None):
    """Publish one complete new directory. Never touch source or old results."""
    validate_predictions(rows)
    joined, heavy_digest = join_heavy(rows, heavy_path) if heavy_path else (None, None)
    parent = Path(output_parent)
    parent.mkdir(parents=True, exist_ok=True)
    name = 'phan_loai_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid4().hex[:8]
    destination = parent / name
    counts = dict(Counter(r['review_status'] for r in rows))
    manifest = dict(rule_version=VERSION, created_at=datetime.now().astimezone().isoformat(),
                    source_path=str(Path(source_path).resolve()) if source_path else None,
                    source_sha256=source_sha256, heavy_sha256=heavy_digest,
                    total_rows=len(rows), review_counts=counts,
                    prediction_versions=dict(Counter(r['rule_version'] for r in rows)),
                    label_counts=dict(Counter(r['label'] for r in rows if r['label'])),
                    category_counts=dict(Counter(r['label'] for r in rows if r['label'])),
                    processing_seconds=processing_seconds,
                    note='The four relative scores total 100%. labeled_data includes unconfirmed automatic labels; use verified_labels for human-confirmed data.')
    with tempfile.TemporaryDirectory(prefix='.dang_luu_', dir=parent) as temporary:
        stage = Path(temporary)
        write_csv(stage / 'predictions.csv', PREDICTION_FIELDS, rows)
        write_csv(stage / 'labeled_data.csv', ('record_id', 'label'), [r for r in rows if r['label']])
        write_csv(stage / 'verified_labels.csv', ('record_id', 'label'),
                  [r for r in rows if r['review_status'] == 'confirmed'])
        write_csv(stage / 'can_xem_lai.csv', PREDICTION_FIELDS,
                  [r for r in rows if r['review_status'] == 'needs_review'])
        if joined is not None:
            write_csv(stage / 'analysis_labeled.csv', ('record_id', 'analysis_text', 'label', 'label_source', 'review_status'), joined)
        (stage / 'summary.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        os.rename(stage, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description='Phân loại Motivation / Purpose / Preparation và tính điểm từng nhóm.')
    parser.add_argument('--input', required=True, type=Path, help='clean_light.csv chỉ gồm PASS')
    parser.add_argument('--output', required=True, type=Path, help='Thư mục cha; mỗi lần tạo kết quả mới')
    parser.add_argument('--heavy', type=Path, help='clean_heavy.csv cùng lượt, tùy chọn')
    parser.add_argument('--learn-from', type=Path, action='append', default=[],
                        help='predictions.csv có các quyết định đã xác nhận, có thể chỉ định nhiều lần')
    parser.add_argument('--ai', action='store_true', help='Dùng Qwen cục bộ để đọc lại các dòng khó')
    args = parser.parse_args()
    try:
        model = BASE_MODEL
        if args.learn_from:
            reviewed = [row for path in args.learn_from for row in load_predictions(path)]
            model = train_from_reviews(reviewed)
            if not sum(model.human_counts.values()):
                raise InputError('Tệp dùng để học chưa có quyết định xác nhận phù hợp.')
        started = perf_counter()
        rows, digest = classify_file(args.input, model)
        if args.ai:
            if __package__:
                from .context_ai import review_with_ai
            else:
                from context_ai import review_with_ai
            rows, count, warning = review_with_ai(rows, lambda done, total: print(f'AI: {done}/{total}', flush=True))
            print(f'AI đã đọc {count} dòng.')
            if warning:
                print(warning)
        elapsed = perf_counter() - started
        output = save_snapshot(rows, args.output, args.input, digest, args.heavy, processing_seconds=elapsed)
    except (InputError, OSError) as exc:
        parser.exit(1, str(exc) + '\n')
    print(f'Đã lưu {len(rows)} dòng: {output}')
    print(f'Thời gian chạy phân loại: {elapsed:.1f} giây')
    print('Nhãn tự động chưa được xác minh; xem predictions.csv và can_xem_lai.csv.')


if __name__ == '__main__':
    main()
