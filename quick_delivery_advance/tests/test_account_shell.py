# -*- coding: utf-8 -*-
"""شاشة "حسابي" كما تُخدَم على جوال المندوب.

وهذه الوحدة ملفٌّ ثانٍ يُحمَّل بعد التطبيق الأساسي، **فلا تمرّ عليه
حرّاسُه**. وقد أفلت منها عيبٌ بعينه كان قد أُزيل من الأساسي:
`window.alert` - نافذةٌ **مكتومةٌ في بعض التطبيقات المثبَّتة**.

وأثرُه هنا أثقلُ منه هناك: المندوب يرفع طلب سلفةٍ ولا يرى تأكيداً،
فيرفعه ثانيةً - والثاني يُرفض بـ"لديك طلب لم يُحسم بعد"، فيحسب أن
الأول لم يُرفع أصلاً، ويتصل بالمحاسبة. فصار التأكيد في الصفحة
يُقرأ ولا يُكتم.

ولذلك هذا الملف: كلُّ حارسٍ في الأساسي يحتاج نظيرَه هنا، وإلا كان
الملفُّ الثاني بابَ دخولٍ لما أُغلق في الأول.
"""
import re

from odoo.tests import HttpCase, tagged

ACCOUNT_JS = '/quick_delivery_advance/static/src/account.js'
ACCOUNT_CSS = '/quick_delivery_advance/static/src/account.css'
APP_JS = '/quick_delivery/static/src/driver_app/app.js'
ARABIC = re.compile(r'[؀-ۿ]')


@tagged('post_install', '-at_install')
class TestAccountScreenShell(HttpCase):

    def _asset(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200, url)
        return response.text

    def _table(self, script, name, end):
        """الجدولُ من اسمه إلى نهايته - والبحثُ عن النهاية **بعد**
        البداية لا من أول الملف.

        والعيبُ الذي وقع: النهاية كانت تُطلب من الموضع صفر، وعلامةُ
        التعليق '/**' ترد قبل الجدول - فجاء المقطعُ فارغاً، فظهر
        كلُّ مفتاحٍ ناقصاً وكأنّ الترجمة كلها سقطت. **حارسٌ يصرخ
        بلا سببٍ يُطفأ ولا يُراجَع.**
        """
        start = script.index(name)
        return script[start:script.index(end, start + len(name))]

    def _keys(self, script):
        """مفاتيحُ t() العربية - و't(' معرِّفٌ قائمٌ بذاته لا ذيلُ
        'toast(' ولا 'createElement('."""
        found = re.findall(r"(?<![A-Za-z0-9_$])t\('((?:[^'\\\n]|\\.)*)'",
                           script)
        return sorted(set(key for key in found if ARABIC.search(key)))

    # ------------------------------------------- النوافذ المكتومة
    def test_no_blocking_native_dialog_remains(self):
        """العيب الذي وقع: تأكيدُ رفع السلفة كان في window.alert،
        وهي مكتومةٌ في التطبيقات المثبَّتة - فيرفع المندوب طلبه
        مرتين ويحسب أن الأولى ضاعت."""
        script = self._asset(ACCOUNT_JS)
        for banned in ('window.alert(', 'window.confirm(',
                       'window.prompt('):
            self.assertNotIn(banned, script,
                             'عاد %s إلى شاشة الحساب' % banned)

    def test_the_confirmation_is_shown_in_the_page(self):
        """وبديلُ النافذة ليس الصمت: المندوب يحتاج أن يرى أن طلبه
        رُفع، وإلا أعاده."""
        script = self._asset(ACCOUNT_JS)
        self.assertIn('qa-notice', script)
        self.assertIn('data.notice', script)
        self.assertIn('.qa-notice', self._asset(ACCOUNT_CSS))

    # ------------------------------------------- اللغة
    def test_the_translation_is_borrowed_not_rebuilt(self):
        """جدولٌ ثانٍ مستقل يعني لغتين منفصلتين: يُبدّل المندوب
        اللغة من الشريط الأعلى فتتحوّل شاشةُ الطلب وتبقى شاشةُ
        حسابه عربية."""
        script = self._asset(ACCOUNT_JS)
        self.assertIn('window.qdI18n', script)
        self.assertIn('window.qdI18n.add', script)
        self.assertIn('onChange', script)

    def test_the_shared_surface_exists_in_the_main_app(self):
        """والسطحُ عقدٌ بين ملفَّين: حذفُه من الأساسي يُسكت ترجمةَ
        هذه الشاشة بلا خطأٍ يُرى."""
        app = self._asset(APP_JS)
        self.assertIn('window.qdI18n = {', app)
        for member in ('add:', 't:', 'lang:', 'onChange:'):
            self.assertIn(member, app, 'غاب %s من السطح المشترك' % member)

    def test_every_string_has_an_english_one(self):
        """والجدولان يُقرآن معاً: ما لم يكن هنا يكون في الأساسي -
        'عهدة التحصيل' و'أرباح اليوم' مشتركتان، وترجمتُهما واحدة
        في الشاشتين."""
        script = self._asset(ACCOUNT_JS)
        mine = self._table(script, 'var T = {', '\n    /**')
        theirs = self._table(self._asset(APP_JS), 'var EN = {',
                             '\n    var LANGS')
        missing = [key for key in self._keys(script)
                   if ("'%s':" % key) not in mine
                   and ("'%s':" % key) not in theirs]
        self.assertFalse(missing, 'نصوصٌ بلا إنجليزية: %s'
                         % '، '.join(missing[:5]))

    def test_no_arabic_string_escapes_the_translator(self):
        """نصٌّ غيرُ ملفوف يبقى عربياً أبداً ولو بُدّلت اللغة."""
        script = self._asset(ACCOUNT_JS)
        # مفاتيحُ الجدول نفسها نصوصٌ عربية غيرُ ملفوفة - ولا يصحّ
        # أن تُحسب. فيُحدَّد مداه بدقّةٍ ويُستثنى.
        start = script.index('var T = {')
        end = script.index('\n    };', start)
        bare = []
        for found in re.finditer(r"'((?:[^'\\\n]|\\.)*)'", script):
            text = found.group(1)
            if not ARABIC.search(text):
                continue
            if start <= found.start() <= end:
                continue
            before = script[:found.start()]
            if re.search(r"(?<![A-Za-z0-9_$])t\($", before):
                continue
            bare.append(text)
        self.assertFalse(bare, 'نصوصٌ لم تمرّ بـt(): %s'
                         % '، '.join(bare[:5]))

    def test_the_amount_keeps_its_placeholder(self):
        """حافظٌ يسقط يُطبع '{max}' حرفاً على الشاشة مكان الحدّ
        الأعلى - والمندوب يقرأها فلا يعرف حدَّه."""
        script = self._asset(ACCOUNT_JS)
        start = script.index("'المبلغ (الحد الأعلى {max})':")
        self.assertIn('{max}', script[start:start + 200])
