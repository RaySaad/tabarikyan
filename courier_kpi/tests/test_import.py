# -*- coding: utf-8 -*-
import base64
import datetime as dt
import io

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import KpiCase


def _xlsx(matrix):
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    for row in matrix:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return base64.b64encode(out.getvalue())


@tagged('post_install', '-at_install')
class TestImportFile(KpiCase):

    def _wizard(self, content, filename, kind, day=None):
        return self.env['courier.kpi.import.wizard'].create({
            'platform_id': self.keeta.id, 'kind': kind, 'date': day,
            'file': content, 'filename': filename,
        })

    def test_the_portal_couriers_export_links_by_iqama(self):
        marwan = self._employee('Marwan', '2612345606')
        content = _xlsx([
            ['Courier list exported 2026-12-16'],  # عنوانٌ فوق الجدول
            ['Serial number', 'Name', 'Staff Code', 'courier ID',
             'MIS account', 'Mobile number', 'ID Number', 'Employment status'],
            [1, 'MARWAN', 49377, 421155, 'km_MARWANHASAN', '966_57*****90',
             '26******06', 'Employed'],
        ])
        action = self._wizard(content, 'staff.xlsx', 'staff').action_import()
        batch = self.env['courier.kpi.batch'].browse(action['res_id'])
        self.assertEqual(batch.state, 'done', batch.log)
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(account.employee_id, marwan)

    def test_a_daily_csv_uses_the_chosen_day(self):
        content = base64.b64encode(
            'Courier ID,Rider Name,Total Delivery Orders\n'
            '421155,MARWAN,17\n,,\n'.encode('utf-8-sig'))
        action = self._wizard(content, 'day.csv', 'daily',
                              dt.date(2026, 12, 3)).action_import()
        row = self.env['courier.kpi.daily'].search(
            [('batch_id', '=', action['res_id'])])
        self.assertEqual(row.date, dt.date(2026, 12, 3))
        self.assertEqual(row.orders_delivered, 17)

    def test_a_bad_row_does_not_sink_the_file(self):
        content = base64.b64encode(
            b'Courier ID,Total Delivery Orders\n421155,5\n,7\n')
        action = self._wizard(content, 'day.csv', 'daily',
                              dt.date(2026, 12, 3)).action_import()
        batch = self.env['courier.kpi.batch'].browse(action['res_id'])
        self.assertEqual(batch.state, 'partial')
        self.assertEqual((batch.created_count, batch.error_count), (1, 1))
        self.assertIn('2', batch.log)

    def test_the_delivery_indicators_download_matches_couriers_by_name(self):
        """ملف Download من لوحة التوصيل: لا رقم للمندوب، اسمه الكامل فقط."""
        self._staff([
            {'riderId': 421155, 'name': 'MARWAN', 'firstName': 'MARWAN',
             'secondName': 'HASAN', 'identityId': '26******06'},
            {'riderId': 63303, 'name': 'Md Robel', 'identityId': '25******00'},
        ])
        head = ['Vendor', 'Courier', 'Store', 'Push-to-delivery orders',
                'Orders delivered', 'Vendor-delivery late orders',
                'Vendor major delayed orders', 'Vendor on_time delivery rate',
                'Vendor pre-marked as delivered orders',
                'Vendor-delivery negative feedback orders',
                'Vendor-delivery positive feedback orders',
                'Total valid order time', '30-min delivery orders',
                '30-min delivery rate', '15-min delivery rate',
                '20-min delivery rate', 'Avg. delivery duration per order']
        content = _xlsx([head,
            ['tabari kyan', 'MARWAN HASAN', 'Riyadh0002', 8, 8, 2, 1, 0.75,
             0, 0, 1, 120.5, 7, 0.875, 0.5, 0.75, 12.5],
            ['tabari kyan', 'Md Robel', 'Riyadh0017', 16, 15, 0, 0, 1,
             0, 0, 1, 235.2, 13, 0.866, 0.6, 0.866, 12.85]])
        action = self._wizard(content, 'delivery.xlsx', 'daily',
                              dt.date(2026, 12, 17)).action_import()
        batch = self.env['courier.kpi.batch'].browse(action['res_id'])
        self.assertEqual(batch.state, 'done', batch.log)
        marwan = self.env['courier.kpi.daily'].search(
            [('account_id.external_ref', '=', '421155')])
        self.assertEqual((marwan.orders_pushed, marwan.orders_delivered,
                          marwan.late_orders, marwan.major_delay_orders),
                         (8, 8, 2, 1))
        self.assertEqual((marwan.orders_15min, marwan.orders_20min,
                          marwan.orders_30min), (4, 6, 7))
        self.assertEqual(marwan.delivery_minutes, 100.0, '12.5 × 8 طلبات')
        # حضورٌ يصل بعدها لا يمحو طلبات لوحة التوصيل
        self.Batch._receive(self.keeta, 'daily', [{
            'riderId': 421155, 'date': '17/12/2026',
            'arrangeTimeDuration': '12.00', 'deliveryOrderCount': 0,
            'startWorkTime': '17 Dec 2026 at 13:10:29'}], 'agent')
        self.assertEqual(marwan.orders_delivered, 8)
        self.assertTrue(marwan.check_in)
        self.assertEqual(marwan.present_days, 1.0)

    def test_an_unknown_or_ambiguous_name_is_refused_not_guessed(self):
        self._staff([{'riderId': 1, 'name': 'Ali'}, {'riderId': 2, 'name': 'Ali'}])
        batch = self.Batch._receive(self.keeta, 'daily', [
            {'Courier': 'Ali', 'Orders delivered': 3},
            {'Courier': 'Nobody', 'Orders delivered': 3}], 'file',
            day=dt.date(2026, 12, 17))
        self.assertEqual((batch.state, batch.error_count), ('failed', 2))
        self.assertIn('More than one', batch.log)

    def test_an_unknown_format_is_refused(self):
        with self.assertRaises(UserError):
            self._wizard(base64.b64encode(b'x'), 'file.pdf',
                         'staff').action_import()
