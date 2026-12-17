# -*- coding: utf-8 -*-
"""الأهداف وخطط الراتب تتغيّر مع الوقت وتختلف بالمنصة والمدينة، والأشهر
السابقة تبقى على ما قيست به."""
import datetime as dt

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.courier_kpi.models.pay import tier_amount

from .common import KEETA_STAFF, KpiCase

JAN, FEB = dt.date(2031, 1, 1), dt.date(2031, 2, 1)


def _day(ref, orders, late=0):
    return {'riderId': ref, 'Total Delivery Orders': orders,
            'Required Attendance Days': 1, 'Actual Attendance Days': 1,
            'Required Attendance Duration (hours)': 10,
            'Actual Attendance Duration (hours)': 10,
            'Late arrival count': late}


@tagged('post_install', '-at_install')
class TestPay(KpiCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.marwan = cls._employee('Marwan', '2612345606')
        cls.ali = cls._employee('Ali', '2799999911')
        cls.Batch._receive(cls.keeta, 'staff', [
            KEETA_STAFF,
            dict(KEETA_STAFF, riderId=777, staffId=2, name='ALI',
                 identityId='27******11', mobile='', cityName='Abha'),
        ], 'file')
        Period = cls.env['courier.kpi.period']
        cls.jan = Period.create({'name': '2031-01', 'date_from': JAN,
                                 'date_to': dt.date(2031, 1, 31)})
        cls.feb = Period.create({'name': '2031-02', 'date_from': FEB,
                                 'date_to': dt.date(2031, 2, 28)})
        cls.Plan = cls.env['courier.kpi.pay.plan']
        # خطة عامة قديمة، وخطة خاصة بـKeeta الرياض.
        cls.general = cls.Plan.create({
            'name': 'General', 'date_from': dt.date(2030, 1, 1),
            'fixed_amount': 1500})
        cls.riyadh = cls.Plan.create({
            'name': 'Keeta Riyadh', 'date_from': dt.date(2030, 6, 1),
            'platform_id': cls.keeta.id, 'city': ' riyadh ',
            'orders_target': 40, 'fixed_amount': 2000,
            'fixed_rule': 'target', 'shortfall_amount': 5,
            'tier_basis': 'above',
            'tier_ids': [(0, 0, {'from_order': 1, 'amount': 10})],
            'unit_ids': [(0, 0, {'measure': 'late_count', 'amount': -20})],
            'band_ids': [(0, 0, {
                'band_id': cls.env.ref('courier_kpi.band_excellent').id,
                'amount': 300})],
        })

    def _pay_of(self, period, employee):
        return period.scorecard_ids.filtered(
            lambda c: c.employee_id == employee).pay_ids

    def test_order_brackets_progressive_and_flat(self):
        tiers = [(1, 5.0), (301, 7.0)]
        self.assertEqual(tier_amount(300, tiers, 'progressive'), 1500)
        self.assertEqual(tier_amount(350, tiers, 'progressive'),
                         300 * 5 + 50 * 7)
        self.assertEqual(tier_amount(350, tiers, 'flat'), 350 * 7)
        self.assertEqual(tier_amount(0, tiers, 'flat'), 0)
        self.assertEqual(tier_amount(5, [(10, 3.0)], 'progressive'), 0,
                         'ما قبل أول شريحةٍ بلا مبلغ')

    def test_each_courier_gets_the_plan_of_his_platform_and_city(self):
        self._daily([_day(421155, 25, late=1), _day(777, 10)], JAN)
        self._daily([_day(421155, 22)], dt.date(2031, 1, 2))
        self.jan.action_compute()

        marwan = self._pay_of(self.jan, self.marwan)
        self.assertEqual(marwan.plan_id, self.riyadh,
                         'الخاص بالمنصة والمدينة قبل العام، والمدينة بلا '
                         'اعتبارٍ للحالة والمسافات')
        # 47 طلباً والتارقت 40: الثابت كاملاً، 7 فوق التارقت × 10، تأخيرٌ
        # واحد −20، وشريحة ممتاز +300.
        self.assertEqual(marwan.fixed_amount, 2000)
        self.assertEqual(marwan.orders_amount, 70)
        self.assertEqual(marwan.shortfall_amount, 0)
        self.assertEqual(marwan.unit_amount, -20)
        card = marwan.scorecard_id
        self.assertEqual(card.band_id,
                         self.env.ref('courier_kpi.band_excellent'))
        self.assertEqual(marwan.band_amount, 300)
        self.assertEqual(marwan.total, 2350)
        self.assertEqual(card.pay_total, 2350)
        self.assertIn('-20.00', marwan.details)

        ali = self._pay_of(self.jan, self.ali)
        self.assertEqual(ali.plan_id, self.general, 'أبها بلا خطةٍ خاصة')
        self.assertEqual(ali.total, 1500)

    def test_below_target_loses_fixed_and_pays_the_shortfall(self):
        self._daily([_day(421155, 30)], JAN)
        self.jan.action_compute()
        pay = self._pay_of(self.jan, self.marwan)
        self.assertEqual(pay.fixed_amount, 0)
        self.assertEqual(pay.orders_amount, 0)
        self.assertEqual(pay.shortfall_amount, -50)

    def test_a_new_plan_version_changes_pay_from_its_month_only(self):
        self._daily([_day(421155, 45)], JAN)
        self._daily([_day(421155, 45)], FEB)
        v2 = self.Plan.browse(self.riyadh.action_new_version()['res_id'])
        self.assertEqual(len(v2.tier_ids), 1, 'النسخة تحمل مكوّناتها')
        v2.write({'date_from': FEB, 'orders_target': 50})
        (self.jan | self.feb).action_compute()
        jan = self._pay_of(self.jan, self.marwan)
        feb = self._pay_of(self.feb, self.marwan)
        self.assertEqual((jan.plan_id, jan.orders_target), (self.riyadh, 40))
        self.assertEqual(jan.fixed_amount, 2000)
        self.assertEqual((feb.plan_id, feb.orders_target), (v2, 50))
        self.assertEqual(feb.fixed_amount, 0)
        self.assertEqual(feb.shortfall_amount, -25)

    def test_a_courier_without_a_plan_is_flagged_not_dropped(self):
        (self.general | self.riyadh).active = False
        self._daily([_day(421155, 10)], JAN)
        self.jan.action_compute()
        pay = self._pay_of(self.jan, self.marwan)
        self.assertFalse(pay.plan_id)
        self.assertEqual(pay.total, 0)
        self.assertTrue(pay.details)

    def test_plans_that_clash_or_miss_their_target_are_refused(self):
        with self.assertRaises(ValidationError):
            self.Plan.create({'name': 'Twin', 'date_from': dt.date(2030, 6, 1),
                              'platform_id': self.keeta.id, 'city': 'RIYADH'})
        with self.assertRaises(ValidationError):
            self.Plan.create({'name': 'No target', 'date_from': FEB,
                              'fixed_amount': 100, 'fixed_rule': 'target'})

    def test_a_target_change_applies_from_its_date_and_scope(self):
        orders_per_day = self.env.ref('courier_kpi.indicator_orders_per_day')
        Target = self.env['courier.kpi.target']
        Target.create({'indicator_id': orders_per_day.id, 'date_from': FEB,
                       'target': 10})
        Target.create({'indicator_id': orders_per_day.id, 'date_from': FEB,
                       'platform_id': self.keeta.id, 'city': 'Abha',
                       'target': 8})
        self._daily([_day(421155, 20), _day(777, 20)], JAN)
        self._daily([_day(421155, 20), _day(777, 20)], FEB)
        (self.jan | self.feb).action_compute()

        def target(period, employee):
            card = period.scorecard_ids.filtered(
                lambda c: c.employee_id == employee)
            return card.line_ids.filtered(
                lambda l: l.indicator_id == orders_per_day).target

        self.assertEqual(target(self.jan, self.marwan), 20,
                         'يناير يبقى على الهدف الافتراضي')
        self.assertEqual(target(self.feb, self.marwan), 10)
        self.assertEqual(target(self.feb, self.ali), 8,
                         'هدف أبها الخاص يسبق التغيير العام')
        data = self.env['courier.kpi.dashboard'].get_data(
            '2031-02-01', '2031-02-28')
        feb_card = self.feb.scorecard_ids.filtered(
            lambda c: c.employee_id == self.marwan)
        top = [c for c in data['couriers']
               if c['employee_id'] == self.marwan.id][0]
        self.assertAlmostEqual(top['score'], feb_card.score, 1,
                               'اللوحة تقيس بالهدف نفسه')

    def test_pay_is_for_managers_only(self):
        self._daily([_day(421155, 45)], JAN)
        self.jan.action_compute()
        viewer = new_test_user(self.env, 'kpi_pay_viewer',
                               groups='courier_kpi.group_kpi_user')
        with self.assertRaises(AccessError):
            self.env['courier.kpi.pay'].with_user(viewer).search([])
        with self.assertRaises(AccessError):
            self.Plan.with_user(viewer).search([])
