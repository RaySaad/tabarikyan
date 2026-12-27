# -*- coding: utf-8 -*-
"""«طلباتي»: طلبات المندوب من تطبيقه وردُّ الإدارة عليها.

ثلاث طبقات: النموذج (الفحوص والانتقالات)، والـAPI عبر HTTP حقيقي
(الجلسة والملكية ورموز الحالة)، والهيكل (ما يُخدَم فعلاً على جوّاله).
"""
import base64
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger

LOGIN_URL = '/api/v1/driver/login'
LIST_URL = '/api/v1/driver/requests'
NEW_URL = '/api/v1/driver/requests/new'
PDF = b'%PDF-1.4 statement for the driver'


@tagged('post_install', '-at_install')
class TestDriverRequestModel(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Request = cls.env['quick.delivery.driver.request']
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب الطلبات', 'phone': '0554440001', 'pin': '7391'})

    def _new(self, **data):
        return self.Request._qd_create_from_app(self.driver, data)

    # ------------------------------------------------------- الإنشاء
    def test_each_type_is_created_with_its_own_fields(self):
        today = fields.Date.context_today(self.Request)
        statement = self._new(type='statement',
                              period_from=str(today - timedelta(days=30)),
                              period_to=str(today))
        self.assertTrue(statement.name.startswith('REQ-'))
        self.assertEqual(statement.state, 'new')
        letter = self._new(type='letter', letter_addressee='مصرف الراجحي',
                           letter_purpose='bank', letter_language='en')
        self.assertEqual(letter.letter_language, 'en')
        supplies = self._new(type='supplies', supply_item='thermal_bag',
                             quantity=2)
        self.assertEqual(supplies.quantity, 2)
        sim = self._new(type='sim', quantity=10)
        self.assertEqual(sim.quantity, 10)
        update = self._new(type='data_update', update_field='iban',
                           new_value='sa03 8000 0000 6080 1016 7519')
        self.assertEqual(update.new_value, 'SA0380000000608010167519',
                         'الآيبان يُحفظ بلا مسافات وبحروفٍ كبيرة')
        complaint = self._new(type='complaint', complaint_kind='suggestion',
                              description='أقترح نقطة استلام عند البوابة')
        self.assertEqual(complaint.complaint_kind, 'suggestion')

    def test_an_unknown_type_is_refused(self):
        """المسار عامّ: نوعٌ لا نعرفه لا يصير سجلاً."""
        with self.assertRaises(UserError):
            self._new(type='salary_raise')

    def test_a_bad_iban_or_phone_is_refused(self):
        with self.assertRaises(UserError):
            self._new(type='data_update', update_field='iban',
                      new_value='SA12')
        with self.assertRaises(UserError):
            self._new(type='data_update', update_field='phone',
                      new_value='0123')
        ok = self._new(type='data_update', update_field='phone',
                       new_value='055 123 4567')
        self.assertEqual(ok.new_value, '0551234567')

    def test_quantities_stay_within_bounds(self):
        for bad in (0, -1, 6, 'كثير'):
            with self.assertRaises(UserError, msg=repr(bad)):
                self._new(type='supplies', supply_item='uniform',
                          quantity=bad)
        with self.assertRaises(UserError):
            self._new(type='sim', quantity=51)

    def test_statement_period_is_checked(self):
        today = fields.Date.context_today(self.Request)
        for start, end in (
            (today, today - timedelta(days=1)),          # مقلوبة
            (today, today + timedelta(days=1)),          # في المستقبل
            (today - timedelta(days=400), today),        # أكثر من سنة
            (None, today),                               # ناقصة
        ):
            with self.assertRaises(UserError, msg='%s → %s' % (start, end)):
                self._new(type='statement',
                          period_from=str(start) if start else '',
                          period_to=str(end))

    def test_letter_and_complaint_need_their_text(self):
        with self.assertRaises(UserError):
            self._new(type='letter', letter_addressee='  ',
                      letter_purpose='bank')
        with self.assertRaises(UserError):
            self._new(type='complaint', complaint_kind='complaint',
                      description='سيء')
        with self.assertRaises(UserError):
            self._new(type='supplies', supply_item='other', quantity=1)

    def test_open_requests_of_one_type_are_capped(self):
        """حلقةٌ معطوبة أو ضغطٌ متكرّر لا يملأ صندوق الموظّف."""
        for _i in range(3):
            self._new(type='sim', quantity=1)
        with self.assertRaises(UserError):
            self._new(type='sim', quantity=1)
        # نوعٌ آخر لا يتأثّر
        self._new(type='supplies', supply_item='helmet', quantity=1)

    # ------------------------------------------------------- الإدارة
    def test_a_statement_cannot_be_closed_without_its_file(self):
        today = fields.Date.context_today(self.Request)
        req = self._new(type='statement', period_from=str(today),
                        period_to=str(today))
        with self.assertRaises(UserError):
            req.action_done()
        req.write({'response_file': base64.b64encode(PDF),
                   'response_filename': 'statement.pdf'})
        req.action_done()
        self.assertEqual(req.state, 'done')
        self.assertTrue(req.responded_at)
        self.assertTrue(req._qd_payload()['has_file'])

    def test_supplies_close_without_a_file(self):
        req = self._new(type='supplies', supply_item='helmet', quantity=1)
        req.action_start()
        self.assertEqual(req.state, 'in_progress')
        req.action_done()
        self.assertEqual(req.state, 'done')

    def test_a_rejection_needs_a_reason_the_driver_can_read(self):
        req = self._new(type='sim', quantity=2)
        with self.assertRaises(UserError):
            req.action_reject()
        req.response_note = 'صُرفت لك شرائح هذا الأسبوع'
        req.action_reject()
        self.assertEqual(req.state, 'rejected')
        self.assertEqual(req._qd_payload()['response'],
                         'صُرفت لك شرائح هذا الأسبوع')

    def test_every_reply_notifies_the_drivers_phone(self):
        """لا ينتظر حتى يفتح التطبيق ليعرف أن طلبه أُجيب."""
        Push = self.env['quick.delivery.push']
        req = self._new(type='supplies', supply_item='uniform', quantity=1)
        before = Push.search_count([('driver_id', '=', self.driver.id)])
        req.action_start()
        req.action_done()
        pushes = Push.search([('driver_id', '=', self.driver.id)],
                             order='id desc')
        self.assertEqual(len(pushes) - before, 2)
        self.assertEqual(set(pushes[:2].mapped('kind')), {'request'})
        self.assertEqual(pushes[0].url, '/driver#requests')
        self.assertEqual(pushes[0]._payload()['tag'],
                         'qd-request-%s' % pushes[0].id,
                         'وسمٌ لكلّ ردّ: الوسمُ المشترك يستبدل الإشعار السابق')

    def test_a_closed_request_is_not_reopened(self):
        req = self._new(type='sim', quantity=1)
        req.action_done()
        for action in (req.action_done, req.action_reject, req.action_start):
            with self.assertRaises(UserError):
                action()

    def test_the_driver_cancels_only_what_nobody_picked_up(self):
        req = self._new(type='sim', quantity=1)
        req._qd_cancel_by_driver()
        self.assertEqual(req.state, 'cancelled')
        started = self._new(type='sim', quantity=1)
        started.action_start()
        with self.assertRaises(UserError):
            started._qd_cancel_by_driver()

    def test_the_payload_shows_no_internal_detail(self):
        """الردُّ المكتوب له وحده - لا اسمُ الموظّف ولا سجلّ الإدارة."""
        req = self._new(type='sim', quantity=1)
        req.action_done()
        payload = req._qd_payload()
        self.assertNotIn('responded_by', payload)
        self.assertNotIn(self.env.user.name, json.dumps(payload,
                                                        ensure_ascii=False))

    def test_the_driver_card_counts_open_requests(self):
        self._new(type='sim', quantity=1)
        done = self._new(type='supplies', supply_item='helmet', quantity=1)
        done.action_done()
        self.driver.invalidate_recordset(['open_request_count'])
        self.assertEqual(self.driver.open_request_count, 1)
        action = self.driver.action_qd_open_requests()
        self.assertEqual(action['domain'], [('driver_id', '=', self.driver.id)])


@tagged('post_install', '-at_install')
class TestDriverRequestApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Driver = cls.env['quick.delivery.driver']
        cls.driver = Driver.create({
            'name': 'مندوب طلبات HTTP', 'phone': '0554440101', 'pin': '8264'})
        cls.other = Driver.create({
            'name': 'مندوب آخر', 'phone': '0554440102', 'pin': '8264'})
        cls.env.cr.flush()

    def _post(self, url, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        return self.url_open(url, data=json.dumps(body or {}).encode('utf-8'),
                             headers=headers)

    def _token(self, phone='0554440101'):
        response = self._post(LOGIN_URL, {'phone': phone, 'pin': '8264'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['token']

    def test_without_a_session_nothing_is_returned(self):
        response = self._post(LIST_URL, {})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json().get('code'), 'session_expired')

    def test_a_request_filed_in_the_app_appears_in_the_list(self):
        token = self._token()
        response = self._post(NEW_URL, {'type': 'supplies',
                                        'supply_item': 'thermal_bag',
                                        'quantity': 2, 'lang': 'en'}, token)
        self.assertEqual(response.status_code, 200, response.text)
        created = response.json()['request']
        self.assertEqual(created['state'], 'new')
        self.assertTrue(created['can_cancel'])
        listed = self._post(LIST_URL, {}, token).json()
        self.assertIn('supplies', listed['types'])
        self.assertEqual([req['id'] for req in listed['requests']],
                         [created['id']])

    def test_a_refusal_reaches_the_app_as_a_readable_400(self):
        token = self._token()
        response = self._post(NEW_URL, {'type': 'data_update',
                                        'update_field': 'iban',
                                        'new_value': 'SA1', 'lang': 'en'},
                              token)
        self.assertEqual(response.status_code, 400)
        self.assertIn('IBAN', response.json()['error'])

    def test_another_driver_cannot_touch_the_request(self):
        """تغييرُ رقمٍ في العنوان لا يفتح طلبَ مندوبٍ آخر ولا ملفَّه."""
        mine = self._post(NEW_URL, {'type': 'sim', 'quantity': 1},
                          self._token()).json()['request']
        intruder = self._token('0554440102')
        for suffix in ('cancel', 'file'):
            response = self._post('%s/%s/%s' % (LIST_URL, mine['id'], suffix),
                                  {}, intruder)
            self.assertEqual(response.status_code, 403, suffix)
        self.assertEqual(
            self.env['quick.delivery.driver.request'].browse(mine['id']).state,
            'new')

    def test_the_file_is_served_only_once_the_request_is_done(self):
        token = self._token()
        today = fields.Date.today()
        created = self._post(NEW_URL, {
            'type': 'statement', 'period_from': str(today),
            'period_to': str(today)}, token).json()['request']
        url = '%s/%s/file' % (LIST_URL, created['id'])
        with mute_logger('odoo.http'):
            self.assertEqual(self._post(url, {}, token).status_code, 404)
        record = self.env['quick.delivery.driver.request'].browse(created['id'])
        record.write({'response_file': base64.b64encode(PDF),
                      'response_filename': 'كشف ديسمبر.pdf'})
        record.action_done()
        self.env.cr.flush()
        response = self._post(url, {}, token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, PDF)
        self.assertIn('no-store', response.headers.get('Cache-Control', ''))
        disposition = response.headers['Content-Disposition']
        self.assertIn('filename="%s.pdf"' % record.name, disposition,
                      'اسمٌ عربيٌّ خالص يُستبدل برقم الطلب ويبقى الامتداد')
        self.assertIn("filename*=UTF-8''", disposition,
                      'والاسمُ العربيُّ الأصليّ يُرسل لمن يقرؤه')

    def test_the_driver_cancels_from_the_app(self):
        token = self._token()
        created = self._post(NEW_URL, {'type': 'sim', 'quantity': 3},
                             token).json()['request']
        response = self._post('%s/%s/cancel' % (LIST_URL, created['id']), {},
                              token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['request']['state'], 'cancelled')


@tagged('post_install', '-at_install')
class TestDriverRequestShell(HttpCase):
    """ما لا يُرى في اختبار بايثون: الشريطُ والشاشةُ والملفّان على جوّاله."""

    def test_the_tab_bar_and_the_requests_pane_are_on_the_page(self):
        page = self.url_open('/driver').text
        for element in ('id="tabBar"', 'id="tabHome"', 'id="tabRequests"',
                        'driver_app/requests.js', 'driver_app/requests.css'):
            self.assertIn(element, page, element)
        self.assertLess(page.index('id="tabRequests"'),
                        page.index('driver_app/requests.js'),
                        'الشاشة قبل السكربت: يُسجَّل التبويب لحظةَ تحميله')

    def test_the_tab_registry_is_shared_by_the_scripts(self):
        app = self.url_open('/quick_delivery/static/src/driver_app/app.js').text
        # typeof لا "||": ترتيبُ الرئيسية صفر، و"0 || 50" قلب الشريط
        # فصارت «طلباتي» قبلها.
        for symbol in ('window.qdTabs', 'window.qdApp', 'function showTab',
                       "showTab('home')", "typeof spec.order === 'number'"):
            self.assertIn(symbol, app, symbol)
        requests = self.url_open(
            '/quick_delivery/static/src/driver_app/requests.js').text
        for symbol in ('qdTabs.register', '/api/v1/driver/requests',
                       'qd_driver_requests_seen'):
            self.assertIn(symbol, requests, symbol)

    def test_user_text_never_goes_through_innerhtml(self):
        """ردُّ الإدارة ووصفُ المندوب نصٌّ حرّ: لا يُفسَّر وسوماً."""
        script = self.url_open(
            '/quick_delivery/static/src/driver_app/requests.js').text
        code = [line for line in script.splitlines()
                if 'innerHTML' in line
                and not line.strip().startswith(('//', '*', '/*'))]
        self.assertEqual(len(code), 1, 'innerHTML خارج رسم الأيقونات: %s'
                         % code)
        start = script.index('span.innerHTML')
        self.assertIn('ICON[name]', script[start:start + 300],
                      'الموضع الوحيد يرسم أيقونةً ثابتة لا نصّاً وارداً')
