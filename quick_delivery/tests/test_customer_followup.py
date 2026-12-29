# -*- coding: utf-8 -*-
""""العميل لا يرد" عند تاجرٍ يُمهِل: محاولةٌ تُسجَّل لا إخفاقٌ يُغلق.

ما تحرسه هذه الاختبارات:

١. الطلب **لا يُغلق** عند أول "لا يرد"، ويبقى مع مندوبه - **ولا يشغله**:
   رجلٌ مشغولٌ ثلاثة أيام بطلبٍ واحد يخرج من الأسطول.
٢. المهلة تنتهي بنهاية اليوم الأخير **بتوقيت الرياض**، لا بعد 72 ساعة
   ولا بمنطقة من شغّل المجدول.
٣. الإغلاق التلقائي لا يكون إلا بعد **محاولةٍ في كل يوم**. واليوم الفائت
   يُرفع إلى المشرف ولا يُغلق الطلب على العميل.
٤. تاجرٌ بلا مهلة، أو طلبٌ قبل الاستلام: السلوك القديم كما هو.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.followup import local_date, local_midnight_utc
from .test_quick_delivery import QuickDeliveryCommon

LOGIN_URL = '/api/v1/driver/login'
STATE_URL = '/api/v1/driver/state'


@tagged('post_install', '-at_install')
class TestCustomerFollowup(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client.qd_no_answer_days = 3
        cls.Attempt = cls.env['quick.delivery.contact.attempt']
        cls.Message = cls.env['quick.delivery.message']
        cls.Push = cls.env['quick.delivery.push']
        cls.Outbox = cls.env['quick.delivery.webhook']
        cls.channel = cls.env['quick.delivery.channel'].create({
            'name': 'رسائل الاختبار', 'kind': 'taqnyat', 'sequence': 1,
            'endpoint_url': 'http://sms-provider.invalid/send',
            'api_key': 'SMS-KEY-0123456789abcdefghij',
            'sender_name': 'DELIVERY',
            'body_template': '{"to": "{phone}", "body": "{message}"}',
        })

    # ------------------------------------------------------------------
    def _on_the_way(self, ref='FU-1'):
        order = self._order(merchant_order_id=ref)
        if order.driver_id != self.driver:
            order.write({'driver_id': self.driver.id,
                         'state': 'driver_assigned'})
        order.write({'state': 'picked_up'})
        return order

    def _window(self, order, tried_days, started_days_ago=3):
        """مهلةٌ بدأت قبل أيام، بمحاولاتٍ في الأيام المذكورة وحدها."""
        now = fields.Datetime.now()
        start = now - timedelta(days=started_days_ago)
        order._qd_log_no_answer(self.driver)
        first = order.qd_contact_attempt_ids
        first.write({'at': start, 'day_no': 1})
        for day in tried_days:
            if day == 1:
                continue
            self.Attempt.create({'order_id': order.id,
                                 'driver_id': self.driver.id,
                                 'at': start + timedelta(days=day - 1),
                                 'day_no': day})
        order.write({'qd_followup_until': local_midnight_utc(
            local_date(start) + timedelta(days=3))})
        order.invalidate_recordset()
        return order

    # ------------------------------------------- المحاولة لا تُغلق
    def test_no_answer_keeps_the_order_and_frees_the_driver(self):
        order = self._on_the_way()
        self.assertEqual(self.driver.driver_status, 'busy')
        info = order._qd_log_no_answer(self.driver, lat=24.72, lng=46.68)
        self.assertEqual(order.state, 'picked_up')
        self.assertTrue(order.qd_awaiting_customer)
        self.assertEqual(order.qd_followup_days, 3)
        self.assertEqual(order.qd_contact_attempt_count, 1)
        self.assertEqual((info['day'], info['days'], info['attempts']),
                         (1, 3, 1))
        # المصيدة الأولى: لو بقي مشغولاً لخرج من الأسطول ثلاثة أيام.
        self.assertEqual(self.driver.driver_status, 'online')
        self.assertFalse(self.driver._qd_has_open_order())
        self.assertIn(order, self.driver._qd_followup_orders())

    def test_a_new_order_reaches_the_freed_driver(self):
        """الضابط العملي لتحريره: يُسنَد إليه طلبٌ جديد فعلاً."""
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        fresh = self._order(merchant_order_id='FU-NEXT')
        self.assertEqual(fresh.driver_id, self.driver)
        self.assertEqual(fresh.state, 'driver_assigned')

    def test_calling_ends_at_riyadh_midnight_after_the_last_day(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        today = local_date(fields.Datetime.now())
        self.assertEqual(order.qd_followup_until,
                         local_midnight_utc(today + timedelta(days=3)))
        # منتصف ليل الرياض هو التاسعة مساءً بتوقيت غرينتش.
        self.assertEqual(order.qd_followup_until.hour, 21)

    def test_the_days_are_fixed_at_the_first_attempt(self):
        """تغيير بطاقة التاجر بعدها لا يُطيل مهلةً جارية ولا يقصّرها."""
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        until = order.qd_followup_until
        self.client.qd_no_answer_days = 1
        order._qd_log_no_answer(self.driver)
        self.assertEqual(order.qd_followup_days, 3)
        self.assertEqual(order.qd_followup_until, until)

    # ------------------------------------------- السلوك القديم
    def test_a_merchant_without_days_is_not_deferred(self):
        self.client.qd_no_answer_days = 0
        order = self._on_the_way()
        self.assertFalse(order._qd_followup_applies())

    def test_it_does_not_apply_before_pickup(self):
        """البضاعة في الفرع: حجزُها أياماً باسم من لم يأخذها لا معنى له."""
        order = self._order(merchant_order_id='FU-BEFORE')
        self.assertEqual(order.state, 'driver_assigned')
        self.assertFalse(order._qd_followup_applies())

    def test_a_warehouse_parcel_keeps_its_return_route(self):
        """طردُ المستودع يرجع آخر اليوم، وحمولةٌ بطردٍ معلَّق لا تُقفل."""
        order = self._on_the_way()
        order.write({'is_warehouse': True})
        self.assertFalse(order._qd_followup_applies())

    def test_once_calling_ends_a_no_answer_closes(self):
        order = self._window(self._on_the_way(), tried_days=(1, 2, 3))
        self.assertFalse(order._qd_followup_applies())

    def test_another_driver_cannot_log_on_it(self):
        other = self.Driver.create({'name': 'غريب', 'phone': '0551110009',
                                    'pin': '7391', 'work_instant': True})
        order = self._on_the_way()
        with self.assertRaises(UserError):
            order._qd_log_no_answer(other)

    def test_the_days_are_bounded(self):
        with self.assertRaises(ValidationError):
            self.client.qd_no_answer_days = 8

    # ------------------------------------------- رسالة العميل
    def test_the_customer_gets_one_message_a_day(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        order._qd_log_no_answer(self.driver)
        self.assertEqual(order.qd_contact_attempt_count, 2)
        sent = self.Message.search([('order_id', '=', order.id),
                                    ('kind', '=', 'no_answer')])
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent.sequence_no, 1)
        self.assertIn(self.driver.phone, sent.body)
        self.assertIn(order._qd_followup_until_text(), sent.body)

    def test_no_message_when_the_channel_has_no_text(self):
        self.channel.no_answer_template = False
        self.env['quick.delivery.channel'].search(
            [('id', '!=', self.channel.id)]).write(
                {'no_answer_template': False})
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        self.assertFalse(self.Message.search_count(
            [('order_id', '=', order.id), ('kind', '=', 'no_answer')]))

    def test_whatsapp_needs_its_own_template_for_this_message(self):
        """قالبُ الرمز لا يحمل نصَّ "لم نصل إليك"، فلا يُستعار."""
        whatsapp = self.env['quick.delivery.channel'].create({
            'name': 'واتساب', 'kind': 'whatsapp',
            'wa_phone_uid': '123', 'wa_token': 'TOKEN',
            'wa_template_name': 'delivery_otp_ar'})
        ok, _code, error = whatsapp._qd_send('0551234567', 'نص',
                                             kind='no_answer')
        self.assertFalse(ok)
        self.assertIn('template', error)

    # ------------------------------------------- ردّ العميل
    def test_resuming_brings_it_back_to_the_delivery_screen(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        order._qd_resume_followup(self.driver)
        self.assertFalse(order.qd_awaiting_customer)
        self.assertEqual(self.driver.driver_status, 'busy')
        # المهلة باقية: إن عاد فلم يردّ، تمضي من حيث وقفت.
        self.assertTrue(order.qd_followup_until)

    def test_leaving_the_road_ends_the_wait(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        order.write({'state': 'searching_driver', 'driver_id': False})
        self.assertFalse(order.qd_awaiting_customer)

    # ------------------------------------------- المجدول
    def test_it_closes_after_a_try_on_every_day(self):
        order = self._window(self._on_the_way(), tried_days=(1, 2, 3))
        before = self.Outbox.search_count([('order_id', '=', order.id)])
        self.Order.cron_customer_followup()
        self.assertEqual(order.state, 'failed')
        self.assertEqual(order.failure_reason, 'customer_no_answer')
        self.assertIn('3 attempts', order.failure_notes)
        self.assertFalse(order.qd_awaiting_customer)
        self.assertGreater(
            self.Outbox.search_count([('order_id', '=', order.id)]), before,
            'التاجر لا يعرف أن الطلب أُغلق')

    def test_a_skipped_day_goes_to_the_supervisor_not_closed(self):
        order = self._window(self._on_the_way(), tried_days=(1, 3))
        self.Order.cron_customer_followup()
        self.assertEqual(order.state, 'picked_up')
        self.assertTrue(order.qd_followup_missed)
        # المشرف قبِل اليومَ الفائت: تُغلق في الجولة التالية.
        order.action_qd_followup_accept_gap()
        self.assertFalse(order.qd_followup_missed)
        self.Order.cron_customer_followup()
        self.assertEqual(order.state, 'failed')

    def test_a_skipped_day_is_raised_while_calling_goes_on(self):
        """لا ينتظر نهاية المهلة: يومٌ فات يُرى صباح اليوم التالي."""
        order = self._window(self._on_the_way(), tried_days=(1,),
                             started_days_ago=2)
        order.write({'qd_followup_until': fields.Datetime.now()
                     + timedelta(days=1)})
        self.Order.cron_customer_followup()
        self.assertTrue(order.qd_followup_missed)
        self.assertTrue(order.qd_awaiting_customer)

    def test_nothing_closes_before_calling_ends(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        self.Order.cron_customer_followup()
        self.assertEqual(order.state, 'picked_up')
        self.assertFalse(order.qd_followup_missed)

    def test_the_driver_is_reminded_once_a_morning(self):
        order = self._window(self._on_the_way(), tried_days=(1,),
                             started_days_ago=1)
        order.write({'qd_followup_until': fields.Datetime.now()
                     + timedelta(days=2)})
        today = local_date(fields.Datetime.now())
        early = local_midnight_utc(today) + timedelta(hours=8)
        late = local_midnight_utc(today) + timedelta(hours=10)
        domain = [('driver_id', '=', self.driver.id),
                  ('kind', '=', 'followup')]
        self.Order.cron_customer_followup(now=early)
        self.assertFalse(self.Push.search_count(domain), 'أيقظه قبل التاسعة')
        self.Order.cron_customer_followup(now=late)
        self.assertEqual(self.Push.search_count(domain), 1)
        self.Order.cron_customer_followup(now=late + timedelta(hours=1))
        self.assertEqual(self.Push.search_count(domain), 1,
                         'التذكير يتكرّر كل نصف ساعة')

    def test_the_supervisor_can_close_it_now(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        order.action_qd_followup_fail()
        self.assertEqual(order.state, 'failed')
        self.assertEqual(order.failure_reason, 'customer_no_answer')

    # ------------------------------------------- الأرقام والعميل
    def test_a_waiting_order_is_not_counted_late(self):
        order = self._on_the_way()
        self.env.cr.execute(
            "UPDATE quick_delivery_order SET sla_deadline = "
            "now() at time zone 'utc' - interval '1 hour' WHERE id = %s",
            (order.id,))
        order.invalidate_recordset()
        self.client.invalidate_recordset()
        self.assertEqual(self.client.qd_late_orders, 1)
        order._qd_log_no_answer(self.driver)
        self.client.invalidate_recordset()
        self.assertEqual(self.client.qd_late_orders, 0)
        home = self.env['quick.delivery.home'].get_home()
        card = [row for row in home['merchants']
                if row['id'] == self.client.id]
        self.assertEqual(card[0]['late_count'], 0)

    def test_the_tracking_page_stops_the_clock(self):
        order = self._on_the_way()
        order._qd_log_no_answer(self.driver)
        data = order._public_tracking_data()
        self.assertTrue(data['awaiting_customer'])
        self.assertEqual(data['remaining_seconds'], 0)


@tagged('post_install', '-at_install')
class TestFollowupDriverApi(HttpCase):
    """المسار الحقيقي من جوال المندوب: "تعذّر - لا يرد" ثم القائمة ثم
    "ردّ العميل"."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Driver = cls.env['quick.delivery.driver']
        Driver.sudo().with_context(active_test=False).search(
            []).write({'driver_status': 'offline'})
        cls.merchant = cls.env['res.partner'].create({
            'name': 'تاجر الشرائح', 'is_qcommerce_client': True,
            'api_key': 'HTTPKEY-FU-0123456789abcdefghij',
            'qd_no_answer_days': 3})
        cls.plain = cls.env['res.partner'].create({
            'name': 'تاجر بلا مهلة', 'is_qcommerce_client': True,
            'api_key': 'HTTPKEY-FP-0123456789abcdefghij'})
        cls.driver = Driver.create({
            'name': 'مندوب المتابعة', 'phone': '0553330091', 'pin': '8264',
            'driver_status': 'online', 'work_instant': True,
            'current_lat': 24.7136, 'current_lng': 46.6753})
        cls.env.cr.flush()

    def _post(self, url, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        return self.url_open(url, data=json.dumps(body or {}).encode('utf-8'),
                             headers=headers)

    def _token(self):
        response = self._post(LOGIN_URL, {'phone': '0553330091',
                                          'pin': '8264'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def _on_the_way(self, client, ref):
        order = self.env['quick.delivery.order'].create({
            'client_id': client.id, 'merchant_order_id': ref,
            'store_name': 'فرع', 'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68,
            'driver_id': self.driver.id, 'state': 'driver_assigned'})
        order.write({'state': 'picked_up'})
        self.env.cr.flush()
        return order

    def _no_answer(self, order, token):
        return self._post('/api/v1/driver/order/%d/status' % order.id,
                          {'state': 'failed',
                           'failure_reason': 'customer_no_answer'}, token)

    def test_the_whole_round_from_the_phone(self):
        token = self._token()
        order = self._on_the_way(self.merchant, 'FU-HTTP-1')
        state = self._post(STATE_URL, {}, token).json()
        self.assertEqual(state['order']['followup_days'], 3)

        response = self._no_answer(order, token)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['state'], 'picked_up')
        self.assertEqual(body['followup']['day'], 1)

        state = self._post(STATE_URL, {}, token).json()
        self.assertFalse(state['has_order'],
                         'الطلب المنتظر صار "الطلب" على الشاشة أياماً')
        self.assertEqual([row['id'] for row in state['followups']],
                         [order.id])
        self.assertEqual(state['driver_status'], 'online')

        resumed = self._post('/api/v1/driver/order/%d/resume' % order.id,
                             {}, token)
        self.assertEqual(resumed.status_code, 200, resumed.text)
        data = resumed.json()
        self.assertTrue(data['has_order'])
        self.assertEqual(data['order']['id'], order.id)
        self.assertEqual(data['followups'], [])

    def test_resuming_an_order_that_is_not_waiting_is_refused(self):
        token = self._token()
        order = self._on_the_way(self.merchant, 'FU-HTTP-2')
        response = self._post('/api/v1/driver/order/%d/resume' % order.id,
                              {}, token)
        self.assertEqual(response.status_code, 409, response.text)

    def test_a_merchant_without_days_still_fails_at_once(self):
        token = self._token()
        order = self._on_the_way(self.plain, 'FU-HTTP-3')
        response = self._no_answer(order, token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['state'], 'failed')
        self.assertIsNone(response.json()['followup'])
