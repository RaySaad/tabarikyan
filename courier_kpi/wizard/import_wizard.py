# -*- coding: utf-8 -*-
"""رفع ملفٍ مصدَّر من بوابة المنصة (Excel أو CSV).

هو طريق اليوم الأول قبل الوكيل، وطريق كل منصةٍ لا تسمح بالسحب الآلي.
الملف يصير صفوفاً بعناوين أعمدته، ثم يدخل الدفعة نفسها التي يدخلها
الوكيل - فلا قراءتان مختلفتان للمنصة الواحدة.
"""
import base64
import csv
import io

from odoo import fields, models, _
from odoo.exceptions import UserError

MAX_FILE = 15 * 1024 * 1024


def _rows_from_matrix(matrix):
    """أول صفٍّ فيه خانتان فأكثر هو العناوين: التقارير تبدأ أحياناً
    بعنوانٍ أو تاريخٍ فوق الجدول."""
    matrix = [list(r) for r in matrix]
    start = next((i for i, r in enumerate(matrix)
                  if sum(1 for c in r if c not in (None, '')) >= 2), None)
    if start is None:
        return []
    heads, seen = [], set()
    for number, head in enumerate(matrix[start], 1):
        name = str(head).strip() if head not in (None, '') \
            else 'column_%d' % number
        base, n = name, 2
        while name in seen:
            name, n = '%s (%d)' % (base, n), n + 1
        seen.add(name)
        heads.append(name)
    rows = []
    for values in matrix[start + 1:]:
        if not any(v not in (None, '') for v in values):
            continue
        rows.append({h: (values[i] if i < len(values) else None)
                     for i, h in enumerate(heads)})
    return rows


def read_table(env, content, filename):
    name = (filename or '').lower()
    if name.endswith(('.xlsx', '.xlsm')):
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(content), read_only=True,
                             data_only=True)
        sheet = book.worksheets[0]
        return _rows_from_matrix(sheet.iter_rows(values_only=True))
    if name.endswith('.csv'):
        for encoding in ('utf-8-sig', 'cp1256'):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise UserError(env._('The CSV file encoding is not recognised.'))
        try:
            dialect = csv.Sniffer().sniff(text[:5000], ',;\t')
        except csv.Error:
            dialect = csv.excel
        return _rows_from_matrix(csv.reader(io.StringIO(text), dialect))
    raise UserError(env._('Upload an Excel (.xlsx) or CSV file.'))


class CourierKpiImportWizard(models.TransientModel):
    _name = 'courier.kpi.import.wizard'
    _description = 'Import Platform File'

    platform_id = fields.Many2one(
        'courier.kpi.platform', string='Platform', required=True)
    kind = fields.Selection(
        [('staff', 'Couriers'), ('daily', 'Daily Performance')],
        string='Data', required=True, default='staff')
    date = fields.Date(
        string='Day',
        help='The day the file covers, for daily files without a date '
             'column.')
    file = fields.Binary(string='File', required=True)
    filename = fields.Char(string='File Name')

    def action_import(self):
        self.ensure_one()
        content = base64.b64decode(self.file or b'')
        if len(content) > MAX_FILE:
            raise UserError(_('The file is larger than 15 MB.'))
        rows = read_table(self.env, content, self.filename)
        if not rows:
            raise UserError(_('No rows were found in the file.'))
        batch = self.env['courier.kpi.batch']._receive(
            self.platform_id, self.kind, rows, 'file', day=self.date,
            company=self.platform_id.company_id)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Import Batch'),
            'res_model': 'courier.kpi.batch',
            'res_id': batch.id,
            'view_mode': 'form',
            'target': 'current',
        }
