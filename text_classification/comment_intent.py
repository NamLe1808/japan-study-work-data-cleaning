"""Evidence of benefits and desired outcomes in conversational Vietnamese."""

import re

BOTH = 'Motivation + Purpose'


def patterns(*expressions):
    return tuple(re.compile(r'\b(?:' + item + r')\b') for item in expressions)


# Benefits may be attributed to parents or discussed critically. A bare
# salary, school name or expense is not sufficient evidence of an incentive.
BENEFITS = patterns(
    r'\d+ năm.{0,45}(?:nhật|việt nam|vn).{0,55}(?:bằng |ngang |số tiền |kiếm được ).{0,25}\d+ năm.{0,12}(?:nhật|việt nam|vn)',
    r'(?:thu nhập|lương).{0,24}(?:gấp|cao hơn|hấp dẫn hơn).{0,26}(?:ở nhà|trong nước|việt nam|vn)',
    r'(?:một|\d+) năm (?:làm |ở |bên )*nhật.{0,28}(?:bằng|ngang).{0,28}(?:ở quê|ở nhà|trong nước|việt nam)',
    r'(?:bằng cấp|tấm bằng|kiến thức|kinh nghiệm).{0,28}(?:mở ra|mở rộng|mang lại).{0,10}(?:cơ hội|triển vọng)',
    r'(?:lương (?:khởi điểm|đầu tay)|thu nhập ban đầu).{0,18}\d+\s*(?:man|triệu|yên)',
    r'(?:du học|đi nhật|sang nhật|đi học).{0,27}(?:để kiếm tiền|dễ (?:làm )?giàu|kiếm (?:được )?nhiều tiền)',
    r'(?:cho đi|mục đích|động cơ).{0,28}(?:kiếm tiề[nm]|là tiền)',
    r'(?:chọn việc|chọn công việc).{0,25}(?:mức lương|thu nhập)',
    r'(?:có|lấy được) (?:tấm )?bằng.{0,36}(?:tương lai|triển vọng|cơ hội nghề nghiệp).{0,16}(?:sáng|rộng|tốt)',
    r'(?:giá trị của (?:tri|trí|chi) thức|kiến thức tích lũy).{0,24}(?:lâu dài|mới có giá|về sau)',
    r'(?:trong tay có tiền|kiếm được tiền).{0,30}(?:trống không|thiếu kiến thức|chẳng học được gì)',
)
OUTCOMES = patterns(
    r'(?:xác định|muốn|định) (?:đi để học|đi học để học|đi du học (?:với|và|để) (?:đi )?làm)',
    r'(?:du học|sang nhật học) (?:về |chuyên )?ngành (?:[\w]+ ){0,2}?[\w]+(?= (?:có được|thì|được không)|$|[.,!?])',
    r'(?:muốn|mong|dự định|định) (?:sau này )?(?:được |sẽ )?(?:học senmon|học trường chuyên môn|nhập (?:tịch|quốc tịch) nhật)',
    r'(?:học|hc) xong.{0,32}(?:làm|lm).{0,16}trả nợ',
    r'(?:để|mong|muốn).{0,22}(?:công việc|cv|việc làm).{0,24}ổn định',
    r'(?:để|mong|muốn|nhằm) (?:sau này |ra trường )?(?:có (?:một )?)?(?:nghề nghiệp vững vàng|việc ổn định|công việc đúng ngành|việc làm lâu dài)',
    r'(?:lấy|đạt) (?:bằng |chứng chỉ )?n[1-5].{0,45}(?:chọn việc|chọn công việc|xin việc)',
    r'(?:học|học ngành) [\w ]{1,36} ở nhật.{0,22}về (?:việt nam|vn|nước).{0,14}(?:xin việc|làm việc)',
    r'(?:qua|sang).{0,32}(?:đi làm luôn|làm việc ngay)',
    r'(?:lên|trở thành|làm) (?:làm )?quản lý ở (?:việt nam|vn)|(?:gửi|gởi) (?:tiền )?về cho (?:gia đình|gd)',
    r'(?:để|muốn) học hỏi.{0,22}(?:để biết|mở rộng|kinh nghiệm)',
    r'mục đích.{0,12}là tiền',
)
OUT_OF_SCOPE = patterns(
    r'(?:học|học đại học|học đhoc|học đh|học cđ).{0,23}(?:ở việt nam|trong nước|trong nc|ở vn).{0,35}(?:visa kĩ sư|visa kỹ sư|sang đó (?:làm|lm)|sau đó sang nhật)',
    r'(?:chưa bao giờ|không hề) (?:tôi |mình )?muốn cho con.{0,24}(?:nước ngoài|nhật)',
    r'(?:gia đình|ba mẹ|bố mẹ|cái nhà).{0,90}(?:đừng qua|đừg qua|không cho.{0,10}qua)',
    r'(?:nhà nghèo|nhà không có điều kiện) có nên đi du học',
    r'(?:đã |từng |t )học.{0,25}ở nhật xong.{0,110}về (?:việt nam|vn).{0,18}lương',
    r'(?:mình|tôi) chọn học (?:đại học|đh) ở (?:việt nam|vn)',
)
OPEN_QUESTION = patterns(r'(?:với |vì )?mục đích (?:gì|nào)(?: vậy| thế)?$')
DENIAL = re.compile(r'(?:không|chẳng|chưa bao giờ|đừng|chả)\s+(?:hề\s+)?$')


def first_cue(expressions, text):
    for expr in expressions:
        for match in expr.finditer(text):
            if not DENIAL.search(text[max(0, match.start()-24):match.start()]):
                return match.group()
    return ''


def comment_cues(text):
    return first_cue(BENEFITS, text), first_cue(OUTCOMES, text)
