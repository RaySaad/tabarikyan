# -*- coding: utf-8 -*-
"""مندوب مبيعات الفرع: موظفٌ بلا مستخدم أودو.

**لماذا سجلٌّ مستقل لا حقلٌ على الموظف:** حقلُ المندوب في أمر البيع
والفاتورة يختاره منسّقٌ لا يملك صلاحية الموارد البشرية. وأودو يقرأ
الموظفَ لغير موظّفي الموارد البشرية من `hr.employee.public`، فأيُّ
حقلٍ نضيفه على الموظف ونُفلتر به يرفع خطأ صلاحية في وجه المنسّق. أما
هذا السجل فمقروءٌ لكل مستخدم داخلي في شركته، ومربوطٌ بالموظف واحداً
لواحد - فالعمولةُ والرواتب تصل إلى الموظف من خلاله.

**والدخول كدخول تطبيق التوصيل:** جوال + رمز سري (PIN) مُعمّى، وقفلٌ
بعد المحاولات الخاطئة، وجلسةٌ تنتهي. ورمزُ الجلسة لا يُخزَّن نصّاً بل
بصمته: من يقرأ قاعدة البيانات لا يدخل بها.
"""
import hashlib
import logging
import re
import secrets
from datetime import timedelta

from passlib.context import CryptContext

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

PIN_CRYPT_CONTEXT = CryptContext(['pbkdf2_sha512'])
PIN_RE = re.compile(r'^\d{4,6}$')
WEAK_PINS = {
    '0000', '1111', '2222', '3333', '4444', '5555', '6666', '7777',
    '8888', '9999', '1234', '4321', '1212', '2580', '0123',
    '000000', '111111', '123456', '654321', '121212', '112233',
    '123123', '999999', '555555',
}
# يوم عمل وزيادة، ثم إعادة دخول: جوالٌ مفقود لا يبقى داخلاً أسبوعاً.
SESSION_HOURS = 16
MAX_PIN_ATTEMPTS = 5
LOCK_MINUTES = 15

MANAGER_GROUP = 'branch_sales_rep.group_branch_sales_manager'


def _token_digest(token):
    return hashlib.sha256((token or '').encode('utf-8')).hexdigest()


class BranchSalesRep(models.Model):
    _name = 'branch.sales.rep'
    _description = 'Branch Sales Representative'
    _inherit = ['mail.thread']
    _order = 'name'
    _check_company_auto = True

    name = fields.Char(related='employee_id.name', store=True, readonly=True,
                       string='Name')
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True,
        ondelete='restrict', tracking=True,
        domain="[('company_id', 'in', allowed_company_ids)]",
        help='The employee behind this representative. Commission and '
             'payroll reach the employee through this link.')
    company_id = fields.Many2one(
        related='employee_id.company_id', store=True, index=True,
        string='Company', readonly=True)
    active = fields.Boolean(default=True, tracking=True)
    phone = fields.Char(
        string='Login mobile', required=True, tracking=True,
        help='The mobile number the representative signs in with.')
    login_key = fields.Char(
        string='Sign-in key', compute='_compute_login_key', store=True,
        index=True, copy=False)
    reviewer_user_id = fields.Many2one(
        'res.users', string='Order reviewer', tracking=True,
        check_company=True,
        domain="[('share', '=', False), ('company_ids', 'in', company_id)]",
        help='The office user who reviews and confirms the orders this '
             'representative submits from the app. Their orders are assigned '
             'to this user as salesperson, with a to-do to review them.')
    max_discount = fields.Float(
        string='Maximum discount (%)', digits=(5, 2), tracking=True,
        help='The highest line discount the representative may enter in the '
             'app. Zero means no discount from the app.')

    # ------------------------------------------------------------------
    # بيانات الدخول - للمدير وحده
    # ------------------------------------------------------------------
    pin = fields.Char(
        string='PIN', compute='_compute_pin', inverse='_inverse_pin',
        groups=MANAGER_GROUP,
        help='Four to six digits. Stored hashed - it cannot be read back. '
             'If the representative forgets it, generate another.')
    pin_hash = fields.Char(string='PIN hash', copy=False, groups=MANAGER_GROUP)
    has_pin = fields.Boolean(string='Has a PIN', compute='_compute_has_pin',
                             compute_sudo=True)
    session_token_hash = fields.Char(string='Session token hash', copy=False,
                                     index=True, groups=MANAGER_GROUP)
    session_expiry = fields.Datetime(string='Session expiry', copy=False,
                                     readonly=True, groups=MANAGER_GROUP)
    session_device = fields.Char(string='Device', copy=False, readonly=True,
                                 groups=MANAGER_GROUP)
    last_login = fields.Datetime(string='Last sign-in', copy=False,
                                 readonly=True)
    login_fail_count = fields.Integer(string='Failed sign-in attempts',
                                      copy=False, readonly=True)
    login_locked_until = fields.Datetime(string='Locked until', copy=False,
                                         readonly=True)

    customer_count = fields.Integer(string='Customers',
                                    compute='_compute_counts')
    order_count = fields.Integer(string='Orders', compute='_compute_counts')

    _employee_uniq = models.Constraint(
        'unique(employee_id)',
        'This employee is already a sales representative.',
    )
    _login_key_uniq = models.Constraint(
        'unique(login_key)',
        'This mobile number belongs to another representative - the login '
        'number must be unique.',
    )

    # ------------------------------------------------------------------
    # الحقول المحسوبة والقيود
    # ------------------------------------------------------------------
    @api.model
    def _phone_key(self, phone):
        """آخر تسعة أرقام: 05X و9665X و+9665X رقمٌ واحد."""
        digits = re.sub(r'\D', '', phone or '')
        return digits[-9:] if len(digits) >= 9 else digits

    @api.depends('phone')
    def _compute_login_key(self):
        for rec in self:
            rec.login_key = self._phone_key(rec.phone)

    def _compute_pin(self):
        """لا يُقرأ أبداً: المخزَّن بصمةٌ لا نصّ."""
        for rec in self:
            rec.pin = ''

    def _inverse_pin(self):
        for rec in self:
            value = (rec.pin or '').strip()
            if not value:
                continue
            if not PIN_RE.match(value):
                raise ValidationError(
                    _('The login PIN must be four to six digits only.'))
            if value in WEAK_PINS or len(set(value)) == 1:
                raise ValidationError(_(
                    'The login PIN %s is too easy to guess. Choose another, '
                    'or use "Generate PIN".') % value)
            rec.sudo().write({
                'pin_hash': PIN_CRYPT_CONTEXT.hash(value),
                # رمزٌ جديد يُخرج من كل جهاز: وإلا بقي الجوالُ المفقود داخلاً.
                'session_token_hash': False,
                'session_expiry': False,
                'login_fail_count': 0,
                'login_locked_until': False,
            })

    @api.depends('pin_hash')
    def _compute_has_pin(self):
        for rec in self:
            rec.has_pin = bool(rec.sudo().pin_hash)

    def _compute_counts(self):
        Order = self.env['sale.order']
        groups = Order._read_group([('branch_rep_id', 'in', self.ids)],
                                   ['branch_rep_id'], ['__count'])
        orders = {rep.id: count for rep, count in groups}
        for rec in self:
            rec.order_count = orders.get(rec.id, 0)
            rec.customer_count = len(rec._customers()) if rec.id else 0

    @api.constrains('phone')
    def _check_phone(self):
        for rec in self:
            if len(self._phone_key(rec.phone)) < 9:
                phone = rec.phone or ''
                raise ValidationError(_(
                    'The login mobile %s is too short - it needs at least '
                    'nine digits.') % phone)

    @api.constrains('employee_id', 'active')
    def _check_company_enabled(self):
        """الحصر في الفرع: لا مندوب لموظفِ شركةٍ لم تُفعَّل لها الميزة."""
        for rec in self.filtered('active'):
            company = rec.employee_id.sudo().company_id
            if not company.sales_rep_enabled:
                raise ValidationError(_(
                    '%(employee)s works for %(company)s, which does not use '
                    'branch sales representatives. Enable the option on the '
                    'company first.') % {
                        'employee': rec.employee_id.sudo().name,
                        'company': company.name or '-'})

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        if self.employee_id and not self.phone:
            self.phone = self.employee_id.sudo().mobile_phone

    def write(self, vals):
        result = super().write(vals)
        # الأرشفة إيقاف: من أُوقف يخرج من جواله فوراً لا بانتهاء جلسته.
        if 'active' in vals and not vals['active']:
            self._close_session()
        return result

    # ------------------------------------------------------------------
    # العملاء والطلبات
    # ------------------------------------------------------------------
    def _customers(self):
        """عملاء المندوب في شركته: حقلُ المندوب على العميل مرتبطٌ بالشركة."""
        self.ensure_one()
        Partner = self.env['res.partner'].sudo().with_company(self.company_id)
        return Partner.search([
            ('branch_rep_id', '=', self.id),
            ('company_id', 'in', [False, self.company_id.id]),
        ])

    def action_view_customers(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Customers of %s') % self.name,
            'res_model': 'res.partner',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self._customers().ids)],
            'context': {'default_branch_rep_id': self.id},
        }

    def action_view_orders(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'sale.action_quotations_with_onboarding')
        action.update({
            'name': _('Orders of %s') % self.name,
            'domain': [('branch_rep_id', '=', self.id)],
            'context': {'default_branch_rep_id': self.id},
        })
        return action

    # ------------------------------------------------------------------
    # الرمز السري والجلسة
    # ------------------------------------------------------------------
    def action_generate_pin(self):
        """رمز عشوائي يُعرض مرة واحدة - المخزَّن بصمته لا نصّه."""
        self.ensure_one()
        new_pin = '%06d' % secrets.randbelow(1000000)
        while new_pin in WEAK_PINS or len(set(new_pin)) == 1:
            new_pin = '%06d' % secrets.randbelow(1000000)
        self.pin = new_pin
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Login PIN for %s') % self.name,
                'message': _(
                    'PIN: %(pin)s - login mobile: %(phone)s. Write it down '
                    'now and hand it to the representative: it will not be '
                    'shown again. Their open sessions have been ended.') % {
                        'pin': new_pin, 'phone': self.phone or ''},
                'sticky': True,
                'type': 'warning',
            },
        }

    def action_end_sessions(self):
        """إخراجٌ من كل جهاز - لجوالٍ مفقود."""
        self._close_session()
        return True

    @api.model
    def _login_lock_minutes(self, phone):
        rep = self.sudo().search([('login_key', '=', self._phone_key(phone))],
                                 limit=1)
        if not rep or not rep.login_locked_until:
            return 0
        seconds = (rep.login_locked_until
                   - fields.Datetime.now()).total_seconds()
        return int(seconds // 60) + 1 if seconds > 0 else 0

    @api.model
    def _authenticate(self, phone, pin):
        """المندوب إن صحّ الجوال والرمز، أو مجموعة فارغة.

        جوابٌ واحد لجوالٍ خاطئ ولرمزٍ خاطئ: التمييز يُفشي من هو مندوب.
        """
        pin = (pin or '').strip()
        key = self._phone_key(phone)
        if len(key) < 9 or not pin:
            return self.browse()
        rep = self.sudo().search([('login_key', '=', key)], limit=1)
        if not rep:
            return self.browse()
        if rep.login_locked_until \
                and rep.login_locked_until > fields.Datetime.now():
            return self.browse()
        if not rep.pin_hash or not PIN_CRYPT_CONTEXT.verify(pin, rep.pin_hash):
            rep._register_failed_login()
            return self.browse()
        return rep

    def _register_failed_login(self):
        self.ensure_one()
        count = self.login_fail_count + 1
        vals = {'login_fail_count': count}
        if count >= MAX_PIN_ATTEMPTS:
            vals.update({
                'login_locked_until': (fields.Datetime.now()
                                       + timedelta(minutes=LOCK_MINUTES)),
                'login_fail_count': 0,
            })
            _logger.warning('قفل دخول مندوب المبيعات %s (id=%s) بعد %d '
                            'محاولات خاطئة', self.name, self.id,
                            MAX_PIN_ATTEMPTS)
        self.sudo().write(vals)

    def _can_use_app(self):
        """الشروط التي تُفحص عند الدخول وعند كل نداء بعده.

        فالمندوب الذي نُقل موظّفُه إلى شركةٍ أخرى، أو أُطفئت الميزة عن
        شركته، أو أُرشف موظّفه - يخرج في نداءه التالي لا بعد انتهاء جلسته.
        """
        self.ensure_one()
        employee = self.employee_id.sudo()
        return bool(self.active and employee.active
                    and employee.company_id == self.company_id
                    and self.company_id.sales_rep_enabled)

    def _open_session(self, device=None):
        self.ensure_one()
        token = secrets.token_urlsafe(32)
        now = fields.Datetime.now()
        self.sudo().write({
            'session_token_hash': _token_digest(token),
            'session_expiry': now + timedelta(hours=SESSION_HOURS),
            'session_device': (device or '')[:120],
            'last_login': now,
            'login_fail_count': 0,
            'login_locked_until': False,
        })
        _logger.info('دخول تطبيق مندوب المبيعات %s (id=%s)', self.name,
                     self.id)
        return token

    def _close_session(self):
        self.sudo().write({'session_token_hash': False,
                           'session_expiry': False})

    @api.model
    def _from_session(self, token):
        """المندوب من رمز الجلسة، مع رفض الفارغ والمنتهي والموقوف."""
        token = (token or '').strip()
        if not token:
            return self.browse()
        rep = self.sudo().search(
            [('session_token_hash', '=', _token_digest(token))], limit=1)
        if not rep or not rep.session_expiry \
                or rep.session_expiry <= fields.Datetime.now():
            return self.browse()
        if not rep._can_use_app():
            return self.browse()
        return rep
