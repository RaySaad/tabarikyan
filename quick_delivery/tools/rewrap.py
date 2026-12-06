# -*- coding: utf-8 -*-
"""إعادةُ لفّ نداءات `_()` الطويلة إلى ٧٩ عموداً.

الأداةُ التي عكست الرسائل تضع النصَّ الإنجليزيّ في سطرٍ واحد، فيبلغ
بعضُها ٢٧١ حرفاً - والكودُ كلُّه على ٧٩.

وللطولِ سببان لا سبب:

١. **النصُّ طويل**: فيُقسَّم عند الفراغات إلى نصوصٍ متلاصقة تُحاذى
   تحت الاقتباس الأول. والقطعُ عند الفراغ وحده، فـ`%(name)s` و`\\n`
   لا فراغَ فيهما فلا تُكسران.

٢. **النداءُ طويل**: `raise ValidationError(_('نصٌّ قصير') % x)` -
   النصُّ قصير والحشوُ عميق، فلا يُجدي قطعُ النصّ. فيُكسر النداءُ
   عند قوسِه (أو عند `=`) ويُعاد الحشوُ أربعةً، كما في سائر الكود:

       raise ValidationError(
           _('...') % x)

وما لم يُفلح فيه هذا ولا ذاك يُترك طويلاً ليُرى: سطرٌ طويل يُعدّه
الفحصُ خيرٌ من سطرٍ مُشوَّه لا يعدّه أحد.
"""
import io
import re
import sys

LIMIT = 79
FLOOR = 34                       # أدنى عرضٍ معقول لقطعة نصّ
CALL = re.compile(r"_\('((?:[^'\\]|\\.)*)'")
# أيُّ نصٍّ مفردِ الاقتباس: `help='...'` ورسالةُ القيد وغيرُهما ليست
# بعد `_(`، والقطعُ إلى نصوصٍ متلاصقة يحفظ القيمةَ حرفاً بحرف فلا
# يضرّ أن يكون النصُّ SQL أو رابطاً.
ANY = re.compile(r"'((?:[^'\\]|\\.)*)'")


def chunks(text, width):
    """قطعٌ لا يتجاوز الواحدُ منها العرضَ، والقطعُ عند الفراغ.

    الفراغُ الفاصل يبقى في ذيل القطعة السابقة: النصوصُ المتلاصقة
    تُجمَع بلا فاصل، فلو ضاع الفراغُ لالتصقت الكلمتان.
    """
    out, current = [], ''
    for word in text.split(' '):
        candidate = (current + ' ' + word) if current else word
        if current and len(candidate) + 1 > width:
            out.append(current + ' ')
            current = word
        else:
            current = candidate
    if current:
        out.append(current)
    return out


def longest(line):
    """أطولُ نصٍّ في السطر - هو الذي أطال السطر فهو الذي يُقطع."""
    best = None
    for found in ANY.finditer(line):
        if best is None or len(found.group(1)) > len(best.group(1)):
            best = found
    return best


def wrap_literal(line):
    """لفُّ النصّ في موضعه، أو None إن لم يكفِ العرض."""
    found = CALL.search(line) or longest(line)
    if not found:
        return None
    body = found.group(1)
    # عمودُ الاقتباس الفاتح نفسِه: بعد `_(` بحرفين، وفي النصِّ
    # المجرَّد أولُ المُطابَقة. والحشوُ يُحاذي الاقتباساتِ بعضَها.
    open_col = line.index("'", found.start())
    head, tail = line[:open_col], line[found.end():]
    pad = ' ' * open_col
    room = LIMIT - open_col - 2 - len(tail.rstrip())
    for width in range(LIMIT - open_col - 2, FLOOR - 1, -1):
        pieces = chunks(body, width)
        # قطعةٌ واحدة تعني أن السطرَ ما زال طويلاً، فيُضيَّق لا يُستسلم
        if len(pieces) > 1 and len(pieces[-1]) <= room:
            lines = [head + "'" + pieces[0] + "'"]
            for piece in pieces[1:-1]:
                lines.append(pad + "'" + piece + "'")
            lines.append(pad + "'" + pieces[-1] + "'" + tail)
            return '\n'.join(lines)
    return None


def split_call(line):
    """كسرُ النداء عند قوسِه أو عند `=`، ثم لفُّ ما بعده."""
    found = CALL.search(line)
    if not found:
        return None
    head = line[:found.start()]
    indent = len(line) - len(line.lstrip())
    stripped = head.rstrip()
    # القوسُ والفاصلةُ وحدها تحمل السطرَ التالي. والكسرُ بعد `=` خطأٌ
    # نحويّ لا لفّ: لا قوسَ يُكمل التعبير، فتُترك تلك المواضعُ لليد.
    if not stripped or not stripped.endswith(('(', '[', ',')):
        return None
    rest = ' ' * (indent + 4) + line[found.start():]
    if len(rest) <= LIMIT:
        return stripped + '\n' + rest
    wrapped = wrap_literal(rest)
    return (stripped + '\n' + wrapped) if wrapped else None


def rewrap_line(line):
    return wrap_literal(line) or split_call(line)


def main():
    changed = 0
    for path in sys.argv[1:]:
        src = io.open(path, encoding='utf-8').read()
        out, hit = [], False
        for line in src.split('\n'):
            new = rewrap_line(line) if len(line) > LIMIT else None
            out.append(new if new else line)
            hit = hit or bool(new)
        if hit:
            io.open(path, 'w', encoding='utf-8',
                    newline='\n').write('\n'.join(out))
            changed += 1
    print('rewrapped %d files' % changed)


if __name__ == '__main__':
    main()
