# -*- coding: utf-8 -*-
"""عكسُ نصوص الشاشات - ومرجعُها القالبُ لا مسحُ الملف.

نصُّ الشاشة ليس نصّاً مُقتبَساً بل **محتوى عقدةٍ**: فيه وسمٌ داخليٌّ
(`<b>` و`<br/>` و`<code>`) وأسطرٌ وحشوُ تنسيق. وأودو يُصدّر العقدةَ
كما هي، فالمُعرَّفُ يحمل ذلك كلَّه.

ومن مسح الملفَّ بنفسه قطّع العقدةَ عند الوسم الداخليّ فترجم أشلاءً،
والقالبُ وحده يقول ما المُعرَّفُ حقّاً. فيُقرأ منه، ويُطابَق في
الملفات حرفاً بحرف - **بحدَّين**:

* **حدُّ العقدة أو السمة**: `'تجريبي'` جزءٌ من كلمة `'التجريبية'`،
  واستبدالٌ بلا حدٍّ يُخرج `الSandboxة`. وأودو لا يستخرج إلا العقدةَ
  كاملةً أو السمةَ كاملةً، فهذه حدودُه هو.
* **خارجَ التعليقات**: التعليقاتُ تحمل نثراً عربيّاً يشرح "لِمَ"،
  وفيه عباراتٌ تُطابق التسميات. واستبدالٌ فيها يُمزّق الشرحَ ولا
  يُفيد - gettext لا يراها أصلاً.

    python tools/invert_views.py --check mapping.json
    python tools/invert_views.py mapping.json [--dry]
    python tools/invert_views.py --pairs mapping.json pairs.json

و`--pairs` **لازمٌ لا اختياريّ**: أزواجُ هذه الشريحة مفتاحُها النصُّ
الملفوف لا المكتوب، فتُؤخذ منه لا من الخريطة.

و`--check` يُجيب قبل الترجمة: أيُّ مُعرَّفٍ يوجد وأيُّه لا، وأيُّه
في أكثر من موضع - فلا تُترجَم مئةٌ ثم يُعلم أن نصفها لا يُطابق.
"""
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# تطبيقُ المندوب وصفحةُ التتبُّع **لا تُعكسان**: قارئُهما عربيٌّ لا
# موظَّفُ خلفية، وأكثرُ نصوصهما في JS داخليٍّ لا يمسّه gettext.
SKIP = ('driver_app_template.xml', 'tracking_page_template.xml')
COMMENT = re.compile(r'(<!--.*?-->)', re.S)


def files():
    found = []
    for folder in ('views', 'data', 'wizard', 'security', 'report'):
        found += sorted(glob.glob(os.path.join(ROOT, folder, '*.xml')))
    found += sorted(glob.glob(os.path.join(
        ROOT, 'static', 'src', '**', '*.xml'), recursive=True))
    return [path for path in found if os.path.basename(path) not in SKIP]


def segments(src):
    """الملفُّ قطعاً: الفرديّةُ تعليقاتٌ لا تُمسّ، والزوجيّةُ تُعكس."""
    return COMMENT.split(src)


def patterns(term):
    safe = re.escape(term)
    return (
        # >  نصُّ العقدة  <   والحشوُ المحيط يُحفظ كما هو
        re.compile(r'(?<=>)(\s*)' + safe + r'(\s*)(?=<)', re.S),
        # ="قيمةُ السمة"
        re.compile(r'(?<=")' + safe + r'(?=")', re.S),
    )


def reflow(term, english):
    """الإنجليزيُّ بحشوِ العربيِّ نفسِه - فلا ينكسر تنسيقُ الملف.

    العقدةُ في الملف مُهندَمة: أسطرٌ وحشوٌ ثابت. فيُقرأ حشوُ أولِ
    سطرٍ تالٍ في النصّ الأصلي، ويُلَفُّ الإنجليزيُّ عليه. وبلا أسطرٍ
    في الأصل يُترك الإنجليزيُّ سطراً واحداً.
    """
    lines = term.split('\n')
    if len(lines) == 1:
        return english
    pad = re.match(r'[ \t]*', lines[1]).group(0)
    width = max(40, 79 - len(pad))
    out, current = [], ''
    for word in english.split(' '):
        candidate = (current + ' ' + word) if current else word
        if current and len(candidate) > width:
            out.append(current)
            current = word
        else:
            current = candidate
    if current:
        out.append(current)
    return ('\n' + pad).join(out)


def count_in(src, term):
    node, attr = patterns(term)
    total = 0
    for index, chunk in enumerate(segments(src)):
        if index % 2:
            continue
        total += len(node.findall(chunk)) + len(attr.findall(chunk))
    return total


def check(mapping):
    missing, many = [], []
    for term in mapping:
        found = []
        for path in files():
            count = count_in(io.open(path, encoding='utf-8').read(), term)
            if count:
                found.append((os.path.basename(path), count))
        total = sum(count for _name, count in found)
        if not total:
            missing.append(term)
        elif total > 1:
            many.append((total, term, found))
    print('%d terms: %d not found, %d in more than one site'
          % (len(mapping), len(missing), len(many)))
    for term in missing[:12]:
        print('  NOT FOUND: %r' % term[:80])
    for total, term, found in sorted(many, reverse=True)[:14]:
        print('  %d SITES %s: %r' % (total, found, term[:55]))
    return 1 if missing else 0


def apply(mapping, dry):
    hits = {term: 0 for term in mapping}
    for path in files():
        src = io.open(path, encoding='utf-8').read()
        chunks = segments(src)
        for index, chunk in enumerate(chunks):
            if index % 2:                       # تعليقٌ: لا يُمسّ
                continue
            # الأطولُ أولاً: نصٌّ قصير قد يكون جزءاً من طويل
            for term in sorted(mapping, key=len, reverse=True):
                english = mapping[term]
                if not english:
                    continue
                node, attr = patterns(term)
                body = reflow(term, english)

                def swap_node(found, body=body, term=term):
                    hits[term] += 1
                    return found.group(1) + body + found.group(2)

                def swap_attr(_found, english=english, term=term):
                    hits[term] += 1
                    return english

                chunk = node.sub(swap_node, chunk)
                chunk = attr.sub(swap_attr, chunk)
            chunks[index] = chunk
        new = ''.join(chunks)
        if new != src and not dry:
            io.open(path, 'w', encoding='utf-8', newline='\n').write(new)
    done = sum(1 for term in hits if hits[term])
    print('%d/%d replaced (%d sites)%s'
          % (done, len(mapping), sum(hits.values()),
             ' [dry run]' if dry else ''))
    missed = [term for term in hits if not hits[term]]
    for term in missed:
        print('  NOT FOUND: %r' % term[:70])
    return 1 if missed else 0


def pairs_file(mapping, out_path):
    """الأزواجُ بالنصّ **كما استقرّ في الملف** لا كما كُتب.

    اللفُّ يُدخل أسطراً وحشواً، وأودو يُصدّر العقدةَ بحشوها - فمُعرَّفُ
    القالب هو النصُّ الملفوف. وزوجٌ مفتاحُه النصُّ المكتوب سطراً
    واحداً لا يُطابق شيئاً، فيخرج الكتالوجُ ناقصاً أربعةً وثلاثين
    سطراً: أطولُ النصوص وأغناها شرحاً، وهي بعينها ما يُقرأ.
    """
    out = {}
    for term, english in mapping.items():
        if english:
            out[term] = reflow(term, english)
    io.open(out_path, 'w', encoding='utf-8').write(
        json.dumps(out, ensure_ascii=False, indent=0))
    print('%d pairs written (reflowed)' % len(out))
    return 0


def main():
    if sys.argv[1] == '--check':
        return check(json.load(io.open(sys.argv[2], encoding='utf-8')))
    if sys.argv[1] == '--pairs':
        return pairs_file(
            json.load(io.open(sys.argv[2], encoding='utf-8')), sys.argv[3])
    mapping = json.load(io.open(sys.argv[1], encoding='utf-8'))
    return apply(mapping, '--dry' in sys.argv)


if __name__ == '__main__':
    sys.exit(main())
