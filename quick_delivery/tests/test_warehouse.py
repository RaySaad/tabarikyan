# -*- coding: utf-8 -*-
"""حمولة المستودع.

ما تحرسه هذه الاختبارات قبل كل شيء **الفرق**: خرج عشرون، سُلّم
سبعة عشر، رجع اثنان - فواحدٌ لا سُلّم ولا رجع. ذاك الواحد هو الغرض
كلّه، وقاعدتُه أن الحمولة لا تُقفل وهو مفتوح. ولولا ذلك لصار الجرد
طقساً: يُمسح ما تيسّر ويُقفل، ولا يُسأل أحدٌ عن شيء.

ويحرس معه العزل بين العالمين: شحنة المستودع لا تُسنَد لأقرب مندوب،
ومندوب المستودع لا يُسحب إلى طلب سوبرماركت. وحراسةُ اتجاهٍ واحد تمرّ
بموديول يخلط العالمين عند أول ضغطة.
"""
import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from .test_quick_delivery import QuickDeliveryCommon


@tagged('post_install', '-at_install')
class TestWarehouseLoad(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Load = cls.env['quick.delivery.load']
        cls.warehouse_client = cls.env['res.partner'].create({
            'name': 'تاجر المستودع', 'is_qcommerce_client': True,
            'api_key': 'WHSKEY-1-0123456789abcdefghij',
            'qd_fulfilment': 'warehouse',
        })
        cls.wh_driver = cls.Driver.create({
            'name': 'مندوب المستودع', 'phone': '0556660001', 'pin': '6601',
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.7100, 'current_lng': 46.6700,
        })

    def _parcel(self, ref):
        return self.Order.create({
            'client_id': self.warehouse_client.id,
            'merchant_order_id': ref,
            'store_name': 'المستودع',
            'store_lat': 24.7100, 'store_lng': 46.6700,
            'customer_name': 'عميل %s' % ref, 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800,
        })

    def _load(self, refs):
        load = self.Load.create({'driver_id': self.wh_driver.id})
        parcels = self.Order.browse()
        for ref in refs:
            parcel = self._parcel(ref)
            load.action_scan_out(parcel.name)
            parcels |= parcel
        return load, parcels

    # ------------------------------------------------- العزل
    def test_a_warehouse_parcel_is_not_auto_assigned(self):
        """لو أُسندت لأقرب مندوب لخرجت مع مندوب الفوري قبل أن يصل
        المستودع إليها أصلاً."""
        parcel = self._parcel('WH-NOAUTO')
        self.assertTrue(parcel.is_warehouse)
        self.assertEqual(parcel.state, 'searching_driver')
        self.assertFalse(parcel.driver_id)

    def test_the_retry_cron_leaves_it_alone(self):
        """الثقب الواضح: الإنشاء يتخطّاها، ثم يلتقطها المجدول بعد دقيقة."""
        parcel = self._parcel('WH-CRON')
        self.Order.cron_retry_auto_assign()
        parcel.invalidate_recordset()
        self.assertFalse(parcel.driver_id)

    def test_an_instant_order_is_still_dispatched(self):
        """الضابط المقابل: العزل لم يُعطّل العمل الأصلي."""
        order = self._order(merchant_order_id='WH-INSTANT')
        self.assertEqual(order.driver_id, self.driver)

    def test_a_warehouse_driver_is_never_dispatched_to(self):
        """حمولتُه تشغله اليوم كله - ولا تُقطع عليه بطلب سوبرماركت."""
        self.driver.driver_status = 'offline'
        order = self._order(merchant_order_id='WH-NODRIVER')
        self.assertNotEqual(order.driver_id, self.wh_driver)
        self.assertEqual(order.state, 'searching_driver')

    def test_the_flag_is_frozen_at_creation(self):
        """لو قُرئت من البطاقة حيّاً لانقلب تصنيف شحنات الأمس يوم
        يُغيَّر تعاقد التاجر."""
        parcel = self._parcel('WH-FROZEN')
        self.warehouse_client.qd_fulfilment = 'dispatch'
        parcel.invalidate_recordset()
        self.assertTrue(parcel.is_warehouse)

    # ------------------------------------------------- التحميل
    def test_scanning_puts_the_parcel_in_his_hands(self):
        load, parcels = self._load(['WH-1'])
        self.assertEqual(parcels.state, 'picked_up')
        self.assertEqual(parcels.driver_id, self.wh_driver)
        self.assertEqual(load.issued_count, 1)

    def test_the_merchant_reference_is_accepted(self):
        """الملصق على الكرتون يحمل رقم التاجر لا رقمنا."""
        load = self.Load.create({'driver_id': self.wh_driver.id})
        parcel = self._parcel('WH-MERCH')
        load.action_scan_out('WH-MERCH')
        self.assertEqual(load.line_ids.order_id, parcel)

    def test_an_unknown_code_is_refused(self):
        load = self.Load.create({'driver_id': self.wh_driver.id})
        with self.assertRaises(UserError):
            load.action_scan_out('NOT-A-PARCEL')

    def test_an_instant_order_cannot_be_loaded(self):
        """خلطُ العالمين: شحنة فوري في حمولة تخرج من أسطولها بلا سبب."""
        load = self.Load.create({'driver_id': self.wh_driver.id})
        order = self._order(merchant_order_id='WH-MIX')
        with self.assertRaises(UserError):
            load.action_scan_out(order.name)

    def test_scanning_twice_is_refused(self):
        """المسح السريع يُكرّر بالخطأ، فينتفخ "خرج معه" ويظهر فرقٌ
        ليس فرقاً."""
        load, parcels = self._load(['WH-DUP'])
        with self.assertRaises(UserError):
            load.action_scan_out(parcels.name)

    def test_a_parcel_in_another_load_is_refused(self):
        """طرفٌ في يد رجلين عهدةٌ لا تُحاسَب."""
        load, parcels = self._load(['WH-TAKEN'])
        other_driver = self.Driver.create({
            'name': 'مندوب مستودع آخر', 'phone': '0556660002',
            'pin': '6602', 'driver_kind': 'warehouse'})
        other = self.Load.create({'driver_id': other_driver.id})
        with self.assertRaises(UserError) as caught:
            other.action_scan_out(parcels.name)
        self.assertIn(load.name, str(caught.exception))

    def test_loading_after_departure_is_refused(self):
        load, parcels = self._load(['WH-LATE'])
        load.action_confirm()
        extra = self._parcel('WH-LATE-2')
        with self.assertRaises(UserError):
            load.action_scan_out(extra.name)

    def test_an_empty_load_cannot_depart(self):
        load = self.Load.create({'driver_id': self.wh_driver.id})
        with self.assertRaises(UserError):
            load.action_confirm()

    # ------------------------------------------------- الجرد
    def _deliver(self, parcel):
        parcel.action_mark_delivered(otp_code=parcel.sudo().delivery_otp)

    def test_a_returned_parcel_goes_back_to_the_warehouse(self):
        """لا يُغلق إخفاقاً: لم يُسلَّم اليوم فحسب."""
        load, parcels = self._load(['WH-R1'])
        load.action_confirm()
        load.action_scan_return(parcels.name)
        parcels.invalidate_recordset()
        self.assertEqual(parcels.state, 'searching_driver')
        self.assertFalse(parcels.driver_id)
        self.assertEqual(load.returned_count, 1)

    def test_a_returned_parcel_is_not_re_dispatched(self):
        """وإلا خرج مع مندوب الفوري ليلاً."""
        load, parcels = self._load(['WH-R2'])
        load.action_confirm()
        load.action_scan_return(parcels.name)
        self.Order.cron_retry_auto_assign()
        parcels.invalidate_recordset()
        self.assertFalse(parcels.driver_id)

    def test_a_delivered_parcel_cannot_be_returned(self):
        """إن كان في يده فالتسليم مُسجَّل كذباً - وهذا سؤالٌ لا جردٌ."""
        load, parcels = self._load(['WH-R3'])
        load.action_confirm()
        self._deliver(parcels)
        with self.assertRaises(UserError):
            load.action_scan_return(parcels.name)

    def test_returning_twice_is_refused(self):
        load, parcels = self._load(['WH-R4'])
        load.action_confirm()
        load.action_scan_return(parcels.name)
        with self.assertRaises(UserError):
            load.action_scan_return(parcels.name)

    def test_a_parcel_from_another_load_is_refused(self):
        load, parcels = self._load(['WH-R5'])
        load.action_confirm()
        stranger = self._parcel('WH-R6')
        with self.assertRaises(UserError):
            load.action_scan_return(stranger.name)

    def test_returning_before_departure_is_refused(self):
        load, parcels = self._load(['WH-R7'])
        with self.assertRaises(UserError):
            load.action_scan_return(parcels.name)

    # ------------------------------------------------- الفرق
    def test_the_counts_add_up(self):
        load, parcels = self._load(['WH-C1', 'WH-C2', 'WH-C3'])
        load.action_confirm()
        self._deliver(parcels[0])
        load.action_scan_return(parcels[1].name)
        self.assertEqual(load.issued_count, 3)
        self.assertEqual(load.delivered_count, 1)
        self.assertEqual(load.returned_count, 1)
        self.assertEqual(load.missing_count, 1)

    def test_a_load_with_a_gap_cannot_be_closed(self):
        """الحارس كلّه: لولاه لصار الجرد طقساً."""
        load, parcels = self._load(['WH-G1', 'WH-G2'])
        load.action_confirm()
        self._deliver(parcels[0])
        with self.assertRaises(UserError) as caught:
            load.action_close()
        self.assertIn('unaccounted for', str(caught.exception))
        self.assertEqual(load.state, 'out')

    def test_a_balanced_load_closes(self):
        load, parcels = self._load(['WH-B1', 'WH-B2'])
        load.action_confirm()
        self._deliver(parcels[0])
        load.action_scan_return(parcels[1].name)
        load.action_close()
        self.assertEqual(load.state, 'done')
        self.assertTrue(load.closed_at)

    def test_a_failed_parcel_still_has_to_come_back(self):
        """المتعذِّر في يده حقيقةً مهما كُتب في التطبيق - فهو ناقصٌ
        حتى يُمسح راجعاً."""
        load, parcels = self._load(['WH-F1'])
        load.action_confirm()
        parcels.action_mark_failed(failure_reason='customer_no_answer')
        self.assertEqual(load.missing_count, 1)
        with self.assertRaises(UserError):
            load.action_close()
        load.action_scan_return(parcels.name)
        self.assertEqual(load.missing_count, 0)
        load.action_close()
        self.assertEqual(load.state, 'done')

    def test_a_returned_parcel_can_ride_again_tomorrow(self):
        """الرجوع ليس نهاية: يخرج في حمولة الغد، وحمولة الأمس تحتفظ
        بسجلّها."""
        load, parcels = self._load(['WH-T1'])
        load.action_confirm()
        load.action_scan_return(parcels.name)
        load.action_close()
        tomorrow = self.Load.create({'driver_id': self.wh_driver.id})
        tomorrow.action_scan_out(parcels.name)
        self.assertEqual(tomorrow.issued_count, 1)
        self.assertEqual(load.returned_count, 1,
                         'فقدت حمولة الأمس سجلّها حين خرج الطرف ثانيةً')

    def test_the_line_refuses_a_non_warehouse_order(self):
        load = self.Load.create({'driver_id': self.wh_driver.id})
        order = self._order(merchant_order_id='WH-LINE')
        with self.assertRaises(ValidationError):
            self.env['quick.delivery.load.line'].create({
                'load_id': load.id, 'order_id': order.id})


@tagged('post_install', '-at_install')
class TestLoadScanWizard(QuickDeliveryCommon):
    """المسح دفعةً: أمين المستودع يمسح عشرين متتابعة لا واحداً."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse_client = cls.env['res.partner'].create({
            'name': 'تاجر الدفعة', 'is_qcommerce_client': True,
            'api_key': 'BATKEY-1-0123456789abcdefghij',
            'qd_fulfilment': 'warehouse'})
        cls.wh_driver = cls.Driver.create({
            'name': 'مندوب الدفعة', 'phone': '0556660003', 'pin': '6603',
            'driver_kind': 'warehouse'})
        cls.load = cls.env['quick.delivery.load'].create(
            {'driver_id': cls.wh_driver.id})

    def _parcel(self, ref):
        return self.Order.create({
            'client_id': self.warehouse_client.id, 'merchant_order_id': ref,
            'store_name': 'المستودع',
            'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68})

    def _wizard(self, codes):
        return self.env['quick.delivery.load.scan'].create({
            'load_id': self.load.id, 'codes': codes})

    def test_a_batch_loads_every_parcel(self):
        first, second = self._parcel('BAT-1'), self._parcel('BAT-2')
        self._wizard('%s\n%s' % (first.name, second.name)).action_scan_out()
        self.assertEqual(self.load.issued_count, 2)

    def test_one_bad_code_does_not_drop_the_rest(self):
        """رفض الدفعة كلها لأجل رمزٍ واحد يجعله يعيد المسح من أوله."""
        good = self._parcel('BAT-3')
        wizard = self._wizard('NOPE\n%s' % good.name)
        wizard.action_scan_out()
        self.assertEqual(self.load.issued_count, 1)
        self.assertIn('NOPE', wizard.result)

    def test_a_repeated_scan_in_one_batch_counts_once(self):
        """الماسح يقرأ الملصق مرتين حين تهتزّ اليد."""
        parcel = self._parcel('BAT-4')
        self._wizard('%s\n%s' % (parcel.name, parcel.name)).action_scan_out()
        self.assertEqual(self.load.issued_count, 1)

    def test_an_empty_batch_is_refused(self):
        with self.assertRaises(UserError):
            self._wizard('   \n  ').action_scan_out()

    def test_the_report_names_what_passed(self):
        parcel = self._parcel('BAT-5')
        wizard = self._wizard(parcel.name)
        wizard.action_scan_out()
        self.assertIn(parcel.name, wizard.result)


@tagged('post_install', '-at_install')
class TestWarehouseDriverState(HttpCase):
    """ما يصل التطبيق فعلاً عبر النداء - لا ما يقوله النموذج."""

    PIN = '6609'
    PHONE = '0556660009'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.warehouse_client = cls.env['res.partner'].create({
            'name': 'تاجر الشاشة', 'is_qcommerce_client': True,
            'api_key': 'SCRKEY-1-0123456789abcdefghij',
            'qd_fulfilment': 'warehouse'})
        cls.instant_client = cls.env['res.partner'].create({
            'name': 'تاجر الشاشة الفوري', 'is_qcommerce_client': True,
            'api_key': 'SCRKEY-2-0123456789abcdefghij'})
        cls.wh_driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب الشاشة', 'phone': cls.PHONE, 'pin': cls.PIN,
            'driver_kind': 'warehouse', 'driver_status': 'online',
            'current_lat': 24.71, 'current_lng': 46.67})
        cls.fast_driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب فوري', 'phone': '0556660010', 'pin': '6610',
            'driver_status': 'online',
            'current_lat': 24.71, 'current_lng': 46.67})
        cls.env.cr.flush()

    def _token(self, phone=None, pin=None):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': phone or self.PHONE,
                             'pin': pin or self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _state(self, token, **extra):
        response = self.url_open(
            '/api/v1/driver/state',
            data=json.dumps(extra).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _loaded(self, count):
        Order = self.env['quick.delivery.order'].sudo()
        load = self.env['quick.delivery.load'].sudo().create(
            {'driver_id': self.wh_driver.id})
        for index in range(count):
            parcel = Order.create({
                'client_id': self.warehouse_client.id,
                'merchant_order_id': 'SCR-%d' % index,
                'store_name': 'المستودع',
                'store_lat': 24.71, 'store_lng': 46.67,
                'customer_name': 'عميل %d' % index,
                'customer_phone': '0550000000',
                'customer_lat': 24.72, 'customer_lng': 46.68})
            load.action_scan_out(parcel.name)
        load.action_confirm()
        self.env.cr.flush()
        return load

    def test_the_whole_load_reaches_the_app(self):
        """limit=1 كانت تُعطيه طرفاً واحداً عشوائياً من ثلاثة، فلا
        يستطيع إغلاق البقية أصلاً."""
        self._loaded(3)
        payload = self._state(self._token())
        self.assertEqual(len(payload['parcels']), 3)

    def test_a_single_parcel_still_lists(self):
        """حمولة طرفٍ واحد قائمةٌ أيضاً: من يراها مرةً يعرف أين يبحث."""
        self._loaded(1)
        payload = self._state(self._token())
        self.assertEqual(len(payload['parcels']), 1)

    def test_an_instant_driver_gets_no_list(self):
        """طرفٌ واحد لا قائمة له - وإرسالها زيادةٌ بلا معنى."""
        self.env['quick.delivery.order'].sudo().create({
            'client_id': self.instant_client.id,
            'merchant_order_id': 'SCR-INSTANT',
            'store_name': 'فرع', 'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68})
        self.env.cr.flush()
        payload = self._state(self._token('0556660010', '6610'))
        self.assertFalse(payload['parcels'])

    def test_the_kind_reaches_the_app(self):
        """نصّ "بانتظار أقرب طلب" عند مندوب المستودع كذبٌ: هو خارج
        الإسناد التلقائي، فيقف ساعةً ينتظر ما لن يأتي."""
        self.assertEqual(self._state(self._token())['driver_kind'],
                         'warehouse')
        self.assertEqual(
            self._state(self._token('0556660010', '6610'))['driver_kind'],
            'instant')

    def test_the_focused_parcel_is_the_one_returned(self):
        """بلا تثبيت الاختيار يُعيدك كل استطلاع إلى أول الحمولة وأنت
        واقف عند باب العاشر."""
        load = self._loaded(3)
        third = load.line_ids[2].order_id
        payload = self._state(self._token(), order_id=third.id)
        self.assertEqual(payload['order']['id'], third.id)

    def test_a_junk_focus_does_not_break_the_call(self):
        """عميلٌ قديم يُرسل نصاً مكان الرقم - تفضيلُ عرضٍ لا صلاحية."""
        self._loaded(2)
        payload = self._state(self._token(), order_id='هنا')
        self.assertTrue(payload['has_order'])
