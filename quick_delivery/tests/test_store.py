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

    def test_an_order_via_a_broker_without_a_store_code_is_refused(self):
        """الشرطُ انتقل من **الحساب** إلى **القناة**: الوسيط لم
        يبقَ نوعَ حساب. ومَن يُرسل عن غيره لا يقف في المتجر، فبلا
        كودٍ لا نعرف من أيّ فرعٍ نستلم."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط', 'qd_is_broker': True})
        with self.assertRaises(StoreError) as caught:
            self._order(broker_id=broker.id)
        self.assertEqual(caught.exception.qd_code, 'store_code_required')

    def test_a_merchant_without_branches_via_a_broker_still_passes(self):
        """التدرّج يبقى: تاجرٌ لم يُملأ جدولُ فروعه يعمل كأمس ولو
        وصل طردُه عبر وسيط - فالكودُ يُطلب لما يُعرف لا لما يُجهل."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط ٢', 'qd_is_broker': True})
        plain = self.env['res.partner'].create({
            'name': 'تاجر بلا فروع', 'is_qcommerce_client': True,
            'api_key': 'NOBRKEY-1-0123456789abcdefghij'})
        order = self.Order.create({
            'client_id': plain.id, 'broker_id': broker.id,
            'merchant_order_id': 'VIA-1',
            'store_name': 'فرع', 'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68})
        self.assertEqual(order.broker_id, broker)
        self.assertFalse(order.store_id)

    def test_the_broker_has_a_place_to_be_added(self):
        """الثغرةُ التي وقعت: بُني العَلَم ولم يُبنَ له موضع. وشاشةُ
        التجّار تُرشّح "عميل توصيل"، فالوسيط لا يظهر فيها - وإنشاؤه
        منها يُشعل عَلَم التاجر فيُعيده تاجراً، وهو ما أُزيل."""
        action = self.env.ref('quick_delivery.action_qd_brokers')
        self.assertIn("('qd_is_broker', '=', True)", action.domain)
        self.assertIn('default_qd_is_broker', action.context)
        menu = self.env.ref('quick_delivery.menu_qd_brokers')
        self.assertEqual(menu.action.id, action.id)

    def test_the_broker_flag_is_not_pulled_while_merchants_hang_on_it(self):
        """ولولا هذا القيد لانقطعت شحناتُ تجّاره **صامتةً**: مفتاحُه
        يبقى صحيحاً فيُقبل، ثم لا يُحلّ له تاجرٌ فيُردّ كلُّ طلبٍ
        بـunknown_merchant - ويُقال "الربط كان يعمل أمس" بلا سببٍ
        ظاهر."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط له تجّار', 'qd_is_broker': True})
        self.client.write({'qd_broker_id': broker.id,
                           'qd_broker_ref': 'HANGREF'})
        with self.assertRaises(ValidationError):
            broker.qd_is_broker = False
        self.assertEqual(broker.qd_brokered_count, 1)

    def test_an_unregistered_ref_matches_nothing(self):
        """المعرّفُ لا يُشترط عند الربط - لكنّ تاجراً بلا معرّفٍ
        لا يُطابقه نداءٌ أبداً: فالربطُ وحده لا يفتح الباب، والحمولةُ
        تُحفظ ليُقرأ منها ثم يُسجَّل."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط بلا معرّف', 'qd_is_broker': True})
        self.client.qd_broker_id = broker.id
        Partner = self.env['res.partner']
        self.assertFalse(Partner._qd_merchant_of_broker(broker, ''))
        self.assertFalse(Partner._qd_merchant_of_broker(broker, 'GUESS'))

    def test_an_account_is_not_its_own_broker(self):
        with self.assertRaises(ValidationError):
            self.client.write({'qd_is_broker': True,
                               'qd_broker_id': self.client.id,
                               'qd_broker_ref': 'SELF'})

    def test_both_the_merchant_and_the_broker_are_notified(self):
        """الوسيط يتتبّع لعميله: بلا إبلاغٍ لا يعرف أن الطرد سُلّم.
        والتاجرُ قد يتابع بنظامه - فمن له رابطٌ يُبلَّغ."""
        broker = self.env['res.partner'].create({
            'name': 'وسيط يتتبّع', 'qd_is_broker': True,
            'webhook_url': 'http://broker.invalid/hook'})
        self.client.write({'qd_broker_id': broker.id,
                           'qd_broker_ref': 'HOOKREF'})
        order = self._order(store_code='RYD-NKH', broker_id=broker.id)
        targets = order._qd_webhook_targets()
        self.assertIn(self.client, targets)
        self.assertIn(broker, targets)

    def test_a_partner_without_a_url_is_not_notified(self):
        """وضعُ الرابط هو طلبُ الإبلاغ بعينه، وإفراغُه إيقافُه -
        فلا مفتاحَ اختيارٍ ثالث يُناقض الرابط."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط بلا رابط', 'qd_is_broker': True})
        self.client.write({'qd_broker_id': broker.id,
                           'qd_broker_ref': 'NOHOOK'})
        order = self._order(store_code='RYD-NKH', broker_id=broker.id)
        self.assertEqual(order._qd_webhook_targets(), self.client)

    def test_a_direct_order_notifies_only_its_merchant(self):
        order = self._order(store_code='RYD-NKH')
        self.assertEqual(order._qd_webhook_targets(), self.client)

    def test_the_api_path_follows_the_base_url(self):
        """يُعرض ولا يُحفظ: لو خُزّن لبقي يُشير إلى عنوان التجربة بعد
        النقل إلى الإنتاج - ويُسلَّم للشريك خطأً."""
        self.env['ir.config_parameter'].sudo().set_param(
            'web.base.url', 'https://example.test')
        self.client.invalidate_recordset(['qd_api_url'])
        self.assertEqual(self.client.qd_api_url,
                         'https://example.test/api/v1/qcommerce/orders')

    def test_the_broker_is_stamped_not_looked_up(self):
        """القناةُ تتغيّر - يُلغى التعاقد مع الوسيط - ولو قُرئت من
        بطاقة التاجر لانقلب تاريخُ ما مضى."""
        broker = self.env['res.partner'].create(
            {'name': 'وسيط ينتهي', 'qd_is_broker': True})
        self.client.write({'qd_broker_id': broker.id,
                           'qd_broker_ref': 'RB-1'})
        order = self._order(store_code='RYD-NKH', broker_id=broker.id)
        self.client.write({'qd_broker_id': False, 'qd_broker_ref': False})
        order.invalidate_recordset()
        self.assertEqual(order.broker_id, broker)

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

    def test_a_brokered_driver_stock_order_is_not_asked_for_a_code(self):
        broker = self.env['res.partner'].create(
            {'name': 'وسيط شرائح', 'qd_is_broker': True})
        self.client.write({'qd_broker_id': broker.id,
                           'qd_broker_ref': 'SIMREF'})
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
        # وسيطٌ يُرسل عن هذا التاجر: مفتاحُه مفتاحُه، والنسبةُ
        # للتاجر لا له.
        cls.BROKER_KEY = 'BRKRKEY-1-0123456789abcdefghij'
        cls.broker = cls.env['res.partner'].create({
            'name': 'وسيط الاختبار', 'qd_is_broker': True,
            'api_key': cls.BROKER_KEY})
        cls.client.write({'qd_broker_id': cls.broker.id,
                          'qd_broker_ref': 'MERCH-1'})
        cls.env.cr.flush()

    def _post(self, ref, store, key=None, **extra):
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
                     'X-API-Key': key or self.KEY})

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

    def test_an_order_via_a_broker_without_a_code_is_refused(self):
        """الوسيط لا يقف في المتجر: بلا كودٍ لا نعرف من أيّ فرعٍ
        نستلم."""
        response = self._post('ST-4', {'store_name': 'فرع',
                                       'lat': 21.5, 'lng': 39.1},
                              key=self.BROKER_KEY, merchant_ref='MERCH-1')
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()['code'], 'store_code_required')

    def test_a_brokered_order_belongs_to_the_merchant_not_the_broker(self):
        """وهذا الغرضُ كلّه: الفاتورةُ والتقريرُ وصنفُ الخدمة
        تُقرأ من بطاقة التاجر - لا من بطاقة من أوصل الطلب."""
        response = self._post('ST-BRK', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY, merchant_ref='MERCH-1')
        self.assertEqual(response.status_code, 201, response.text)
        order = self.env['quick.delivery.order'].search(
            [('merchant_order_id', '=', 'ST-BRK')])
        self.assertEqual(order.client_id, self.client)
        self.assertEqual(order.broker_id, self.broker)

    def test_a_rejected_broker_call_leaves_its_payload_to_read(self):
        """المعرِّف لا يُعرف قبل أول طلبٍ حقيقيّ: وثيقةُ الشريك تقول
        'merchantId' ونظامُه يُرسل 'store_ref'. فلو رُدَّ النداء
        وحده لبقي السؤال بلا جواب، ولطُلب منه أن يُعيد الإرسال
        ليُرى ما أرسل."""
        before = self.env['quick.delivery.inbox'].sudo().search_count(
            [('client_id', '=', self.broker.id)])
        response = self._post('ST-CAP', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY, merchant_ref='WHO-AM-I')
        self.assertEqual(response.status_code, 404, response.text)
        rows = self.env['quick.delivery.inbox'].sudo().search(
            [('client_id', '=', self.broker.id)], order='id desc')
        self.assertEqual(len(rows) - before, 1, 'لم تُحفظ حمولة الوسيط')
        self.assertIn('WHO-AM-I', rows[0].raw_body)
        self.assertEqual(rows[0].state, 'failed')
        self.assertIn('WHO-AM-I', rows[0].error)

    def _captured_broker_row(self):
        return self.env['quick.delivery.inbox'].sudo().search(
            [('client_id', '=', self.broker.id)], order='id desc', limit=1)

    def test_replaying_a_broker_call_credits_the_merchant_not_the_broker(self):
        """ما وعد به البابُ نصّاً: "ثم تُعاد المحاولة وتمضي".

        وكانت الإعادةُ تنسب الطردَ إلى **حامل المفتاح**: السطرُ
        محفوظٌ باسم الوسيط لأن التاجرَ لم يكن معروفاً لحظتَها - وهو
        سببُ حفظه - فيُنشأ الطردُ باسم الوسيط ويُحاسَب عليه وهو
        وكيلٌ لا يملك، وتبقى خانةُ القناة فارغة فلا يصله إبلاغُ حالة.
        """
        response = self._post('ST-REPLAY', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY, merchant_ref='LATE-REF')
        self.assertEqual(response.status_code, 404, response.text)
        row = self._captured_broker_row()
        self.assertEqual(row.state, 'failed')

        # يُقرأ المعرّفُ من الحمولة ويُسجَّل، ثم يُضغط الزر.
        self.client.sudo().qd_broker_ref = 'LATE-REF'
        row.action_replay()

        self.assertEqual(row.state, 'mapped', row.error or '')
        order = row.order_id
        self.assertTrue(order, 'لم يُنشأ طلبٌ من الإعادة')
        self.assertEqual(order.client_id, self.client,
                         'الطردُ نُسب إلى غير مالكه')
        self.assertEqual(order.broker_id, self.broker,
                         'القناةُ لم تُختم، فلا يصل الوسيطَ إبلاغ')

    def test_replaying_a_broker_call_of_an_unknown_merchant_creates_nothing(
            self):
        """والرفضُ أهونُ من طردٍ بلا مالك: بلا تسجيل المعرّف يبقى
        السطرُ فاشلاً ولا يُنشأ شيء - لا باسم الوسيط ولا بغيره."""
        response = self._post('ST-NOOWNER', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY,
                              merchant_ref='STILL-UNKNOWN')
        self.assertEqual(response.status_code, 404, response.text)
        row = self._captured_broker_row()

        row.action_replay()

        self.assertEqual(row.state, 'failed')
        self.assertFalse(row.order_id)
        self.assertIn('STILL-UNKNOWN', row.error or '')
        self.assertFalse(
            self.env['quick.delivery.order'].sudo().search(
                [('merchant_order_id', '=', 'ST-NOOWNER')]),
            'أُنشئ طردٌ لتاجرٍ لا نعرفه')

    def test_a_broker_may_be_linked_before_its_ref_is_known(self):
        """يُربط الوسيط اليوم، ويُسجَّل معرّفُه بعد أول طلبٍ يُقرأ
        منه - ولا يُخمَّن."""
        broker = self.env['res.partner'].sudo().create(
            {'name': 'وسيط بلا معرّف بعد', 'qd_is_broker': True})
        pending = self.env['res.partner'].sudo().create({
            'name': 'تاجر ينتظر المعرّف', 'is_qcommerce_client': True,
            'qd_broker_id': broker.id})
        self.assertFalse(pending.qd_broker_ref)
        self.assertEqual(pending.qd_broker_id, broker)

    def test_a_malformed_body_is_refused_after_the_key_not_before(self):
        """الترتيب مقصود: لو قُرئت الحمولة قبل المفتاح لعمل محلِّلُ
        JSON لمجهولٍ بلا حدٍّ ولا مفتاح. وهذا انحدارٌ وقع فعلاً حين
        جُمع الاستيثاق بنسبِ التاجر في دالةٍ واحدة."""
        response = self.url_open(
            API_URL, data=b'{ not json',
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 401, response.text)
        self.assertIn('API Key', response.json()['error'])

    def test_a_broker_can_cancel_for_its_merchant(self):
        """الوسيط يُنشئ فيجب أن يستطيع التراجع: وبلا المعرّف في
        الإلغاء كان مفتاحُه يُردّ على كل محاولة."""
        created = self._post('ST-CANCEL', {'store_code': 'HTTP-B1'},
                             key=self.BROKER_KEY, merchant_ref='MERCH-1')
        self.assertEqual(created.status_code, 201, created.text)
        response = self.url_open(
            '/api/v1/qcommerce/orders/ST-CANCEL/cancel',
            data=json.dumps({'merchant_ref': 'MERCH-1'}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'X-API-Key': self.BROKER_KEY})
        self.assertEqual(response.status_code, 200, response.text)
        order = self.env['quick.delivery.order'].sudo().search(
            [('merchant_order_id', '=', 'ST-CANCEL')])
        self.assertEqual(order.state, 'cancelled')

    def test_a_broker_key_without_a_merchant_ref_is_refused(self):
        """مفتاحُ الوسيط واحدٌ لعشرات التجّار: بلا معرّفٍ لا يُعرف
        صاحبُ الطرد، ولا يُخمَّن."""
        response = self._post('ST-NOREF', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY)
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()['code'], 'merchant_ref_required')

    def test_an_unknown_store_code_names_the_registered_ones(self):
        """وبدون ذكرها يقف المُتَّصِل أمام "كود لا نعرفه" ولا يدري
        ما نعرفه - فيسأل بالبريد ويُنتظر الجواب يوماً. وقع هذا في
        أول تجربة ربط."""
        response = self._post('ST-HINT', {'store_code': 'NOPE-99'},
                              key=self.BROKER_KEY, merchant_ref='MERCH-1')
        self.assertEqual(response.status_code, 400, response.text)
        body = response.json()
        self.assertEqual(body['code'], 'unknown_store')
        self.assertIn('HTTP-B1', body['error'])
        self.assertIn('HTTP-D1', body['error'])

    def test_an_unknown_merchant_ref_is_refused(self):
        response = self._post('ST-BADREF', {'store_code': 'HTTP-B1'},
                              key=self.BROKER_KEY, merchant_ref='NOPE')
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()['code'], 'unknown_merchant')

    def test_a_broker_cannot_create_for_another_brokers_merchant(self):
        """**الحارسُ الذي يفتحه هذا الفصل**: مفتاحُ الوسيط صار
        يعبر الحسابات، فلو لم يُقصر البحثُ على تجّاره لأنشأ شحنةً
        تُحاسَب على تاجرِ وسيطٍ آخر."""
        other_broker = self.env['res.partner'].sudo().create({
            'name': 'وسيط آخر', 'qd_is_broker': True,
            'api_key': 'OTHRKEY-1-0123456789abcdefghij'})
        self.env.cr.flush()
        response = self._post('ST-CROSS', {'store_code': 'HTTP-B1'},
                              key='OTHRKEY-1-0123456789abcdefghij',
                              merchant_ref='MERCH-1')
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()['code'], 'unknown_merchant')
        self.assertTrue(other_broker.id)

    def test_two_merchants_may_use_the_same_order_number(self):
        """العيبُ الذي أُصلح: التكرار كان يُفحص بـ(حاملُ المفتاح +
        رقم الطلب). فتاجران يُرسلان عبر وسيطٍ رقمَ '1001' - وأرقامُ
        الطلبات تبدأ من 1 عند كثيرٍ من الأنظمة - كان الثاني يُردّ
        بـ200 و**ببيان شحنة التاجر الأول**. لا رسالةَ خطأ، وطردُ
        غيرِه في يده."""
        second = self.env['res.partner'].sudo().create({
            'name': 'تاجر ثانٍ عبر الوسيط', 'is_qcommerce_client': True,
            'qd_broker_id': self.broker.id, 'qd_broker_ref': 'MERCH-2'})
        self.env['quick.delivery.store'].sudo().create({
            'client_id': second.id, 'code': 'HTTP-B1',
            'name': 'فرع الثاني', 'lat': 21.5, 'lng': 39.2})
        self.env.cr.flush()
        first = self._post('1001', {'store_code': 'HTTP-B1'},
                           key=self.BROKER_KEY, merchant_ref='MERCH-1')
        self.assertEqual(first.status_code, 201, first.text)
        again = self._post('1001', {'store_code': 'HTTP-B1'},
                           key=self.BROKER_KEY, merchant_ref='MERCH-2')
        self.assertEqual(again.status_code, 201, again.text)
        self.assertNotEqual(first.json()['tracking_number'],
                            again.json()['tracking_number'])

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

    def test_the_merchant_reference_is_read_the_three_ways_it_is_written(self):
        """هجاءٌ واحدٌ في موضعٍ واحد.

        الوسطاء يكتبونها camelCase في وثائقهم ويُعشّشونها تحت
        `merchant`، فتُقبل الثلاثة. وكانت مقروءةً في الباب وحده: فلو
        أُضيف هجاءٌ رابعٌ هناك لقُبل الطلبُ من الـAPI ورُفض من زرّ
        الإعادة بالحمولة نفسها - ولا يُفهم لماذا.
        """
        read = self.env['res.partner']._qd_merchant_ref_in
        self.assertEqual(read({'merchant_ref': ' M-1 '}), 'M-1')
        self.assertEqual(read({'merchantRef': 'M-2'}), 'M-2')
        self.assertEqual(read({'merchant': {'ref': 'M-3'}}), 'M-3')
        self.assertEqual(read({}), '')
        # حمولةٌ تُسمّي `merchant` نصّاً لا كائناً: تُقرأ فارغةً
        # ويُردّ الطلبُ برمزه - لا أن يسقط الخادمُ بخطأ 500.
        self.assertEqual(read({'merchant': 'OTO'}), '')
        self.assertEqual(read('not a dict'), '')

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
