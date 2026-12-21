# -*- coding: utf-8 -*-
import datetime as dt

from odoo.tests import TransactionCase, tagged

from odoo.addons.courier_kpi.models import adapters
from odoo.addons.courier_kpi.models.account import (
    mask_like, mobile_matches)

from .common import KEETA_STAFF


@tagged('post_install', '-at_install')
class TestAdapters(TransactionCase):

    def test_keeta_staff_row_is_read(self):
        vals = adapters.staff_values(KEETA_STAFF)
        self.assertEqual(vals['external_ref'], '421155',
                         'رقم المندوب هو riderId لا staffId')
        self.assertEqual(vals['staff_code'], '49377')
        self.assertEqual(vals['identity_masked'], '26******06')
        self.assertEqual(vals['platform_state'], 'active')
        self.assertEqual(vals['store'], 'Riyadh002-Ghirnatah')
        self.assertFalse(vals['left_on'], 'resignTime صفر يعني لم يغادر')
        # 1797439412948 ملّي = 2026-12-16 19:43 بتوقيت الرياض
        self.assertEqual(vals['joined_on'], dt.date(2026, 12, 16))

    def test_exported_file_headers_read_like_json_keys(self):
        """عنوان العمود في ملف Excel ومفتاح JSON يُطبَّعان إلى شيءٍ واحد."""
        vals = adapters.staff_values({
            'courier ID': 421155.0, 'Name': 'MARWAN',
            'MIS account': 'km_MARWANHASAN', 'Mobile number': '966_57*****90',
            'Employment status': 'Employed',
            'Registration time': '16 Dec 2026 at 19:43:32',
        })
        self.assertEqual(vals['external_ref'], '421155')
        self.assertEqual(vals['login'], 'km_MARWANHASAN')
        self.assertEqual(vals['joined_on'], dt.date(2026, 12, 16))
        ref, name, day, daily = adapters.daily_values({
            'Courier ID': '421155', 'Rider Name': 'MARWAN',
            'Total Delivery Orders': '23',
            'Actual Attendance Days': 1,
            'Required Attendance Duration (hours)': '10',
            'Actual Attendance Duration (hours)': '9.5',
            'Late arrival count': '1',
        }, dt.date(2026, 12, 16))
        self.assertEqual((ref, day), ('421155', dt.date(2026, 12, 16)))
        # «Total Delivery Orders» عمودُ ملف الحضور: طلبات الوردية.
        self.assertEqual(daily['shift_orders'], 23)
        self.assertTrue(daily['has_shift_orders'])
        self.assertEqual(daily['worked_hours'], 9.5)
        self.assertEqual(daily['required_hours'], 10.0)
        self.assertEqual(daily['late_count'], 1)

    def test_keeta_daily_summary_row_is_derived(self):
        """صف «التجميع اليومي» الحقيقي: مُدَدٌ ونصوص لا أعداد (المفاتيح
        مؤكَّدة في 2026-12-17، والقيم مختلَقة)."""
        row = {
            'riderId': 32372, 'riderName': 'Waael Nasser',
            'riderIdentityId': '26******24', 'date': '17/12/2026',
            'arrangeRange': '2:00 م-2:00 ص', 'arrangeTimeDuration': '12.00',
            'startWorkTime': '١٦/١٢/٢٠٢٦، 12:25:51 م', 'endWorkTime': '',
            'actualAttendanceDuration': '9.5', 'leaveDuration': '0',
            'arriveLateDuration': '0.43', 'leaveEarlyDuration': '0',
            'effectiveAttendanceDuration': '9', 'deliveryOrderCount': 14,
            'status': 10, 'statusDesc': 'متأخر', 'siteId': 23,
        }
        ref, _name, day, vals = adapters.daily_values(
            row, today=dt.date(2026, 12, 18),
            now=dt.datetime(2026, 12, 18, 9, 0))
        self.assertEqual((ref, day), ('32372', dt.date(2026, 12, 17)))
        self.assertEqual(vals['required_hours'], 12.0)
        self.assertEqual(vals['required_days'], 1.0)
        self.assertEqual(vals['present_days'], 1.0)
        # عدّاد الحضور طلباتُ الوردية، لا طلبات يوم التقويم.
        self.assertEqual(vals['shift_orders'], 14)
        self.assertNotIn('orders_delivered', vals)
        # «2:00 م-2:00 ص» يوم 17: من 11:00 إلى 23:00 بتوقيت UTC.
        self.assertEqual((vals['shift_start'], vals['shift_end']),
                         (dt.datetime(2026, 12, 17, 11, 0),
                          dt.datetime(2026, 12, 17, 23, 0)))
        self.assertTrue(vals['shift_ended'])
        self.assertEqual(vals['late_minutes'], 25.8, '0.43 ساعة = 25.8 دقيقة')
        self.assertEqual(vals['late_count'], 1)
        self.assertEqual(vals['early_leave_count'], 0)
        # 12:25:51 م بتوقيت الرياض = 09:25:51 UTC، والأرقام العربية تُقرأ
        self.assertEqual(vals['check_in'], dt.datetime(2026, 12, 16, 9, 25, 51))
        self.assertFalse(vals['check_out'])
        self.assertEqual(vals['missed_punches'], 1,
                         'دخل ولم ينصرف في يومٍ انتهى')
        self.assertEqual(vals['shift'], '2:00 م-2:00 ص')
        self.assertEqual(vals['attendance_status'], 'متأخر')
        # اليوم الجاري لم ينتهِ دوامه: لا بصمة ناقصة بعد.
        _r, _n, _d, today_vals = adapters.daily_values(
            row, today=dt.date(2026, 12, 17),
            now=dt.datetime(2026, 12, 17, 20, 0))
        self.assertEqual(today_vals['missed_punches'], 0)
        self.assertFalse(today_vals['shift_ended'])
        # بعد منتصف الليل والوردية لم تنتهِ (02:00): لا بصمة ناقصة بعد.
        _r, _n, _d, night = adapters.daily_values(
            row, today=dt.date(2026, 12, 18),
            now=dt.datetime(2026, 12, 17, 22, 30))
        self.assertEqual(night['missed_punches'], 0)
        self.assertFalse(night['shift_ended'])

    def test_the_shift_window_is_read_in_both_languages(self):
        day = dt.date(2026, 12, 17)
        self.assertEqual(adapters.shift_window('08:00-20:00', day),
                         (dt.datetime(2026, 12, 17, 5, 0),
                          dt.datetime(2026, 12, 17, 17, 0)))
        self.assertEqual(adapters.shift_window('6:00 PM - 2:00 AM', day),
                         (dt.datetime(2026, 12, 17, 15, 0),
                          dt.datetime(2026, 12, 17, 23, 0)))
        self.assertEqual(adapters.shift_window('٤:٠٠ م-١٢:٠٠ ص', day),
                         (dt.datetime(2026, 12, 17, 13, 0),
                          dt.datetime(2026, 12, 17, 21, 0)))
        self.assertEqual(adapters.shift_window('', day), (None, None))
        self.assertEqual(adapters.shift_window('Rest day', day),
                         (None, None))

    def test_an_absent_scheduled_courier(self):
        _r, _n, _d, vals = adapters.daily_values({
            'riderId': 1, 'date': '17/12/2026', 'arrangeTimeDuration': '12.00',
            'startWorkTime': '', 'actualAttendanceDuration': '0'})
        self.assertEqual((vals['required_days'], vals['present_days']),
                         (1.0, 0.0))
        self.assertFalse(vals['check_in'])

    def test_hidden_direction_marks_do_not_sink_the_row(self):
        """العيب الذي وقع فعلاً: نصُّ البوابة بالعربية يحمل علامات اتجاه
        ومسافاتٍ خاصة لا تُرى، ففشل تحليل الوقت ورُفض الصف كلُّه."""
        self.assertEqual(
            adapters.portal_datetime('\u200f17/12/2026\u060c 1:18:49\u00a0\u0645'),
            dt.datetime(2026, 12, 17, 10, 18, 49))
        self.assertEqual(
            adapters.portal_datetime('\u061c17/12/2026\u060c\u202f8:44:14\u202f\u0635'),
            dt.datetime(2026, 12, 17, 5, 44, 14))
        _r, _n, _d, vals = adapters.daily_values({
            'riderId': 1, 'date': '17/12/2026', 'arrangeTimeDuration': '12.00',
            'startWorkTime': 'unreadable', 'actualAttendanceDuration': '0'})
        self.assertEqual(vals['present_days'], 1.0,
                         'وقتٌ لا يُقرأ لا يُضيّع حضور اليوم')
        self.assertFalse(vals['check_in'])

    def test_portal_times_in_english_too(self):
        self.assertEqual(adapters.portal_datetime('17/12/2026, 9:30:17 AM'),
                         dt.datetime(2026, 12, 17, 6, 30, 17))
        # البوابة بالإنجليزية - وهي لغة متصفح الوكيل: «17 Dec 2026 at 13:10:29»
        self.assertEqual(adapters.portal_datetime('17 Dec 2026 at 13:10:29'),
                         dt.datetime(2026, 12, 17, 10, 10, 29))
        # 12/05 يومٌ أم شهر؟ اليوم المطلوب يحسم.
        self.assertEqual(
            adapters.portal_datetime('12/05/2026, 1:10:29 PM',
                                     near=dt.date(2026, 12, 5)),
            dt.datetime(2026, 12, 5, 10, 10, 29))
        self.assertIsNone(adapters.portal_datetime(''))

    def test_delivery_board_row_from_the_agent(self):
        """ما يقرؤه الوكيل من لوحة التوصيل: رموز الحقول ونصوصٌ رقمية و«null»."""
        ref, name, day, vals = adapters.daily_values({
            'rider_id': '415225', 'rider_name': 'MARWAN HASAN',
            'transport_push_order_num': '26', 'transport_end_order_num': '26',
            'transport_supplier_timeout_order_num': '1',
            'transport_supplier_delivery_case_num': 'null',
            'fast_15min_delivery_order_ratio': '0.5769230769230769',
            'fast_transport_end_30min_order_num': '23',
            'order_avg_transport_road_interval': '15.0372955000',
        }, default_date=dt.date(2026, 12, 16))
        self.assertEqual((ref, day), ('415225', dt.date(2026, 12, 16)))
        self.assertEqual(vals['orders_delivered'], 26)
        self.assertEqual(vals['orders_pushed'], 26)
        self.assertEqual(vals['late_orders'], 1)
        self.assertEqual(vals['complaint_orders'], 0)
        self.assertEqual(vals['orders_15min'], 15)
        self.assertEqual(vals['orders_30min'], 23)
        self.assertAlmostEqual(vals['delivery_minutes'], 390.97, places=2)
        self.assertNotIn('present_days', vals,
                         'صف التوصيل لا يمسّ الحضور')

    def test_a_row_without_courier_or_date_is_refused(self):
        with self.assertRaises(ValueError):
            adapters.staff_values({'name': 'x'})
        with self.assertRaises(ValueError):
            adapters.daily_values({'riderId': 1})

    def test_masks(self):
        self.assertEqual(mask_like('26******06'), '26______06')
        self.assertEqual(mask_like('2612345606'), '2612345606')
        self.assertIsNone(mask_like('**********'), 'قناعٌ بلا رقمٍ لا يُضيّق')
        self.assertIsNone(mask_like('n/a'))
        self.assertTrue(mobile_matches('966_57*****90', '0571234590'))
        self.assertTrue(mobile_matches('966_57*****90', '+966 57 123 4590'))
        self.assertFalse(mobile_matches('966_57*****90', '0551234590'))
