# -*- coding: utf-8 -*-
"""عكسُ رسائل `_()` - وهي مكسورةٌ على أسطر في المصدر.

    _('كود فرع لا نعرفه لحساب "%(client)s": '
      '"%(code)s". المسجَّل عندنا: %(known)s')

فالنصُّ المنطقيُّ واحد، ومواضعُه في الملف ثلاثة. وخريطةٌ بالنصّ
الكامل لا تُطابق شيئاً، وخريطةٌ بالأجزاء تُترجم أشلاءً.

فتُجمع النصوصُ المتلاصقة داخل `_(` إلى نصٍّ واحد، ويُبحث عنه، ثم
يُستبدل **المجموعُ كلُّه** بنصٍّ إنجليزيّ واحد.

    python tools/invert_messages.py --dump out.json
    python tools/invert_messages.py mapping.json [--dry]
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = ('models', 'controllers', 'wizard')
ARABIC = re.compile(r'[\u0600-\u06FF]')

# _( ثم نصٌّ أو أكثر متلاصقة، بينها فراغٌ أو سطرٌ جديد
GROUP = re.compile(
    r"(?<![A-Za-z0-9_])_\(\s*((?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"
    r"(?:\s*(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"))*)",
    re.S)
LITERAL = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", re.S)


def joined(group):
    """النصُّ المنطقيّ من أجزائه، بفكّ الهروب كما يراه بايثون."""
    parts = []
    for found in LITERAL.finditer(group):
        raw = found.group(1) if found.group(1) is not None else found.group(2)
        parts.append(raw.replace("\\'", "'").replace('\\"', '"')
                     .replace('\\n', '\n').replace('\\t', '\t'))
    return ''.join(parts)


def as_literal(text):
    """نصٌّ بايثونيّ مفرد الاقتباس، مُهرَّبٌ كما يلزم."""
    out = text.replace('\\', '\\\\').replace("'", "\\'")
    out = out.replace('\n', '\\n').replace('\t', '\\t')
    return "'%s'" % out


def walk():
    for folder in TARGETS:
        for root, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            if '__pycache__' in root:
                continue
            for name in files:
                if name.endswith('.py'):
                    yield os.path.join(root, name)


def dump(path):
    terms = {}
    for src_path in walk():
        src = io.open(src_path, encoding='utf-8').read()
        for found in GROUP.finditer(src):
            text = joined(found.group(1))
            if ARABIC.search(text):
                terms[text] = ''
    io.open(path, 'w', encoding='utf-8').write(
        json.dumps(terms, ensure_ascii=False, indent=0))
    print('messages found: %d' % len(terms))


def apply(path, dry):
    mapping = json.load(io.open(path, encoding='utf-8'))
    hits = {term: 0 for term in mapping}
    for src_path in walk():
        src = io.open(src_path, encoding='utf-8').read()

        def swap(match):
            text = joined(match.group(1))
            english = mapping.get(text)
            if not english:
                return match.group(0)
            hits[text] += 1
            return '_(%s' % as_literal(english)

        new = GROUP.sub(swap, src)
        if new != src and not dry:
            io.open(src_path, 'w', encoding='utf-8',
                    newline='\n').write(new)
    done = sum(1 for term in hits if hits[term])
    print('%d/%d messages replaced (%d sites)%s'
          % (done, len(mapping), sum(hits.values()),
             ' [dry run]' if dry else ''))
    for term in [t for t in hits if not hits[t]]:
        print('  NOT FOUND: %s' % term[:70].replace('\n', ' '))
    return 1 if any(not hits[t] for t in hits) else 0


def main():
    if sys.argv[1] == '--dump':
        dump(sys.argv[2])
        return 0
    return apply(sys.argv[1], '--dry' in sys.argv)


if __name__ == '__main__':
    sys.exit(main())
