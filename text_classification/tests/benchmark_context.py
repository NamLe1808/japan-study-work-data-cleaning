"""Compare fast and local-AI results on a fixed set of independent Vietnamese examples."""

from time import perf_counter

from text_classification.classifier import predict
from text_classification.context_ai import review_with_ai


CASES = [
    ('Motivation', 'Thấy người ta coi trọng thợ lành nghề nên em mới nghiêng về Nhật.'),
    ('Motivation', 'Nếu hồi đó không được chị họ rủ thì chắc em đã không chọn Nhật.'),
    ('Motivation', 'Được hỗ trợ gần hết học phí, em mới dám chọn Nhật.'),
    ('Motivation', 'Ở bên đó có ngành đóng tàu đúng sở thích từ hồi nhỏ, thế là em quyết luôn.'),
    ('Purpose', 'Mình muốn sau này mở xưởng ở quê bằng những gì học được bên Nhật.'),
    ('Purpose', 'Em sang đó cốt có cái nghề để lúc về tự nuôi sống mình.'),
    ('Purpose', 'Học xong ở Nhật em tính đứng lớp dạy nghề cho tụi nhỏ ở quê.'),
    ('Purpose', 'Qua đó vài năm em tính dành đủ vốn để về tự mở tiệm.'),
    ('Preparation', 'Bên Nhật cần giấy xác nhận của ai nếu mẹ em đứng ra bảo lãnh?'),
    ('Preparation', 'Em đang nhờ cô dịch sổ điểm để kịp đợt nộp tháng mười.'),
    ('Preparation', 'Có bằng N4 mà chưa thi đậu N3 thì nộp sang trường tiếng được chưa ạ?'),
    ('Preparation', 'Em đã tập trả lời bằng tiếng Nhật trước gương mỗi tối để mai gặp trường.'),
    ('Preparation', 'Trước khi sang Nhật em lên hội cựu du học sinh hỏi về chỗ ở tháng đầu.'),
    ('', 'Video này quay bằng điện thoại nào vậy bạn?'),
    ('', 'Săn vé Hàn Quốc đại hạ giá, nhắn cho shop giữ chỗ.'),
    ('', 'Chúc cả nhà đầu tuần vui vẻ.'),
    ('', 'Mình cũng vậy, nhưng nhà mình thì khác.'),
    ('', 'Cho em hỏi cái đó có được không ạ?'),
    ('', 'Em thích văn hóa Nhật, cũng muốn ở lại Nhật lâu dài. Cả hai với em quan trọng như nhau.'),
    ('', 'Du học Nhật không phải lựa chọn của em.'),
]


def report(rows):
    assigned = sum(bool(row['label']) for row in rows)
    correct = sum(bool(expected) and row['label'] == expected for (expected, _), row in zip(CASES, rows))
    return f'{correct} gán đúng, {assigned - correct} gán sai, {len(rows) - assigned} cần xem lại'


def main():
    start = perf_counter()
    base = [dict(cleaned_text=text, **predict(text)) for _, text in CASES]
    print(f'Chế độ nhanh: {report(base)} trong {perf_counter() - start:.2f} giây', flush=True)
    start = perf_counter()
    combined, evaluated, warning = review_with_ai(
        base, lambda done, total: print(f'AI đã đọc {done}/{total}', flush=True))
    if warning:
        raise SystemExit(warning)
    print(f'Chế độ kết hợp: {report(combined)} trong {perf_counter() - start:.2f} giây (AI đọc {evaluated} câu)', flush=True)
    for index, ((expected, _), old, new) in enumerate(zip(CASES, base, combined), 1):
        print(index, expected or 'review', old['label'] or 'review', new['label'] or 'review')


if __name__ == '__main__':
    main()
