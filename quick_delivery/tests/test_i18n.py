# -*- coding: utf-8 -*-
"""عكسُ لغة المصدر - وحارسُ تلازم الملفّين.

أودو **لا يُترجم إلى الإنجليزية**: في شيفرته `if lang == 'en_US':
translation = source`. فالإنجليزيةُ هي لغةُ المصدر عنده، وأيُّ
`en_US.po` يُهمَل. ولا سبيلَ إلى الإنجليزية إلا بعكس الاتجاه:
الإنجليزية في الكود، والعربية في `i18n/ar.po`.

وخطرُ هذا العكس أن **العربية صارت تابعةً لملفّ**. فكانت مكتوبةً في
الكود لا تُفقد، وصارت في ar.po: فإن نُقل نصٌّ إلى الإنجليزية ولم
يُكتب سطرُه في ar.po، رأى موظّفو غرفة العمليات إنجليزيةً في موضعٍ
عربيّ - ولا يُكتشف إلا بالعين.

وأخطرُ منه **فقدُ حافظة**: `%(name)s` تسقط من الترجمة فيُرفع
KeyError في وجه المستخدم لحظةَ الخطأ - أي أن رسالة الخطأ نفسها
تتحوّل إلى خطأ. ولذلك يُطابَق كلُّ حافظٍ هنا، واحداً واحداً.
"""
import io
import os
import re

from odoo.tests import TransactionCase, tagged

# حوافظ بايثون المسمّاة والمُرقَّمة، وحوافظ أودو في الشاشات.
PLACEHOLDER_RE = re.compile(r'%\([a-zA-Z_][a-zA-Z0-9_]*\)[sdfr]|%[sdfr]')
ARABIC_RE = re.compile(r'[؀-ۿ]')


def _unquote(chunk):
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', chunk)
    joined = ''.join(parts)
    return (joined.replace('\\n', '\n').replace('\\t', '\t')
            .replace('\\"', '"').replace('\\\\', '\\'))


@tagged('post_install', '-at_install')
class TestArabicCatalogue(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        here = os.path.dirname(os.path.abspath(__file__))
        cls.po_path = os.path.join(os.path.dirname(here), 'i18n', 'ar.po')

    def _pairs(self):
        """كلُّ (إنجليزي، عربي) في الملف، بلا ترويسته."""
        text = io.open(self.po_path, encoding='utf-8').read()
        pairs = []
        for found in re.finditer(
                r'^msgid ((?:".*"\n?)+)msgstr ((?:".*"\n?)+)',
                text, re.M):
            english = _unquote(found.group(1))
            arabic = _unquote(found.group(2))
            if english:
                pairs.append((english, arabic))
        return pairs

    def test_the_arabic_catalogue_exists_and_is_not_empty(self):
        """بلا ملفٍّ لا عربية: ومن يُثبّت الوحدة بالعربية يرى
        إنجليزيةً في كل موضع."""
        self.assertTrue(os.path.exists(self.po_path),
                        'i18n/ar.po غائب - العربية تُفقد كلّها')
        self.assertTrue(self._pairs(), 'i18n/ar.po بلا أزواج')

    def test_every_english_term_has_an_arabic_one(self):
        """سطرٌ بلا ترجمة يُعرض إنجليزياً لموظّفٍ عربيّ - ولا يُكتشف
        إلا بالعين."""
        empty = [english for english, arabic in self._pairs()
                 if not arabic.strip()]
        self.assertFalse(empty, 'نصوصٌ بلا ترجمة عربية: %s'
                         % '، '.join(empty[:5]))

    def test_no_arabic_remains_in_a_source_term(self):
        """العكسُ يكون تامّاً في كل سطر: msgid عربيّ يعني أن النصّ
        لم يُنقل - فالإنجليزية لا تظهر، والسطرُ يُترجم العربيةَ إلى
        نفسها."""
        bad = [english for english, _arabic in self._pairs()
               if ARABIC_RE.search(english)]
        self.assertFalse(bad, 'مصدرٌ عربيّ لم يُعكس: %s'
                         % '، '.join(bad[:5]))

    def test_every_entry_carries_its_reference(self):
        """**العيب الذي وقع فعلاً**: ملفٌّ كُتب بيدٍ بلا أسطر مرجع.

        فأودو يحتاج `#: model:ir.ui.menu,name:xmlid` ليعرف أيَّ
        حقلٍ في أيِّ سجل يُترجم. وبدونها يُعامَل السطرُ كترجمةِ
        **كود** - والقوائمُ والشاشاتُ والمجموعاتُ سجلاتٌ لا كود،
        فلا تُترجم أبداً.

        ولم يُرفض الملفّ ولم يُسجَّل خطأ: اُستورد صامتاً ولم يُطبَّق
        شيء، ورأى الموظّفُ العربيّ قائمةً إنجليزية. **وصمتُ الفشل
        هو ما يجعل هذا الحارس لازماً** - ولذلك يُولَّد الملفُّ من
        مُصدِّر أودو نفسه، لا بيد.
        """
        text = io.open(self.po_path, encoding='utf-8').read()
        blocks = [b for b in re.split(r'\n\n+', text) if 'msgid "' in b]
        bare = []
        for block in blocks:
            key = re.search(r'^msgid "(.*)"', block, re.M)
            if not key or not key.group(1):
                continue          # الترويسة
            if not re.search(r'^#: ', block, re.M):
                bare.append(key.group(1))
        self.assertFalse(bare, 'أسطرٌ بلا مرجع - لن تُطبَّق أبداً: %s'
                         % '، '.join(bare[:5]))

    def test_the_catalogue_covers_the_navigation(self):
        """القائمةُ أولُ ما يراه الموظّف، وأولُ ما ظهر إنجليزياً."""
        pairs = dict(self._pairs())
        for term in ('Delivery', 'Orders', 'Drivers', 'Merchants',
                     'Messaging', 'Configuration', 'SIM Cards'):
            self.assertIn(term, pairs, 'القائمة "%s" بلا عربية' % term)

    def test_the_placeholders_match_on_both_sides(self):
        """حافظٌ يسقط من الترجمة يرفع KeyError في وجه المستخدم لحظةَ
        الخطأ - أي أن رسالة الخطأ نفسها تتحوّل إلى خطأ.

        والمطابقة بالمجموعة لا بالترتيب: العربية تُقدّم وتُؤخّر في
        الجملة بطبعها، والحافظُ المسمّى يسمح بذلك - فالترتيب ليس
        عيباً، والغيابُ عيب.
        """
        for english, arabic in self._pairs():
            if not arabic:
                continue
            source = set(PLACEHOLDER_RE.findall(english))
            target = set(PLACEHOLDER_RE.findall(arabic))
            self.assertEqual(
                source, target,
                'حوافظ مختلفة في "%s": المصدر %s والترجمة %s'
                % (english[:60], sorted(source), sorted(target)))

    def test_a_numbered_placeholder_is_not_used_where_order_changes(self):
        """'%s' غيرُ مسمّى: العربية تُقدّم وتُؤخّر، فجملةٌ فيها
        اثنان تُترجم مقلوبةً ولا شيء يمنع. والمسمّى يحرس نفسه.

        فالحارسُ على ما فيه أكثر من واحد - والواحدُ لا يُقلب.
        """
        loose = [english for english, arabic in self._pairs()
                 if arabic and len(re.findall(r'(?<!\()%[sdfr]', english)) > 1]
        self.assertFalse(loose, 'أكثرُ من حافظٍ غير مسمّى في: %s'
                         % '، '.join(loose[:3]))
