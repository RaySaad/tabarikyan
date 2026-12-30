# -*- coding: utf-8 -*-
import re

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

ORDER_BASE = {
    'store_name': 'فرع العليا', 'store_lat': 24.71, 'store_lng': 46.67,
    'customer_name': 'عميل اللوحة', 'customer_phone': '0551112222',
    'customer_lat': 24.72, 'customer_lng': 46.68,
}


@tagged('post_install', '-at_install')
class TestMerchantPortal(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['quick.delivery.driver'].sudo().with_context(
            active_test=False).search([]).write({'driver_status': 'offline'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب اللوحة', 'phone': '0557770001', 'pin': '5182',
            'driver_status': 'offline'})
        Partner = cls.env['res.partner']
        cls.merchant = Partner.create({
            'name': 'تاجر اللوحة', 'is_qcommerce_client': True,
            'delivery_fee_per_order': 12.0})
        cls.other_merchant = Partner.create({
            'name': 'تاجر آخر', 'is_qcommerce_client': True})
        Order = cls.env['quick.delivery.order']
        cls.open_order = Order.create(dict(
            ORDER_BASE, client_id=cls.merchant.id, merchant_order_id='MP-OPEN',
            driver_id=cls.driver.id, state='driver_assigned'))
        cls.delivered = Order.create(dict(
            ORDER_BASE, client_id=cls.merchant.id, merchant_order_id='MP-DONE',
            store_name='فرع النخيل', customer_name='سارة',
            customer_phone='0559990000', driver_id=cls.driver.id,
            state='delivered', delivered_at=fields.Datetime.now(),
            payment_method='COD', cod_amount=150.0))
        cls.foreign = Order.create(dict(
            ORDER_BASE, client_id=cls.other_merchant.id,
            merchant_order_id='MP-FOREIGN', driver_id=cls.driver.id,
            state='driver_assigned'))

        cls.portal_user = new_test_user(
            cls.env, login='mp_merchant', groups='base.group_portal',
            name='موظف التاجر')
        cls.portal_user.partner_id.parent_id = cls.merchant
        cls.stranger = new_test_user(
            cls.env, login='mp_stranger', groups='base.group_portal')
        cls.manager = new_test_user(
            cls.env, login='mp_manager',
            groups='base.group_user,quick_delivery.group_qd_manager')
        cls.env.cr.flush()

    def _json(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json()

    # ------------------------------------------------------ سجل الحالات
    def test_every_state_change_is_logged(self):
        order = self.open_order
        self.assertEqual(order.qd_event_ids.mapped('state'), ['driver_assigned'])
        order.write({'state': 'arrived_at_store'})
        order.write({'state': 'picked_up'})
        self.assertEqual(order.qd_event_ids.mapped('state'),
                         ['driver_assigned', 'arrived_at_store', 'picked_up'])
        order.write({'bags_count': 4})
        self.assertEqual(len(order.qd_event_ids), 3,
                         'كتابةٌ لا تمسّ الحالة لا تُكتب في السجلّ')

    def test_an_order_older_than_the_log_starts_from_its_creation(self):
        order = self.open_order
        order.qd_event_ids.unlink()
        order.write({'state': 'arrived_at_store'})
        events = order.qd_event_ids
        self.assertEqual(events.mapped('state'),
                         ['driver_assigned', 'arrived_at_store'])
        self.assertEqual(events[0].at, order.create_date)

    # ----------------------------------------------------------- الصفحة
    def test_the_merchant_sees_the_page(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        response = self.url_open('/merchant')
        self.assertEqual(response.status_code, 200)
        self.assertIn('تاجر اللوحة', response.text)
        self.assertEqual(response.headers.get('X-Frame-Options'), 'DENY')

    def test_a_portal_user_without_a_merchant_is_refused(self):
        self.authenticate('mp_stranger', 'mp_stranger')
        self.assertEqual(self.url_open('/merchant').status_code, 403)
        self.assertEqual(
            self.url_open('/merchant/api/summary').status_code, 403)
        self.assertEqual(
            self.url_open('/merchant/api/orders').status_code, 403)

    def test_anonymous_visitors_are_sent_to_login(self):
        response = self.url_open('/merchant/api/orders',
                                 allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertIn('/web/login', response.headers.get('Location', ''))

    def test_login_lands_the_merchant_on_the_dashboard(self):
        page = self.url_open('/web/login').text
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        response = self.url_open('/web/login', data={
            'login': 'mp_merchant', 'password': 'mp_merchant',
            'csrf_token': csrf}, allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertTrue(response.headers['Location'].endswith('/merchant'),
                        response.headers['Location'])

    def test_a_redirect_he_asked_for_is_kept(self):
        page = self.url_open('/web/login').text
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        response = self.url_open('/web/login', data={
            'login': 'mp_merchant', 'password': 'mp_merchant',
            'csrf_token': csrf, 'redirect': '/my'}, allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertTrue(response.headers['Location'].endswith('/my'),
                        response.headers['Location'])

    # ----------------------------------------------------------- الأرقام
    def test_the_summary_counts_only_his_orders(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/summary?period=today')
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['counts']['delivered'], 1)
        self.assertEqual(data['active_now'], 1)
        self.assertEqual(data['cod_collected'], 150.0)
        self.assertEqual(data['cod_with_drivers'], 150.0)
        self.assertEqual(data['cod_received'], 0.0)
        self.assertAlmostEqual(data['fees'], self.delivered.delivery_fee)
        self.assertEqual(data['branches'], sorted(['فرع العليا', 'فرع النخيل']))

    def test_settled_cash_moves_to_received(self):
        self.delivered.is_cod_settled = True
        self.env.cr.flush()
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/summary?period=today')
        self.assertEqual(data['cod_received'], 150.0)
        self.assertEqual(data['cod_with_drivers'], 0.0)

    def test_yesterday_is_empty(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/summary?period=yesterday')
        self.assertEqual(data['total'], 0)

    # ----------------------------------------------------------- الطلبات
    def test_the_list_holds_only_his_orders(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/orders?period=today')
        refs = {row['order_id'] for row in data['orders']}
        self.assertEqual(refs, {'MP-OPEN', 'MP-DONE'})
        row = next(r for r in data['orders'] if r['order_id'] == 'MP-DONE')
        self.assertEqual(row['phone'], '0559990000',
                         'العميل عميلُ التاجر: جواله كاملاً')
        self.assertNotIn('driver_commission', row)
        self.assertNotIn('net_revenue', row)

    def test_filters_narrow_the_list(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        base = '/merchant/api/orders?period=today'
        self.assertEqual(
            [r['order_id'] for r in self._json(base + '&state=active')['orders']],
            ['MP-OPEN'])
        self.assertEqual(
            [r['order_id'] for r in self._json(base + '&q=0559990000')['orders']],
            ['MP-DONE'])
        branch = self._json(base + '&branch=%D9%81%D8%B1%D8%B9%20%D8%A7%D9%84%D9%86%D8%AE%D9%8A%D9%84')
        self.assertEqual([r['order_id'] for r in branch['orders']], ['MP-DONE'])

    def test_another_merchants_order_is_not_found(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        self.assertEqual(self.url_open(
            '/merchant/api/order/%d' % self.foreign.id).status_code, 404)
        self.assertEqual(self.url_open(
            '/merchant/order/%d/photo' % self.foreign.id).status_code, 404)

    def test_the_detail_shows_the_timeline(self):
        self.open_order.write({'state': 'arrived_at_store'})
        self.env.cr.flush()
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/order/%d' % self.open_order.id)
        self.assertEqual([e['state'] for e in data['events']],
                         ['driver_assigned', 'arrived_at_store'])
        self.assertTrue(data['tracking_url'])
        self.assertEqual(data['driver_phone'], '0557770001')

    def test_a_portal_user_cannot_preview_another_merchant(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        data = self._json('/merchant/api/orders?period=today&merchant_id=%d'
                          % self.other_merchant.id)
        self.assertNotIn('MP-FOREIGN',
                         {row['order_id'] for row in data['orders']})

    def test_a_manager_can_preview_a_merchant(self):
        self.authenticate('mp_manager', 'mp_manager')
        data = self._json('/merchant/api/orders?period=today&merchant_id=%d'
                          % self.other_merchant.id)
        self.assertEqual([r['order_id'] for r in data['orders']],
                         ['MP-FOREIGN'])

    def test_the_portal_user_cannot_read_orders_through_the_orm(self):
        """الحارس في الباب لا في النموذج: لا قراءة مباشرة لمستخدم البوابة."""
        Order = self.env['quick.delivery.order'].with_user(self.portal_user)
        self.assertFalse(Order.has_access('read'))

    # ----------------------------------------------------------- التصدير
    def test_the_export_is_an_excel_file_of_his_orders(self):
        self.authenticate('mp_merchant', 'mp_merchant')
        response = self.url_open('/merchant/export.xlsx?period=today&lang=en')
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response.headers['Content-Type'])
        self.assertTrue(response.content.startswith(b'PK'))

    # ------------------------------------------------------------ الدعوة
    def test_the_invite_button_opens_the_portal_wizard(self):
        action = self.merchant.action_qd_portal_invite()
        self.assertEqual(action['res_model'], 'portal.wizard')
        wizard = self.env['portal.wizard'].browse(action['res_id'])
        self.assertIn(self.merchant, wizard.partner_ids)
        self.assertEqual(self.merchant.qd_portal_user_count, 1)

    # ------------------------------------------------ العميل لا يرد
    def _waiting_order(self):
        self.merchant.qd_no_answer_days = 3
        order = self.env['quick.delivery.order'].create(dict(
            ORDER_BASE, client_id=self.merchant.id,
            merchant_order_id='MP-WAIT', driver_id=self.driver.id,
            state='driver_assigned'))
        order.write({'state': 'picked_up'})
        order._qd_log_no_answer(self.driver)
        self.env.cr.execute(
            "UPDATE quick_delivery_order SET sla_deadline = "
            "now() at time zone 'utc' - interval '1 hour' WHERE id = %s",
            (order.id,))
        self.env.cr.flush()
        return order

    def test_a_waiting_order_shows_its_day_and_is_not_late(self):
        order = self._waiting_order()
        self.authenticate('mp_merchant', 'mp_merchant')
        rows = {row['order_id']: row for row in self._json(
            '/merchant/api/orders?period=today')['orders']}
        row = rows['MP-WAIT']
        self.assertTrue(row['awaiting'])
        self.assertEqual((row['followup_day'], row['followup_days']), (1, 3))
        self.assertFalse(row['late'], 'عميلٌ لم يردّ يُعدّ تأخيراً علينا')
        summary = self._json('/merchant/api/summary?period=today')
        self.assertEqual(summary['awaiting_now'], 1)
        self.assertEqual(summary['late_now'], 0)
        only = self._json('/merchant/api/orders?period=today&state=awaiting')
        self.assertEqual([r['order_id'] for r in only['orders']],
                         ['MP-WAIT'])
        detail = self._json('/merchant/api/order/%d' % order.id)
        self.assertEqual(len(detail['contact_attempts']), 1)
        self.assertTrue(detail['followup_last_day'])
