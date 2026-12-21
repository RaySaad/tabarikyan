# -*- coding: utf-8 -*-
import datetime as dt

from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.courier_kpi.models.indicator import achievement

from .common import KEETA_STAFF, KpiCase

# سنةٌ بعيدة: قاعدةٌ فيها بياناتٌ حقيقية لشهرنا لا تختلط بأرقام الاختبار.
DAY1, DAY2 = dt.date(2031, 1, 1), dt.date(2031, 1, 2)


def _day(ref, orders, worked=10.0, late=0, present=1):
    return {'riderId': ref, 'Total Delivery Orders': orders,
            'Required Attendance Days': 1, 'Actual Attendance Days': present,
            'Required Attendance Duration (hours)': 10,
            'Actual Attendance Duration (hours)': worked,
            'Late arrival count': late}


@tagged('post_install', '-at_install')
class TestScorecard(KpiCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.marwan = cls._employee('Marwan', '2612345606')
        cls.ali = cls._employee('Ali', '2799999911')
        cls.env['courier.kpi.batch']._receive(cls.keeta, 'staff', [
            KEETA_STAFF,
            dict(KEETA_STAFF, riderId=777, staffId=2, name='ALI',
                 identityId='27******11', mobile=''),
        ], 'file')
        cls.period = cls.env['courier.kpi.period'].create({
            'name': '2031-01', 'date_from': dt.date(2031, 1, 1),
            'date_to': dt.date(2031, 1, 31)})

    def test_achievement_is_capped_and_lower_is_better_inverts(self):
        self.assertEqual(achievement(30, 20, False, 1.2), 1.2)
        self.assertEqual(achievement(10, 20, False, 1.2), 0.5)
        self.assertEqual(achievement(10, 5, True, 1.2), 0.5)
        self.assertEqual(achievement(0, 5, True, 1.2), 1.2,
                         'صفر تأخيرٍ تحقيقٌ كامل حتى السقف')
        self.assertIsNone(achievement(None, 5, False, 1.2))

    def test_the_period_ranks_couriers_by_score(self):
        self._daily([_day(421155, 25), _day(777, 10, worked=6, late=1)],
                    DAY1)
        self._daily([_day(421155, 22), _day(777, 12, worked=8)], DAY2)
        self.period.action_compute()
        cards = self.period.scorecard_ids
        self.assertEqual(len(cards), 2)
        best = cards.filtered(lambda c: c.employee_id == self.marwan)
        worst = cards.filtered(lambda c: c.employee_id == self.ali)
        self.assertEqual(best.rank, 1)
        self.assertEqual(worst.rank, 2)
        self.assertEqual(best.orders_delivered, 47)
        self.assertGreater(best.score, worst.score)
        # مروان: إنتاجية 23.5/20 = 117.5% (تحت السقف)، حضور 100/95،
        # ساعات 100/95، بلا تأخير ولا بصمة ناقصة → سقف 120%.
        self.assertAlmostEqual(best.score, (40 * 1.175 + 25 * 100 / 95
                                            + 15 * 100 / 95 + 10 * 1.2
                                            + 10 * 1.2) / 100 * 100, 1)
        self.assertEqual(best.band_id, self.env.ref('courier_kpi.band_excellent'))
        self.assertEqual(len(best.line_ids), len(self.env['courier.kpi.indicator'].search([])))

    def test_rows_of_an_unlinked_account_wait_and_join_when_linked(self):
        stranger = self.env['courier.kpi.account'].create({
            'platform_id': self.keeta.id, 'external_ref': '31'})
        self._daily([_day(31, 15)], DAY1)
        self.period.action_compute()
        self.assertFalse(self.period.scorecard_ids)
        late_hire = self._employee('Late Hire', '1000000001')
        stranger.employee_id = late_hire
        self.period.action_compute()
        self.assertEqual(self.period.scorecard_ids.employee_id, late_hire,
                         'أيام الحساب السابقة تنتقل إلى الموظف بالربط')

    def test_a_closed_period_is_not_recomputed(self):
        self.period.action_close()
        with self.assertRaises(UserError):
            self.period.action_compute()

    def test_a_daily_row_is_updated_not_duplicated(self):
        self._daily([_day(421155, 5)], DAY1)
        self._daily([_day(421155, 9)], DAY1)
        rows = self.env['courier.kpi.daily'].search(
            [('employee_id', '=', self.marwan.id)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.kpi_orders, 9)

    def test_the_dashboard_agrees_with_the_scorecard(self):
        self._daily([_day(421155, 25), _day(777, 10, worked=6, late=1)],
                    DAY1)
        self.period.action_compute()
        viewer = new_test_user(self.env, 'kpi_viewer',
                               groups='courier_kpi.group_kpi_user')
        data = self.env['courier.kpi.dashboard'].with_user(
            viewer).get_data('2031-01-01', '2031-01-31')
        self.assertEqual(data['totals']['orders'], 35)
        self.assertEqual(data['totals']['couriers'], 2)
        self.assertEqual(len(data['series']), 31)
        top = data['top'][0]
        card = self.period.scorecard_ids.filtered(
            lambda c: c.employee_id.id == top['employee_id'])
        self.assertAlmostEqual(top['score'], card.score, 1)
        self.assertEqual(top['name'], 'Marwan',
                         'المتابع بلا صلاحية موارد بشرية يرى الاسم')

    def test_orders_without_attendance_still_score_productivity(self):
        """ملف لوحة التوصيل يعطي الطلبات بلا حضور: الإنتاجية تُقاس بأيام
        النشاط، والمؤشرات التي لا مقام لها تُستبعد ولا تُحسب صفراً."""
        self._daily([{'riderId': 421155, 'Total Delivery Orders': 30}], DAY1)
        self._daily([{'riderId': 421155, 'Total Delivery Orders': 10}], DAY2)
        self.period.action_compute()
        card = self.period.scorecard_ids
        self.assertTrue(card.has_score)
        # 40 طلباً في يومي نشاط = 20/يوم = الهدف تماماً → 100
        self.assertAlmostEqual(card.score, 100.0, 1)
        measured = card.line_ids.filtered('has_value')
        self.assertEqual(measured.indicator_id.metric, 'orders_per_day')

    def test_the_dashboard_compares_with_the_previous_period(self):
        self._daily([_day(421155, 10)], DAY1 - dt.timedelta(days=1))
        self._daily([_day(421155, 15)], DAY1)
        data = self.env['courier.kpi.dashboard'].get_data(
            DAY1.isoformat(), DAY1.isoformat())
        self.assertEqual(data['totals']['orders'], 15)
        self.assertEqual(data['previous']['orders'], 10)
        self.assertEqual(data['couriers'][0]['rank'], 1)

    def test_the_dashboard_lists_the_attendance_of_the_last_day(self):
        day = DAY2.strftime('%d/%m/%Y')
        self._daily([
            {'riderId': 421155, 'date': day, 'arrangeTimeDuration': '12.00',
             'startWorkTime': day + ', 2:05:00 PM', 'arriveLateDuration': '0.08',
             'actualAttendanceDuration': '11'},
            {'riderId': 777, 'date': day, 'arrangeTimeDuration': '12.00',
             'startWorkTime': '', 'actualAttendanceDuration': '0'},
        ])
        # 2031 في المستقبل: يومٌ لم ينتهِ، فلا غياب حتى يُقفل.
        self.env['courier.kpi.daily']._cron_close_shifts(
            now=dt.datetime(2031, 1, 3, 12, 0))
        att = self.env['courier.kpi.dashboard'].get_data(
            DAY1.isoformat(), DAY2.isoformat())['attendance']
        self.assertEqual(att['date'], DAY2.isoformat())
        self.assertEqual((att['scheduled'], att['late'], att['absent']),
                         (2, 1, 1))
        late = att['rows'][0]
        self.assertEqual((late['name'], late['status']), ('Marwan', 'late'))
        self.assertEqual(late['late_minutes'], 4.8)
        self.assertEqual(att['rows'][1]['status'], 'absent')

    def test_the_dashboard_shows_delivery_quality(self):
        """صفوف لوحة التوصيل كما يرسلها الوكيل: النسب من الأعداد، والأضعف
        في الوقت أولاً."""
        self._daily([
            {'rider_id': '421155', 'transport_push_order_num': '20',
             'transport_end_order_num': '20',
             'transport_supplier_timeout_order_num': '1',
             'transport_supplier_serious_timeout_order_num': '0',
             'fast_transport_end_30min_order_num': '18',
             'order_avg_transport_road_interval': '15',
             'transport_supplier_delivery_bad_comment_order_num': '1'},
            {'rider_id': '777', 'transport_push_order_num': '10',
             'transport_end_order_num': '9',
             'transport_supplier_timeout_order_num': '3',
             'transport_supplier_serious_timeout_order_num': '1',
             'fast_transport_end_30min_order_num': '5',
             'order_avg_transport_road_interval': '25'},
        ], DAY1)
        self._daily([_day(421155, 12)], DAY2)   # حضورٌ بلا توصيل
        q = self.env['courier.kpi.dashboard'].get_data(
            DAY1.isoformat(), DAY2.isoformat())['delivery']
        self.assertTrue(q['has_data'])
        t = q['totals']
        self.assertEqual((t['pushed'], t['delivered'], t['late_orders']),
                         (30, 29, 4), 'يوم الحضور لا يدخل في المقام')
        self.assertEqual(t['ontime_rate'], 86.7)
        self.assertEqual(t['fast30_rate'], 79.3)
        self.assertEqual(t['avg_delivery_minutes'], 18.1)
        self.assertEqual(t['major_delay_orders'], 1)
        self.assertEqual(t['couriers'], 2)
        self.assertEqual([r['ontime_rate'] for r in q['rows']], [70.0, 95.0])
        self.assertEqual([r['name'] for r in q['rows']], ['Ali', 'Marwan'])
        self.assertEqual(q['previous']['pushed'], 0)

    def test_the_cron_creates_and_computes_the_current_month(self):
        self.env['courier.kpi.period']._cron_compute_current()
        today = dt.date.today()
        period = self.env['courier.kpi.period'].search([
            ('date_from', '=', today.replace(day=1)),
            ('company_id', '=', self.env.company.id)])
        self.assertTrue(period.computed_at)

    def test_changing_a_target_recomputes_open_periods_at_once(self):
        """غيّر المستخدم هدف الإنتاجية من 20 إلى 25 فبقيت البطاقة على 20:
        كانت تنتظر حساب الليلة. الآن يُعاد حساب المفتوح لحظة الحفظ."""
        self._daily([_day(421155, 25)], DAY1)
        self.period.action_compute()
        closed = self.env['courier.kpi.period'].create({
            'name': '2031-03', 'date_from': dt.date(2031, 3, 1),
            'date_to': dt.date(2031, 3, 31)})
        self._daily([_day(421155, 25)], dt.date(2031, 3, 1))
        closed.action_compute()
        closed.action_close()
        productivity = self.env.ref('courier_kpi.indicator_orders_per_day')

        def target(period):
            return period.scorecard_ids.line_ids.filtered(
                lambda l: l.indicator_id == productivity).target

        productivity.target = 25
        self.assertEqual(target(self.period), 25)
        self.assertEqual(target(closed), 20, 'المقفلة لا تُمسّ')
