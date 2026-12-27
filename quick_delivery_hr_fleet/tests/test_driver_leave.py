# -*- coding: utf-8 -*-
"""الإجازة من رصيد المندوب، وأداؤه في الصفحة الأولى.

أخطرُ ما هنا رصيدٌ يُعطى خطأً: رصيدٌ يُضخَّم من تاريخ التعيين، أو
رصيدٌ يُصفَّر أولَ كلّ سنة لأن خطّة الاستحقاق بلا ترحيل.
"""
import json
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged


PLAN_21 = 'quick_delivery_hr_fleet.accrual_plan_driver_21'
PLAN_30 = 'quick_delivery_hr_fleet.accrual_plan_driver_30'
LEAVE_TYPE = 'quick_delivery_hr_fleet.leave_type_driver_annual'


def next_monday(today):
    return today + timedelta(days=7 - today.weekday())


@tagged('post_install', '-at_install')
class TestDriverLeave(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = cls.env['hr.employee'].create({'name': 'سعد المندوب'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'سعد', 'phone': '0556660011', 'pin': '7391',
            'employee_id': cls.employee.id})
        cls.loose = cls.env['quick.delivery.driver'].create({
            'name': 'بلا ملف', 'phone': '0556660012'})
        cls.today = fields.Date.context_today(cls.env['res.users'])

    def _allocations(self):
        return self.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', self.employee.id),
            ('holiday_status_id', '=', self.env.ref(LEAVE_TYPE).id)])

    def _opening(self, days):
        """الرصيد الافتتاحي: تخصيصٌ عاديّ تُدخله الموارد البشرية."""
        allocation = self.env['hr.leave.allocation'].sudo().create({
            'name': 'رصيد افتتاحي',
            'holiday_status_id': self.env.ref(LEAVE_TYPE).id,
            'employee_id': self.employee.id,
            'allocation_type': 'regular',
            'number_of_days': days,
            'date_from': self.today - timedelta(days=1),
        })
        if allocation.state != 'validate':
            allocation.action_approve()
        return allocation

    # ---------------------------------------------------------- الرصيد
    def test_opening_the_form_creates_the_monthly_accrual(self):
        options = self.driver._qd_leave_options()
        self.assertTrue(options['can_request'])
        allocation = self._allocations()
        self.assertEqual(len(allocation), 1)
        self.assertEqual(allocation.allocation_type, 'accrual')
        self.assertEqual(allocation.accrual_plan_id, self.env.ref(PLAN_21))
        self.assertEqual(allocation.state, 'validate')
        # مرةٌ واحدة: الفتحُ الثاني لا يُنشئ تخصيصاً ثانياً.
        self.driver._qd_leave_options()
        self.assertEqual(len(self._allocations()), 1)

    def test_accrual_starts_today_not_at_the_hiring_date(self):
        """إجازاتُ ما قبل أودو لم تُسجَّل: الحسابُ من التعيين يُضخّم الرصيد."""
        self.patch(type(self.employee), '_qd_service_start',
                   lambda rec: self.today - relativedelta(years=4))
        options = self.driver._qd_leave_options()
        self.assertLess(options['balance'], 1.75,
                        'لا رصيدَ متراكماً من سنوات ما قبل النظام')
        self.assertEqual(self._allocations().date_from, self.today)

    def test_twenty_one_days_a_year_and_nothing_lost_at_new_year(self):
        """خطّةٌ بلا ترحيل تُصفّر غيرَ المستعمل أول كل سنة."""
        self.driver._qd_leave_options()
        allocation = self._allocations()
        allocation._process_accrual_plans(self.today + relativedelta(years=1, months=2))
        self.assertGreaterEqual(allocation.number_of_days, 21,
                                'سنةٌ وشهران عبرت أول السنة ولم يضع شيء')
        self.assertLess(allocation.number_of_days, 21 + 2 * 1.75 + 0.01)

    def test_five_years_of_service_get_thirty_days(self):
        self.patch(type(self.employee), '_qd_service_start',
                   lambda rec: self.today - relativedelta(years=6))
        self.driver._qd_leave_options()
        self.assertEqual(self._allocations().accrual_plan_id,
                         self.env.ref(PLAN_30))

    def test_crossing_five_years_moves_to_thirty_and_keeps_the_balance(self):
        self.driver._qd_leave_options()
        old = self._allocations()
        old._process_accrual_plans(self.today + relativedelta(months=6))
        earned = old.number_of_days
        self.assertGreater(earned, 0)
        self.patch(type(self.employee), '_qd_is_senior', lambda rec, on_date=None: True)
        moved = self.env['hr.employee']._cron_qd_leave_seniority()
        self.assertEqual(moved, 1)
        self.assertEqual(old.allocation_type, 'regular',
                         'القديم جُمِّد على ما بلغه لا أُغلق بتاريخ')
        self.assertEqual(old.number_of_days, earned)
        current = self._allocations().filtered(
            lambda rec: rec.allocation_type == 'accrual')
        self.assertEqual(current.accrual_plan_id, self.env.ref(PLAN_30))

    def test_an_empty_allocation_simply_switches_plan(self):
        """تخصيصٌ بلا أيامٍ بعد لا يُجمَّد (العاديُّ لا يكون صفراً)."""
        self.driver._qd_leave_options()
        allocation = self._allocations()
        self.patch(type(self.employee), '_qd_is_senior', lambda rec, on_date=None: True)
        self.env['hr.employee']._cron_qd_leave_seniority()
        self.assertEqual(len(self._allocations()), 1)
        self.assertEqual(allocation.accrual_plan_id, self.env.ref(PLAN_30))

    # ---------------------------------------------------------- الطلب
    def test_a_leave_beyond_the_balance_is_refused(self):
        start = next_monday(self.today)
        with self.assertRaises(UserError):
            self.driver._qd_request_leave(str(start), str(start + timedelta(days=1)))

    def test_a_leave_within_the_balance_waits_for_approval(self):
        self._opening(10)
        start = next_monday(self.today)
        leave = self.driver._qd_request_leave(
            str(start), str(start + timedelta(days=1)), 'زواج أخي')
        self.assertEqual(leave.state, 'confirm', 'يطلب ولا يعتمد')
        self.assertEqual(leave.employee_id, self.employee)
        self.assertEqual(leave.holiday_status_id, self.env.ref(LEAVE_TYPE))
        items = self.env['quick.delivery.driver.request']._qd_app_items(self.driver)
        mine = [item for item in items if item['id'] == 'leave-%s' % leave.id]
        self.assertEqual(mine[0]['state'], 'new')
        self.assertTrue(mine[0]['can_cancel'])
        self.assertEqual(mine[0]['cancel_url'],
                         '/api/v1/driver/leave/%s/cancel' % leave.id)

    def test_bad_dates_are_refused(self):
        self._opening(10)
        for start, end in ((self.today - timedelta(days=1), self.today),
                           (self.today + timedelta(days=9), self.today + timedelta(days=8)),
                           (self.today + timedelta(days=1), self.today + timedelta(days=90)),
                           (None, None)):
            with self.assertRaises(UserError, msg='%s → %s' % (start, end)):
                self.driver._qd_request_leave(start and str(start), end and str(end))

    def test_the_driver_cancels_only_an_unapproved_leave(self):
        self._opening(10)
        start = next_monday(self.today)
        leave = self.driver._qd_request_leave(str(start), str(start))
        self.assertTrue(self.driver._qd_cancel_leave(leave.id))
        self.assertEqual(leave.state, 'cancel')
        self.assertFalse(self.loose._qd_cancel_leave(leave.id),
                         'إجازةُ غيره لا تُلغى من جواله')

    def test_a_driver_without_an_employee_cannot_ask(self):
        self.assertFalse(self.loose._qd_leave_options()['can_request'])
        with self.assertRaises(UserError):
            self.loose._qd_request_leave(str(self.today + timedelta(days=3)), None)

    def test_the_leave_is_announced_in_my_requests(self):
        codes = [item['code'] for item in self.env[
            'quick.delivery.driver.request']._qd_app_types(self.driver)]
        self.assertIn('leave', codes)

    # ---------------------------------------------------------- الأداء
    def test_without_courier_kpi_the_card_stays_hidden(self):
        if 'courier.kpi.daily' in self.env:
            self.skipTest('مؤشرات المناديب مثبّتة على هذه القاعدة')
        self.assertEqual(self.driver._qd_kpi_summary(), {'available': False})



@tagged('post_install', '-at_install')
class TestDriverLeaveApi(HttpCase):

    def test_leave_and_kpi_routes_answer_the_session_owner(self):
        employee = self.env['hr.employee'].create({'name': 'مندوب HTTP'})
        self.env['quick.delivery.driver'].create({
            'name': 'مندوب HTTP', 'phone': '0556660101', 'pin': '8264',
            'employee_id': employee.id})
        self.env.cr.flush()
        token = self.url_open('/api/v1/driver/login', data=json.dumps(
            {'phone': '0556660101', 'pin': '8264'}).encode(),
            headers={'Content-Type': 'application/json'}).json()['token']
        headers = {'Content-Type': 'application/json',
                   'Authorization': 'Bearer %s' % token}
        options = self.url_open('/api/v1/driver/leave/options', data=b'{}',
                                headers=headers)
        self.assertEqual(options.status_code, 200, options.text)
        self.assertTrue(options.json()['can_request'])
        self.assertIn('balance', options.json())
        kpi = self.url_open('/api/v1/driver/kpi', data=b'{}', headers=headers)
        self.assertEqual(kpi.status_code, 200)
        self.assertIn('available', kpi.json())
        refused = self.url_open('/api/v1/driver/leave/request', data=json.dumps(
            {'date_from': '2020-01-01', 'date_to': '2020-01-02'}).encode(),
            headers=headers)
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self.url_open('/api/v1/driver/leave/options',
                                       data=b'{}').status_code, 401)

    def test_the_kpi_card_is_on_the_first_page(self):
        page = self.url_open('/driver').text
        self.assertIn('quick_delivery_hr_fleet/static/src/kpi_card.js', page)
        self.assertLess(page.index('driver_app/requests.js'),
                        page.index('kpi_card.js'))
        script = self.url_open('/quick_delivery_hr_fleet/static/src/kpi_card.js').text
        code = [line for line in script.splitlines()
                if 'innerHTML' in line and not line.strip().startswith(('//', '*', '/*'))]
        self.assertFalse(code, 'نصوصُ البطاقة عُقدٌ لا innerHTML')


@tagged('post_install', '-at_install')
class TestDriverKpiCard(TransactionCase):
    """البطاقة من بيانات المنصّة نفسها - تُختبر حيث مؤشرات المناديب مثبّتة."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if 'courier.kpi.daily' not in cls.env:
            return
        cls.today = fields.Date.context_today(cls.env['res.users'])
        cls.employee = cls.env['hr.employee'].create({'name': 'فهد المندوب'})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'فهد', 'phone': '0556660201',
            'employee_id': cls.employee.id})
        platform = cls.env['courier.kpi.platform'].create({
            'name': 'منصة الاختبار', 'code': 'qd_test_platform',
            'company_id': cls.env.company.id})
        cls.account = cls.env['courier.kpi.account'].create({
            'platform_id': platform.id, 'external_ref': 'QD-T-1',
            'company_id': cls.env.company.id,
            'employee_id': cls.employee.id, 'link_state': 'manual'})
        cls.plan = cls.env['courier.kpi.pay.plan'].create({
            'name': 'خطة الاختبار', 'platform_id': platform.id,
            'company_id': cls.env.company.id, 'daily_target': 20,
            'daily_amount': 100, 'daily_order_amount': 4})

    def setUp(self):
        super().setUp()
        if 'courier.kpi.daily' not in self.env:
            self.skipTest('مؤشرات المناديب غير مثبّتة')

    def _day(self, day, orders, worked=8, effective=6, present=1):
        return self.env['courier.kpi.daily'].create({
            'account_id': self.account.id, 'date': day, 'kpi_orders': orders,
            'orders_delivered': orders, 'required_days': 1,
            'present_days': present, 'worked_hours': worked,
            'effective_hours': effective})

    def test_the_card_reads_the_platform_numbers(self):
        if self.today.day < 3:
            self.skipTest('أول يومين من الشهر: لا أيامَ سابقة فيه')
        self._day(self.today - timedelta(days=1), 24)
        self._day(self.today - timedelta(days=2), 15)
        self._day(self.today, 9, worked=4, effective=2)
        card = self.driver._qd_kpi_summary()
        self.assertTrue(card['available'])
        self.assertEqual(card['today']['orders'], 9)
        self.assertEqual(card['today']['target'], 20, 'هدف اليوم من خطّة الأجر')
        self.assertEqual(card['month']['orders'], 48)
        self.assertEqual(card['month']['target_days'], 1,
                         'يومٌ واحدٌ فوق الهدف من يومين منتهيين')
        self.assertEqual(card['month']['closed_days'], 2)
        self.assertEqual(card['month']['attendance_pct'], 100)
        self.assertEqual(card['month']['activity_pct'], 70, '14 ÷ 20 ساعة')

    def test_no_effective_hours_means_not_available_not_zero(self):
        """منصّةٌ لا تعطي الساعات الفعّالة: "غير متاح" أصدق من 0%."""
        self._day(self.today, 5, worked=8, effective=0)
        self.assertIsNone(self.driver._qd_kpi_summary()['month']['activity_pct'])

    def test_an_approved_leave_excuses_the_absence_of_its_days(self):
        start = next_monday(self.today)
        row = self._day(start, 0, worked=0, effective=0, present=0)
        allocation = self.env['hr.leave.allocation'].sudo().create({
            'name': 'رصيد', 'holiday_status_id': self.env.ref(LEAVE_TYPE).id,
            'employee_id': self.employee.id, 'allocation_type': 'regular',
            'number_of_days': 5, 'date_from': self.today})
        if allocation.state != 'validate':
            allocation.action_approve()
        leave = self.driver._qd_request_leave(str(start), str(start))
        self.assertFalse(row.absence_excused)
        leave.sudo().action_approve()
        if leave.state != 'validate':
            leave.sudo().action_validate()
        self.assertTrue(row.absence_excused,
                        'الإجازة المعتمدة تُعفي غياب يومها في المؤشرات')
