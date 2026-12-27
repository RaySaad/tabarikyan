# -*- coding: utf-8 -*-
"""المسح والعهدة.

"تم الاستلام" كانت ضغطةً بلا مُتعلَّق: كاونتر الفرع فيه خمسة أكياس
لخمسة طلبات، فيضغط المندوب ويأخذ ما تناوله. والخطأ لا يُكتشف إلا عند
باب العميل - إن اكتُشف.

وأهمّ ما تحرسه هذه الاختبارات **عزل العهدة**: المسح يُطابق على شحنات
هذا المندوب وحدها. فلو قُبل أي رمزٍ في القاعدة لصار المسح طقساً لا
حارساً: يُطمئن ولا يمنع.

والرفض مفصَّل عمداً: "ليست لك" و"لا نعرفه" فعلان مختلفان - الأول
يُعاد إلى الرفّ والثاني لا شأن له بنا. ورسالةٌ واحدة لهما تُربك الرجل
وهو واقف.
"""
import json

from odoo.tests import HttpCase, tagged

from odoo.addons.quick_delivery.models.custody import ScanError
from .test_quick_delivery import QuickDeliveryCommon

SCAN_URL = '/api/v1/driver/scan'


@tagged('post_install', '-at_install')
class TestCustodyScan(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.operator = cls.env['quick.delivery.sim.operator'].create(
            {'name': 'مشغّل العهدة', 'code': 'CUSTODY_OP'})

    def _at_store(self, ref='CUST-1'):
        """شحنة مُسندة ومقبولة والمندوب عند الفرع."""
        order = self._order(merchant_order_id=ref)
        order._qd_accept(self.driver)
        order.write({'state': 'arrived_at_store'})
        return order

    # --------------------------------------------------- ما يُقبل
    def test_our_tracking_number_is_matched(self):
        order = self._at_store()
        match = self.Order._qd_scan(self.driver, order.name)
        self.assertEqual(match['kind'], 'order')
        self.assertEqual(match['record'], order)

    def test_the_merchant_reference_is_matched_too(self):
        """ملصق التاجر يحمل رقمه لا رقمنا - ومسحُه هو الواقع في الفرع."""
        order = self._at_store('CUST-MERCH')
        match = self.Order._qd_scan(self.driver, 'CUST-MERCH')
        self.assertEqual(match['record'], order)

    def test_the_code_is_case_and_space_tolerant(self):
        order = self._at_store('CUST-CASE')
        match = self.Order._qd_scan(self.driver, '  cust-case  ')
        self.assertEqual(match['record'], order)

    def test_a_sim_in_his_custody_is_matched(self):
        """حقلٌ واحد لنوعين: المندوب يمسح ولا يختار النوع."""
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000111',
            'operator_id': self.operator.id})
        sim._qd_issue_to(self.driver)
        match = self.Order._qd_scan(self.driver, '8966-0000 0000 0111')
        self.assertEqual(match['kind'], 'sim')
        self.assertEqual(match['record'], sim)

    # --------------------------------------------------- ما يُرفض
    def test_an_empty_code_is_refused(self):
        with self.assertRaises(ScanError) as caught:
            self.Order._qd_scan(self.driver, '   ')
        self.assertEqual(caught.exception.qd_code, 'empty_code')

    def test_an_unknown_code_is_refused(self):
        with self.assertRaises(ScanError) as caught:
            self.Order._qd_scan(self.driver, 'NOT-A-PARCEL')
        self.assertEqual(caught.exception.qd_code, 'unknown_code')

    def test_an_unknown_code_is_written_to_the_log_with_what_was_scanned(self):
        """جوابُ هذا الرفض في النصّ لا في الحالة: ملصقُ التاجر يحمل
        رقمه الداخلي لا ما أرسله، أو الماسح يُلحق بادئة GS1. وبلا
        سجلٍّ لا يُعرف ذلك إلا بأن يُقرأ الرمزُ من جوال المندوب
        بالهاتف - مرةً مرة، فلا يُرى النمط أبداً."""
        logger = 'odoo.addons.quick_delivery.models.custody'
        with self.assertLogs(logger, level='WARNING') as caught:
            with self.assertRaises(ScanError):
                self.Order._qd_scan(self.driver, ']C100123456789')
        joined = '\n'.join(caught.output)
        self.assertIn(']C100123456789', joined,
                      'السجل لا يحمل ما مسحه المندوب - وهو كلُّ الفائدة')
        self.assertIn(self.driver.name, joined)

    def test_another_drivers_shipment_is_refused(self):
        """عزل العهدة - وبلا هذا الاختبار يصير المسح طقساً لا حارساً."""
        other = self.Driver.create({
            'name': 'مندوب آخر', 'phone': '0551119999', 'pin': '1199',
            'driver_status': 'online',
            'current_lat': 24.71, 'current_lng': 46.67})
        order = self._order(merchant_order_id='CUST-OTHER')
        order.sudo().write({'driver_id': other.id,
                            'state': 'arrived_at_store'})
        with self.assertRaises(ScanError) as caught:
            self.Order._qd_scan(self.driver, order.name)
        self.assertEqual(caught.exception.qd_code, 'not_your_shipment')

    def test_the_two_refusals_are_distinguishable(self):
        """الفرق بينهما فعلان مختلفان: يُعيده إلى الرفّ، أو يتركه."""
        order = self._order(merchant_order_id='CUST-DIST')
        order.sudo().write({'driver_id': False,
                            'state': 'searching_driver'})
        with self.assertRaises(ScanError) as mine:
            self.Order._qd_scan(self.driver, order.name)
        with self.assertRaises(ScanError) as unknown:
            self.Order._qd_scan(self.driver, 'ZZZ-NOTHING')
        self.assertNotEqual(mine.exception.qd_code,
                            unknown.exception.qd_code)

    def test_a_sim_of_another_driver_is_refused(self):
        other = self.Driver.create({
            'name': 'مندوب الشريحة', 'phone': '0551118888', 'pin': '1188',
            'driver_status': 'online', 'work_sims': True,
            'current_lat': 24.71, 'current_lng': 46.67})
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000222',
            'operator_id': self.operator.id})
        sim._qd_issue_to(other)
        with self.assertRaises(ScanError) as caught:
            self.Order._qd_scan(self.driver, '8966000000000222')
        self.assertEqual(caught.exception.qd_code, 'not_your_shipment')

    def test_a_delivered_shipment_is_no_longer_scannable(self):
        """المُغلقة خرجت من عهدته: مسحُها لا يُعيدها."""
        order = self._at_store('CUST-DONE')
        order.write({'state': 'picked_up'})
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp)
        with self.assertRaises(ScanError) as caught:
            self.Order._qd_scan(self.driver, order.name)
        self.assertEqual(caught.exception.qd_code, 'not_your_shipment')

    # --------------------------------------------- ما يقوله المسح
    def test_a_scan_before_pickup_does_not_claim_custody(self):
        """'في عهدتك' قبل الاستلام كذبٌ صغير: يُطمئنه على ما لم يأخذه،
        فيمضي وقد تركه على الكاونتر."""
        order = self._order(merchant_order_id='CUST-MSG')
        order._qd_accept(self.driver)
        payload = self.Order._qd_scan_payload('order', order, False)
        self.assertFalse(payload['took'])
        self.assertNotIn('in your custody', payload['message'])

    def test_a_scan_after_pickup_says_it_is_held(self):
        order = self._at_store('CUST-MSG2')
        order.write({'state': 'picked_up'})
        payload = self.Order._qd_scan_payload('order', order, False)
        self.assertIn('in your custody', payload['message'])

    # ------------------------------------------------- الردّ بعد القبول
    def test_an_accepted_order_can_still_be_declined(self):
        """الزرّ كان مدفوناً في صندوق القبول فيختفي لحظة "قبلت"، والخادم
        يقبل الردّ حتى يصل الفرع. فمن انفجر إطاره لم يبق له إلا "تعذّر
        التسليم" - تُغلق الطلب إخفاقاً بدل أن يعود لمندوب آخر."""
        order = self._order(merchant_order_id='CUST-DECL')
        order._qd_accept(self.driver)
        self.assertEqual(order.state, 'driver_assigned')
        self.assertTrue(order.accepted_at)
        order._qd_decline(self.driver, 'إطار منفجر')
        self.assertNotEqual(order.driver_id, self.driver)

    def test_a_started_order_cannot_be_declined(self):
        """الحدّ المقابل: من وصل الفرع لا يردّ - الطلب بدأ تنفيذه."""
        from odoo.exceptions import UserError
        order = self._at_store('CUST-DECL2')
        with self.assertRaises(UserError):
            order._qd_decline(self.driver, 'تأخّرت')

    # --------------------------------------------------- ختم العهدة
    def test_the_custody_stamp_is_written_on_pickup(self):
        order = self._at_store('CUST-STAMP')
        self.assertFalse(order.custody_at)
        order.write({'state': 'picked_up'})
        self.assertTrue(order.custody_at)

    def test_the_stamp_survives_a_manual_pickup(self):
        """غرفة العمليات تُعلّم الاستلام يدوياً حين يتعطّل الماسح -
        فلو خُتم في نداء المسح وحده لظهرت عهدة بلا وقت دخول."""
        order = self._at_store('CUST-MANUAL')
        order.sudo().write({'state': 'picked_up'})
        self.assertTrue(order.custody_at)
        self.assertFalse(order.custody_scan_code)

    def test_the_stamp_is_not_overwritten(self):
        order = self._at_store('CUST-ONCE')
        order.write({'state': 'picked_up'})
        first = order.custody_at
        order.write({'state': 'picked_up'})
        self.assertEqual(order.custody_at, first)

    def test_the_custody_flag_follows_the_state(self):
        order = self._at_store('CUST-FLAG')
        self.assertFalse(order.in_driver_custody)
        order.write({'state': 'picked_up'})
        self.assertTrue(order.in_driver_custody)
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp)
        self.assertFalse(order.in_driver_custody,
                         'بقيت الشحنة "في العهدة" بعد تسليمها')

    # --------------------------------------------------- عدّ العهدة
    def test_the_driver_custody_list_shows_only_what_he_holds(self):
        held = self._at_store('CUST-HELD')
        held.write({'state': 'picked_up'})
        self._order(merchant_order_id='CUST-NOTHELD')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.custody_order_ids, held)
        self.assertEqual(self.driver.custody_order_count, 1)

    def test_the_custody_action_is_scoped_to_the_driver(self):
        action = self.driver.action_qd_view_custody()
        self.assertIn(('driver_id', '=', self.driver.id), action['domain'])


@tagged('post_install', '-at_install')
class TestCustodyScanHttp(HttpCase):
    """ما يصل الخادم من الجوال: الرمز في الرد هو ما يُلوّن الشاشة."""

    PIN = '4471'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.client = cls.env['res.partner'].create({
            'name': 'تاجر المسح', 'is_qcommerce_client': True,
            'api_key': 'SCNKEY-1-0123456789abcdefghij'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب المسح', 'phone': '0557770001', 'pin': cls.PIN,
            'driver_status': 'online', 'work_sims': True,
            'current_lat': 24.7100, 'current_lng': 46.6700})
        cls.env.cr.flush()

    def _token(self):
        response = self.url_open(
            '/api/v1/driver/login',
            data=json.dumps({'phone': '0557770001',
                             'pin': self.PIN}).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _order_at_store(self, ref):
        order = self.env['quick.delivery.order'].sudo().create({
            'client_id': self.client.id, 'merchant_order_id': ref,
            'store_name': 'فرع', 'store_lat': 24.7100, 'store_lng': 46.6700,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800})
        order._qd_accept(self.driver)
        order.write({'state': 'arrived_at_store'})
        self.env.cr.flush()
        return order

    def _scan(self, code, token, **extra):
        body = {'code': code}
        body.update(extra)
        return self.url_open(
            SCAN_URL, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % token})

    def test_a_scan_at_the_store_takes_the_shipment(self):
        """نداءٌ واحد لا نداءان: الشبكة في مواقف السوبرماركت رديئة،
        و"امسح ثم استلم" يعني نصف استلام حين ينقطع الثاني."""
        token = self._token()
        order = self._order_at_store('HTTP-SCN-1')
        response = self._scan(order.name, token,
                              lat=24.7101, lng=46.6701, accuracy=8)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['took'])
        order.invalidate_recordset()
        self.assertEqual(order.state, 'picked_up')
        self.assertTrue(order.custody_at)
        self.assertEqual(order.custody_scan_code, order.name)

    def test_a_far_away_scan_is_refused_by_the_geofence(self):
        """المسح يمرّ بالحارس نفسه: لو تخطّاه لصار بابَ إغلاقٍ من
        البيت بعد أن سُدّ بابُ الزرّ."""
        token = self._token()
        order = self._order_at_store('HTTP-SCN-2')
        response = self._scan(order.name, token,
                              lat=24.80, lng=46.75, accuracy=10)
        self.assertEqual(response.status_code, 400, response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, 'arrived_at_store')

    def test_another_drivers_code_is_refused_with_403(self):
        token = self._token()
        other = self.env['quick.delivery.driver'].sudo().create({
            'name': 'مندوب غريب', 'phone': '0557770002', 'pin': '4472',
            'driver_status': 'online',
            'current_lat': 24.71, 'current_lng': 46.67})
        order = self.env['quick.delivery.order'].sudo().create({
            'client_id': self.client.id, 'merchant_order_id': 'HTTP-SCN-3',
            'store_name': 'فرع', 'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68})
        order.sudo().write({'driver_id': other.id,
                            'state': 'arrived_at_store'})
        self.env.cr.flush()
        response = self._scan(order.name, token)
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(response.json().get('code'), 'not_your_shipment')

    def test_an_unknown_code_is_refused_with_404(self):
        token = self._token()
        response = self._scan('NOTHING-HERE', token)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json().get('code'), 'unknown_code')

    def test_a_verification_scan_after_pickup_changes_nothing(self):
        """المسح أمام باب العميل للتأكّد - لا يُغيّر حالةً ولا يُخفق."""
        token = self._token()
        order = self._order_at_store('HTTP-SCN-4')
        self._scan(order.name, token, lat=24.7101, lng=46.6701, accuracy=8)
        order.invalidate_recordset()
        self.assertEqual(order.state, 'picked_up')
        response = self._scan(order.name, token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()['took'])
        order.invalidate_recordset()
        self.assertEqual(order.state, 'picked_up')

    def test_the_scan_requires_a_session(self):
        response = self._scan('ANY', 'not-a-token')
        self.assertEqual(response.status_code, 401, response.text)
