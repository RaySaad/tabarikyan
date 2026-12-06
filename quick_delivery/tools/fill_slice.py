# -*- coding: utf-8 -*-
"""تعبئةُ خريطةٍ بالترتيب، وفحصُها قبل الكتابة.

تُلحق القيمُ بالمفاتيح بترتيب الملف: إعادةُ كتابة المفتاح العربيّ
بيدي تُخطئ شدّةً أو همزةً فلا يُطابق، ولا يصرخ شيء.

ويُفحص أربعةُ أشياء:

* العدد.
* الحوافظُ `%(name)s` في الطرفين سواء.
* لا نصَّ إنجليزيّاً مكرَّراً **داخل الشريحة**: نصّان عربيّان
  يندمجان في مدخلةٍ واحدة فتصير ترجمةُ أحدهما ترجمةَ الآخر.
* ولا اصطدامَ **بالكتالوج القائم**: نصٌّ إنجليزيٌّ موجودٌ فيه بعربيٍّ
  مختلف هو نفسُ الاندماج، لكنه يعبر الشرائح فلا تراه الشريحةُ وحدها.

    python tools/fill_slice.py <src.json> <translations.py>

وملفُّ الترجمات يُعرّف `ENGLISH` قائمةً بترتيب المفاتيح، وله أن
يُعرّف `TAKEOVER` بنصوصٍ إنجليزية تُستلَم من مدخلةٍ قائمة بقصد.
"""
import io
import json
import os
import re
import sys

PLACEHOLDER = re.compile(r'%(?:\([^)]+\))?[-#0-9. +]*[a-zA-Z]')
PO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  'i18n', 'ar.po')
ENTRY = re.compile(r'^msgid ((?:".*"\n?)+)msgstr ((?:".*"\n?)+)', re.M)
PO_LIT = re.compile(r'"((?:[^"\\]|\\.)*)"')


def existing():
    pairs = {}
    text = io.open(PO, encoding='utf-8').read()
    for found in ENTRY.finditer(text):
        def unpo(chunk):
            joined = ''.join(PO_LIT.findall(chunk))
            return (joined.replace('\\n', '\n').replace('\\t', '\t')
                    .replace('\\"', '"').replace('\\\\', '\\'))
        english, arabic = unpo(found.group(1)), unpo(found.group(2))
        if english:
            pairs[english] = arabic
    return pairs


def main():
    src_path, trans_path = sys.argv[1], sys.argv[2]
    scope = {}
    exec(compile(io.open(trans_path, encoding='utf-8').read(),
                 trans_path, 'exec'), scope)
    english_list = scope['ENGLISH']
    # نصوصٌ إنجليزية تُشارِك مدخلةً قائمة **بقصد**، ولها حالان:
    #
    # ١. مصدرُها القديم أُعيدت تسميتُه - مُرشِّحُ بحثٍ تنازل عن
    #    الكلمة لقيمة التعداد - فمعرَّفُه القديم يسقط من القالب.
    # ٢. النصّان مفهومٌ واحد بصيغتين، فتوحيدُهما أحسنُ من تفريقٍ
    #    مُختلَق: "سُلّم اليوم" تسميةُ بطاقةٍ و"سُلّمت اليوم" تسميةُ
    #    الحقل الذي تعرضه - فليقرآ معاً.
    #
    # وتُعلَن هنا لا يُعطَّل الفحص: ما لم يُعلَن يبقى اصطداماً يُوقف
    # العمل، وهو الذي منع سبعةَ اندماجاتٍ لم تكن مقصودة.
    takeover = set(scope.get('TAKEOVER', ()))
    terms = json.load(io.open(src_path, encoding='utf-8'))
    keys = list(terms)
    if len(keys) != len(english_list):
        print('COUNT MISMATCH: %d keys, %d translations'
              % (len(keys), len(english_list)))
        return 1
    bad = 0
    old = existing()
    seen = {}
    for key, english in zip(keys, english_list):
        want = sorted(PLACEHOLDER.findall(key))
        got = sorted(PLACEHOLDER.findall(english))
        if want != got:
            bad += 1
            print('PLACEHOLDERS: %s\n   ar %s != en %s'
                  % (english[:60], want, got))
        if english in seen:
            bad += 1
            print('DUPLICATE IN SLICE: %r\n   %r\n   %r'
                  % (english[:50], seen[english][:40], key[:40]))
        seen[english] = key
        if english in old and old[english] != key and english not in takeover:
            bad += 1
            print('COLLIDES WITH CATALOGUE: %r\n   already: %r\n   now:     %r'
                  % (english[:50], old[english][:40], key[:40]))
    if bad:
        print('ABORTED, %d problems' % bad)
        return 1
    io.open(src_path, 'w', encoding='utf-8').write(json.dumps(
        dict(zip(keys, english_list)), ensure_ascii=False, indent=0))
    print('%d translations written' % len(keys))
    return 0


if __name__ == '__main__':
    sys.exit(main())
