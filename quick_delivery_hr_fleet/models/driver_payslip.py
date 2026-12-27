# -*- coding: utf-8 -*-
"""مسيّرُ راتب المندوب في تطبيقه.

يُقرأ من قسائم الرواتب (hr.payslip) إن كان تطبيقُ الرواتب مثبّتاً -
رواتبُ أودو أو om_hr_payroll، فكلاهما يحمل النموذجَ نفسه بأسطره
ورموزها. ولا اعتمادَ عليه في البيان: بلا رواتب يقول الخادم "غير متاح"
فلا يظهر القسمُ أصلاً.

ولا تظهر إلا القسائمُ المعتمدة: المسودةُ رقمٌ قد يتغيّر، والمندوبُ
الذي رأى راتباً أعلى ثم قبض أقلّ يسأل عن الفرق لا عن السبب.
"""
from odoo import SUPERUSER_ID, fields, models

HIDDEN_STATES = ('draft', 'verify', 'cancel')
SUMMARY_CODES = ('GROSS', 'NET', 'BASIC_TOTAL')
MAX_SLIPS = 12


class QuickDeliveryDriverPayslip(models.Model):
    _inherit = 'quick.delivery.driver'

    def _qd_payslip_env(self):
        env = self.env(user=SUPERUSER_ID)
        return env['hr.payslip'] if 'hr.payslip' in env else None

    def _qd_payslips_payload(self):
        self.ensure_one()
        Slip = self._qd_payslip_env()
        employee = self.sudo().employee_id
        if Slip is None:
            return {'available': False, 'payslips': []}
        if not employee:
            return {'available': True, 'payslips': []}
        slips = Slip.search([('employee_id', '=', employee.id),
                             ('state', 'not in', HIDDEN_STATES)],
                            order='date_to desc, id desc', limit=MAX_SLIPS)
        return {'available': True,
                'payslips': [self._qd_payslip_row(slip) for slip in slips]}

    def _qd_payslip_row(self, slip):
        lines = slip.line_ids
        if lines and 'appears_on_payslip' in lines._fields:
            lines = lines.filtered('appears_on_payslip')
        earnings, deductions = [], []
        net = None
        for line in lines.sorted(lambda rec: (rec.sequence
                                              if 'sequence' in rec._fields
                                              else 0)):
            code = (line.code or '').upper()
            category = (line.category_id.code or '').upper() \
                if 'category_id' in line._fields else ''
            if code == 'NET' or category == 'NET':
                net = line.total
                continue
            if code in SUMMARY_CODES or category in ('GROSS',):
                continue
            if not line.total:
                continue
            row = {'name': line.name, 'amount': round(abs(line.total), 2)}
            (deductions if line.total < 0 else earnings).append(row)
        if net is None:
            net = sum(row['amount'] for row in earnings) \
                - sum(row['amount'] for row in deductions)
        return {
            'id': slip.id,
            'name': slip.number or slip.name or '',
            'date_from': fields.Date.to_string(slip.date_from),
            'date_to': fields.Date.to_string(slip.date_to),
            'state': slip.state,
            'net': round(net, 2),
            'earnings': earnings,
            'deductions': deductions,
            'currency': slip.company_id.currency_id.symbol or 'ر.س',
        }

    def _qd_payslip_pdf(self, slip_id):
        """ملفُّ القسيمة بتقرير تطبيق الرواتب نفسه - لقسيمته هو وحده."""
        self.ensure_one()
        Slip = self._qd_payslip_env()
        employee = self.sudo().employee_id
        if Slip is None or not employee:
            return None
        slip = Slip.search([('id', '=', slip_id),
                            ('employee_id', '=', employee.id),
                            ('state', 'not in', HIDDEN_STATES)], limit=1)
        if not slip:
            return None
        Report = self.env['ir.actions.report'].with_user(SUPERUSER_ID)
        report = Report.search([('model', '=', 'hr.payslip'),
                                ('report_type', '=', 'qweb-pdf')],
                               order='id', limit=1)
        if not report:
            return None
        content, _kind = Report._render_qweb_pdf(report.report_name,
                                                 res_ids=slip.ids)
        return content
