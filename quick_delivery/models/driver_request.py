# -*- coding: utf-8 -*-
"""طلبات المندوب من تطبيقه: مستلزمات، شريحة، خطاب، كشف حساب، تحديث
بيانات، شكوى أو اقتراح.

كانت كلُّها تمرّ باتصالٍ أو رسالة واتساب إلى غرفة العمليات - فلا رقمَ
للطلب، ولا أثرَ لمن وعد بماذا، ولا يعرف المندوبُ أين وصل طلبُه.

**ولا رصيدَ محاسبياً هنا:** كشفُ الحساب *طلبٌ* يُجاب بملفّ يرفقه
المحاسب من كشف الموظف الرسميّ. فالرقمُ له موضعٌ واحد كما قُرّر حين
أُزيل كشفُ الحساب من التطبيق، والمندوبُ ينال كشفه بلا زيارة.

**ولا يُطبَّق تحديثُ البيانات تلقائياً:** آيبانٌ يُغيَّر بضغطة من
جوّالٍ ضائع بابُ احتيال. الطلبُ يحمل القيمة الجديدة، والموظّفُ
يراجعها ويُطبّقها بيده.

والأنواع المربوطة بوحداتٍ أخرى (الإجازة، الصيانة) تُضاف بـ
selection_add من جسورها - فالتوصيل لا يعرف الموارد البشرية ولا الأسطول.
"""
import re
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields, models, _
from odoo.exceptions import UserError

# طلباتٌ مفتوحةٌ من النوع نفسه في آنٍ واحد: حلقةٌ معطوبة في التطبيق أو
# ضغطٌ متكرّر لا يملأ صندوق الموظّف بعشرين طلب شنطة.
MAX_OPEN_PER_TYPE = 3
MAX_TEXT = 1000
MAX_QUANTITY = {'supplies': 5, 'sim': 50}
# كشفُ حسابٍ لأكثر من سنة يُطلب من المحاسبة مباشرةً.
MAX_STATEMENT_DAYS = 366
IBAN_RE = re.compile(r'^SA\d{22}$')
PHONE_RE = re.compile(r'^05\d{8}$')

OPEN_STATES = ('new', 'in_progress')
# أنواعٌ لا تكتمل إلا بملفّ: كشفٌ أو خطابٌ بلا مرفق وعدٌ فارغ.
FILE_TYPES = ('statement', 'letter')


class QuickDeliveryDriverRequest(models.Model):
    _name = 'quick.delivery.driver.request'
    _description = 'Driver request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Request number', readonly=True, copy=False,
                       default='/', index=True)
    driver_id = fields.Many2one(
        'quick.delivery.driver', string='Driver', required=True,
        index=True, ondelete='restrict', tracking=True)
    driver_phone = fields.Char(related='driver_id.phone',
                               string='Driver mobile')
    request_type = fields.Selection([
        ('statement', 'Account statement'),
        ('letter', 'Introduction letter'),
        ('supplies', 'Work supplies'),
        ('sim', 'SIM cards'),
        ('data_update', 'Update my details'),
        ('complaint', 'Complaint or suggestion'),
    ], string='Type', required=True, index=True, tracking=True)
    state = fields.Selection([
        ('new', 'New'),
        ('in_progress', 'In progress'),
        ('done', 'Done'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled by the driver'),
    ], string='Status', default='new', required=True, index=True,
        tracking=True)
    description = fields.Text(string='Details')
    submitted_at = fields.Datetime(string='Submitted at', readonly=True,
                                   default=fields.Datetime.now)

    # كشف الحساب
    period_from = fields.Date(string='Statement from')
    period_to = fields.Date(string='Statement to')
    # الخطاب
    letter_addressee = fields.Char(string='Addressed to')
    letter_purpose = fields.Selection([
        ('bank', 'Bank'),
        ('embassy', 'Embassy'),
        ('government', 'Government body'),
        ('rental', 'Housing rental'),
        ('other', 'Other'),
    ], string='Letter purpose')
    letter_language = fields.Selection([
        ('ar', 'Arabic'),
        ('en', 'English'),
    ], string='Letter language', default='ar')
    # المستلزمات والشرائح
    supply_item = fields.Selection([
        ('thermal_bag', 'Thermal delivery bag'),
        ('uniform', 'Uniform'),
        ('phone_holder', 'Phone holder'),
        ('helmet', 'Helmet'),
        ('raincoat', 'Raincoat'),
        ('other', 'Other'),
    ], string='Item')
    quantity = fields.Integer(string='Quantity', default=1)
    # تحديث البيانات
    update_field = fields.Selection([
        ('phone', 'Mobile number'),
        ('iban', 'IBAN'),
        ('address', 'Home address'),
        ('emergency_contact', 'Emergency contact'),
        ('other', 'Other'),
    ], string='Detail to change')
    new_value = fields.Char(string='New value')
    # الشكوى
    complaint_kind = fields.Selection([
        ('complaint', 'Complaint'),
        ('suggestion', 'Suggestion'),
    ], string='Kind')

    # ردّ الإدارة - يراه المندوب في تطبيقه
    response_note = fields.Text(string='Reply to the driver', tracking=True)
    response_file = fields.Binary(string='Attached file', attachment=True)
    response_filename = fields.Char(string='File name')
    responded_at = fields.Datetime(string='Replied at', readonly=True)
    responded_by = fields.Many2one('res.users', string='Replied by',
                                   readonly=True)

    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        Sequence = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = (Sequence.next_by_code(
                    'quick.delivery.driver.request') or '/')
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # من التطبيق
    # ------------------------------------------------------------------
    @api.model
    def _qd_types_from_app(self):
        """الأنواع التي يرفعها التطبيق هنا. والجسورُ تُضيف أنواعها
        بمساراتها هي (الإجازة إلى hr.leave، السلفة إلى السداد البنكي)
        فلا تمرّ بهذا الباب."""
        return ('statement', 'letter', 'supplies', 'sim', 'data_update',
                'complaint')

    @api.model
    def _qd_create_from_app(self, driver, data):
        """ينشئ طلباً باسم المندوب بعد فحص كل حقلٍ يرسله التطبيق.

        المسار عامّ والتطبيقُ عميلٌ لا يُوثق به: نوعٌ مجهول أو كميةٌ
        سالبة أو نصٌّ بطول كتاب تُرفض هنا لا في الشاشة وحدها.
        """
        request_type = str(data.get('type') or '')
        if request_type not in self._qd_types_from_app():
            raise UserError(_('Unknown request type.'))
        open_count = self.sudo().search_count([
            ('driver_id', '=', driver.id),
            ('request_type', '=', request_type),
            ('state', 'in', OPEN_STATES),
        ])
        if open_count >= MAX_OPEN_PER_TYPE:
            raise UserError(_(
                'You already have %(count)s open requests of this type. '
                'Wait for a reply before filing another.')
                % {'count': open_count})

        description = str(data.get('description') or '').strip()[:MAX_TEXT]
        vals = {
            'driver_id': driver.id,
            'request_type': request_type,
            'description': description or False,
        }
        builder = getattr(self, '_qd_vals_%s' % request_type)
        vals.update(builder(data, description))
        record = self._qd_app_env().create(vals)
        record.message_post(body=_('Filed from the driver app.'))
        return record

    def _qd_app_env(self):
        """بمستخدمٍ حقيقيّ لا بـsudo وحده.

        مسارات المندوب بـauth='none' تعمل **بلا مستخدم**، و`sudo()`
        يرفع الصلاحية ولا يُعطي uid - فيسقط السجلُّ (chatter) عند أول
        رسالة أو تتبّع: يسأل عن المستخدم الحاليّ فيجد فراغاً. ووحدةُ
        السلفة لقيت العطل نفسه وحلّته بالطريقة نفسها.
        """
        return self.with_user(SUPERUSER_ID)

    def _qd_selection(self, field, value, message):
        allowed = dict(self._fields[field].selection)
        if value not in allowed:
            raise UserError(message)
        return value

    def _qd_quantity(self, kind, value):
        try:
            quantity = int(value)
        except (TypeError, ValueError):
            raise UserError(_('The quantity must be a whole number.'))
        maximum = MAX_QUANTITY[kind]
        if quantity < 1 or quantity > maximum:
            raise UserError(_('The quantity must be between 1 and '
                              '%(max)s.') % {'max': maximum})
        return quantity

    def _qd_vals_statement(self, data, description):
        today = fields.Date.context_today(self)
        try:
            date_from = fields.Date.to_date(data.get('period_from'))
            date_to = fields.Date.to_date(data.get('period_to'))
        except (TypeError, ValueError):
            raise UserError(_('Choose the statement period.'))
        if not date_from or not date_to:
            raise UserError(_('Choose the statement period.'))
        if date_from > date_to:
            raise UserError(_('The statement start is after its end.'))
        if date_to > today:
            raise UserError(_('The statement cannot end in the future.'))
        if (date_to - date_from) > timedelta(days=MAX_STATEMENT_DAYS):
            raise UserError(_('A statement covers one year at most. For a '
                              'longer period contact accounting.'))
        return {'period_from': date_from, 'period_to': date_to}

    def _qd_vals_letter(self, data, description):
        addressee = str(data.get('letter_addressee') or '').strip()[:120]
        if not addressee:
            raise UserError(_('Who is the letter addressed to?'))
        return {
            'letter_addressee': addressee,
            'letter_purpose': self._qd_selection(
                'letter_purpose', data.get('letter_purpose'),
                _('Choose the purpose of the letter.')),
            'letter_language': self._qd_selection(
                'letter_language', data.get('letter_language') or 'ar',
                _('Choose the language of the letter.')),
        }

    def _qd_vals_supplies(self, data, description):
        item = self._qd_selection('supply_item', data.get('supply_item'),
                                  _('Choose the item you need.'))
        if item == 'other' and not description:
            raise UserError(_('Describe the item you need.'))
        return {'supply_item': item,
                'quantity': self._qd_quantity('supplies',
                                              data.get('quantity'))}

    def _qd_vals_sim(self, data, description):
        return {'quantity': self._qd_quantity('sim', data.get('quantity'))}

    def _qd_vals_data_update(self, data, description):
        field = self._qd_selection('update_field', data.get('update_field'),
                                   _('Choose the detail to change.'))
        value = str(data.get('new_value') or '').strip()[:200]
        if not value:
            raise UserError(_('Enter the new value.'))
        if field == 'iban':
            value = value.replace(' ', '').upper()
            if not IBAN_RE.match(value):
                raise UserError(_('A Saudi IBAN is SA followed by 22 '
                                  'digits.'))
        elif field == 'phone':
            value = re.sub(r'\D', '', value)
            if not PHONE_RE.match(value):
                raise UserError(_('A mobile number is 10 digits starting '
                                  'with 05.'))
        return {'update_field': field, 'new_value': value}

    def _qd_vals_complaint(self, data, description):
        kind = self._qd_selection('complaint_kind', data.get('complaint_kind'),
                                  _('Is it a complaint or a suggestion?'))
        if len(description) < 10:
            raise UserError(_('Write a few words so we understand it.'))
        return {'complaint_kind': kind}

    def _qd_cancel_by_driver(self):
        self.ensure_one()
        if self.state != 'new':
            raise UserError(_('Only a request nobody has picked up yet can '
                              'be cancelled.'))
        record = self._qd_app_env()
        record.write({'state': 'cancelled'})
        record.message_post(body=_('Cancelled by the driver from the app.'))

    def _qd_summary(self):
        """سطرٌ واحد يميّز الطلب في القائمة: الكمية أو الجهة أو الفترة."""
        self.ensure_one()
        labels = {name: dict(self._fields[name]._description_selection(
            self.env)) for name in ('supply_item', 'letter_purpose',
                                    'update_field', 'complaint_kind')}
        if self.request_type == 'statement' and self.period_from:
            # شرطةٌ لا سهم: السهمُ يُشير يميناً والعربيةُ تُقرأ يساراً.
            return '%s – %s' % (self.period_from, self.period_to)
        if self.request_type == 'letter':
            return self.letter_addressee or ''
        if self.request_type == 'supplies':
            return '%s × %s' % (labels['supply_item'].get(
                self.supply_item, ''), self.quantity)
        if self.request_type == 'sim':
            return '× %s' % self.quantity
        if self.request_type == 'data_update':
            return labels['update_field'].get(self.update_field, '')
        if self.request_type == 'complaint':
            return labels['complaint_kind'].get(self.complaint_kind, '')
        return ''

    def _qd_payload(self):
        """ما يراه المندوب. ولا اسمَ موظّفٍ ولا ملاحظةً داخلية: الردُّ
        المكتوب له وحده، والسجلُّ (chatter) للإدارة."""
        self.ensure_one()
        return {
            'id': self.id,
            'name': self.name,
            'type': self.request_type,
            'state': self.state,
            'summary': self._qd_summary(),
            'description': self.description or '',
            'submitted_at': fields.Datetime.to_string(self.submitted_at)
            if self.submitted_at else '',
            'responded_at': fields.Datetime.to_string(self.responded_at)
            if self.responded_at else '',
            'response': self.response_note or '',
            'has_file': bool(self.response_file),
            'filename': self.response_filename or '',
            'can_cancel': self.state == 'new',
        }

    # ------------------------------------------------------------------
    # من الإدارة
    # ------------------------------------------------------------------
    def action_start(self):
        for rec in self:
            if rec.state != 'new':
                raise UserError(_('Only a new request can be started.'))
            rec.write({'state': 'in_progress'})
            rec._qd_notify_driver(_('Your request %(name)s is being '
                                    'handled.') % {'name': rec.name})

    def action_done(self):
        for rec in self:
            if rec.state not in OPEN_STATES:
                raise UserError(_('This request is already closed.'))
            if rec.request_type in FILE_TYPES and not rec.response_file:
                raise UserError(_('Attach the file before closing this '
                                  'request - the driver is waiting for it.'))
            rec.write({'state': 'done',
                       'responded_at': fields.Datetime.now(),
                       'responded_by': self.env.user.id})
            rec._qd_notify_driver(_('Your request %(name)s is done.')
                                  % {'name': rec.name})

    def action_reject(self):
        for rec in self:
            if rec.state not in OPEN_STATES:
                raise UserError(_('This request is already closed.'))
            if not (rec.response_note or '').strip():
                raise UserError(_('Write the reason in "Reply to the '
                                  'driver" before rejecting - they will '
                                  'read it in the app.'))
            rec.write({'state': 'rejected',
                       'responded_at': fields.Datetime.now(),
                       'responded_by': self.env.user.id})
            rec._qd_notify_driver(_('Your request %(name)s was declined.')
                                  % {'name': rec.name})

    def _qd_notify_driver(self, body):
        """إشعارٌ على جوّاله: لا ينتظر حتى يفتح التطبيق ليعرف."""
        self.ensure_one()
        self.env['quick.delivery.push'].sudo()._enqueue(
            self.driver_id, _('My requests'), body,
            url='/driver#requests', kind='request')


class QuickDeliveryDriver(models.Model):
    _inherit = 'quick.delivery.driver'

    request_ids = fields.One2many('quick.delivery.driver.request',
                                  'driver_id', string='Requests')
    open_request_count = fields.Integer(
        string='Open requests', compute='_compute_open_request_count')

    @api.depends('request_ids.state')
    def _compute_open_request_count(self):
        for rec in self:
            rec.open_request_count = len(rec.request_ids.filtered(
                lambda req: req.state in OPEN_STATES))

    def action_qd_open_requests(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'quick_delivery.action_qd_driver_requests')
        action['domain'] = [('driver_id', '=', self.id)]
        action['context'] = {'default_driver_id': self.id}
        return action
