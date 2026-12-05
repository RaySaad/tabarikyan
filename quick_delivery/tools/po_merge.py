# -*- coding: utf-8 -*-
"""بناءُ i18n/ar.po من مُصدِّر أودو نفسه، لا بيدٍ.

والعيبُ الذي أصلحه هذا: الملفُّ المكتوب بيدٍ لا يحمل أسطرَ المرجع
'#: model:ir.ui.menu,name:...'. وأودو يحتاجها ليعرف **أيَّ حقلٍ في
أيِّ سجل** يُترجم؛ وبدونها يُعامَل السطرُ كترجمةِ كود - والقوائمُ
والشاشاتُ والمجموعاتُ سجلاتٌ لا كود، فلا تُترجم أبداً وتظهر
إنجليزيةً للموظّف العربي.

فالقالبُ يُصدَّر من أودو (ومعه كلُّ المراجع)، ويُملأ msgstr من
الأزواج المحفوظة، ويُكتب ما امتلأ منه فقط.

    python po_merge.py <template.pot> <pairs.json> <out.po>
"""
import io
import json
import re
import sys


def blocks(text):
    """كتلُ الملف: الترويسة أولاً ثم كتلةٌ لكل مصطلح."""
    chunks = re.split(r'\n\n+', text)
    return [c for c in chunks if c.strip()]


def msgid_of(block):
    found = re.search(r'^msgid ((?:".*"\n?)+)', block, re.M)
    if not found:
        return None
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', found.group(1))
    joined = ''.join(parts)
    return (joined.replace('\\n', '\n').replace('\\t', '\t')
            .replace('\\"', '"').replace('\\\\', '\\'))


def quote(value):
    out = value.replace('\\', '\\\\').replace('"', '\\"')
    out = out.replace('\n', '\\n').replace('\t', '\\t')
    return '"%s"' % out


def main():
    template, pairs_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    text = io.open(template, encoding='utf-8').read()
    pairs = json.load(io.open(pairs_path, encoding='utf-8'))

    parts = blocks(text)
    header = parts[0]
    # الترويسة تُوسَم بالعربية: بلا 'Language' يُستورد الملفّ للغةٍ
    # يُخمّنها أودو من اسمه، والتخمينُ يُخطئ في اللهجات.
    header = re.sub(r'"Language-Team: \\n"',
                    '"Language-Team: \\\\n"\n"Language: ar\\\\n"', header)

    kept, used = [], set()
    for block in parts[1:]:
        key = msgid_of(block)
        if not key or key not in pairs or not pairs[key].strip():
            continue
        body = re.sub(r'(?ms)^msgstr ((?:".*"\n?)+)',
                      'msgstr %s\n' % quote(pairs[key]), block)
        if body == block:
            body = block.rstrip('\n') + '\nmsgstr %s\n' % quote(pairs[key])
        kept.append(body.rstrip('\n'))
        used.add(key)

    io.open(out_path, 'w', encoding='utf-8', newline='\n').write(
        header.rstrip('\n') + '\n\n' + '\n\n'.join(kept) + '\n')
    missing = sorted(set(pairs) - used)
    print('wrote %d entries (of %d pairs)' % (len(kept), len(pairs)))
    for term in missing:
        print('  NOT IN TEMPLATE:', term)
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
