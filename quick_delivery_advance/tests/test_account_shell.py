# -*- coding: utf-8 -*-
"""السلفةُ وكشفُ الحساب داخل «طلباتي».

كانت للسلفة شاشةٌ مستقلّة خلف زرّ ﷼ في الشريط العلويّ، فصار للطلب
الواحد بابان. الآن تُعرض في «طلباتي» بجانب طلباته الأخرى، والشاشةُ
القديمة أُزيلت. وكشفُ الحساب يُصدَر من كشف الموظف الرسميّ بضغطة.
"""
import base64
import json

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

from .test_driver_account import DriverAccountCommon


@tagged('post_install', '-at_install')
class TestAdvanceInRequests(DriverAccountCommon):

    def setUp(self):
        super().setUp()
        self.Request = self.env['quick.delivery.driver.request']

    def test_the_advance_is_announced_with_its_existing_routes(self):
        types = self.Request._qd_app_types(self.driver)
        advance = [item for item in types if item['code'] == 'advance']
        self.assertEqual(len(advance), 1)
        self.assertEqual(advance[0]['options_url'], '/api/v1/driver/account')
        self.assertEqual(advance[0]['submit_url'],
                         '/api/v1/driver/advance/request')
        self.assertNotIn('letter', [item['code'] for item in types],
                         'خطاب التعريف حُذف بطلب صاحب النظام')

    def test_advances_sit_in_the_same_list_as_the_other_requests(self):
        advance = self.driver._qd_request_advance(
            amount=750, reason_id=self.reason.id,
            method='stc_pay', detail='0551110099')
        items = self.Request._qd_app_items(self.driver)
        mine = [item for item in items if item['id'] == 'adv-%s' % advance.id]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]['type'], 'advance')
        self.assertEqual(mine[0]['state'], 'new')
        self.assertIn('750', mine[0]['summary'])
        self.assertFalse(mine[0]['can_cancel'])

    def test_a_rejected_advance_still_shows_with_its_reason(self):
        """المرفوضة تُؤرشَف في السداد البنكي، ولولا active_test لاختفت
        من قائمته فظنّ أنها ما زالت تنتظر."""
        advance = self.driver._qd_request_advance(
            amount=400, reason_id=self.reason.id,
            method='stc_pay', detail='0551110099')
        # بمسار الرفض الرسميّ: السداد البنكي يمنع تغيير الحالة بالكتابة.
        self.env.user.group_ids |= self.env.ref(
            'bank_settlement.group_bank_settlement_manager')
        advance.action_reject('لديك سلفة لم تُسدَّد')
        items = self.Request._qd_app_items(self.driver)
        mine = [item for item in items if item['id'] == 'adv-%s' % advance.id]
        self.assertEqual(mine[0]['state'], 'rejected')
        self.assertEqual(mine[0]['response'], 'لديك سلفة لم تُسدَّد')

    def test_a_driver_without_an_employee_lists_no_advances(self):
        self.assertFalse([item for item in self.Request._qd_app_items(self.loose)
                          if item['type'] == 'advance'])


@tagged('post_install', '-at_install')
class TestStatementIssue(DriverAccountCommon):
    """الموافقةُ هي الإصدار: من كشف الموظف الرسميّ، لا كشفاً ثانياً."""

    def _statement(self, driver):
        today = fields.Date.context_today(self.env['res.users'])
        return self.env['quick.delivery.driver.request']._qd_create_from_app(
            driver, {'type': 'statement', 'period_from': str(today.replace(day=1)),
                     'period_to': str(today)})

    def test_approving_issues_the_official_statement(self):
        request = self._statement(self.driver)
        request.action_qd_issue_statement()
        self.assertEqual(request.state, 'done')
        self.assertTrue(request.response_file, 'الكشف أُرفق')
        self.assertTrue(base64.b64decode(request.response_file))
        self.assertTrue(request.response_filename.endswith('.pdf'))
        self.assertIn(str(request.period_from), request.response_note)
        payload = request._qd_payload()
        self.assertTrue(payload['has_file'])

    def test_no_employee_record_no_statement(self):
        request = self._statement(self.loose)
        with self.assertRaises(UserError):
            request.action_qd_issue_statement()
        self.assertEqual(request.state, 'new')

    def test_a_closed_request_is_not_issued_twice(self):
        request = self._statement(self.driver)
        request.action_qd_issue_statement()
        with self.assertRaises(UserError):
            request.action_qd_issue_statement()


@tagged('post_install', '-at_install')
class TestOldAccountScreenIsGone(HttpCase):

    def test_the_page_no_longer_loads_the_separate_account_screen(self):
        page = self.url_open('/driver').text
        self.assertNotIn('quick_delivery_advance/static/src/account.js', page,
                         'بابان لطلبٍ واحد: السلفة في «طلباتي» وحدها')
        self.assertEqual(
            self.url_open('/quick_delivery_advance/static/src/account.js')
            .status_code, 404)

    def test_the_requests_api_announces_the_advance(self):
        employee = self.env['hr.employee'].create({'name': 'مندوب الطلبات'})
        self.env['quick.delivery.driver'].create({
            'name': 'مندوب الطلبات', 'phone': '0551110201', 'pin': '8264',
            'employee_id': employee.id})
        self.env.cr.flush()
        login = self.url_open('/api/v1/driver/login', data=json.dumps(
            {'phone': '0551110201', 'pin': '8264'}).encode(),
            headers={'Content-Type': 'application/json'})
        token = login.json()['token']
        listed = self.url_open('/api/v1/driver/requests', data=b'{}', headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer %s' % token}).json()
        self.assertIn('advance', [item['code'] for item in listed['types']])
