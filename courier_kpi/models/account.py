# -*- coding: utf-8 -*-
"""حسابُ المندوب في منصة - والربطُ بالموظف عبر رقم الإقامة.

الإقامة هي المفتاح الذي يجمع الشخص بين الأنظمة: ثابتةٌ لا تتغير بالتجديد،
ومسجّلةٌ عندنا (hr.employee.identification_id) وفي كل منصة.

لكن بوابة Keeta تعرضها مقنّعةً: `26******06` - أول رقمين وآخر رقمين.
وكل الإقامات تبدأ بـ2، فيبقى ثلاثة أرقامٍ مميِّزة: ألفُ احتمال. يكفي
لعشرين مندوباً، ويتصادم مع ثلاثمئة. فالقناع يُضيّق ولا يحسم وحده:
يحسم معه الجوال المقنّع، ثم الاسم، وما بقي ملتبساً يُعرض للمراجعة ولا
يُخمَّن. ربطٌ خاطئ ينسب أداءَ رجلٍ إلى غيره - ومكافأته أيضاً.

والربط مرةً واحدة: بعده تأتي بيانات الحضور والطلبات برقم المندوب في
المنصة، فلا مطابقة يومية.
"""
import re

from odoo import api, fields, models, _
from odoo.exceptions import UserError


def mask_like(masked):
    """`26******06` ← `26______06` لعامل `=like`: الطول والأرقام الظاهرة
    تُطابَق في قاعدة البيانات نفسها. رقمٌ كامل بلا نجوم يُطابَق كما هو.
    ما ليس أرقاماً ونجوماً لا يصلح مفتاحاً (None)."""
    value = re.sub(r'\s', '', masked or '')
    if not value or not re.fullmatch(r'[0-9*]+', value) \
            or not re.search(r'\d', value):
        return None
    return value.replace('*', '_')


def _saudi_digits(phone):
    """أرقام الجوال بصيغة 966…: 05x و+966 و00966 تصير شيئاً واحداً."""
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('00'):
        digits = digits[2:]
    if digits.startswith('05'):
        digits = '966' + digits[1:]
    elif len(digits) == 9 and digits.startswith('5'):
        digits = '966' + digits     # رابح يكتب الجوال بلا صفرٍ ولا رمز
    return digits


def mobile_matches(masked, phone):
    """`966_57*****90` يطابق `0571234590`؟ الفاصل بعد رمز الدولة يُهمل.
    والرقم الكامل (هنقرستيشن: +966563677079) يُطبَّع كالجوال نفسه."""
    pattern = re.sub(r'[^0-9*]', '', masked or '')
    if '*' not in pattern:
        pattern = _saudi_digits(pattern)
    digits = _saudi_digits(phone)
    if not pattern or not digits or len(pattern) != len(digits):
        return False
    return all(p == '*' or p == d for p, d in zip(pattern, digits))


def name_overlaps(name_a, name_b):
    tokens = lambda s: {t for t in re.split(r'\W+', (s or '').lower())
                        if len(t) > 1}
    return bool(tokens(name_a) & tokens(name_b))


class CourierKpiAccount(models.Model):
    _name = 'courier.kpi.account'
    _description = 'Courier Platform Account'
    _order = 'platform_id, name, id'

    platform_id = fields.Many2one(
        'courier.kpi.platform', string='Platform', required=True,
        ondelete='restrict', index=True)
    external_ref = fields.Char(
        string='Courier ID', required=True, index=True,
        help='The courier number on the platform. Daily data is matched by it.')
    staff_code = fields.Char(string='Staff Code')
    name = fields.Char(string='Name on Platform')
    full_name = fields.Char(
        string='Full Name on Platform',
        help='First and second name as the platform reports them. Delivery '
             'reports name the courier this way, without his number.')
    login = fields.Char(string='Platform Login')
    identity_masked = fields.Char(
        string='Iqama on Platform',
        help='As the platform shows it, often masked like 26******06.')
    mobile_masked = fields.Char(string='Mobile on Platform')
    city = fields.Char(string='City')
    store = fields.Char(string='Store')
    platform_state = fields.Selection(
        [('active', 'Working'), ('left', 'Left')],
        string='Status on Platform', default='active', required=True)
    joined_on = fields.Date(string='Joined On')
    left_on = fields.Date(string='Left On')
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', index=True, ondelete='set null')
    link_state = fields.Selection(
        [('unlinked', 'Not Linked'),
         ('review', 'Needs Review'),
         ('auto', 'Linked by Iqama'),
         ('manual', 'Linked Manually')],
        string='Link', default='unlinked', required=True, index=True)
    candidate_ids = fields.Many2many(
        'hr.employee', 'courier_kpi_account_candidate_rel', 'account_id',
        'employee_id', string='Possible Employees',
        help='Employees whose iqama fits the masked number. Pick the right one.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True,
        default=lambda self: self.env.company)
    daily_ids = fields.One2many(
        'courier.kpi.daily', 'account_id', string='Daily Performance')

    _ref_uniq = models.Constraint(
        'unique(platform_id, external_ref)',
        'This courier ID already exists on this platform.')
    _employee_uniq = models.Constraint(
        'unique(platform_id, employee_id)',
        'This employee is already linked to another account on this platform.')

    @api.depends('name', 'external_ref', 'platform_id')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s [%s] %s' % (
                rec.platform_id.name or '', rec.external_ref or '',
                rec.name or '')

    def write(self, vals):
        # من يختار الموظف بيده يحسم الالتباس: الربط يدويّ، والمرشّحون
        # يُمحَون. والربط الآلي يمرّ بالسياق فيكتب حالته بنفسه.
        if 'employee_id' in vals and 'link_state' not in vals:
            vals['link_state'] = 'manual' if vals['employee_id'] \
                else 'unlinked'
            if vals['employee_id']:
                vals['candidate_ids'] = [(5, 0, 0)]
        return super().write(vals)

    def action_match(self):
        """إعادة المطابقة لغير المربوط - بعد تسجيل إقامةٍ ناقصة مثلاً."""
        pending = self.filtered(
            lambda a: a.link_state in ('unlinked', 'review'))
        if not pending:
            raise UserError(_('The selected accounts are already linked.'))
        pending._match_employee()
        return True

    def action_unlink_employee(self):
        self.write({'employee_id': False})
        return True

    @api.model
    def _iqama_domain(self, Employee, pattern):
        """أين تُكتب الإقامة عندنا: رقم الهوية أولاً، ثم آخرُ الاسم.

        طلباتُ الاستقدام في السداد البنكي تُنشئ الموظف باسمٍ صيغته
        «الاسم|الإقامة» - وموظفٌ أُدخل يدوياً قد يحمل الإقامة في اسمه
        وحده ورقمُ هويته فارغ. والرمز السعودي للموظف (l10n_sa) إن وُجد.
        """
        clauses = [('identification_id', '=like', pattern),
                   ('name', '=like', '%|' + pattern)]
        if 'l10n_sa_employee_code' in Employee._fields:
            clauses.append(('l10n_sa_employee_code', '=like', pattern))
        return ['|'] * (len(clauses) - 1) + clauses

    def _match_employee(self):
        # sudo للبحث وحده: رقم الإقامة محصورٌ بمجموعة الموارد البشرية، ومن
        # يربط المناديب ليس بالضرورة منها - والنتيجة ربطٌ لا كشفُ رقم.
        Employee = self.env['hr.employee'].sudo()
        for acc in self:
            if acc.link_state not in ('unlinked', 'review'):
                continue
            pattern = mask_like(acc.identity_masked)
            candidates = Employee.browse()
            if pattern:
                taken = self.sudo().search([
                    ('platform_id', '=', acc.platform_id.id),
                    ('employee_id', '!=', False),
                    ('id', '!=', acc.id),
                ]).employee_id
                # كل الشركات: الإقامة لشخصٍ واحد أينما سُجّل ملفه. حصرُها
                # في شركة المنصة أبقى مناديبَ ملفاتُهم في شركةٍ شقيقة بلا
                # ربطٍ وإقامتُهم صحيحة. وشركةُ المنصة تُفضَّل عند التعدّد.
                candidates = Employee.with_context(active_test=True).search(
                    self._iqama_domain(Employee, pattern)) - taken
            elif acc.mobile_masked and '*' not in acc.mobile_masked:
                # منصةٌ بلا إقامة (هنقرستيشن): الجوال الكامل وحده مفتاحاً.
                taken = self.sudo().search([
                    ('platform_id', '=', acc.platform_id.id),
                    ('employee_id', '!=', False),
                    ('id', '!=', acc.id),
                ]).employee_id
                candidates = Employee.with_context(active_test=True).search([
                    '|', '|', ('mobile_phone', '!=', False),
                    ('work_phone', '!=', False),
                    ('private_phone', '!=', False),
                ]).filtered(lambda e: any(
                    mobile_matches(acc.mobile_masked, phone)
                    for phone in (e.mobile_phone, e.work_phone,
                                  e.private_phone))) - taken
            if len(candidates) > 1:
                same = candidates.filtered(
                    lambda e: e.company_id == acc.company_id)
                candidates = same or candidates
            if len(candidates) > 1 and acc.mobile_masked:
                narrowed = candidates.filtered(lambda e: any(
                    mobile_matches(acc.mobile_masked, phone)
                    for phone in (e.mobile_phone, e.work_phone,
                                  e.private_phone)))
                candidates = narrowed or candidates
            if len(candidates) > 1 and acc.name:
                narrowed = candidates.filtered(
                    lambda e: name_overlaps(acc.name, e.name))
                candidates = narrowed or candidates
            if len(candidates) == 1:
                vals = {'employee_id': candidates.id, 'link_state': 'auto',
                        'candidate_ids': [(5, 0, 0)]}
            elif candidates:
                vals = {'link_state': 'review',
                        'candidate_ids': [(6, 0, candidates.ids)]}
            else:
                vals = {'link_state': 'unlinked',
                        'candidate_ids': [(5, 0, 0)]}
            # sudo للكتابة أيضاً: أودو 19 يشترط قراءة النموذج المقابل
            # لتعديل علاقةٍ إليه، ومنسّق المؤشرات لا يقرأ ملفات الموظفين.
            acc.sudo().write(vals)
