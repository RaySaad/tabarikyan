# -*- coding: utf-8 -*-
"""أزواجُ الترجمة: من `ar.po` القائم، ومن خرائط العكس الجديدة.

`po_merge.py` يحتاج ملفَّ أزواجٍ `{"English": "عربي"}`. وكان ذلك
الملفُّ يُكتب في مجلّدٍ مؤقّت ويُمحى بعده - فالشريحةُ التالية من
العكس تجد نفسها بلا أزواج ما سبق، فيخرج كتالوجٌ ناقص **يحذف** ترجماتٍ
كانت تعمل. ولا يصرخ شيء: الشاشاتُ تعود إنجليزيةً وحدها.

فالمصدرُ الآن `i18n/ar.po` نفسه - وهو في المستودع، يُراجَع ويُنسخ -
تُضاف إليه خرائطُ العكس مقلوبةً: الخريطةُ `{عربي: English}`
والأزواجُ `{English: عربي}`.

    python tools/po_pairs.py -o pairs.json --po i18n/ar.po \\
        --invert messages.json [--invert labels.json ...]
"""
import io
import json
import re
import sys

BLOCK = re.compile(r'\n\n+')
MSGID = re.compile(r'^msgid ((?:".*"\n?)+)', re.M)
MSGSTR = re.compile(r'^msgstr ((?:".*"\n?)+)', re.M)
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"')


def unquote(chunk):
    joined = ''.join(LITERAL.findall(chunk))
    return (joined.replace('\\n', '\n').replace('\\t', '\t')
            .replace('\\"', '"').replace('\\\\', '\\'))


def from_po(path):
    """الأزواجُ التي فيها ترجمةٌ فعلاً - والفارغةُ ليست زوجاً."""
    pairs = {}
    text = io.open(path, encoding='utf-8').read()
    for block in BLOCK.split(text):
        key, value = MSGID.search(block), MSGSTR.search(block)
        if not key or not value:
            continue
        source, target = unquote(key.group(1)), unquote(value.group(1))
        if source and target.strip():
            pairs[source] = target
    return pairs


def main():
    args = sys.argv[1:]
    out_path = None
    pairs = {}
    index = 0
    while index < len(args):
        flag = args[index]
        if flag == '-o':
            out_path = args[index + 1]
        elif flag == '--po':
            pairs.update(from_po(args[index + 1]))
        elif flag == '--invert':
            mapping = json.load(io.open(args[index + 1], encoding='utf-8'))
            for arabic, english in mapping.items():
                if english and english.strip():
                    pairs[english] = arabic
        else:
            print('unknown flag: %s' % flag)
            return 2
        index += 2
    if not out_path:
        print('-o <out.json> is required')
        return 2
    io.open(out_path, 'w', encoding='utf-8').write(
        json.dumps(pairs, ensure_ascii=False, indent=0, sort_keys=True))
    print('%d pairs written' % len(pairs))
    return 0


if __name__ == '__main__':
    sys.exit(main())
