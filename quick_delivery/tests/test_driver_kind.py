# -*- coding: utf-8 -*-
"""مندوبُ منصّات التوصيل، وتأمينُ الجلسة والردود.

التطبيقُ واحدٌ لنوعين من الرجال: مندوبٌ يوصّل للشركة طروداً وشرائح،
ومندوبٌ يعمل لكيتا أو جاهز أو هنقرستيشن فلا يرى من التطبيق إلا أداءه
وطلباته. والفصلُ في الخادم لا في الشاشة وحدها.
"""
import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from odoo.addons.quick_delivery.models.delivery_driver import _token_digest

from .test_quick_delivery import QuickDeliveryCommon

LOGIN_URL = '/api/v1/driver/login'
STATE_URL = '/api/v1/driver/state'
SCAN_URL = '/api/v1/driver/scan'
LIST_URL = '/api/v1/driver/requests'
NEW_URL = '/api/v1/driver/requests/new'


@tagged('post_install', '-at_install')
class TestPlatformCourierModel(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.platform = cls.Driver.create({
            'name': 'مندوب كيتا', 'phone': '0557770001', 'pin': '7391',
            'driver_kind': 'platform', 'driver_status': 'online',
            'current_lat': 24.7101, 'current_lng': 46.6701})
        cls.operator = cls.env['quick.delivery.sim.operator'].create(
            {'name': 'مشغّل المنصّات', 'code': 'PLATFORM_OP'})

    def test_a_platform_courier_is_created_off_shift(self):
        self.assertEqual(self.platform.driver_status, 'offline')

    def test_dispatch_never_picks_a_platform_courier(self):
        order = self._order(merchant_order_id='PLAT-1')
        domain = order._qd_driver_domain(self.Driver.browse())
        self.assertNotIn(self.platform,
                         self.Driver.sudo().search(domain))

    def test_he_cannot_be_given_an_order_by_hand(self):
        order = self._order(merchant_order_id='PLAT-2')
        with self.assertRaises(ValidationError):
            order.write({'driver_id': self.platform.id})

    def test_a_driver_with_an_open_order_is_not_switched(self):
        order = self._order(merchant_order_id='PLAT-3')
        if order.driver_id != self.driver:
            order.write({'driver_id': self.driver.id})
        self.assertTrue(self.driver._qd_has_open_order())
        with self.assertRaises(UserError):
            self.driver.write({'driver_kind': 'platform'})

    def test_switching_to_platform_ends_the_shift(self):
        courier = self.Driver.create({
            'name': 'مندوب يتحوّل', 'phone': '0557770002', 'pin': '7391',
            'driver_status': 'online'})
        courier.write({'driver_kind': 'platform'})
        self.assertEqual(courier.driver_status, 'offline')

    def test_a_driver_holding_sims_is_not_switched(self):
        courier = self.Driver.create({
            'name': 'مندوب شرائح', 'phone': '0557770003', 'pin': '7391',
            'work_sims': True})
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000777', 'operator_id': self.operator.id})
        sim._qd_issue_to(courier)
        with self.assertRaises(UserError):
            courier.write({'driver_kind': 'platform'})

    def test_no_sim_is_issued_to_a_platform_courier(self):
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000778', 'operator_id': self.operator.id})
        with self.assertRaises(UserError):
            sim._qd_issue_to(self.platform)

    def test_the_sim_request_is_neither_shown_nor_accepted(self):
        Request = self.env['quick.delivery.driver.request']
        codes = [row['code'] for row in Request._qd_app_types(self.platform)]
        self.assertNotIn('sim', codes)
        self.assertIn('supplies', codes)
        self.assertIn('sim', [row['code'] for row
                              in Request._qd_app_types(self.driver)])
        with self.assertRaises(UserError):
            Request._qd_create_from_app(self.platform,
                                        {'type': 'sim', 'quantity': 5})

    # --------------------------------------------------- المختلط
    def test_work_types_combine_and_the_summary_follows(self):
        both = self.Driver.create({
            'name': 'طرود وشرائح', 'phone': '0557770004', 'pin': '7391',
            'work_instant': False, 'work_parcels': True, 'work_sims': True})
        self.assertEqual(both.driver_kind, 'mixed')
        both.write({'work_sims': False})
        self.assertEqual(both.driver_kind, 'warehouse')
        both.driver_kind = 'instant'
        self.assertTrue(both.work_instant)
        self.assertFalse(both.work_parcels)

    def test_at_least_one_work_type_is_required(self):
        with self.assertRaises(ValidationError):
            self.Driver.create({
                'name': 'بلا عمل', 'phone': '0557770005', 'pin': '7391',
                'work_instant': False})

    def test_a_platform_courier_who_carries_sims(self):
        """منصّاتٌ وشرائح: تصله طلباتُ الشرائح وحدها لا طلباتُ الفروع."""
        mixed = self.Driver.create({
            'name': 'كيتا وشرائح', 'phone': '0557770006', 'pin': '7391',
            'work_instant': False, 'work_platforms': True, 'work_sims': True,
            'driver_status': 'online',
            'current_lat': 24.7101, 'current_lng': 46.6701})
        self.assertFalse(mixed._qd_is_platform())
        self.assertEqual(mixed.driver_status, 'online')
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000779', 'operator_id': self.operator.id})
        sim._qd_issue_to(mixed)
        store_order = self._order(merchant_order_id='MIX-1')
        self.assertNotIn(mixed, self.Driver.sudo().search(
            store_order._qd_driver_domain(self.Driver.browse())))
        sim_order = self._order(merchant_order_id='MIX-2',
                                origin_type='driver_stock',
                                sim_operator_id=self.operator.id)
        # الوحيدُ الذي يحمل الشريحة: إمّا أُسند إليه فوراً أو هو مرشَّح.
        self.assertTrue(
            sim_order.driver_id == mixed
            or mixed in self.Driver.sudo().search(
                sim_order._qd_driver_domain(self.Driver.browse())))
        self.assertNotEqual(store_order.driver_id, mixed)
        Request = self.env['quick.delivery.driver.request']
        self.assertIn('sim', [row['code'] for row
                              in Request._qd_app_types(mixed)])

    def test_sims_cannot_be_unticked_while_held(self):
        courier = self.Driver.create({
            'name': 'يحمل شرائح', 'phone': '0557770007', 'pin': '7391',
            'work_sims': True})
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000780', 'operator_id': self.operator.id})
        sim._qd_issue_to(courier)
        with self.assertRaises(UserError):
            courier.write({'work_sims': False})

    def test_a_sim_is_issued_only_to_a_sim_carrier(self):
        sim = self.env['quick.delivery.sim'].create({
            'serial': '8966000000000781', 'operator_id': self.operator.id})
        instant_only = self.Driver.create({
            'name': 'فوري فقط', 'phone': '0557770008', 'pin': '7391'})
        with self.assertRaises(UserError):
            sim._qd_issue_to(instant_only)

    def test_the_session_token_is_stored_as_a_digest(self):
        token = self.driver._qd_open_session('test')
        stored = self.driver.sudo().session_token_hash
        self.assertNotEqual(stored, token)
        self.assertEqual(stored, _token_digest(token))
        self.assertEqual(self.Driver._qd_driver_from_session(token),
                         self.driver)
        self.assertFalse(self.Driver._qd_driver_from_session(stored),
                         'البصمةُ المسرّبة لا تفتح جلسة')


@tagged('post_install', '-at_install')
class TestPlatformCourierApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Driver = cls.env['quick.delivery.driver']
        cls.platform = Driver.create({
            'name': 'مندوب جاهز', 'phone': '0557770101', 'pin': '8264',
            'driver_kind': 'platform'})
        cls.courier = Driver.create({
            'name': 'مندوب توصيل', 'phone': '0557770102', 'pin': '8264'})
        cls.env.cr.flush()

    def _post(self, url, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        return self.url_open(url, data=json.dumps(body or {}).encode('utf-8'),
                             headers=headers)

    def _login(self, phone):
        response = self._post(LOGIN_URL, {'phone': phone, 'pin': '8264'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_login_tells_the_app_his_kind(self):
        self.assertEqual(self._login('0557770101')['driver']['kind'],
                         'platform')
        self.assertEqual(self._login('0557770102')['driver']['kind'],
                         'instant')

    def test_he_cannot_start_a_shift_and_his_location_is_not_kept(self):
        token = self._login('0557770101')['token']
        refused = self._post(STATE_URL, {'set_status': 'online'}, token)
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(refused.json().get('code'), 'platform_courier')
        state = self._post(STATE_URL, {'lat': 24.71, 'lng': 46.67}, token)
        self.assertEqual(state.status_code, 200, state.text)
        self.assertEqual(state.json()['driver_kind'], 'platform')
        self.platform.invalidate_recordset()
        self.assertFalse(self.platform.current_lat)
        self.assertEqual(self.platform.driver_status, 'offline')

    def test_scanning_is_refused(self):
        token = self._login('0557770101')['token']
        response = self._post(SCAN_URL, {'code': 'ANY-1'}, token)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json().get('code'), 'platform_courier')

    def test_his_request_list_has_no_sim(self):
        token = self._login('0557770101')['token']
        listed = self._post(LIST_URL, {}, token).json()
        self.assertNotIn('sim', [row['code'] for row in listed['types']])
        refused = self._post(NEW_URL, {'type': 'sim', 'quantity': 3}, token)
        self.assertNotEqual(refused.status_code, 200)

    def test_the_app_receives_his_work_types(self):
        Driver = self.env['quick.delivery.driver']
        Driver.create({
            'name': 'مختلط HTTP', 'phone': '0557770103', 'pin': '8264',
            'work_instant': False, 'work_platforms': True,
            'work_sims': True})
        self.env.cr.flush()
        login = self._login('0557770103')
        self.assertEqual(login['driver']['kind'], 'mixed')
        self.assertEqual(login['driver']['work'], {
            'instant': False, 'parcels': False, 'sims': True,
            'platforms': True})
        state = self._post(STATE_URL, {'set_status': 'online',
                                       'lat': 24.71, 'lng': 46.67},
                           login['token'])
        self.assertEqual(state.status_code, 200, state.text)
        self.assertEqual(state.json()['driver_status'], 'online')
        self.assertTrue(state.json()['work']['sims'])

    def test_the_idle_poll_interval_comes_from_the_server(self):
        token = self._login('0557770102')['token']
        state = self._post(STATE_URL, {}, token).json()
        self.assertEqual(state['poll_idle_seconds'], 30)
        Param = self.env['ir.config_parameter'].sudo()
        for raw, expected in (('45', 45), ('2', 8), ('9999', 120),
                              ('كثير', 30)):
            Param.set_param('quick_delivery.driver_idle_poll_seconds', raw)
            self.env.cr.flush()
            state = self._post(STATE_URL, {}, token).json()
            self.assertEqual(state['poll_idle_seconds'], expected, raw)

    def test_an_open_app_is_woken_by_a_push(self):
        """المنتظرُ يتّصل كل نصف دقيقة: الإشعارُ يوقظ التطبيقَ المفتوح."""
        sw = self.url_open('/driver/sw.js').text
        self.assertIn("type: 'qd-push'", sw)
        script = self.url_open(
            '/quick_delivery/static/src/driver_app/app.js').text
        self.assertIn("event.data.type === 'qd-push'", script)
        self.assertIn('return !isOnline || pushActive;', script,
                      'بلا إشعارٍ يصله لا تُطال المدّة وهو في الوردية')

    def test_api_replies_are_never_cached(self):
        token = self._login('0557770102')['token']
        response = self._post(STATE_URL, {}, token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('no-store', response.headers.get('Cache-Control', ''))
        self.assertEqual(response.headers.get('X-Content-Type-Options'),
                         'nosniff')
        self.assertEqual(response.headers.get('Referrer-Policy'),
                         'no-referrer')

    def test_the_shell_cannot_be_framed(self):
        response = self.url_open('/driver')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get('X-Frame-Options'), 'DENY')
        self.assertIn("frame-ancestors 'none'",
                      response.headers.get('Content-Security-Policy', ''))
        self.assertIn('id="platformBox"', response.text)
        self.assertIn('qd-delivery-only', response.text)
