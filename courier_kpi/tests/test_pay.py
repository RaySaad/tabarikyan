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
        # خطط القاعدة الحقيقية (كيمارت مثلاً) لا تختلط بخطط الاختبار.
        cls.Plan.with_context(kpi_no_recompute=True).search([]).write(
            {'active': False})
        # خطة عامة قديمة، وخطة خاصة بـKeeta الرياض.
        cls.general = cls.Plan.create({
            'name': 'General', 'date_from': dt.date(2030, 1, 1),
            'fixed_amount': 1500})
        cls.riyadh = cls.Plan.create({
            'name': 'Keeta Riyadh', 'date_from': dt.date(2030, 6, 1),
            'platform_id': cls.keeta.id, 'city': ' riyadh ',
            'orders_target': 40, 'fixed_amount': 2000,
            'fixed_rule': 'target', 'shortfall_amount': 5,
            'tier_ids': [(0, 0, {'from_order': 41, 'amount': 10})],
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

    def test_the_keemart_plan_comes_back_when_deleted_or_archived(self):
        old = self.env.ref('courier_kpi.pay_plan_keemart',
                           raise_if_not_found=False)
        if old:
            old.with_context(kpi_no_recompute=True).unlink()
        plan = self.Plan._ensure_keemart_plan()
        self.assertEqual(plan, self.env.ref('courier_kpi.pay_plan_keemart'))
        self.assertTrue(plan.active)
        self.assertFalse(plan.company_id, 'لكل الشركات')
        self.assertEqual(plan.platform_id.adapter, 'keeta')
        self.assertEqual((plan.orders_target, plan.fixed_amount,
                          plan.fixed_rule), (650, 2300, 'target'))
        self.assertEqual(plan.tier_ids.mapped('from_order'), [651, 701, 801])
        self.assertEqual(plan.missed_tier_ids.mapped('from_order'),
                         [1, 501, 551, 601])
        self.assertEqual((plan.quality_metric, plan.quality_min,
                          plan.quality_amount), ('ontime_rate', 90, 1.5))
        self.assertEqual(sorted(plan.unit_ids.mapped('amount')), [-300, -100])

        plan.with_context(kpi_no_recompute=True).active = False
        self.assertEqual(self.Plan._ensure_keemart_plan(), plan,
                         'المؤرشفة تُفعَّل ولا تُنشأ نسخةٌ ثانية')
        self.assertTrue(plan.active)

    def test_a_day_on_target_earns_the_daily_wage_below_it_pays_per_order(self):
        # تارقت 25 يومياً: يومية 150، ودونه 5 للطلب.
        self.riyadh.write({
            'orders_target': 0, 'fixed_amount': 0, 'fixed_rule': 'always',
            'shortfall_amount': 0, 'tier_ids': [(5, 0, 0)],
            'daily_target': 25, 'daily_amount': 150,
            'daily_order_amount': 5})
        for day, orders in ((1, 30), (2, 25), (3, 20), (4, 12)):
            self._daily([_day(421155, orders)], dt.date(2031, 1, day))
        self.jan.action_compute()
        pay = self._pay_of(self.jan, self.marwan)
        # يومان بلغاه: 2 × 150، ويومان دونه: (20 + 12) × 5 = 160.
        self.assertEqual((pay.days_on_target, pay.daily_amount), (2, 460))
        self.assertEqual(pay.total, 460 + pay.unit_amount + pay.band_amount)
        self.assertIn('2 × 150.00 = 300.00', pay.details)
        self.assertIn('32', pay.details)

        with self.assertRaises(ValidationError):
            self.riyadh.daily_target = 0   # يومية بلا تارقت يومي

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
        self.assertIn('Keeta Riyadh: archived', pay.details,
                      'السبب مكتوب لكل خطةٍ لم تسرِ')

    def test_a_plan_without_company_applies_in_every_company(self):
        other = self.env['res.company'].create({'name': 'Other Co'})
        self.riyadh.company_id = other
        self._daily([_day(421155, 45)], JAN)
        self.jan.action_compute()
        pay = self._pay_of(self.jan, self.marwan)
        self.assertEqual(pay.plan_id, self.general,
                         'خطة شركةٍ أخرى لا تسري')
        self.assertIn('Keeta Riyadh: company Other Co',
                      self._why(pay))
        self.riyadh.company_id = False
        pay = self._pay_of(self.jan, self.marwan)
        self.assertEqual(pay.plan_id, self.riyadh,
                         'بلا شركة: تسري في كل الشركات، ويُعاد الحساب فوراً')

    def test_all_cities_written_in_the_city_field_means_every_city(self):
        """حدث على Staging: «كل المدن» مكتوبةً في المدينة فلم تسرِ الخطة."""
        self.riyadh.city = 'كل المدن'
        self._daily([_day(777, 45)], JAN)
        self.jan.action_compute()
        self.assertEqual(self._pay_of(self.jan, self.ali).plan_id,
                         self.riyadh, 'أبها تدخل في «كل المدن»')

    def _why(self, pay):
        return self.Plan._why_none(pay.company_id, JAN, pay.platform_id,
                                   pay.city)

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


@tagged('post_install', '-at_install')
class TestKeemartPolicy(KpiCase):
    """هيكل رواتب كيمارت كما أرسله التشغيل، وبالأمثلة التي أكّدها المستخدم:
    675 طلباً ← 2,400، و575 ← 1,437.50."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['courier.kpi.pay.plan'].with_context(
            kpi_no_recompute=True).search([]).write({'active': False})
        cls.plan = cls.env['courier.kpi.pay.plan'].create({
            'name': 'Keemart', 'date_from': dt.date(2030, 1, 1),
            'platform_id': cls.keeta.id,
            'orders_target': 650, 'fixed_amount': 2300,
            'fixed_rule': 'target', 'tier_mode': 'progressive',
            'tier_ids': [(0, 0, {'from_order': n, 'amount': a})
                         for n, a in ((651, 4), (701, 4.5), (801, 5))],
            'missed_tier_mode': 'flat',
            'missed_tier_ids': [(0, 0, {'from_order': n, 'amount': a})
                                for n, a in ((1, 1), (501, 2), (551, 2.5),
                                             (601, 3))],
            'quality_metric': 'ontime_rate', 'quality_min': 90,
            'quality_amount': 1.5,
            'unit_ids': [(0, 0, {'measure': 'late_count', 'amount': -100}),
                         (0, 0, {'measure': 'absent_days', 'amount': -300})],
        })

    def _total(self, orders, ontime=None, **extra):
        agg = dict(orders_delivered=orders, **extra)
        if ontime is not None:
            agg.update(orders_pushed=100, late_orders=100 - ontime)
        return self.plan._pay(agg)['total']

    def test_with_target_each_order_at_its_bracket(self):
        self.assertEqual(self._total(650), 2300)
        self.assertEqual(self._total(675), 2400)
        # مجاميع الجدول عند نهاية كل شريحة.
        self.assertEqual(self._total(700), 2500)
        self.assertEqual(self._total(800), 2950)
        self.assertEqual(self._total(900), 3450)

    def test_below_target_all_orders_at_the_bracket_reached(self):
        self.assertEqual(self._total(300), 300)
        self.assertEqual(self._total(500), 500)
        self.assertEqual(self._total(550), 1100)
        self.assertEqual(self._total(575), 1437.5)
        self.assertEqual(self._total(649), 1947)

    def test_on_time_below_90_pays_per_order_then_deductions(self):
        self.assertEqual(self._total(700, ontime=95), 2500)
        pay = self.plan._pay({'orders_delivered': 700, 'orders_pushed': 100,
                              'late_orders': 15, 'late_count': 2})
        self.assertTrue(pay['quality_failed'])
        self.assertEqual(pay['orders_amount'], 1050)
        self.assertEqual(pay['fixed_amount'], 0)
        self.assertEqual(pay['total'], 1050 - 200)
        self.assertFalse(self.plan._pay({'orders_delivered': 700})
                         ['quality_failed'], 'بلا بيانات توصيل لا يُطبَّق')

    def test_unexcused_absence_is_deducted_until_excused(self):
        employee = self._employee('Marwan', '2612345606')
        self._staff([KEETA_STAFF])
        absent = {'riderId': 421155, 'Required Attendance Days': 1,
                  'Actual Attendance Days': 0,
                  'Required Attendance Duration (hours)': 12,
                  'Actual Attendance Duration (hours)': 0}
        self._daily([dict(absent, **{'Total Delivery Orders': 660,
                                     'Actual Attendance Days': 1,
                                     'Actual Attendance Duration (hours)': 12})],
                    JAN)
        self._daily([absent], dt.date(2031, 1, 2))
        self._daily([absent], dt.date(2031, 1, 3))
        period = self.env['courier.kpi.period'].create({
            'name': '2031-01', 'date_from': JAN,
            'date_to': dt.date(2031, 1, 31)})
        period.action_compute()

        def total():
            return period.scorecard_ids.filtered(
                lambda c: c.employee_id == employee).pay_ids.total

        # 660 طلباً: 2,300 + 10 × 4، ويوما غيابٍ بلا إذن × 300.
        self.assertEqual(total(), 2340 - 600)
        day = self.env['courier.kpi.daily'].search(
            [('employee_id', '=', employee.id),
             ('date', '=', dt.date(2031, 1, 2))])
        self.assertEqual(day.absent_days, 1)
        day.action_excuse_absence()
        self.assertEqual(day.absent_days, 0)
        self.assertEqual(total(), 2340 - 300, 'الإعفاء يعيد الحساب فوراً')
