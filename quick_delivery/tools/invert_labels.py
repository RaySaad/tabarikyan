# -*- coding: utf-8 -*-
"""عكسُ أسماء الحقول وقيم التعدادات - **في مواضعها وحدها**.

والاستبدالُ الشامل خطرٌ هنا: اسمُ حقلٍ قصير مثل "الحالة" يرد أيضاً
داخل عشرات التلميحات والتعليقات التي لم تُترجم بعد. فاستبدالُه
أينما ورد يُمزّق نصوصاً أخرى ولا يُكتشف إلا بالعين.

فالاستبدالُ محصورٌ بالمواضع التي يكون فيها النصُّ **تسميةً**:

    string='...'  /  string="..."      في بايثون وXML
    _description = '...'
    ('code', '...')                     قيمةُ تعداد

وما لم يُطابَق يُذكر: نقصٌ يُرى خيرٌ من استبدالٍ لا يُرى.

    python tools/invert_labels.py <mapping.json> [--dry]
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = ('models', 'views', 'wizard', 'controllers', 'data', 'security')


def quoted(term):
    """أنماطُ المواضع التي يكون فيها النصُّ تسمية."""
    safe = re.escape(term)
    return [
        # string='...' و string="..." - بايثون وXML سواء
        (re.compile(r"(string\s*=\s*')%s(')" % safe), r'\g<1>%s\g<2>'),
        (re.compile(r'(string\s*=\s*")%s(")' % safe), r'\g<1>%s\g<2>'),
        # _description = '...'
        (re.compile(r"(_description\s*=\s*')%s(')" % safe), r'\g<1>%s\g<2>'),
        # قيمةُ تعداد: ('code', 'النص')
        (re.compile(r"(,\s*')%s('\s*\))" % safe), r'\g<1>%s\g<2>'),
        # عنوانُ شاشة في XML: <list string="..."> مشمولٌ أعلاه،
        # و <field name="name">...</field> لسجلّات البيانات
        (re.compile(r'(<field name="name">)%s(</field>)' % safe),
         r'\g<1>%s\g<2>'),
    ]


def walk():
    for folder in TARGETS:
        base = os.path.join(ROOT, folder)
        for root, _dirs, files in os.walk(base):
            if '__pycache__' in root:
                continue
            for name in files:
                if name.endswith(('.py', '.xml')):
                    yield os.path.join(root, name)


def main():
    mapping = json.load(io.open(sys.argv[1], encoding='utf-8'))
    dry = '--dry' in sys.argv
    hits = {term: 0 for term in mapping}
    # الأطولُ أولاً: نصٌّ قصير قد يكون جزءاً من طويل في نفس الموضع.
    order = sorted(mapping, key=len, reverse=True)

    for path in walk():
        src = io.open(path, encoding='utf-8').read()
        original = src
        for term in order:
            english = mapping[term]
            for pattern, template in quoted(term):
                src, count = pattern.subn(template % english, src)
                hits[term] += count
        if src != original and not dry:
            io.open(path, 'w', encoding='utf-8', newline='\n').write(src)

    done = sum(1 for term in hits if hits[term])
    print('%d/%d terms replaced (%d substitutions)%s'
          % (done, len(mapping), sum(hits.values()),
             ' [dry run]' if dry else ''))
    missed = [term for term in hits if not hits[term]]
    for term in missed:
        print('  NOT FOUND AS A LABEL: %s' % term)
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
