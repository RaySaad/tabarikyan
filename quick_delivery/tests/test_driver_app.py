# -*- coding: utf-8 -*-
"""هيكل تطبيق المندوب: ما يُخدَم فعلاً على جواله.

هذه الاختبارات ليست عن منطق - هي عن **وجود** ما لا يُرى في اختبار
بايثون. ومرّتان في هذه الوحدة ضاع عملٌ كامل لأن عنصراً واحداً كان
في الصفحة ولا يراه المندوب: زرُّ الردّ داخل صندوقٍ يُخفى بعد القبول،
وحقلُ المسح لا يظهر إلا في حالةٍ واحدة. والمندوب لا يُبلّغ عن حقلٍ
لا يراه - يحسبه غير موجود، ويتصل بغرفة العمليات.

ولا ماسحَ جافاسكربت هنا، فالحارس نصّي: العنصر موجود في الصفحة،
والدالة موجودة في الملف. وهذا يمسك الانحدار الذي وقع فعلاً - حذفُ
عنصرٍ أو دالةٍ في تعديلٍ لاحق - ولا يدّعي أكثر.
"""
import re

from odoo.tests import HttpCase, tagged

APP_JS = '/quick_delivery/static/src/driver_app/app.js'
APP_CSS = '/quick_delivery/static/src/driver_app/app.css'
ARABIC = re.compile(r'[؀-ۿ]')


@tagged('post_install', '-at_install')
class TestDriverAppShell(HttpCase):

    def _page(self):
        response = self.url_open('/driver')
        self.assertEqual(response.status_code, 200)
        return response.text

    def _asset(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200, url)
        return response.text

    # ------------------------------------------- عناصر الميدان
    def test_the_field_elements_are_all_on_the_page(self):
        """كلٌّ منها يحلّ مشكلةً وقعت في الميدان لا ترفاً."""
        page = self._page()
        for element, why in (
            ('outboxBar', 'ما حُفظ على الجوال حين انقطعت الشبكة'),
            ('customerAddr', 'العنوان الوطني يصل إلى المبنى بعينه'),
            ('copyAddrBtn', 'نسخ العنوان ليُلصق في تطبيق خرائط آخر'),
            ('wazeBtn', 'مندوبو الرياض منقسمون بين جوجل وويز'),
            ('waBtn', 'واتساب هو ما يُجيب حين لا يُجاب الاتصال'),
            ('simSerial', 'رقم الشريحة - كان يُسأل بنافذة مكتومة'),
            ('simRecipient', 'هوية المستلم'),
            ('declineBox', 'سبب الردّ من قائمة لا بنافذة'),
            ('declineSubmit', 'تأكيد الردّ'),
            ('scanInput', 'المسح لا يُخفى أبداً - ملصقٌ ممزَّق يُقرأ بالعين'),
            ('declineBtn', 'الردّ متاحٌ بعد القبول حتى يصل الفرع'),
            ('loadBar', 'عدُّ ما أخذه من المستودع - وإلا عدَّه بيده'),
            ('scanTitle', 'المسح تحقّقٌ أو أخذٌ: العنوان يُفرّق'),
            ('scanHome', 'موضع المسح بلا طلب - الأخذ من مستودع تاجر'),
            ('scanSlot', 'موضعه في مجرى خطوات طلبٍ مفتوح'),
            ('blindOpenBox', 'فتحُ حمولة عدٍّ من مستودع تاجر'),
            ('blindStore', 'اختيار المستودع - والمسافة تُفرّق بين متشابهَي الاسم'),
            ('blindList', 'ما بقي في يده: رمزٌ وزرّان'),
            ('blindDoneToggle', 'تصحيحُ ضغطةٍ خاطئة - ولولاه لاتصل بغرفة العمليات'),
            ('blindModeRow', 'الوضع صريحٌ: مسحةٌ في الوضع الخطأ تُجاب "تمّ" في الحالتين'),
            ('blindReturnBtn', 'جرد الراجع - والإرجاع يُمسح لا يُضغط'),
        ):
            self.assertIn('id="%s"' % element, page,
                          'العنصر %s غاب عن الصفحة: %s' % (element, why))

    def test_the_decline_button_is_not_inside_the_accept_box(self):
        """العيب الذي وقع: الردّ كان داخل صندوق القبول، فيختفي لحظة
        يضغط "قبلت" - ويبقى من انفجر إطاره بـ"تعذّر التسليم" وحدها."""
        page = self._page()
        accept = page.index('id="acceptBox"')
        decline = page.index('id="declineBtn"')
        closing = page.index('</div>', accept)
        self.assertGreater(decline, closing,
                           'زرّ الردّ عاد إلى داخل صندوق القبول')

    # ------------------------------------------- الصندوق الصادر
    def test_the_outbox_machinery_is_in_the_script(self):
        """تسليمٌ جرى فعلاً لا يُهدر لأجل برجٍ ضعيف."""
        script = self._asset(APP_JS)
        for symbol in ('function loadOutbox', 'function saveOutbox',
                       'function flushOutbox', 'function enqueue',
                       'function withFixAge', 'function pendingStateFor',
                       'qd_driver_outbox'):
            self.assertIn(symbol, script,
                          'غاب %s - الصندوق الصادر معطَّل' % symbol)

    def test_the_outbox_recomputes_the_fix_age_when_it_sends(self):
        """العمر يُحسب لحظة الإرسال لا لحظة الحفظ: قراءةٌ عمرها نصف
        ساعة لا تُسجَّل كأنها إثبات وقوفٍ عند الباب."""
        script = self._asset(APP_JS)
        self.assertIn('withFixAge(entry.body)', script)
        self.assertIn("body.pos_at", script)

    # ------------------------------------------- اللغة
    def _en_table(self, script):
        """جدولُ الإنجليزية وحده، بلا بقية الملف."""
        return script[script.index('var EN = {'):
                      script.index("\n    var LANGS")]

    def _t_keys(self, script):
        """مفاتيحُ t() العربية.

        و't(' معرِّفٌ قائمٌ بذاته لا ذيلُ 'toast(' ولا
        'createElement(' - وهذا الفرقُ بعينه تركَ كلَّ نداء toast
        بلا لفٍّ في أول محاولة، فظنّتها الأداةُ ملفوفةً سلفاً.
        """
        keys = re.findall(r"(?<![A-Za-z0-9_$])t\('((?:[^'\\\n]|\\.)*)'",
                          script)
        return sorted(set(key for key in keys if ARABIC.search(key)))

    def test_every_translated_string_has_an_english_one(self):
        """مندوبو أساطيل السعودية أكثرُهم غيرُ ناطقين بالعربية:
        شاشةٌ عربيةٌ فقط تجعل الرجل يحفظ مواضعَ الأزرار ويضغط
        بالعادة لا بالقراءة - ويضغط الخطأ حين تتغيّر الشاشة.

        والحارسُ على **الاكتمال** لا على الوجود: نصٌّ واحد بلا
        ترجمة يظهر عربياً وسط إنجليزية، ولا يُكتشف إلا بالعين.
        """
        script = self._asset(APP_JS)
        table = self._en_table(script)
        missing = [key for key in self._t_keys(script)
                   if ("'%s':" % key) not in table]
        self.assertFalse(missing, 'نصوصٌ بلا إنجليزية: %s'
                         % '، '.join(missing[:5]))

    def test_every_static_page_text_has_an_english_one(self):
        """نصوصُ الصفحة تُترجم بالمشي على عُقَد النصّ، فلا سمةَ
        تُنسى في عنصر - لكنّ سطرَ الجدول يُنسى."""
        script = self._asset(APP_JS)
        table = self._en_table(script)
        page = re.sub(r'<!--.*?-->', '', self._page(), flags=re.S)
        texts = set(' '.join(found.group(1).split()) for found in
                    re.finditer(r'>([^<>]*[؀-ۿ][^<>]*)<', page))
        for attr in ('placeholder', 'aria-label', 'title'):
            texts |= set(' '.join(value.split()) for value in re.findall(
                attr + r'="([^"]*[؀-ۿ][^"]*)"', page))
        texts.discard('')
        missing = sorted(text for text in texts
                         if ("'%s':" % text) not in table)
        self.assertFalse(missing, 'نصوصُ صفحةٍ بلا إنجليزية: %s'
                         % '، '.join(missing[:5]))

    def test_the_direction_follows_the_language(self):
        """العربية RTL والإنجليزية LTR. والأنماطُ تستعمل الخصائص
        المنطقية، فسمةُ dir واحدةٌ تكفي الصفحة كلها - ولا تُكتب
        ورقةُ أنماطٍ ثانية."""
        script = self._asset(APP_JS)
        self.assertIn("'dir', lang === 'en' ? 'ltr' : 'rtl'", script)
        self.assertIn("'lang', lang === 'en' ? 'en' : 'ar'", script)

    def test_the_driver_can_switch_it_himself(self):
        """من سُجّل بلغةٍ خطأ يُصلحها بنفسه ولا ينتظر غرفة العمليات.
        ونصُّ الزرّ هو اللغةُ الأخرى لا الحالية - فيُفهم بلا
        قراءةٍ أصلاً."""
        self.assertIn('id="langBtn"', self._page())
        script = self._asset(APP_JS)
        self.assertIn('function applyLang', script)
        self.assertIn('qd_driver_lang', script)
        self.assertIn('data.driver_lang', script)

    def _function_body(self, script, name):
        """جسمُ دالةٍ بعينها: القاعدة على ما تفعله الدالة لا على
        عددِ مواضعَ في الملف. وعدٌّ في ملفٍ كامل يكسره كلُّ إضافةٍ
        مشروعة، فيُصلَح الحارسُ بالرقم ولا يُراجَع معناه.

        والقطعُ عند أول دالةٍ **في مستواها** (أربع مسافات): القطعُ
        عند أي 'function ' يقف عند أول رِدّة - 'then(function ...' -
        فيبدو جسمُ الدالة خالياً مما فيه بعدها.
        """
        head = '\n    function %s' % name
        start = script.index(head)
        nxt = script.find('\n    function ', start + len(head))
        return script[start:nxt if nxt != -1 else len(script)]

    def test_only_physical_acts_are_queued(self):
        """"وصلت، استلمت، سلّمت، رجع" أفعالٌ مادّية جرت فعلاً،
        وتأخّرُ إبلاغها لا يُكذّبها - فتُحفظ.

        أما **القبول** فقرارُ الخادم: قد يكون الطلب أُسنِد لغيرك.
        و**المسح** سؤالٌ يُجيب عنه الخادم. فحفظُهما يعني أن نقول
        "تم" ولا شيء تمّ.
        """
        script = self._asset(APP_JS)
        for name in ('acceptOrder', 'submitScan'):
            self.assertNotIn('enqueue(', self._function_body(script, name),
                             'صار %s يُحفظ في الصندوق - وهو ليس فعلاً '
                             'مادّياً' % name)
        # والحفظُ من موضعَين لا أكثر: تغييرُ حالة طلبٍ مُسجَّل،
        # وإقرارُ طرفٍ في حمولة عدّ. وكلاهما فعلٌ جرى.
        for name in ('submitStatus', 'setBlindOutcome'):
            self.assertIn('enqueue(', self._function_body(script, name),
                          'توقّف %s عن الحفظ - يضيع العمل بانقطاع '
                          'الشبكة' % name)
        self.assertEqual(script.count('if (enqueue('), 2)

    # ------------------------------------------- الأخذ من المستودع
    def test_the_scan_box_is_not_locked_inside_the_order_card(self):
        """العيب الذي كان: الصندوق ابنُ بطاقة الطلب، فمندوبٌ واقفٌ في
        مستودع تاجرٍ بلا طلبٍ بعد لا يرى حقلَ مسحٍ أصلاً - وما لا
        يراه يحسبه غير موجود، فيتصل بغرفة العمليات بدل أن يمسح."""
        page = self._page()
        order = page.index('id="orderBox"')
        scan = page.index('id="scanBox"')
        self.assertLess(scan, order,
                        'صندوق المسح عاد إلى داخل بطاقة الطلب')
        # والنقل يحتاج موضعين: هما ما يجعل صندوقاً واحداً يكفي
        # الحالتين بلا صندوقٍ ثانٍ يُنسى تحديثه.
        script = self._asset(APP_JS)
        self.assertIn('function placeScan', script)
        self.assertIn("$('scanSlot')", script)

    def test_the_camera_sits_above_the_field_and_above_the_load_lists(self):
        """العدسةُ في وسط الشاشة لا في أسفلها.

        والعيبُ الذي كان: الكاميرا آخرُ ما في آخر صندوقٍ في الصفحة -
        تحت الحقل، والصندوقُ تحت قائمتَي الحمولة. فالمندوبُ الواقفُ
        في المستودع يُمرّر قائمةَ ما معه كلَّها ثم يصوّب الجوال على
        ملصقٍ وهو لا يرى ما تراه العدسة.

        والترتيبُ ليس تجميلاً: المسحُ عملُه هناك، والقوائمُ خبرٌ عمّا
        مضى - وترتيبُ الصفحة يقول أيُّهما المقصود. وحارسٌ نصّيٌّ هنا
        لأن ترتيب العناصر لا يُرى في اختبار بايثون، ويعود بسطرٍ
        يُنقل سهواً.
        """
        page = self._page()
        video = page.index('id="scanVideo"')
        field = page.index('class="qd-scan__row"')
        self.assertLess(video, field, 'الكاميرا عادت تحت حقل الكتابة')
        for later, why in (('parcelBox', 'قائمة حمولة مندوب المستودع'),
                           ('blindBox', 'ما بقي في يده من حمولة العدّ')):
            self.assertLess(video, page.index('id="%s"' % later),
                            'الكاميرا نزلت تحت %s' % why)

    def test_scanning_does_not_require_an_open_order(self):
        """الشرط كان يُسكت الزرَّ بلا رسالة، فيحسب المندوب الماسحَ
        معطَّلاً.

        والفحص على دالة المسح وحدها: "تقدَّم خطوة" و"تعذّر التسليم"
        يلزمهما طلبٌ حقيقةً - وحارسٌ يمنع الشرط في الملف كلّه يمنع
        الصواب مع الخطأ.
        """
        script = self._asset(APP_JS)
        self.assertNotIn('!order', self._function_body(script, 'submitScan'),
                         'مسحُ المندوب عاد يشترط طلباً مفتوحاً')
        self.assertIn('function renderScan', script)

    def test_the_waiting_screen_does_not_promise_a_load_that_never_comes(self):
        """نصٌّ واحد كان يكذب على نصفهم: مَن يأخذ بنفسه من مستودع
        تاجرٍ لا "يُمسح له باسمه" أحد - يقف ينتظر ما لن يأتي."""
        script = self._asset(APP_JS)
        self.assertIn('امسح الطرود التي أخذتها', script)

    def test_the_refusals_that_demand_an_act_buzz(self):
        """أعِد الكيس، أو اقترب من المستودع، أو أقفِل حمولتك: ثلاثةٌ
        تستدعي فعلاً من الرجل. و"رمزٌ غير معروف" لا تُفزعه - كيسٌ
        لشركةٍ أخرى لا شأن له به."""
        script = self._asset(APP_JS)
        for code in ('not_your_shipment', 'too_far', 'claim_limit'):
            self.assertIn("'%s'" % code, script,
                          'الرفض %s بلا اهتزاز' % code)

    def test_the_blind_screen_shows_a_code_and_nothing_it_lacks(self):
        """شاشةٌ تُشبه شاشة الطلب تُوهم المندوب أن تحتها بياناً،
        فيبحث عن عنوانٍ لا وجود له. ولا نملك هنا إلا الرمز."""
        script = self._asset(APP_JS)
        for symbol in ('function renderBlind', 'function renderBlindList',
                       'function setBlindOutcome', 'function fetchWarehouses',
                       'function openBlindLoad', 'function pendingOutcomeFor'):
            self.assertIn(symbol, script, 'غاب %s' % symbol)

    def test_a_blind_declaration_survives_a_dead_signal(self):
        """إقرارٌ عن فعلٍ مادّيّ جرى فعلاً لا يضيع لأجل برجٍ ضعيف -
        وجوفُ المستودع هو بعينه موضعُ انقطاع الشبكة. والصندوق صار
        يحمل عنوانه، فلم يبقَ مربوطاً بمسار حالة الطلب وحده."""
        script = self._asset(APP_JS)
        self.assertIn("'/api/v1/driver/blind/outcome')", script)
        self.assertIn('entry.url', script)

    def test_a_return_has_no_button_only_a_scan(self):
        """زرٌّ على سطرٍ في قائمةٍ من عشرين رمزاً متشابه يُضغط على
        السطر الخطأ، ويُمكن ضغطُه والكرتون في صندوق السيارة. فالمسح
        وحده يلزمه الكرتون."""
        script = self._asset(APP_JS)
        body = self._function_body(script, 'renderBlindList')
        self.assertNotIn("'returned'", body,
                         'عاد زرُّ الإرجاع إلى سطر القائمة')
        self.assertIn("'delivered'", body)
        self.assertIn('function renderBlindMode', script)
        self.assertIn("body.mode = 'return'", script)

    def test_the_scan_mode_is_not_remembered_between_loads(self):
        """من أنهى جردَ أمس يبدأ غداً على "آخذ" - ولا تُمسح طرودُ
        الصباح في مسار الإرجاع."""
        script = self._asset(APP_JS)
        self.assertIn("blindMode = 'take'", script)

    # ------------------------------------------- نوافذ النظام
    def test_no_blocking_native_dialog_remains(self):
        """نافذة prompt مكتومةٌ في بعض التطبيقات المثبَّتة: المندوب
        كان لا يستطيع تسليم شريحةٍ أصلاً ولا يرى سبباً."""
        script = self._asset(APP_JS)
        for banned in ('window.prompt(', 'window.alert(',
                       'window.confirm('):
            self.assertNotIn(banned, script,
                             'عاد %s إلى التطبيق' % banned)

    # ------------------------------------------- الاستطلاع
    def test_polling_slows_in_the_background_but_does_not_stop(self):
        """وردية تسع ساعات كل ثماني ثوان تُنهك البطارية - وتوقّفها
        كلّياً يجعل المندوب يُسنَد بموقعٍ عمره ساعة."""
        script = self._asset(APP_JS)
        self.assertIn('HIDDEN_MIN_MS', script)
        self.assertIn("document.visibilityState !== 'visible'", script)

    # ------------------------------------------- الأنماط
    def test_every_toast_kind_has_a_style(self):
        """تنبيهٌ بصنفٍ لا نمطَ له يخرج رمادياً: "تم - الطلب لك"
        كانت تُعرض كرسالةٍ محيّدة لا كتأكيد."""
        script = self._asset(APP_JS)
        css = self._asset(APP_CSS)
        kinds = set(re.findall(r"toast\([^;]*?,\s*'([a-z]+)'\s*\)", script))
        self.assertTrue(kinds)
        for kind in kinds:
            self.assertIn('.qd-toast--%s' % kind, css,
                          'الصنف %s بلا نمط' % kind)

    def test_the_new_elements_have_styles(self):
        css = self._asset(APP_CSS)
        for rule in ('.qd-outbox-bar', '.qd-leg__addr', '.qd-mini',
                     '.qd-btn--wa', '.qd-sim', '.qd-load-bar',
                     '.qd-blind__row', '.qd-blind__code',
                     '.qd-blind__btn', '.qd-seg', '.qd-scan--return'):
            self.assertIn(rule, css, 'النمط %s غائب' % rule)

    # ------------------------------------------- لا شبكة خارجية
    def test_the_script_fetches_nothing_from_a_cdn(self):
        """تطبيقٌ ميدانيّ على شبكة جوال متقطعة: لا شكلَ ولا صوتَ
        يُجلب من الإنترنت. والخرائط وواتساب روابطُ يفتحها المندوب
        بيده، لا موارد تُحمَّل في الصفحة."""
        # التعليقات تُنزع قبل الفحص: الملف يُسمّي في تعليقاته ما كان
        # يجلبه ولم يعد - وحارسٌ يمنع ذكرَ العلّة يمنع شرحَها.
        code = re.sub(r'/\*.*?\*/', '', self._asset(APP_JS), flags=re.S)
        code = re.sub(r'(?m)^\s*//.*$', '', code)
        for host in ('jsdelivr', 'unpkg', 'cdnjs', 'googleapis',
                     'actions.google.com'):
            self.assertNotIn(host, code,
                             'التطبيق يجلب من %s' % host)
