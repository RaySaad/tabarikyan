# -*- coding: utf-8 -*-
"""دفعة استيراد: ما وصل من الوكيل أو من ملف، محفوظاً خاماً قبل معالجته.

الخامُ يُحفظ أولاً لأن المعالجة قد تخطئ - مفتاحٌ تغيّر اسمه في بوابة
المنصة، أو مندوبٌ لم يُسجَّل بعد - فتُصلَح القراءة وتُعاد المعالجة على
البيانات نفسها بلا سحبٍ جديد. وكل صفٍّ يُعالَج في نقطة حفظٍ وحده: صفٌّ
معطوب لا يُسقط الدفعة.
"""
import json
import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from . import adapters

_logger = logging.getLogger(__name__)

MAX_LOG_LINES = 200


class CourierKpiBatch(models.Model):
    _name = 'courier.kpi.batch'
    _description = 'KPI Import Batch'
    _order = 'id desc'

    name = fields.Char(string='Batch', required=True, readonly=True,
                       default=lambda self: _('New'))
    platform_id = fields.Many2one(
        'courier.kpi.platform', string='Platform', required=True,
        ondelete='restrict', index=True)
    kind = fields.Selection(
        [('staff', 'Couriers'), ('daily', 'Daily Performance')],
        string='Data', required=True)
    source = fields.Selection(
        [('agent', 'Agent'), ('file', 'File'), ('api', 'Rabeh')],
        string='Source',
        required=True, default='file')
    date = fields.Date(
        string='Day',
        help='The day of the daily rows, when the rows do not carry one.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    payload = fields.Text(string='Received Rows', readonly=True)
    row_count = fields.Integer(string='Rows', readonly=True)
    created_count = fields.Integer(string='Created', readonly=True)
    updated_count = fields.Integer(string='Updated', readonly=True)
    error_count = fields.Integer(string='Errors', readonly=True)
    state = fields.Selection(
        [('new', 'Received'), ('done', 'Processed'),
         ('partial', 'Processed with Errors'), ('failed', 'Failed')],
        string='Status', default='new', required=True, readonly=True)
    log = fields.Text(string='Log', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'courier.kpi.batch') or _('New')
        return super().create(vals_list)

    @api.model
    def _receive(self, platform, kind, rows, source, day=None,
                 company=None):
        """مدخلٌ واحد للوكيل والملف: يحفظ الخام ثم يعالج."""
        batch = self.sudo().create({
            'platform_id': platform.id,
            'kind': kind,
            'source': source,
            'date': day or False,
            'company_id': (company or self.env.company).id,
            'payload': json.dumps(rows, ensure_ascii=False, default=str),
            'row_count': len(rows),
        })
        batch._process()
        platform.sudo().last_sync_at = fields.Datetime.now()
        return batch

    def action_process(self):
        for batch in self:
            batch._process()
        return True

    def _process(self):
        self.ensure_one()
        try:
            rows = json.loads(self.payload or '[]')
        except ValueError:
            self.write({'state': 'failed', 'log': _('The rows are not JSON.')})
            return
        if not isinstance(rows, list):
            self.write({'state': 'failed',
                        'log': _('The rows must be a list.')})
            return
        handler = self._process_staff if self.kind == 'staff' \
            else self._process_daily
        created = updated = 0
        errors = []
        touched = self.env['courier.kpi.account']
        for number, row in enumerate(rows, 1):
            try:
                with self.env.cr.savepoint():
                    is_new, account = handler(row)
                    touched |= account
                    created += is_new
                    updated += not is_new
            except Exception as exc:  # صفٌّ واحد لا يُسقط الدفعة
                errors.append('%s %d: %s' % (_('Row'), number, exc))
        if self.kind == 'staff':
            touched.filtered(
                lambda a: a.link_state in ('unlinked', 'review')
            )._match_employee()
        log = '\n'.join(errors[:MAX_LOG_LINES])
        if len(errors) > MAX_LOG_LINES:
            log += '\n…'
        self.write({
            'created_count': created,
            'updated_count': updated,
            'error_count': len(errors),
            'log': log or False,
            'state': 'done' if not errors else (
                'partial' if created or updated else 'failed'),
        })

    def _account(self, ref, name=False):
        Account = self.env['courier.kpi.account'].sudo()
        account = Account.search([('platform_id', '=', self.platform_id.id),
                                  ('external_ref', '=', ref)], limit=1)
        if account:
            return False, account
        return True, Account.create({
            'platform_id': self.platform_id.id,
            'external_ref': ref,
            'name': name,
            'company_id': self.company_id.id,
        })

    def _process_staff(self, row):
        vals = adapters.staff_values(row)
        is_new, account = self._account(vals['external_ref'], vals['name'])
        # الموظف المربوط لا يُمسّ: الصف يحدّث ما تعرفه المنصة وحده.
        account.write({k: v for k, v in vals.items() if k != 'external_ref'})
        return is_new, account

    def _account_by_name(self, name):
        """لوحة التوصيل تسمّي المندوب ولا ترقّمه: «MARWAN HASAN». يُطابَق
        باسمه الكامل في المنصة، ثم باسمه المختصر. والملتبس يُرفض ولا يُخمَّن."""
        key = adapters.name_key(name)
        accounts = self.env['courier.kpi.account'].sudo().search(
            [('platform_id', '=', self.platform_id.id)])
        for field in ('full_name', 'name'):
            found = accounts.filtered(
                lambda a: adapters.name_key(a[field]) == key)
            if len(found) == 1:
                return found
            if len(found) > 1:
                raise ValueError(_('More than one courier is named "%s" on '
                                   'this platform.') % name)
        raise ValueError(_('No courier named "%s" on this platform yet - '
                           'import the couriers first.') % name)

    def _process_daily(self, row):
        ref, name, day, vals = adapters.daily_values(row, self.date)
        if ref:
            _new_account, account = self._account(ref, name)
        else:
            account = self._account_by_name(name)
        Daily = self.env['courier.kpi.daily'].sudo()
        line = Daily.search([('account_id', '=', account.id),
                             ('date', '=', day)], limit=1)
        vals['batch_id'] = self.id
        # طلبات لوحة التوصيل أدقُّ من عدّاد الحضور: إن وصلت لليوم فلا يكتب
        # فوقها صفُّ حضورٍ لاحق.
        if line and line.orders_pushed and 'orders_pushed' not in vals:
            vals.pop('orders_delivered', None)
        if line:
            line.write(vals)
            return False, account
        Daily.create(dict(vals, account_id=account.id, date=day))
        return True, account

    def action_open_rows(self):
        self.ensure_one()
        if self.kind == 'staff':
            raise UserError(_('Courier batches update accounts, not daily '
                              'rows.'))
        action = self.env['ir.actions.act_window']._for_xml_id(
            'courier_kpi.action_courier_kpi_daily')
        action['domain'] = [('batch_id', '=', self.id)]
        return action
