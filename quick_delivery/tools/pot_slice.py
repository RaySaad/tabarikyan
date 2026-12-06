# -*- coding: utf-8 -*-
"""استخراجُ مصطلحات القالب العربية بنوعِ موضعها.

القالبُ هو المرجعُ الصادق: هو يقول **ما يراه أودو قابلاً للترجمة**،
بخلاف مسحٍ للمصدر يخلط التسميةَ بالبيانات وبنصِّ السجلّ.

    python pot_slice.py fresh.pot <kind> out.json

و`kind` أحدُ: fields_help، selection، constraint، view، action، code
"""
import io
import json
import re
import sys

ARABIC = re.compile(r'[؀-ۿ]')
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"')

KINDS = {
    'fields_help': r'^#: model:ir\.model\.fields,help:',
    'selection': r'^#: model:ir\.model\.fields\.selection,name:',
    'constraint': r'^#: model:ir\.model\.constraint,message:',
    # نصوصُ الشاشات ومساعدةُ الإجراءات مرجعُها `model_terms:` لا
    # `model:`: فالمُترجَم جزءٌ من قيمة الحقل لا القيمةُ كلُّها.
    'view': r'^#: model_terms:ir\.ui\.view,arch_db:',
    'action': r'^#: model_terms:ir\.actions\.act_window,help:',
    'code': r'^#: code:',
}


def unquote(chunk):
    joined = ''.join(LITERAL.findall(chunk))
    return (joined.replace('\\n', '\n').replace('\\t', '\t')
            .replace('\\"', '"').replace('\\\\', '\\'))


def main():
    template, kind, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    marker = re.compile(KINDS[kind], re.M)
    text = io.open(template, encoding='utf-8').read()
    terms = {}
    for block in re.split(r'\n\n+', text):
        found = re.search(r'^msgid ((?:".*"\n?)+)', block, re.M)
        if not found or not marker.search(block):
            continue
        term = unquote(found.group(1))
        if term and ARABIC.search(term):
            terms[term] = ''
    io.open(out_path, 'w', encoding='utf-8').write(
        json.dumps(terms, ensure_ascii=False, indent=0))
    print('%s: %d terms' % (kind, len(terms)))


if __name__ == '__main__':
    main()
