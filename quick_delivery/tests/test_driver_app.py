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
from odoo.tests import HttpCase, tagged

APP_JS = '/quick_delivery/static/src/driver_app/app.js'
APP_CSS = '/quick_delivery/static/src/driver_app/app.css'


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

    def test_only_state_changes_are_queued(self):
        """القبول قرارُ الخادم، والمسح سؤالٌ يُجيب عنه - وحفظُهما
        يعني أن نقول "تم" ولا شيء تمّ."""
        script = self._asset(APP_JS)
        self.assertNotIn('enqueue(order.id, { state', script)
        # القبول والمسح يمرّان بـcallApi مباشرةً بلا صندوق
        self.assertIn('function acceptOrder', script)
        self.assertIn('function submitScan', script)
        # ولا يُحفظ إلا من موضع واحد - submitStatus
        self.assertEqual(script.count('if (enqueue('), 1)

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

    def test_scanning_does_not_require_an_open_order(self):
        """الشرط كان يُسكت الزرَّ بلا رسالة، فيحسب المندوب الماسحَ
        معطَّلاً.

        والفحص على دالة المسح وحدها: "تقدَّم خطوة" و"تعذّر التسليم"
        يلزمهما طلبٌ حقيقةً - وحارسٌ يمنع الشرط في الملف كلّه يمنع
        الصواب مع الخطأ.
        """
        script = self._asset(APP_JS)
        start = script.index('function submitScan')
        body = script[start:script.index('function ', start + 20)]
        self.assertNotIn('!order', body,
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
        import re
        kinds = set(re.findall(r"toast\([^;]*?,\s*'([a-z]+)'\s*\)", script))
        self.assertTrue(kinds)
        for kind in kinds:
            self.assertIn('.qd-toast--%s' % kind, css,
                          'الصنف %s بلا نمط' % kind)

    def test_the_new_elements_have_styles(self):
        css = self._asset(APP_CSS)
        for rule in ('.qd-outbox-bar', '.qd-leg__addr', '.qd-mini',
                     '.qd-btn--wa', '.qd-sim', '.qd-load-bar'):
            self.assertIn(rule, css, 'النمط %s غائب' % rule)

    # ------------------------------------------- لا شبكة خارجية
    def test_the_script_fetches_nothing_from_a_cdn(self):
        """تطبيقٌ ميدانيّ على شبكة جوال متقطعة: لا شكلَ ولا صوتَ
        يُجلب من الإنترنت. والخرائط وواتساب روابطُ يفتحها المندوب
        بيده، لا موارد تُحمَّل في الصفحة."""
        # التعليقات تُنزع قبل الفحص: الملف يُسمّي في تعليقاته ما كان
        # يجلبه ولم يعد - وحارسٌ يمنع ذكرَ العلّة يمنع شرحَها.
        import re
        code = re.sub(r'/\*.*?\*/', '', self._asset(APP_JS), flags=re.S)
        code = re.sub(r'(?m)^\s*//.*$', '', code)
        for host in ('jsdelivr', 'unpkg', 'cdnjs', 'googleapis',
                     'actions.google.com'):
            self.assertNotIn(host, code,
                             'التطبيق يجلب من %s' % host)
