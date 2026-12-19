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
NAMED_RE = re.compile(r'%\([^)]*\)[-#0-9. +]*[a-zA-Z]')
LOOSE_RE = re.compile(r'%[-#0-9. +]*[a-zA-Z]')
ARABIC_RE = re.compile(r'[؀-ۿ]')

_LIT = r"(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"
_GROUP = r'(%s(?:\s*%s)*)' % (_LIT, _LIT)

# تسمياتٌ يُصدّرها أودو من تعريف النموذج بلا `_()`.
LABEL_RES = (
    re.compile(r'string\s*=\s*' + _GROUP, re.S),
    re.compile(r'help\s*=\s*' + _GROUP, re.S),
    re.compile(r'_description\s*=\s*' + _GROUP, re.S),
)
# قيمُ التعداد **داخل `fields.Selection([...])` وحدها**: الزوجُ
# `('state', '=', 'x')` ليس تعداداً، ومسحُه بلا هذا الحدّ يُخرج
# عشراتِ المطابقات الكاذبة - أسماءَ حقولٍ ورموزَ حالاتٍ ومساراتِ روابط.
SELECTION_BLOCK_RE = re.compile(r'fields\.Selection\(\s*\[(.*?)\]', re.S)
SELECTION_PAIR_RE = re.compile(
    r"\(\s*'[A-Za-z0-9_.-]+'\s*,\s*" + _GROUP + r'\s*\)', re.S)

# نصُّ `_()` في المصدر: نصوصٌ متلاصقة تُجمع إلى msgid واحد.
GETTEXT_RE = re.compile(
    r"(?<![A-Za-z0-9_])_\(\s*((?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"
    r"(?:\s*(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"))*)",
    re.S)
PY_LITERAL_RE = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"",
                           re.S)


def _loose_placeholders(text):
    """الحوافظُ غيرُ المسمّاة - والمسمّياتُ تُمحى قبل العدّ.

    وكانت القاعدةُ `(?<!\\()%[sdfr]`: ترفض ما بعد قوسٍ فاتح لتستثني
    `%(name)s`، فتستثني معها `(%s)` - وهي حافظٌ غيرُ مسمّى كاملُ
    الخطر. فكان في الوحدة نصٌّ فيه `%s` و`(%s)` يمرُّ بلا حارس.
    """
    return LOOSE_RE.findall(NAMED_RE.sub('', text))


def _join_literals(group):
    """النصُّ المنطقيّ من أجزائه المتلاصقة، كما يراه بايثون."""
    parts = []
    for found in PY_LITERAL_RE.finditer(group):
        raw = found.group(1) if found.group(1) is not None else found.group(2)
        parts.append(raw.replace("\\'", "'").replace('\\"', '"')
                     .replace('\\n', '\n').replace('\\t', '\t'))
    return ''.join(parts)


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
        for term in ('Branch Representatives', 'Representatives',
                     'Orders from the app', 'Sales by representative',
                     'Invoices by representative', 'Branch representative'):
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
                 if arabic and len(_loose_placeholders(english)) > 1]
        self.assertFalse(loose, 'أكثرُ من حافظٍ غير مسمّى في: %s'
                         % '، '.join(loose[:3]))

    def test_every_line_in_the_catalogue_is_a_well_formed_po_line(self):
        """البنيةُ قبل المضمون: سطرٌ مكسور يفسد ما حوله لا نفسه وحده.

        وقع هذا فعلاً: الأداةُ التي تبني الكتالوج استعملت `re.sub`
        بنصِّ بدلٍ فيه `\\n` مكتوبةً حرفين، و`re.sub` **يُفسّر** الهروبَ
        في البدل - فصارت سطراً حقيقياً داخل `msgstr`. وفي صيغة PO
        السطرُ الفارغ فاصلُ الكتل، فانكسرت الكتلةُ وما بعدها.

        ولم يظهر إلا في أول شريحةٍ فيها رسالةٌ ذاتُ أسطر (مفتاح الـAPI
        ورسالةُ البُعد). ثلاثُ كتلٍ فسدت، والعدُّ وحده لا يكشفها: لذا
        يُفحص **كلُّ سطر** - إما تعليقٌ أو كلمةٌ مفتاحية أو نصٌّ
        مُقتبَس، ولا رابعَ.
        """
        allowed = re.compile(r'^(#|msgid\b|msgstr\b|msgctxt\b|"|$)')
        text = io.open(self.po_path, encoding='utf-8').read()
        stray = [(number, line) for number, line
                 in enumerate(text.split('\n'), 1)
                 if not allowed.match(line)]
        self.assertFalse(
            stray, 'أسطرٌ خارج صيغة PO - الكتلةُ وما بعدها فاسدة: %s'
            % '، '.join('%d: %s' % (n, l[:40]) for n, l in stray[:4]))
        declared = len(re.findall(r'^msgid ', text, re.M))
        self.assertEqual(
            declared - 1, len(self._pairs()),
            'عددُ الكتل لا يطابق ما قُرئ منها - كتلةٌ بلا msgstr')

    def _module_sources(self):
        here = os.path.dirname(os.path.abspath(__file__))
        root = os.path.dirname(here)
        for folder in ('models', 'controllers', 'wizard'):
            base = os.path.join(root, folder)
            if not os.path.isdir(base):
                continue
            for name in sorted(os.listdir(base)):
                if name.endswith('.py'):
                    yield name, io.open(os.path.join(base, name),
                                        encoding='utf-8').read()

    def test_every_label_in_the_code_has_an_arabic_entry(self):
        """الحارسُ يسأل عن **الغائب**، لا عن الحاضر وحده.

        بقيةُ الفحوص تنظر في الكتالوج: كلُّ مدخلةٍ بمرجع، وكلُّ مدخلةٍ
        لها ترجمة. ومصطلحٌ **لم يدخل الكتالوج أصلاً** لا مدخلةَ له،
        فلا يسأل عنه فاحصٌ يفحص المدخلات - ويُعرض إنجليزياً للموظّف
        العربيّ بلا أن يصرخ شيء.

        وقع هذا في `Webhook URL` و`Webhook Secret` و`API Key` و`Lat`
        و`Lng`: تسمياتٌ عُكست إلى الإنجليزية ونُسي زوجُها. ورآها صاحبُ
        النظام على شاشته قبل أن تُكتشف هنا - **للمرة الثانية**، فالأولى
        كانت القوائمَ حين كُتب `ar.po` بلا أسطر مرجع.
        """
        pairs = dict(self._pairs())
        missing = []
        for name, source in self._module_sources():
            terms = []
            for pattern in LABEL_RES:
                terms += [_join_literals(found.group(1))
                          for found in pattern.finditer(source)]
            for block in SELECTION_BLOCK_RE.finditer(source):
                terms += [_join_literals(found.group(1)) for found
                          in SELECTION_PAIR_RE.finditer(block.group(1))]
            for term in terms:
                if not term or ARABIC_RE.search(term):
                    continue
                if not pairs.get(term, '').strip():
                    missing.append('%s: %s' % (name, term[:60]))
        self.assertFalse(
            missing,
            'تسمياتٌ في الكود بلا عربية في ar.po (%d): %s'
            % (len(missing), ' | '.join(missing[:6])))

    def test_every_message_in_the_code_has_an_arabic_entry(self):
        """الحارسُ الذي كان غائباً، وهو خطرُ العكس بعينه.

        الاختباراتُ الأخرى تفحص الكتالوجَ **في نفسه**: كلُّ سطرٍ
        بمرجع، وكلُّ حافظٍ متطابق. ولا واحدَ منها يسأل السؤالَ الذي
        يُهمّ المندوبَ: هل لكلِّ رسالةٍ في الكود سطرٌ في الكتالوج؟

        فلو عُكست شريحةٌ من الرسائل إلى الإنجليزية ونُسي بناءُ
        `ar.po` بعدها - أو بُني من أزواجٍ ناقصة - لم يسقط اختبارٌ
        واحد، ولظهرت الرسالةُ إنجليزيةً للمندوب لحظةَ الخطأ: وهي
        أسوأُ لحظةٍ لتضييع لغته.
        """
        here = os.path.dirname(os.path.abspath(__file__))
        root = os.path.dirname(here)
        pairs = dict(self._pairs())
        missing = []
        for folder in ('models', 'controllers', 'wizard'):
            base = os.path.join(root, folder)
            if not os.path.isdir(base):
                continue
            for name in sorted(os.listdir(base)):
                if not name.endswith('.py'):
                    continue
                source = io.open(os.path.join(base, name),
                                 encoding='utf-8').read()
                for found in GETTEXT_RE.finditer(source):
                    term = _join_literals(found.group(1))
                    if term and not pairs.get(term, '').strip():
                        missing.append('%s: %s' % (name, term[:60]))
        self.assertFalse(
            missing,
            'رسائلُ في الكود بلا عربية في ar.po (%d): %s'
            % (len(missing), ' | '.join(missing[:6])))
