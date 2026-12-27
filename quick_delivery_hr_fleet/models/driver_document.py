# -*- coding: utf-8 -*-
"""وثائق المندوب وتنبيهات انتهائها.

الإقامةُ والرخصةُ والاستمارةُ والتأمينُ والفحصُ الدوري: وثيقةٌ تنتهي
فيُوقَف المندوبُ في نقطة تفتيش، أو تُحجز مركبته، أو تُفرض غرامة. وكان
الانتهاءُ يُعرف يومَ يقع. هنا لكلّ وثيقةٍ تاريخُها، وتنبيهٌ على جوال
المندوب قبل شهر وأسبوعين وأسبوع ويوم، ونشاطٌ عند الموارد البشرية.

والمندوبُ يرفع صورةَ الوثيقة المجدّدة من تطبيقه، فلا تُستبدل القديمةُ
حتى يعتمدها الموظّف: صورةٌ لا تُقرأ أو تاريخٌ خاطئ لا يُطفئ التنبيه.
"""
import base64
import logging
from datetime import timedelta

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype

_logger = logging.getLogger(__name__)

DOC_TYPES = [
    ('iqama', 'الإقامة'),
    ('national_id', 'الهوية الوطنية'),
    ('driving_license', 'رخصة القيادة'),
    ('vehicle_registration', 'استمارة المركبة'),
    ('vehicle_insurance', 'تأمين المركبة'),
    ('periodic_inspection', 'الفحص الدوري'),
    ('operating_card', 'بطاقة التشغيل'),
    ('health_card', 'الشهادة الصحية'),
    ('passport', 'جواز السفر'),
    ('other', 'أخرى'),
]
# أيامُ التنبيه قبل الانتهاء. والصفرُ يومُ الانتهاء وما بعده.
ALERT_DAYS = (30, 14, 7, 1, 0)
EXPIRING_DAYS = 30
NO_ALERT = 999
MAX_FILE_BYTES = 8 * 1024 * 1024
ALLOWED_MIMES = ('image/jpeg', 'image/png', 'image/webp', 'image/heic',
                 'image/heif', 'application/pdf')


class QdDriverDocument(models.Model):
    _name = 'qd.driver.document'
    _description = 'وثيقة المندوب'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date asc, id'
    _rec_name = 'display_label'

    driver_id = fields.Many2one(
        'quick.delivery.driver', string='المندوب', required=True,
        index=True, ondelete='cascade', tracking=True)
    employee_id = fields.Many2one(
        related='driver_id.employee_id', store=True, string='الموظف')
    doc_type = fields.Selection(DOC_TYPES, string='نوع الوثيقة',
                                required=True, tracking=True)
    display_label = fields.Char(compute='_compute_display_label',
                                string='الوثيقة')
    number = fields.Char(string='رقم الوثيقة', tracking=True)
    expiry_date = fields.Date(string='تاريخ الانتهاء', tracking=True,
                              index=True)
    file = fields.Binary(string='صورة الوثيقة', attachment=True)
    file_name = fields.Char(string='اسم الملف')
    notes = fields.Text(string='ملاحظات')
    active = fields.Boolean(default=True)

    status = fields.Selection([
        ('valid', 'سارية'),
        ('expiring', 'تنتهي قريباً'),
        ('expired', 'منتهية'),
        ('no_expiry', 'بلا تاريخ'),
    ], string='الحالة', compute='_compute_status', search='_search_status')
    days_left = fields.Integer(string='الأيام المتبقية',
                               compute='_compute_status')
    # آخرُ حدٍّ نُبّه عليه (30، 14، 7، 1، 0) - فلا يتكرّر التنبيه يومياً.
    alert_level = fields.Integer(default=NO_ALERT, copy=False)

    # النسخةُ المجدّدة من التطبيق - لا تحلّ محلّ القديمة قبل الاعتماد.
    pending_file = fields.Binary(string='النسخة المرفوعة', attachment=True,
                                 copy=False)
    pending_file_name = fields.Char(copy=False)
    pending_number = fields.Char(string='الرقم المرفوع', copy=False)
    pending_expiry = fields.Date(string='الانتهاء المرفوع', copy=False)
    pending_at = fields.Datetime(string='رُفعت في', copy=False, readonly=True)
    has_pending = fields.Boolean(string='بانتظار الاعتماد',
                                 compute='_compute_has_pending', store=True)
    reject_reason = fields.Char(string='سبب الرفض', copy=False)

    @api.depends('doc_type', 'number')
    def _compute_display_label(self):
        labels = dict(DOC_TYPES)
        for rec in self:
            label = labels.get(rec.doc_type, '')
            rec.display_label = ('%s %s' % (label, rec.number)).strip() \
                if rec.number else label

    @api.depends('expiry_date')
    def _compute_status(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.expiry_date:
                rec.status = 'no_expiry'
                rec.days_left = 0
                continue
            days = (rec.expiry_date - today).days
            rec.days_left = days
            if days < 0:
                rec.status = 'expired'
            elif days <= EXPIRING_DAYS:
                rec.status = 'expiring'
            else:
                rec.status = 'valid'

    def _search_status(self, operator, value):
        if operator not in ('=', 'in'):
            raise UserError(_('بحثٌ غير مدعوم على حالة الوثيقة.'))
        values = [value] if operator == '=' else list(value)
        today = fields.Date.context_today(self)
        soon = today + timedelta(days=EXPIRING_DAYS)
        parts = []
        for item in values:
            if item == 'expired':
                parts.append([('expiry_date', '<', today)])
            elif item == 'expiring':
                parts.append(['&', ('expiry_date', '>=', today),
                              ('expiry_date', '<=', soon)])
            elif item == 'valid':
                parts.append([('expiry_date', '>', soon)])
            elif item == 'no_expiry':
                parts.append([('expiry_date', '=', False)])
        if not parts:
            return [('id', '=', 0)]
        domain = parts[0]
        for part in parts[1:]:
            domain = ['|'] + domain + part
        return domain

    @api.depends('pending_at')
    def _compute_has_pending(self):
        for rec in self:
            rec.has_pending = bool(rec.pending_at)

    def write(self, vals):
        # تاريخٌ جديد يبدأ دورةَ تنبيهٍ جديدة.
        if 'expiry_date' in vals:
            vals = dict(vals, alert_level=NO_ALERT)
        return super().write(vals)

    # ------------------------------------------------------------------
    # من الموارد البشرية
    # ------------------------------------------------------------------
    def action_approve_renewal(self):
        for rec in self:
            if not rec.has_pending:
                continue
            vals = {'pending_file': False, 'pending_file_name': False,
                    'pending_number': False, 'pending_expiry': False,
                    'pending_at': False, 'reject_reason': False}
            if rec.pending_file:
                vals['file'] = rec.pending_file
                vals['file_name'] = rec.pending_file_name
            if rec.pending_expiry:
                vals['expiry_date'] = rec.pending_expiry
            if rec.pending_number:
                vals['number'] = rec.pending_number
            rec.write(vals)
            rec._qd_sync_employee()
            rec.activity_feedback(['mail.mail_activity_data_todo'])
            rec.message_post(body=_('اعتُمدت النسخة المجدّدة.'))
            rec._qd_notify(_('اعتُمدت %s - شكراً لتحديثها.')
                           % rec.display_label)
        return True

    def action_reject_renewal(self):
        for rec in self:
            if not rec.has_pending:
                continue
            if not rec.reject_reason:
                raise UserError(_('اكتب سبب الرفض أولاً: يصل المندوبَ '
                                  'ليُعيد الرفع صحيحاً.'))
            reason = rec.reject_reason
            rec.write({'pending_file': False, 'pending_file_name': False,
                       'pending_number': False, 'pending_expiry': False,
                       'pending_at': False})
            rec.activity_feedback(['mail.mail_activity_data_todo'])
            rec.message_post(body=_('رُفضت النسخة المرفوعة: %s') % reason)
            rec._qd_notify(_('رُفضت صورة %(doc)s: %(reason)s - أعد رفعها '
                             'من «ملفي».')
                           % {'doc': rec.display_label, 'reason': reason})
        return True

    def _qd_sync_employee(self):
        """الإقامةُ لها تاريخٌ في ملف الموظف (التوظيف): يبقيان واحداً."""
        self.ensure_one()
        employee = self.employee_id
        if self.doc_type != 'iqama' or not employee:
            return
        vals = {}
        if 'iqama_expiry_date' in employee._fields and self.expiry_date:
            vals['iqama_expiry_date'] = self.expiry_date
        if self.number and not employee.identification_id:
            vals['identification_id'] = self.number
        if vals:
            employee.sudo().write(vals)

    def _qd_hr_user(self):
        """من يُسنَد إليه نشاطُ الوثيقة: مديرُ إجازات الموظف ثم مديرُه."""
        self.ensure_one()
        employee = self.employee_id
        if not employee:
            return self.env['res.users']
        return (employee.leave_manager_id
                or employee.parent_id.user_id
                or self.env['res.users'])

    def _qd_todo(self, summary, note=''):
        self.ensure_one()
        user = self._qd_hr_user()
        if not user:
            return
        self.sudo().activity_schedule(
            'mail.mail_activity_data_todo', user_id=user.id,
            summary=summary, note=note)

    def _qd_notify(self, body):
        self.ensure_one()
        self.env['quick.delivery.push'].sudo()._enqueue(
            self.driver_id, _('وثائقي'), body, url='/driver#profile',
            kind='request')

    # ------------------------------------------------------------------
    # التنبيهات اليومية
    # ------------------------------------------------------------------
    @api.model
    def _qd_level_for(self, days):
        """أصغرُ حدٍّ لا يقلّ عن الأيام المتبقية - أو لا شيء قبل الشهر."""
        if days > ALERT_DAYS[0]:
            return None
        if days < 0:
            return -1       # انتهت: تنبيهٌ واحدٌ بعد الانتهاء
        return min(level for level in ALERT_DAYS if level >= days)

    @api.model
    def _cron_qd_document_alerts(self):
        today = fields.Date.context_today(self)
        horizon = today + timedelta(days=ALERT_DAYS[0])
        docs = self.with_user(SUPERUSER_ID).search([
            ('expiry_date', '!=', False),
            ('expiry_date', '<=', horizon),
            ('driver_id.active', '=', True),
        ])
        sent = 0
        for doc in docs:
            days = (doc.expiry_date - today).days
            level = self._qd_level_for(days)
            if level is None or level >= doc.alert_level:
                continue
            first = doc.alert_level == NO_ALERT
            doc.alert_level = level
            if days < 0:
                body = _('انتهت %s - جدّدها وارفع صورتها من «ملفي».') \
                    % doc.display_label
            elif days == 0:
                body = _('تنتهي %s اليوم - جدّدها وارفع صورتها من «ملفي».') \
                    % doc.display_label
            else:
                body = _('تنتهي %(doc)s بعد %(n)s يوم - جدّدها قبل '
                         'انتهائها.') % {'doc': doc.display_label, 'n': days}
            doc._qd_notify(body)
            if first or days <= 0:
                doc._qd_todo(_('وثيقة مندوب تنتهي: %s') % doc.display_label,
                             body)
            sent += 1
        if sent:
            _logger.info('وثائق المناديب: %d تنبيه انتهاء.', sent)
        return sent


class QuickDeliveryDriverDocuments(models.Model):
    _inherit = 'quick.delivery.driver'

    document_ids = fields.One2many('qd.driver.document', 'driver_id',
                                   string='الوثائق')
    document_alert_count = fields.Integer(
        string='وثائق تنتهي', compute='_compute_document_alert_count',
        compute_sudo=True)

    def _compute_document_alert_count(self):
        Doc = self.env['qd.driver.document']
        groups = Doc._read_group(
            [('driver_id', 'in', self.ids),
             ('status', 'in', ('expiring', 'expired'))],
            ['driver_id'], ['__count'])
        counts = {driver.id: count for driver, count in groups}
        for rec in self:
            rec.document_alert_count = counts.get(rec.id, 0)

    def action_qd_open_documents(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('الوثائق'),
            'res_model': 'qd.driver.document',
            'view_mode': 'list,form',
            'domain': [('driver_id', '=', self.id)],
            'context': {'default_driver_id': self.id},
        }

    # ------------------------------------------------------------------
    # للتطبيق
    # ------------------------------------------------------------------
    def _qd_documents_payload(self):
        self.ensure_one()
        labels = dict(DOC_TYPES)
        docs = self.env['qd.driver.document'].sudo().search(
            [('driver_id', '=', self.id)])
        rows = [{
            'id': doc.id,
            'type': doc.doc_type,
            'label': labels.get(doc.doc_type, ''),
            'number': doc.number or '',
            'expiry_date': fields.Date.to_string(doc.expiry_date)
            if doc.expiry_date else False,
            'days_left': doc.days_left if doc.expiry_date else None,
            'status': doc.status,
            'has_file': bool(doc.file),
            'pending': doc.has_pending,
            'source': 'document',
        } for doc in docs]
        # الإقامةُ من ملف الموظف إن لم تُسجَّل وثيقةً: تاريخُها هناك أصلاً.
        employee = self.sudo().employee_id
        if employee and 'iqama_expiry_date' in employee._fields \
                and employee.iqama_expiry_date \
                and 'iqama' not in [row['type'] for row in rows]:
            today = fields.Date.context_today(self)
            days = (employee.iqama_expiry_date - today).days
            rows.append({
                'id': False, 'type': 'iqama', 'label': labels['iqama'],
                'number': employee.identification_id or '',
                'expiry_date': fields.Date.to_string(
                    employee.iqama_expiry_date),
                'days_left': days,
                'status': 'expired' if days < 0 else (
                    'expiring' if days <= EXPIRING_DAYS else 'valid'),
                'has_file': False, 'pending': False, 'source': 'employee',
            })
        rows.sort(key=lambda row: (row['days_left'] is None,
                                   row['days_left'] or 0))
        return {'documents': rows,
                'types': [{'code': code, 'label': label}
                          for code, label in DOC_TYPES]}

    def _qd_upload_document(self, data):
        """صورةُ وثيقةٍ مجدّدة أو جديدة - تنتظر اعتماد الموارد البشرية."""
        self.ensure_one()
        Doc = self.env['qd.driver.document'].with_user(SUPERUSER_ID)
        raw = str(data.get('photo_base64') or '')
        if ',' in raw[:80]:
            raw = raw.split(',', 1)[1]
        try:
            content = base64.b64decode(raw, validate=True)
        except (ValueError, TypeError):
            raise UserError(_('الصورة غير صالحة - أعد التصوير.'))
        if not content:
            raise UserError(_('أرفق صورة الوثيقة.'))
        if len(content) > MAX_FILE_BYTES:
            raise UserError(_('الصورة أكبر من 8 ميغابايت - صوّرها بدقّةٍ أقل.'))
        mime = guess_mimetype(content)
        if mime not in ALLOWED_MIMES:
            raise UserError(_('أرفق صورةً أو ملف PDF للوثيقة.'))
        expiry = data.get('expiry_date')
        try:
            expiry = fields.Date.to_date(expiry) if expiry else False
        except ValueError:
            raise UserError(_('تاريخ الانتهاء غير صالح.'))
        today = fields.Date.context_today(self)
        if expiry and expiry < today:
            raise UserError(_('تاريخ الانتهاء مضى - ارفع الوثيقة المجدّدة.'))
        number = str(data.get('number') or '').strip()[:40]

        doc_id = data.get('document_id')
        if doc_id:
            try:
                doc_id = int(doc_id)
            except (TypeError, ValueError):
                doc_id = 0
            doc = Doc.search([('id', '=', doc_id),
                              ('driver_id', '=', self.id)], limit=1)
            if not doc:
                raise UserError(_('الوثيقة غير موجودة.'))
        else:
            doc_type = str(data.get('doc_type') or '')
            if doc_type not in dict(DOC_TYPES):
                raise UserError(_('اختر نوع الوثيقة.'))
            doc = Doc.search([('driver_id', '=', self.id),
                              ('doc_type', '=', doc_type)], limit=1)
            if not doc or doc_type == 'other':
                doc = Doc.create({'driver_id': self.id,
                                  'doc_type': doc_type})
        if not expiry and doc.doc_type not in ('other', 'national_id'):
            raise UserError(_('اكتب تاريخ انتهاء الوثيقة الجديدة.'))
        ext = {'application/pdf': 'pdf', 'image/png': 'png',
               'image/webp': 'webp'}.get(mime, 'jpg')
        doc.write({
            'pending_file': base64.b64encode(content),
            'pending_file_name': '%s.%s' % (doc.doc_type, ext),
            'pending_expiry': expiry,
            'pending_number': number or False,
            'pending_at': fields.Datetime.now(),
            'reject_reason': False,
        })
        doc.message_post(body=_('رفع المندوب نسخةً من تطبيقه.'))
        doc._qd_todo(_('اعتماد وثيقة مجدّدة: %s') % doc.display_label)
        return doc

    def _qd_document_file(self, doc_id):
        self.ensure_one()
        doc = self.env['qd.driver.document'].sudo().search(
            [('id', '=', doc_id), ('driver_id', '=', self.id)], limit=1)
        if not doc or not doc.file:
            return None, None
        content = base64.b64decode(doc.file)
        return content, guess_mimetype(content)
