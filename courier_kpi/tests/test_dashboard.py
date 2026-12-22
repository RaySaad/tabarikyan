# -*- coding: utf-8 -*-
"""ما أُضيف إلى اللوحة من لوحة متابعة التشغيل (Google Sheets): التارقت
اليومي وتحقيقه، والمتجر، وسهم كل مندوبٍ عن فترته السابقة، وملفُّه."""
import datetime as dt

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import KEETA_STAFF, KpiCase

DAY1, DAY2, DAY3 = (dt.date(2032, 3, 1), dt.date(2032, 3, 2),
                    dt.date(2032, 3, 3))


def _day(ref, orders, late=0, present=1):
    return {'riderId': ref, 'Total Delivery Orders': orders,
            'Required Attendance Days': 1, 'Actual Attendance Days': present,
            'Required Attendance Duration (hours)': 10,
            'Actual Attendance Duration (hours)': 10 if present else 0,
            'Late arrival count': late}


def _delivery(ref, pushed, delivered, late=0, major=0, fast30=None,
              negative=0):
    return {'rider_id': str(ref), 'transport_push_order_num': str(pushed),
            'transport_end_order_num': str(delivered),
            'transport_supplier_timeout_order_num': str(late),
            'transport_supplier_serious_timeout_order_num': str(major),
            'fast_transport_end_30min_order_num':
                str(delivered if fast30 is None else fast30),
            'transport_supplier_delivery_bad_comment_order_num':
                str(negative)}


@tagged('post_install', '-at_install')
class TestDashboard(KpiCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        quiet = cls.env(context=dict(cls.env.context, kpi_no_recompute=True))
        # التارقت اليومي 20 أينما كانت قاعدة الاختبار: أهدافٌ أضافها
        # مستخدمٌ في قاعدة التطوير لا تُغيّر أرقام الاختبار.
        quiet.ref('courier_kpi.indicator_orders_per_day').target = 20
        quiet['courier.kpi.target'].search([]).unlink()
        cls.marwan = cls._employee('Marwan', '2612345606')
        cls.ali = cls._employee('Ali', '2799999911')
        cls.env['courier.kpi.batch']._receive(cls.keeta, 'staff', [
            KEETA_STAFF,
            dict(KEETA_STAFF, riderId=777, staffId=2, name='ALI',
                 identityId='27******11', mobile=''),
        ], 'file')
        Account = cls.env['courier.kpi.account']
        cls.acc_marwan = Account.search([('external_ref', '=', '421155')])
        cls.acc_ali = Account.search([('external_ref', '=', '777')])
        cls.acc_marwan.store = 'Ghirnatah'
        cls.acc_ali.store = 'Malqa'
        cls.Dashboard = cls.env['courier.kpi.dashboard']

    def _seed(self):
        self._daily([_day(421155, 25), _day(777, 12, late=1)], DAY2)
        self._daily([_day(421155, 18), _day(777, 14)], DAY3)
        self._daily([_delivery(421155, 18, 18),
                     _delivery(777, 15, 14, late=4, major=2, fast30=10)],
                    DAY3)

    def test_daily_target_attainment_and_days_on_target(self):
        self._seed()
        data = self.Dashboard.get_data(DAY2.isoformat(), DAY3.isoformat())
        rows = {c['employee_id']: c for c in data['couriers']}
        marwan, ali = rows[self.marwan.id], rows[self.ali.id]
        self.assertEqual(marwan['target'], 20)
        # 43 طلباً في يومين أمام 40: فوق التارقت بثلاثة، ويومٌ واحد بلغه.
        self.assertEqual((marwan['target_gap'], marwan['hit'],
                          marwan['days_hit']), (3, True, 1))
        self.assertEqual((ali['target_gap'], ali['hit'], ali['days_hit']),
                         (-14, False, 0))
        t = data['totals']
        self.assertEqual(t['daily_target'], 20)
        self.assertEqual((t['target_couriers'], t['target_hit']), (2, 1))
        self.assertEqual(t['team_gap'], -11)
        self.assertEqual(t['attainment'], round(69 / 80 * 100, 1))
        self.assertEqual(ali['major_delay_orders'], 2)
        self.assertEqual(marwan['fast30_rate'], 100.0)

    def test_the_store_filter_and_the_store_breakdown(self):
        self._seed()
        data = self.Dashboard.get_data(DAY2.isoformat(), DAY3.isoformat())
        self.assertTrue({'Ghirnatah', 'Malqa'} <= set(data['store_options']))
        self.assertEqual([(s['name'], s['orders']) for s in data['stores']],
                         [('Ghirnatah', 43), ('Malqa', 26)])
        only = self.Dashboard.get_data(DAY2.isoformat(), DAY3.isoformat(),
                                       False, 'Malqa')
        self.assertEqual([c['employee_id'] for c in only['couriers']],
                         [self.ali.id])
        self.assertEqual(only['totals']['orders'], 26)
        self.assertEqual(only["delivery"]["totals"]["pushed"], 15)
        self.assertEqual([r['name'] for r in only['attendance']['rows']],
                         ['Ali'])

    def test_each_courier_carries_his_trend_against_the_previous_period(self):
        # الفترة السابقة (يوم 1): علي 4 طلبات ومروان 30 - فعليٌّ صعد ومروان نزل.
        self._daily([_day(421155, 30), _day(777, 4)], DAY1)
        self._daily([_day(421155, 20), _day(777, 16)], DAY2)
        data = self.Dashboard.get_data(DAY2.isoformat(), DAY2.isoformat())
        rows = {c['employee_id']: c for c in data['couriers']}
        self.assertEqual(rows[self.ali.id]['trend'], 12.0)
        self.assertEqual(rows[self.marwan.id]['trend'], -10.0)
        self.assertEqual(rows[self.ali.id]['prev_orders_per_day'], 4.0)
        self.assertEqual([c['employee_id'] for c in data['trending']],
                         [self.ali.id], 'النازل لا يدخل قائمة الصاعدين')

    def test_the_courier_profile(self):
        self._seed()
        p = self.Dashboard.get_courier(self.marwan.id, DAY2.isoformat(),
                                       DAY3.isoformat())
        self.assertEqual((p['name'], p['store'], p['rank'], p['ranked']),
                         ('Marwan', 'Ghirnatah', 1, 2))
        self.assertEqual((p['active_days'], p['best_day'],
                          p['best_day_date']), (2, 25, DAY2.isoformat()))
        self.assertEqual([d['date'] for d in p['history']],
                         [DAY3.isoformat(), DAY2.isoformat()],
                         'الأحدث أولاً')
        self.assertEqual([d['hit'] for d in p['history']], [False, True])
        self.assertEqual(p['delivery']['completion_rate'], 100.0)
        self.assertEqual(p['attendance']['present_days'], 2)
        self.assertTrue(p['lines'])
        productivity = next(line for line in p['lines']
                            if line['metric'] == 'orders_per_day')
        self.assertEqual((productivity['value'], productivity['target']),
                         (21.5, 20))
        badges = {b['key']: b for b in p['badges']}
        self.assertEqual(len(badges), 8)
        self.assertTrue(badges['target']['unlocked'])
        self.assertTrue(badges['top']['unlocked'])
        self.assertTrue(badges['clean']['unlocked'])
        self.assertTrue(badges['fast']['unlocked'])
        self.assertFalse(badges['punctual']['unlocked'],
                         'يومان فقط - الانضباط يحتاج خمسة أيام')
        self.assertEqual(badges['punctual']['progress'], 40)
        self.assertEqual(p['badges_unlocked'],
                         sum(b['unlocked'] for b in p['badges']))

        ali = self.Dashboard.get_courier(self.ali.id, DAY2.isoformat(),
                                         DAY3.isoformat())
        ali_badges = {b['key']: b for b in ali['badges']}
        self.assertFalse(ali_badges['clean']['unlocked'])
        self.assertFalse(ali_badges['target']['unlocked'])
        self.assertEqual(ali_badges['target']['progress'], 65)

    def test_a_courier_without_data_in_the_period_is_refused(self):
        self._seed()
        with self.assertRaises(UserError):
            self.Dashboard.get_courier(self.ali.id, DAY1.isoformat(),
                                       DAY1.isoformat())


@tagged('post_install', '-at_install')
class TestShifts(KpiCase):
    """وردية 2 م - 2 ص: طلباتها على يوم بدايتها، ولا غياب قبل نهايتها."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        quiet = cls.env(context=dict(cls.env.context, kpi_no_recompute=True))
        quiet.ref('courier_kpi.indicator_orders_per_day').target = 25
        quiet['courier.kpi.target'].search([]).unlink()
        cls.keeta.with_env(quiet).orders_basis = 'shift'
        cls.marwan = cls._employee('Marwan', '2612345606')
        cls.env['courier.kpi.batch']._receive(cls.keeta, 'staff',
                                              [KEETA_STAFF], 'file')
        cls.Daily = cls.env['courier.kpi.daily']

    def _attendance(self, day, orders, checked_in=True, shift='2:00 م-2:00 ص'):
        text = day.strftime('%d/%m/%Y')
        return {'riderId': 421155, 'date': text, 'arrangeRange': shift,
                'arrangeTimeDuration': '12.00',
                'startWorkTime': text + ', 2:05:00 PM' if checked_in else '',
                'endWorkTime': '',
                'actualAttendanceDuration': '12' if checked_in else '0',
                'deliveryOrderCount': orders}

    def test_a_night_shift_counts_its_orders_on_the_day_it_started(self):
        # 20 طلباً قبل منتصف الليل و7 بعده: لوحة التوصيل تقسمها على يومين،
        # وسجل الوردية يعدّها 27 في يومها - فيبلغ تارقت 25.
        self._daily([self._attendance(DAY1, 27)])
        self._daily([_delivery(421155, 20, 20)], DAY1)
        self._daily([_delivery(421155, 7, 7)], DAY2)   # يوم راحته
        rows = self.Daily.search([('employee_id', '=', self.marwan.id)],
                                 order='date')
        self.assertEqual([(r.orders_delivered, r.shift_orders, r.kpi_orders)
                          for r in rows], [(20, 27, 27), (7, 0, 0)],
                         'طلبات ما بعد منتصف الليل لا تُعدّ مرتين')
        data = self.env['courier.kpi.dashboard'].get_data(
            DAY1.isoformat(), DAY2.isoformat())
        [card] = data['couriers']
        self.assertEqual((card['orders'], card['target'], card['hit'],
                          card['days_hit']), (27, 25, True, 1))
        self.assertEqual(data['delivery']['totals']['delivered'], 27,
                         'جودة التوصيل تبقى على لوحة التوصيل')

        # فلتر يوم البداية وحده: كل اللوحة تعرض 27 - جدول التوصيل وملف
        # المندوب - ومسلَّم اليوم التقويمي (20) عمودٌ ثانوي.
        Dashboard = self.env['courier.kpi.dashboard']
        # يوم الاختبار في المستقبل: نُنهي الوردية، وإلا ظهرت «جارية».
        self.Daily._cron_close_shifts(now=rows[0].shift_end
                                      + dt.timedelta(minutes=5))
        one = Dashboard.get_data(DAY1.isoformat(), DAY1.isoformat())
        self.assertEqual(one['couriers'][0]['orders'], 27)
        [line] = one['delivery']['rows']
        self.assertEqual((line['orders'], line['delivered'], line['running']),
                         (27, 20, False))
        self.assertEqual(one['delivery']['totals']['orders'], 27)
        profile = Dashboard.get_courier(self.marwan.id, DAY1.isoformat(),
                                        DAY1.isoformat())
        [day] = profile['history']
        self.assertEqual((day['orders'], day['delivered'], day['running']),
                         (27, 20, False))

        # بيوم التقويم: 20 ثم 7 - لا يبلغ التارقت في أي يوم.
        self.keeta.with_context(kpi_no_recompute=True).orders_basis = 'day'
        self.assertEqual(rows.mapped('kpi_orders'), [20, 7])

    def test_no_absence_before_the_shift_ends(self):
        day = dt.date.today() + dt.timedelta(days=30)
        self._daily([self._attendance(day, 0, checked_in=False)])
        row = self.Daily.search([('employee_id', '=', self.marwan.id),
                                 ('date', '=', day)])
        self.assertFalse(row.shift_ended)
        self.assertEqual((row.absent_days, row.missed_punches), (0, 0))
        att = self.env['courier.kpi.dashboard'].get_data(
            day.isoformat(), day.isoformat())['attendance']
        self.assertEqual((att['absent'], att['upcoming']), (0, 1))
        self.assertEqual(att['rows'][0]['status'], 'upcoming')

        # بعد نهاية الوردية (2 فجر اليوم التالي) يُعدّ الغياب.
        self.Daily._cron_close_shifts(now=row.shift_end
                                      + dt.timedelta(minutes=5))
        self.assertTrue(row.shift_ended)
        self.assertEqual(row.absent_days, 1)

    def test_a_missing_check_out_waits_for_the_end_of_the_shift(self):
        day = dt.date.today() + dt.timedelta(days=30)
        self._daily([self._attendance(day, 5)])
        row = self.Daily.search([('employee_id', '=', self.marwan.id),
                                 ('date', '=', day)])
        self.assertEqual(row.missed_punches, 0)
        # بدأ ورديته ولم تنتهِ: رقمه «جارٍ» لا نهائي.
        Dashboard = self.env['courier.kpi.dashboard']
        data = Dashboard.get_data(day.isoformat(), day.isoformat())
        self.assertTrue(data['couriers'][0]['running'])
        self.assertEqual(data['totals']['running'], 1)
        [history] = Dashboard.get_courier(self.marwan.id, day.isoformat(),
                                          day.isoformat())['history']
        self.assertTrue(history['running'])
        self.Daily._cron_close_shifts(now=row.shift_end
                                      + dt.timedelta(minutes=5))
        self.assertEqual((row.missed_punches, row.absent_days), (1, 0))
        data = Dashboard.get_data(day.isoformat(), day.isoformat())
        self.assertFalse(data['couriers'][0]['running'])
        self.assertEqual(data['totals']['running'], 0)

    def test_last_nights_running_shift_shows_in_todays_attendance(self):
        """الثالثة فجراً: وردية الأمس 16:00-04:00 جارية وورديات اليوم لم
        تبدأ - فتظهر وردية الأمس في حضور اليوم، لا قائمةٌ كلُّها «لم تبدأ»."""
        Dashboard = self.env['courier.kpi.dashboard']._local()
        today = fields.Date.context_today(Dashboard)
        now = fields.Datetime.now()
        self._daily([self._attendance(today - dt.timedelta(days=1), 9)])
        row = self.Daily.search([('employee_id', '=', self.marwan.id)])
        row.write({'shift_start': now - dt.timedelta(hours=10),
                   'shift_end': now + dt.timedelta(hours=2),
                   'shift_ended': False})
        att = Dashboard.get_data(today.isoformat(),
                                 today.isoformat())['attendance']
        self.assertEqual(att['carried'], 1)
        self.assertEqual((att['rows'][0]['status'], att['rows'][0]['carried']),
                         ('present', True))
        # انتهت ورديته: لا تبقى في حضور اليوم.
        row.write({'shift_end': now - dt.timedelta(minutes=1),
                   'shift_ended': True})
        att = Dashboard.get_data(today.isoformat(),
                                 today.isoformat())['attendance']
        self.assertEqual(att['scheduled'], 0)
