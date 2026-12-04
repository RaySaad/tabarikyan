# -*- coding: utf-8 -*-
"""جدول الفروع: موضع الحقيقة لنقطة الاستلام.

كانت نقطة الاستلام تُرسل **مع كل طرد**: الاسم والإحداثيتان في حمولة
كل طلب. فعشرون طرداً من فرعٍ واحد تحمل عشرين نسخةً من موقعه، ورقمٌ
مخطوءٌ في خط العرض يرسل مندوباً إلى مدينةٍ أخرى ولا شيءَ يمنعه.

وكان عَلَمُ "طريقة التنفيذ" على **بطاقة الحساب**: صوابٌ لسلسلةٍ كلُّ
فروعها سوبرماركت، وكذبٌ للوسيط - حسابٌ واحد يحمل طرودَ عشرات
المتاجر، منها استلامٌ من فرعٍ ومنها خطُّ سيرٍ من مستودع.

فهذه الاختبارات تحرس أربعة أشياء:

١. **التدرّج**: حسابٌ لا فروعَ له يعمل كأمس تماماً. فلا ينكسر تاجرٌ
   قائم لأجل جدولٍ لم يُملأ له بعد - وهذا أثقل ما يُخشى في نشرةٍ
   تمسّ باب الـAPI.
٢. **الأرجحية**: حين يُسجَّل الفرع فهو الحكم، وإحداثياتُ الحمولة
   تُهمَل. وإلا فما فائدة الجدول.
٣. **الرفض برمزٍ**: كودٌ لا نعرفه، ووسيطٌ بلا كود - لكلٍّ رمزٌ
   يُفرّق به نظام الشريك بين علّةٍ في حمولته وعلّةٍ في جدولنا.
٤. **اللقطة**: الطلب يحمل موقعَه لا رابطاً حيّاً. فتصحيحُ إحداثيّ
   فرعٍ اليوم لا ينقل شحنات الأمس ولا يُعيد حساب مسافاتها.
"""
import json

from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.quick_delivery.models.store import StoreError
from .test_quick_delivery import QuickDeliveryCommon

API_URL = '/api/v1/qcommerce/orders'


@tagged('post_install', '-at_install')
class TestStoreResolution(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Store = cls.env['quick.delivery.store']
        cls.branch = cls.Store.create({
            'client_id': cls.client.id, 'code': 'RYD-NKH',
            'name': 'فرع النخيل', 'city': 'الرياض',
            'city_code': 'riyadh', 'lat': 24.7500, 'lng': 46.6300,
        })
        cls.depot = cls.Store.create({
            'client_id': cls.client.id, 'code': 'DEPOT-1',
            'name': 'مستودع الصناعية', 'fulfilment': 'warehouse',
            'lat': 24.6000, 'lng': 46.7700,
        })

    # --------------------------------------------------- حلّ الفرع
    def test_a_registered_code_supplies_the_pickup_point(self):
        """هذا هو الغرض: كودٌ واحد يكفي، والموقع من جدولنا."""
        order = self._order(store_code='RYD-NKH', store_name='',
                            store_lat=0.0, store_lng=0.0)
        self.assertEqual(order.store_id, self.branch)
        self.assertEqual(order.store_name, 'فرع النخيل')
        self.assertEqual(order.store_lat, 24.7500)
        self.assertEqual(order.store_lng, 46.6300)
        self.assertEqual(order.store_city, 'الرياض')

    def test_the_branch_overrides_coordinates_sent_in_the_payload(self):
        """أرجحيةُ الجدول: وإلا بقي الخطأ يصل كما كان يصل."""
        order = self._order(store_code='RYD-NKH',
                            store_lat=1.0, store_lng=1.0)
        self.assertEqual(order.store_lat, 24.7500)
        self.assertEqual(order.store_lng, 46.6300)

    def test_the_code_is_matched_ignoring_case_and_spaces(self):
        """نظام التاجر قد يُصغّر الكود بين إصدارٍ وإصدار."""
        order = self._order(store_code='  ryd-nkh ')
        self.assertEqual(order.store_id, self.branch)

    def test_the_stored_code_is_written_back_canonically(self):
        """فيُجمَّع سجلّ الطلبات على فرعٍ واحد لا على رسمَين لكوده."""
        order = self._order(store_code='ryd-nkh')
        self.assertEqual(order.store_code, 'RYD-NKH')

    def test_the_city_code_is_normalised_upwards(self):
        self.assertEqual(self.branch.city_code, 'RIYADH')

    # ------------------------------------------------- طريقة التنفيذ
    def test_a_warehouse_branch_marks_the_order(self):
        order = self._order(store_code='DEPOT-1')
        self.assertTrue(order.is_warehouse)

    def test_a_dispatch_branch_does_not_mark_the_order(self):
        order = self._order(store_code='RYD-NKH')
        self.assertFalse(order.is_warehouse)

    def test_the_branch_beats_the_account_flag(self):
        """جوهرُ النقل: الحسابُ "مستودع" وفرعُه "فوري" - الفرعُ أحق.

        وهذا حال الوسيط: حسابٌ واحد يجمع الاثنين، فلا يُسأل عن
        طريقة التنفيذ مرةً واحدةً لجميع متاجره.
        """
        self.client.qd_fulfilment = 'warehouse'
        order = self._order(store_code='RYD-NKH')
        self.assertFalse(order.is_warehouse)

    def test_the_account_flag_still_rules_when_no_branch_matches(self):
        """التوافق الخلفي: حسابٌ بلا فروعٍ يعمل كأمس."""
        plain = self.env['res.partner'].create({
            'name': 'تاجر بلا فروع', 'is_qcommerce_client': True,
            'qd_fulfilment': 'warehouse'})
        order = self._order(client_id=plain.id)
        self.assertTrue(order.is_warehouse)
        self.assertFalse(order.store_id)

    def test_a_warehouse_branch_order_is_not_auto_dispatched(self):
        """الحارس كلّه: طرفُ مستودعٍ يُسنَد لأقرب مندوب طرفٌ ضائع."""
        order = self._order(store_code='DEPOT-1')
        self.assertFalse(order.driver_id)
        self.assertEqual(order.state, 'searching_driver')

    # ------------------------------------------------------- الرفض
    def test_an_unknown_code_is_refused_with_its_reason(self):
        with self.assertRaises(StoreError) as caught:
            self._order(store_code='RYD-GHOST')
        self.assertEqual(caught.exception.qd_code, 'unknown_store')

    def test_an_archived_branch_is_not_matched(self):
        """فرعٌ أُغلق يُرفض فيُنبَّه التاجر، ولا تصل شحنةٌ إلى بابٍ
        مقفول."""
        self.branch.active = False
        with self.assertRaises(StoreError) as caught:
            self._order(store_code='RYD-NKH')
        self.assertEqual(caught.exception.qd_code, 'unknown_store')

    def test_an_unknown_code_passes_for_an_account_with_no_branches(self):
        """لا يُفرَض الجدول على من لم يُملأ له: الكود يبقى نصّاً."""
        plain = self.env['res.partner'].create({
            'name': 'تاجر بلا جدول', 'is_qcommerce_client': True})
        order = self._order(client_id=plain.id, store_code='ANY-CODE')
        self.assertFalse(order.store_id)
        self.assertEqual(order.store_name, 'فرع العليا')

    def test_a_broker_without_a_store_code_is_refused(self):
        """الوسيط بلا كودٍ طردٌ لا نعرف من أين نحمله."""
        self.client.qd_account_kind = 'broker'
        with self.assertRaises(StoreError) as caught:
            self._order()
        self.assertEqual(caught.exception.qd_code, 'store_code_required')

    def test_a_direct_merchant_without_a_store_code_is_accepted(self):
        """تاجرُ الفرع الواحد لا يُرسل كوداً ولا حاجةَ به."""
        order = self._order()
        self.assertFalse(order.store_id)
        self.assertEqual(order.store_name, 'فرع العليا')

    def test_neither_name_nor_code_is_refused_clearly(self):
        """بلا هذا الرفض يصل الشريك خطأَ قاعدة بيانات لا يُفهم."""
        with self.assertRaises(StoreError) as caught:
            self._order(store_name='')
        self.assertEqual(caught.exception.qd_code, 'store_required')

    # ------------------------------------------- بضاعة مع المندوب
    def test_a_driver_stock_order_asks_for_no_branch(self):
        """الشرائح: لا فرعَ يُقصد، فلا كودَ ولا إحداثيات."""
        operator = self.env['quick.delivery.sim.operator'].create({
            'name': 'مشغّل', 'code': 'TSTOP'})
        order = self._order(origin_type='driver_stock',
                            sim_operator_id=operator.id,
                            store_lat=0.0, store_lng=0.0)
        self.assertFalse(order.store_id)
        self.assertFalse(order.is_warehouse)

    def test_a_broker_driver_stock_order_is_not_asked_for_a_code(self):
        self.client.qd_account_kind = 'broker'
        operator = self.env['quick.delivery.sim.operator'].create({
            'name': 'مشغّل', 'code': 'TSTOP2'})
        order = self._order(origin_type='driver_stock',
                            sim_operator_id=operator.id,
                            store_lat=0.0, store_lng=0.0)
        self.assertTrue(order.id)

    # ------------------------------------------------------- اللقطة
    def test_moving_a_branch_does_not_move_yesterdays_orders(self):
        """لو كانت related لانقلبت مسافاتُ شهرٍ مضى بتصحيحِ إحداثية."""
        order = self._order(store_code='RYD-NKH')
        self.branch.write({'lat': 21.0, 'lng': 39.0, 'name': 'فرع جديد'})
        self.assertEqual(order.store_lat, 24.7500)
        self.assertEqual(order.store_name, 'فرع النخيل')
        self.assertEqual(order.store_id, self.branch)

    # -------------------------------------------------- قيود الجدول
    def test_a_code_is_unique_within_an_account(self):
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            with self.env.cr.savepoint():
                self.Store.create({
                    'client_id': self.client.id, 'code': 'RYD-NKH',
                    'name': 'مكرر', 'lat': 24.7, 'lng': 46.6})

    def test_the_same_code_may_serve_two_accounts(self):
        """كودُ الفرع كودُ التاجر: "001" عند بندة ليس "001" عند العثيم."""
        other = self.env['res.partner'].create({
            'name': 'تاجر آخر', 'is_qcommerce_client': True})
        twin = self.Store.create({
            'client_id': other.id, 'code': 'RYD-NKH',
            'name': 'فرع آخر', 'lat': 24.7, 'lng': 46.6})
        self.assertTrue(twin.id)

    def test_a_branch_without_coordinates_is_refused(self):
        """الصفر يضع الفرع في خليج غينيا - ويُفسد كل طردٍ بعده."""
        with self.assertRaises(ValidationError):
            self.Store.create({
                'client_id': self.client.id, 'code': 'ZERO',
                'name': 'بلا موقع', 'lat': 0.0, 'lng': 46.6})

    def test_out_of_range_coordinates_are_refused(self):
        with self.assertRaises(ValidationError):
            self.Store.create({
                'client_id': self.client.id, 'code': 'FAR',
                'name': 'خارج الأرض', 'lat': 120.0, 'lng': 46.6})

    def test_the_branch_counts_its_orders(self):
        self._order(store_code='RYD-NKH', merchant_order_id='C-1')
        self._order(store_code='RYD-NKH', merchant_order_id='C-2')
        self.branch.invalidate_recordset(['order_count'])
        self.assertEqual(self.branch.order_count, 2)

    def test_the_account_counts_its_branches(self):
        self.assertEqual(self.client.qd_store_count, 2)

    def test_deleting_an_account_deletes_its_branches(self):
        other = self.env['res.partner'].create({
            'name': 'تاجر زائل', 'is_qcommerce_client': True})
        branch = self.Store.create({
            'client_id': other.id, 'code': 'GONE',
            'name': 'فرع زائل', 'lat': 24.7, 'lng': 46.6})
        other.unlink()
        self.assertFalse(branch.exists())


@tagged('post_install', '-at_install')
class TestStoreHttp(HttpCase):
    """ما يصل الخادم فعلاً - والرمز في جسم الرد هو ما يقرؤه برنامج
    الشريك، لا النصّ العربي."""

    KEY = 'STOREKEY-1-0123456789abcdefghij'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = cls.env['res.partner'].create({
            'name': 'تاجر الفروع', 'is_qcommerce_client': True,
            'api_key': cls.KEY})
        cls.branch = cls.env['quick.delivery.store'].create({
            'client_id': cls.client.id, 'code': 'HTTP-B1',
            'name': 'فرع الحمولة', 'city': 'جدة', 'city_code': 'JEDDAH',
            'lat': 21.5433, 'lng': 39.1728})
        cls.depot = cls.env['quick.delivery.store'].create({
            'client_id': cls.client.id, 'code': 'HTTP-D1',
            'name': 'مستودع الحمولة', 'fulfilment': 'warehouse',
            'lat': 21.4000, 'lng': 39.2000})
        cls.env.cr.flush()

    def _post(self, ref, store, **extra):
        body = {
            'order_id': ref,
            'store': store,
            'customer': {'name': 'عميل', 'phone': '0550000000',
                         'lat': 21.55, 'lng': 39.18},
        }
        body.update(extra)
        return self.url_open(
            API_URL, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'X-API-Key': self.KEY})

    def test_a_code_alone_is_enough(self):
        """الثمرة العملية: حمولةٌ أقصر، وخطأٌ أقلّ."""
        response = self._post('ST-1', {'store_code': 'HTTP-B1'})
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(body['store_code'], 'HTTP-B1')
        self.assertEqual(body['fulfilment'], 'dispatch')
        order = self.env['quick.delivery.order'].search(
            [('merchant_order_id', '=', 'ST-1')])
        self.assertEqual(order.store_lat, 21.5433)
        self.assertEqual(order.store_city, 'جدة')

    def test_a_warehouse_code_is_echoed_as_warehouse(self):
        """الصدى يُغني الوسيط عن السؤال: بأيّ مسارٍ فُهم طردي."""
        response = self._post('ST-2', {'store_code': 'HTTP-D1'})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['fulfilment'], 'warehouse')

    def test_an_unknown_code_is_refused_with_its_code(self):
        response = self._post('ST-3', {'store_code': 'HTTP-GHOST'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'unknown_store')

    def test_a_broker_without_a_code_is_refused_with_its_code(self):
        self.client.qd_account_kind = 'broker'
        self.env.cr.flush()
        response = self._post('ST-4', {'store_name': 'فرع',
                                       'lat': 21.5, 'lng': 39.1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'store_code_required')

    def test_neither_name_nor_code_is_refused(self):
        response = self._post('ST-5', {'lat': 21.5, 'lng': 39.1})
        self.assertEqual(response.status_code, 400)
        self.assertIn('store_name', response.text)

    def test_a_name_without_a_code_still_works(self):
        """التوافق الخلفي على الباب نفسه - وهذا ما يُنشَر عليه غداً."""
        response = self._post('ST-6', {'store_name': 'فرع حرّ',
                                       'lat': 21.5, 'lng': 39.1})
        self.assertEqual(response.status_code, 201, response.text)
        order = self.env['quick.delivery.order'].search(
            [('merchant_order_id', '=', 'ST-6')])
        self.assertEqual(order.store_name, 'فرع حرّ')
        self.assertFalse(order.store_id)

    def test_a_code_without_coordinates_does_not_ask_for_them(self):
        """الحارس القديم كان يرفض الحمولة قبل أن يراها جدولُ الفروع."""
        response = self._post('ST-7', {'store_code': 'http-b1'})
        self.assertEqual(response.status_code, 201, response.text)


@tagged('post_install', '-at_install')
class TestStoreIntake(QuickDeliveryCommon):
    """رابط الاستقبال باب كالـAPI: من يُرسل إليه يُرسل الحمولة نفسها،
    فيلزمه الحارس نفسه."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.branch = cls.env['quick.delivery.store'].create({
            'client_id': cls.client.id, 'code': 'IN-B1',
            'name': 'فرع الوارد', 'lat': 24.8000, 'lng': 46.7000})
        cls.Inbox = cls.env['quick.delivery.inbox']

    def test_the_native_mapper_accepts_a_code_without_a_name(self):
        vals = self.Inbox._qd_native_vals(self.client, {
            'order_id': 'IN-1',
            'store': {'store_code': 'IN-B1'},
            'customer': {'name': 'عميل', 'phone': '0550000000',
                         'lat': 24.72, 'lng': 46.68},
        })
        self.assertEqual(vals['store_code'], 'IN-B1')
        self.assertEqual(vals['store_name'], '')
        order = self.Order.create({'client_id': self.client.id, **vals})
        self.assertEqual(order.store_id, self.branch)
        self.assertEqual(order.store_lat, 24.8000)

    def test_the_native_mapper_still_demands_a_name_without_a_code(self):
        with self.assertRaises(ValidationError) as caught:
            self.Inbox._qd_native_vals(self.client, {
                'order_id': 'IN-2',
                'store': {'lat': 24.7, 'lng': 46.6},
                'customer': {'name': 'عميل', 'phone': '0550000000',
                             'lat': 24.72, 'lng': 46.68},
            })
        self.assertIn('store.store_name', str(caught.exception))
