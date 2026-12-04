# -*- coding: utf-8 -*-
"""حارس صنف الخدمة.

OTO وسيطٌ يُمكن التسجيل عنده لعدة أصناف بمفتاح واحد، فالذي يحرسنا
ليس التسجيل بل ما نقبله على الباب. والثقب كان قائماً قبل أي تسجيل:
المدة تصل رقماً حرّاً، فـ720 دقيقة تُقبل كما تُقبل 30، ويُسنَد لها
مندوب **فوراً** فيخرج من الأسطول يوماً كاملاً - لأن المُسنَد يصير
busy والترشيح يشترط online.

وهذه الاختبارات تحرس أربعة أشياء:

١. الرفض برمزٍ مميَّز لكل سبب - نظام الشريك يُفرّق به بين كتابةٍ
   خاطئة عنده وقرارٍ عندنا، وكلٌّ إصلاحٌ مختلف.
٢. الموقوف ليس مجهولاً: من أرسل كوداً صحيحاً لصنفٍ أوقفناه يُقال له
   "أوقفناه" لا "لا نعرفه"، وإلا بحث عن خطأٍ في طرفه لا وجود له.
٣. السقف يرفض ولا يُقصّر: التقصير الصامت يجعل الوسيط يظنّ مدةً
   ونظنّ أخرى، فتصل الشكوى من العميل لا من النظام.
٤. الصنف المُجمَّع لا يُفعَّل: الرفض وقت الإعداد لا وقت وصول شحنةٍ
   عند عميلٍ ينتظر.
"""
import json

from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.quick_delivery.models.service_level import (
    DEFAULT_MAX_SLA_MINUTES, PARAM_MAX_SLA, ServiceLevelError)
from .test_quick_delivery import QuickDeliveryCommon

API_URL = '/api/v1/qcommerce/orders'


@tagged('post_install', '-at_install')
class TestServiceLevelGuard(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Level = cls.env['quick.delivery.service.level']
        cls.instant = cls.Level.create({
            'name': 'فوري', 'code': 'TST_INSTANT', 'max_sla_minutes': 120})
        cls.stopped = cls.Level.create({
            'name': 'موقوف', 'code': 'TST_PAUSED', 'max_sla_minutes': 120,
            'active': False})

    def _resolve(self, code, sla=30, client=None):
        return self.Order._qd_service_vals(
            self.client if client is None else client, code, sla)

    # ------------------------------------------------------- القبول
    def test_a_served_code_is_accepted(self):
        vals = self._resolve('TST_INSTANT')
        self.assertEqual(vals['service_level_id'], self.instant.id)

    def test_the_code_is_case_and_space_tolerant(self):
        """رفض شحنة على حرفٍ كبير أو مسافة ليس حراسةً بل عناد."""
        self.assertEqual(self._resolve('  tst_instant ')['service_level_id'],
                         self.instant.id)

    def test_no_code_falls_back_to_the_client_default(self):
        """العثيم وأمثاله لا يُرسلون الصنف - بطاقتهم هي التصريح."""
        self.client.qd_service_level_id = self.instant
        self.assertEqual(self._resolve(None)['service_level_id'],
                         self.instant.id)

    def test_no_code_and_no_default_is_still_accepted(self):
        """التوافق الخلفي: شريكٌ قائم لا يُرسل الصنف ولا بطاقته مضبوطة
        لا تتوقف شحناته يوم النشر."""
        self.assertFalse(self._resolve(None)['service_level_id'])

    # ------------------------------------------------------- الرفض
    def test_an_unknown_code_is_refused(self):
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve('TELEPORT')
        self.assertEqual(caught.exception.qd_code, 'unknown_service_level')

    def test_the_refusal_lists_what_is_served(self):
        """"صنف غير معروف" وحدها تُنتج بريداً ذهاباً وإياباً."""
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve('TELEPORT')
        self.assertIn('TST_INSTANT', str(caught.exception))

    def test_a_stopped_code_is_refused_as_stopped_not_unknown(self):
        """الفرق كلّه: من أرسل كوداً صحيحاً لصنفٍ أوقفناه لا يُرسَل
        يبحث عن خطأٍ في كتابته."""
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve('TST_PAUSED')
        self.assertEqual(caught.exception.qd_code,
                         'service_level_unavailable')

    def test_an_archived_client_default_is_refused_too(self):
        """الباب لا يُستثنى منه مسار البطاقة: لو استُثني لمرّت شحنات
        صنفٍ أوقفناه عبر كل تاجر ضُبطت بطاقته قبل الإيقاف."""
        self.client.qd_service_level_id = self.stopped
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve(None)
        self.assertEqual(caught.exception.qd_code,
                         'service_level_unavailable')

    # ------------------------------------------------------- السقف
    def test_an_sla_beyond_the_level_cap_is_refused(self):
        """ثقب الـ720: كان يُقبل ويُسنَد فوراً فيخصم مندوباً ليوم."""
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve('TST_INSTANT', sla=720)
        self.assertEqual(caught.exception.qd_code,
                         'sla_exceeds_service_level')

    def test_the_cap_refusal_names_both_numbers(self):
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve('TST_INSTANT', sla=720)
        message = str(caught.exception)
        self.assertIn('720', message)
        self.assertIn('120', message)

    def test_an_sla_at_the_cap_passes(self):
        """الضابط المقابل: السقف حدٌّ مقبول لا مرفوض."""
        self.assertTrue(self._resolve('TST_INSTANT', sla=120))

    def test_the_global_cap_guards_a_levelless_order(self):
        """من لم تُضبط بطاقته بعد لا يبقى ثقبُه مفتوحاً."""
        with self.assertRaises(ServiceLevelError) as caught:
            self._resolve(None, sla=DEFAULT_MAX_SLA_MINUTES + 1)
        self.assertEqual(caught.exception.qd_code,
                         'sla_exceeds_service_level')

    def test_the_global_cap_is_configurable(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_MAX_SLA, '60')
        with self.assertRaises(ServiceLevelError):
            self._resolve(None, sla=61)
        self.assertTrue(self._resolve(None, sla=60))

    def test_a_broken_global_cap_falls_back(self):
        """بارامتر مكتوب بخطأ لا يفتح الباب ولا يُغلقه كلّه."""
        self.env['ir.config_parameter'].sudo().set_param(
            PARAM_MAX_SLA, 'طويلة')
        self.assertEqual(self.Order._qd_max_sla_minutes(),
                         DEFAULT_MAX_SLA_MINUTES)

    # ------------------------------------------------ حراسة الإعداد
    def test_a_batched_level_cannot_be_activated(self):
        """الرفض وقت الإعداد: من يُفعّله يقرأ السبب وهو جالس في
        الإعدادات، لا بعد وصول شحنةٍ عند عميلٍ ينتظر."""
        with self.assertRaises(ValidationError):
            self.Level.create({
                'name': 'نفس اليوم', 'code': 'SAMEDAY-X',
                'dispatch_mode': 'batched'})

    def test_a_batched_level_may_exist_while_stopped(self):
        """تسجيله موقوفاً مقصود: فيُرفض الوارد منه بـ"أوقفناه"."""
        level = self.Level.create({
            'name': 'نفس اليوم', 'code': 'SAMEDAY-Y',
            'dispatch_mode': 'batched', 'active': False})
        self.assertTrue(level.id)

    def test_activating_a_batched_level_later_is_refused_too(self):
        """الثقب الواضح: يُنشأ موقوفاً ثم يُفعَّل بضغطة."""
        level = self.Level.create({
            'name': 'نفس اليوم', 'code': 'SAMEDAY-Z',
            'dispatch_mode': 'batched', 'active': False})
        with self.assertRaises(ValidationError):
            level.active = True

    def test_a_zero_cap_is_refused(self):
        with self.assertRaises(ValidationError):
            self.Level.create({'name': 'بلا سقف', 'code': 'ZERO',
                               'max_sla_minutes': 0})

    def test_a_duplicate_code_is_refused(self):
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            with self.env.cr.savepoint():
                self.Level.create({'name': 'فوري ثانٍ',
                                   'code': 'TST_INSTANT'})

    # ------------------------------------------------- على الطلب
    def test_the_level_is_stored_on_the_order(self):
        order = self._order(service_level_id=self.instant.id)
        self.assertEqual(order.service_level_id, self.instant)

    def test_the_order_count_is_reported(self):
        self._order(merchant_order_id='SL-CNT',
                    service_level_id=self.instant.id)
        self.instant.invalidate_recordset()
        self.assertEqual(self.instant.order_count, 1)

    def test_a_manual_order_is_not_capped(self):
        """حدّ الحراسة مقصود: غرفة العمليات تُنشئ ما تراه - قرارٌ بشري
        بعينٍ ترى ليس كسيلٍ آليّ من نظام وسيط."""
        order = self._order(merchant_order_id='SL-MAN', sla_minutes=720)
        self.assertEqual(order.sla_minutes, 720)


@tagged('post_install', '-at_install')
class TestServiceLevelHttp(HttpCase):
    """ما يصل الخادم فعلاً: الرمز في جسم الرد هو ما يقرؤه برنامج
    الشريك، لا النص العربي."""

    KEY = 'SVCKEY-1-0123456789abcdefghij'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = cls.env['res.partner'].create({
            'name': 'تاجر الأصناف', 'is_qcommerce_client': True,
            'api_key': cls.KEY,
        })
        cls.level = cls.env['quick.delivery.service.level'].create({
            'name': 'فوري', 'code': 'HTTP_INSTANT', 'max_sla_minutes': 120})
        cls.env.cr.flush()

    def _create(self, ref, **extra):
        body = {
            'order_id': ref,
            'store': {'store_name': 'فرع', 'lat': 24.71, 'lng': 46.67},
            'customer': {'name': 'عميل', 'phone': '0550000000',
                         'lat': 24.72, 'lng': 46.68},
        }
        body.update(extra)
        return self.url_open(
            API_URL, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'X-API-Key': self.KEY})

    def test_a_served_level_creates_the_order(self):
        response = self._create('SVC-1', service_level='HTTP_INSTANT')
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['service_level'], 'HTTP_INSTANT')

    def test_camel_case_is_accepted(self):
        """الوسطاء يكتبونها serviceLevel في وثائقهم."""
        response = self._create('SVC-2', serviceLevel='HTTP_INSTANT')
        self.assertEqual(response.status_code, 201, response.text)

    def test_an_unknown_level_is_refused_with_its_code(self):
        response = self._create('SVC-3', service_level='TELEPORT')
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json().get('code'),
                         'unknown_service_level')

    def test_a_long_sla_is_refused_with_its_code(self):
        response = self._create('SVC-4', service_level='HTTP_INSTANT',
                                sla_minutes=720)
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json().get('code'),
                         'sla_exceeds_service_level')

    def test_a_refused_order_is_not_created(self):
        """الرفض على الباب: لا سجلّ نصف مُنشأ يبقى في القاعدة."""
        self._create('SVC-5', service_level='TELEPORT')
        self.assertEqual(self.env['quick.delivery.order'].sudo().search_count(
            [('merchant_order_id', '=', 'SVC-5')]), 0)
