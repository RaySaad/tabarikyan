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

    def test_an_unknown_format_is_refused(self):
        with self.assertRaises(UserError):
            self._wizard(base64.b64encode(b'x'), 'file.pdf',
                         'staff').action_import()
