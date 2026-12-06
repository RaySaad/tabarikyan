# -*- coding: utf-8 -*-
"""عكسُ النصوص التي يُترجمها أودو بلا `_()`.

`help=` وقيمةُ التعداد ورسالةُ القيد تُصدَّر إلى القالب من تعريف
النموذج نفسه، فلا تحتاج `_()` - ولذلك لا تراها أداةُ الرسائل.

**ولا يُستبدل النصُّ أينما ورد**: `'غير متصل'` قيمةُ تعداد، وقد ترد
نفسُها قيمةَ بيانات أو طرفَ مقارنةٍ في موضعٍ آخر، فاستبدالٌ شامل
يُغيّر منطقاً لا تسمية. فيُشترط أمران معاً: أن يكون النصُّ في الخريطة
(أي أن القالبَ ذكره)، وأن يكون **موضعُه** من المواضع المعروفة:

    help='...'                     تلميحُ حقل
    ('code', '...')                قيمةُ تعداد
    models.Constraint('sql', '...')  رسالةُ قيد

والنصوصُ المتلاصقة تُجمع أولاً: التلميحُ الطويل مكسورٌ على أسطر.

    python tools/invert_attrs.py --dump <kind> out.json
    python tools/invert_attrs.py <kind> mapping.json [--dry]

و`kind` أحدُ: help، selection، constraint
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = ('models', 'controllers', 'wizard')
ARABIC = re.compile(r'[\u0600-\u06FF]')

_LIT = r"(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"
_GROUP = r'(%s(?:\s*%s)*)' % (_LIT, _LIT)
LITERAL = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", re.S)

KINDS = {
    'help': re.compile(r'help\s*=\s*' + _GROUP, re.S),
    'selection': re.compile(r"\(\s*'[A-Za-z0-9_.-]+'\s*,\s*" + _GROUP
                            + r'\s*\)', re.S),
    'constraint': re.compile(r'models\.Constraint\(\s*' + _GROUP
                             + r'\s*,\s*' + _GROUP, re.S),
}
# أيُّ مجموعةٍ في النمط هي النصُّ المُترجَم (القيدُ أولُه SQL)
GROUP_INDEX = {'help': 1, 'selection': 1, 'constraint': 2}


def joined(group):
    """النصُّ المنطقيّ من أجزائه، بفكّ الهروب كما يراه بايثون."""
    parts = []
    for found in LITERAL.finditer(group):
        raw = found.group(1) if found.group(1) is not None else found.group(2)
        parts.append(raw.replace("\\'", "'").replace('\\"', '"')
                     .replace('\\n', '\n').replace('\\t', '\t'))
    return ''.join(parts)


def as_literal(text):
    out = text.replace('\\', '\\\\').replace("'", "\\'")
    out = out.replace('\n', '\\n').replace('\t', '\\t')
    return "'%s'" % out


def walk():
    for folder in TARGETS:
        for root, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            if '__pycache__' in root:
                continue
            for name in sorted(files):
                if name.endswith('.py'):
                    yield os.path.join(root, name)


def dump(kind, path):
    pattern, index = KINDS[kind], GROUP_INDEX[kind]
    terms = {}
    for src_path in walk():
        src = io.open(src_path, encoding='utf-8').read()
        for found in pattern.finditer(src):
            text = joined(found.group(index))
            if ARABIC.search(text):
                terms[text] = ''
    io.open(path, 'w', encoding='utf-8').write(
        json.dumps(terms, ensure_ascii=False, indent=0))
    print('%s: %d terms found' % (kind, len(terms)))


def apply(kind, path, dry):
    pattern, index = KINDS[kind], GROUP_INDEX[kind]
    mapping = json.load(io.open(path, encoding='utf-8'))
    hits = {term: 0 for term in mapping}
    for src_path in walk():
        src = io.open(src_path, encoding='utf-8').read()

        def swap(match):
            whole = match.group(0)
            text = joined(match.group(index))
            english = mapping.get(text)
            if not english:
                return whole
            hits[text] += 1
            # يُستبدل النصُّ وحده داخل المُطابَقة، فيبقى ما حوله
            start = match.start(index) - match.start(0)
            end = match.end(index) - match.start(0)
            return whole[:start] + as_literal(english) + whole[end:]

        new = pattern.sub(swap, src)
        if new != src and not dry:
            io.open(src_path, 'w', encoding='utf-8',
                    newline='\n').write(new)
    done = sum(1 for term in hits if hits[term])
    print('%d/%d replaced (%d sites)%s'
          % (done, len(mapping), sum(hits.values()),
             ' [dry run]' if dry else ''))
    # نصٌّ استُبدل في أكثر من موضعين يُذكر: قد يكون أحدُها بياناتٍ
    # لا تسمية، فيُراجع بالعين قبل القبول.
    for term in sorted(hits, key=lambda t: -hits[t]):
        if hits[term] > 2:
            print('  %d SITES: %s' % (hits[term], term[:60]))
    missed = [term for term in hits if not hits[term]]
    for term in missed:
        print('  NOT FOUND IN THIS POSITION: %s'
              % term[:70].replace('\n', ' '))
    return 1 if missed else 0


def main():
    if sys.argv[1] == '--dump':
        dump(sys.argv[2], sys.argv[3])
        return 0
    return apply(sys.argv[1], sys.argv[2], '--dry' in sys.argv)


if __name__ == '__main__':
    sys.exit(main())
