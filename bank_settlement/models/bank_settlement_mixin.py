# -*- coding: utf-8 -*-
import calendar
from datetime import timedelta

import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.addons.recruitment_workflow.models.internal_context import INTERNAL, is_internal

_logger = logging.getLogger(__name__)


class BankSettlementMixin(models.AbstractModel):
    """
    Mixin مشترك بين كل نماذج السداد البنكي (السلف، الرسوم الحكومية،
    تحويلات المركبات، التأمين الطبي، تصفيات المناديب).

    يوفر:
    - دورة حياة موحّدة (مسودة -> تحت المراجعة -> مؤكدة -> منفّذة)
    - الربط بالموظف/المندوب وبيانات الإقامة
    - الربط بالمنصة (كيتا/هنقرستيشن/جاهز) عبر الحساب التحليلي
      (نفس منطق العزل المالي المستخدم في recruitment_workflow)
    - بيانات السداد البنكي (تاريخ التحويل، رقم السداد، مرفق الإثبات)
    - تتبع كامل عبر mail.thread (Chatter)

    ملاحظة: هذا mixin تجريدي (AbstractModel) — كل نموذج فرعي يحدد
    قيم/تسميات حقل state الخاصة به حسب سياقه (مثال: "تم الصرف" للسلف
    مقابل "تم التحويل" لتحويلات المركبات).
    """
    _name = 'bank.settlement.mixin'
    _description = 'Bank Settlement Mixin'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(
        string='الكود', required=True, copy=False, readonly=True,
        default=lambda self: ('New'),
    )

    # -- بيانات الموظف / المندوب --------------------------------------
    # يستخدم recruitment_workflow نموذج hr.employee القياسي مباشرة (لا يوجد
    # نموذج "مندوب" مخصص منفصل) - المنصة الحالية للمندوب متاحة عبر
    # employee_id.project_id، وشريكه الشخصي عبر employee_id._get_personal_partner().
    # ليس required=True على مستوى Python عمداً - يبقى إلزامياً في كل
    # الشاشات (required="1" في كل عروض الفورم) لمن يُنشئ السجل يدوياً، لكن
    # هذا يسمح لكود آلي محدَّد (bank.settlement.government.fee المُنشأ
    # تلقائياً من recruitment.request قبل وجود سجل الموظف الرسمي) بإنشاء
    # السجل بدون موظف مؤقتاً، ثم إكمال الحقل تلقائياً لاحقاً.
    # ondelete='restrict': بدونها (والحقل غير required عمداً) الافتراضي
    # 'set null' - حذف سجل الموظف (hr.employee) كان يُفرغ هذا الحقل بصمت
    # على أي عملية سداد بنكي نشطة (حتى "بانتظار الموافقة") بدل منع الحذف
    # - يترك السجل عالقاً بحقل إلزامي في الواجهة فارغ ولا يمكن حفظه، ويفقد
    # الرابط الرسمي لهوية الموظف نهائياً - ثغرة حقيقية سبّبت فقدان بيانات
    # فعلي (اكتُشفت من بلاغ مستخدم حقيقي).
    employee_id = fields.Many2one(
        'hr.employee', string='اسم الموظف', tracking=True, ondelete='restrict',
    )
    # رقم الإقامة يُشتق مباشرة من hr.version (عبر _inherits على hr.employee)
    # - نفس الرقم المستخدم في recruitment_workflow (identification_id) -
    # وليس حقلاً مدخلاً يدوياً منفصلاً قد يتعارض مع ملف الموظف الفعلي.
    # groups='' صراحة: بدونها يرث هذا الحقل تلقائياً قيد hr.group_hr_user
    # الموجود على identification_id في نواة hr (حماية خصوصية معيارية) - ما
    # يمنع أي مستخدم سداد بنكي (محاسب/مدير عام/مسؤول مشروع) لا يملك تلك
    # الصلاحية من مجرد فتح شاشة السداد البنكي أصلاً (AccessError عند عرض
    # النموذج بالكامل) - ثغرة حقيقية خطيرة اكتُشفت بمحاكاة مستخدم غير
    # إداري (اختبارات الوحدة لم تكتشفها لأن base.user_admin يملك تلك
    # الصلاحية أصلاً فمرّت كل الاختبارات رغم الثغرة).
    residency_number = fields.Char(
        string='رقم الإقامة', related='employee_id.identification_id',
        store=True, readonly=True, groups='',
    )
    # "متعاون" للفريلانسر: يحتاج سلفاً كغيره، لكنه ليس موظفاً رسمياً -
    # لا عقد ولا مسير رواتب، واسترداد سلفته يكون بخصمها من مستحقاته عن
    # عمله لا من راتب. الحقل وصفي بحت (لا منطق يتفرّع عليه)، فالتمييز
    # هنا للفرز والتقارير وللمحاسب حين يختار "الحساب المرتبط".
    # حالةُ المندوب - تُقرأ من سجلّه لا تُكتب هنا.
    #
    # "نوع الموظف" أدناه تصنيفٌ يدويٌّ للفرز، ولا يُملأ تلقائياً إلا
    # للمتعاون - فمن كان على كفالةٍ يبقى حقلُه **فارغاً**، فلا يدري
    # المحاسبُ أفارغٌ لأنه على كفالة أم لأن أحداً نسي أن يملأه. وليس
    # في قائمته قيمةٌ اسمُها "كفالة" أصلاً.
    #
    # وهذا حقلٌ آخر غرضُه واحد: أن تُرى الحالةُ لحظةَ اختيار المندوب.
    # ومحسوبٌ غيرُ مخزَّن عمداً - فلا يَقدُم: متعاونٌ عاد بكفالةٍ تتبعه
    # قراءتُه من تلقائها، ولو خُزِّنت لجمّدت حقيقةً انتهت.
    #
    # و`compute_sudo`: `is_freelancer` من recruitment_workflow وليس في
    # hr.employee.public، فمستخدمُ السداد البنكي بلا عضوية مجموعة
    # الموارد البشرية كان يتلقّى AccessError بمجرد اختيار موظف - وهي
    # ثغرةٌ وقعت فعلاً هنا من قبل (انظر _onchange_employee_id).
    employee_sponsorship = fields.Selection(
        selection=[
            ('freelancer', 'متعاون (فريلانسر)'),
            ('sponsored', 'على كفالة الشركة'),
        ],
        string='حالة المندوب', compute='_compute_employee_sponsorship',
        compute_sudo=True,
        help='تُقرأ من سجلّ الموظف مباشرةً ولا تُكتب هنا - فلا تتعارض '
             'معه أبداً.',
    )

    @api.depends('employee_id', 'employee_id.is_freelancer')
    def _compute_employee_sponsorship(self):
        for rec in self:
            employee = rec.employee_id
            if not employee:
                rec.employee_sponsorship = False
            elif 'is_freelancer' in employee._fields and employee.is_freelancer:
                rec.employee_sponsorship = 'freelancer'
            else:
                rec.employee_sponsorship = 'sponsored'

    employee_category = fields.Selection(
        selection=[
            ('full_time_rep', 'Full Time مندوب'),
            ('foreign_admin', 'موظف إداري أجنبي'),
            ('freelancer', 'متعاون (فريلانسر)'),
        ],
        string='نوع الموظف', tracking=True,
    )

    # -- الربط بالمنصة (كيتا / هنقرستيشن / جاهز) -----------------------
    # المنصة في recruitment_workflow هي project.project (وليست حساباً
    # تحليلياً مباشرة) - كل منصة لها حساب تحليلي خاص بها (project_id.
    # account_id) يُشتق منه تلقائياً هنا، بدل اختيار الحساب التحليلي يدوياً
    # بمعزل عن المنصة الفعلية.
    project_id = fields.Many2one(
        'project.project', string='المنصة', tracking=True,
        help='المنصة (كيتا/هنقرستيشن/جاهز) - تُقترح تلقائياً من المنصة '
             'الحالية للموظف المختار، ويمكن تغييرها يدوياً إن لزم.',
    )
    analytic_account_id = fields.Many2one(
        'account.analytic.account', string='الحساب التحليلي',
        related='project_id.account_id', store=True, readonly=True,
        help='يُشتق تلقائياً من المنصة المختارة أعلاه - لتحقيق العزل '
             'المالي لكل منصة في القيود المحاسبية.',
    )
    operating_system = fields.Char(string='نظام التشغيل')

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        # sudo() ضروري هنا: project_id/company_id حقلان "خاصان" (Private)
        # من منظور hr.employee (project_id تحديداً حقل مخصَّص أضافه
        # recruitment_workflow، غير مُدرَج في hr.employee.public) - أي
        # مستخدم سداد بنكي عادي (بلا عضوية في مجموعة الموارد البشرية
        # الأصلية hr.group_hr_user) كان سيتلقى AccessError فوراً بمجرد
        # اختيار موظف في أي من الشاشات الخمس، رغم أن هذا القراءة هنا
        # داخلية بحتة (اشتقاق حقل آخر) ولا تعرض بيانات الموظف الخاصة
        # للمستخدم مباشرة - ثغرة حقيقية مكتشفة بالاختبار الفعلي.
        employee = self.employee_id.sudo()
        # المتعاون يُعلَّم على سجله في الموارد البشرية عند إنشائه من مسار
        # التوظيف المبسّط - فيُملأ "نوع الموظف" تلقائياً بدل أن يتذكّره
        # المحاسب في كل سلفة (والنوع هو ما يُبنى عليه الفرز والتقارير).
        if employee and 'is_freelancer' in employee._fields and employee.is_freelancer:
            self.employee_category = 'freelancer'
        if employee and employee.project_id:
            self.project_id = employee.project_id
        # الشركة تُشتق من فرع الموظف نفسه - بدل تركها على الشركة النشطة
        # افتراضياً في جلسة من ينشئ السجل (غالباً الشركة الرئيسية إن لم
        # يُبدّلها المستخدم يدوياً)، والتي قد تختلف عن فرع الموظف الفعلي.
        if employee and employee.company_id:
            self.company_id = employee.company_id

    # -- المبالغ والعملة -------------------------------------------------
    amount = fields.Monetary(string='المبلغ', tracking=True)
    # يُحسب من ضريبة المشتريات الافتراضية للشركة ويبقى قابلاً للتعديل:
    # سجلات معفاة (رسوم حكومية غالباً) يُصفِّرها المحاسب بيده، وعندها
    # تُبنى الفاتورة بالإجمالي بلا ضريبة كما كانت.
    tax_amount = fields.Monetary(
        string='مبلغ الضريبة', compute='_compute_tax_amount',
        store=True, readonly=False,
    )
    total_amount = fields.Monetary(
        string='الإجمالي', compute='_compute_total_amount', store=True,
    )
    currency_id = fields.Many2one(
        'res.currency', string='العملة',
        default=lambda self: self.env.company.currency_id,
    )
    company_id = fields.Many2one(
        'res.company', string='الشركة', default=lambda self: self.env.company,
    )

    # -- المحاسبة ---------------------------------------------------------
    linked_account_id = fields.Many2one(
        'account.account', string='الحساب المرتبط', tracking=True,
        help='حساب الأستاذ العام المرتبط بهذا النوع من المصروفات',
    )
    journal_id = fields.Many2one(
        'account.journal', string='دفتر اليومية', tracking=True,
        domain="[('company_id', 'parent_of', company_id)]",
        help='الدفتر الذي سيُسجَّل فيه هذا القيد - يُحدَّد صراحة بدل '
             'اختيار أول دفتر بنكي متاح تلقائياً. غير مقيَّد بنوع "بنكي" '
             'فقط، حتى تختار دفاتر مخصصة موجودة أصلاً لديكم (مثل "المدفوعات '
             'الحكومية")، دون الحاجة لفاتورة مورد أو شريك محدَّد - القيد '
             'يُسجَّل مباشرة بلا حاجة لربطه بجهة/شريك معيّن. تشمل القائمة '
             'أيضاً دفاتر الشركة الرئيسية (الأعلى في تسلسل الفروع) - '
             'نفس منطق الفروع المستخدم في كل شاشات المحاسبة القياسية '
             'بـ Odoo، لا تقتصر على دفاتر فرعكم فقط.',
    )
    # -- الدفعة المقدمة (استهلاك دوري مع تتبع تحليلي حسب منصة المندوب) ---
    # طلب صريح: مصاريف تُدفع مقدماً لكن تخص المندوب على مدى فترة زمنية
    # بالأيام (كرت العمل: 90/180/270 يوماً، الفندق: بالأشهر...) - يجب أن
    # يتوزع مصروفها تحليلياً حسب المنصة الفعلية للمندوب في كل فترة، لا
    # منصته وقت السداد فقط (قد يتحوّل بين المنصات أثناء الفترة). بدل قيد
    # فوري واحد (_create_settlement_move)، يُنشأ جدول استحقاق دوري
    # (bank.settlement.prepaid.line - نموذج مملوك بالكامل لهذا الموديول،
    # بلا أي اعتماد على تطبيق "أصول" خارجي) - انظر _create_prepaid_schedule
    # وbank_settlement/models/prepaid_schedule.py لتفاصيل الآلية الكاملة.
    is_prepaid = fields.Boolean(
        string='دفعة مقدمة', tracking=True,
        help='فعّلها إن كان هذا المبلغ يغطي فترة زمنية للمندوب (كرت عمل، '
             'إقامة فندقية...) بدل مصروف فوري - يُوزَّع تحليلياً تلقائياً '
             'حسب منصة المندوب الفعلية خلال الفترة، ويُسوَّى تلقائياً عند '
             'أي نقل منصة أثناء سريانها.',
    )
    prepaid_days = fields.Integer(
        string='عدد أيام التغطية', tracking=True,
        help='الفترة التي يغطيها هذا المبلغ بالأيام بالضبط (مثال: 90، '
             '180، 270) - وليس بالأشهر، حتى لو غير مطابقة لحدود الأشهر '
             'التقويمية.',
    )
    prepaid_category_id = fields.Many2one(
        'bank.settlement.prepaid.category', string='فئة الدفعة المقدمة',
        tracking=True, ondelete='restrict',
        help='تحدد حساب "المصروفات المدفوعة مقدماً" (مثال: 114001) وحساب '
             'المصروف الفعلي ودفتر اليومية المستخدَمة لجدولة الاستحقاق. '
             'تُعَدّ مرة واحدة من إعدادات السداد البنكي.',
    )
    prepaid_line_count = fields.Integer(
        string='عدد أسطر جدول الاستحقاق', compute='_compute_prepaid_line_count',
    )

    move_id = fields.Many2one(
        'account.move', string='القيد المحاسبي', readonly=True, copy=False,
    )

    # -- السداد البنكي -----------------------------------------------------
    transfer_date = fields.Date(string='تاريخ التحويل', tracking=True)
    bank_reference = fields.Char(string='رقم السداد البنكي', tracking=True)
    attachment_count = fields.Integer(
        string='عدد المرفقات', compute='_compute_attachment_count',
    )

    notes = fields.Text(string='ملاحظات')

    # يُفعَّل (False) تلقائياً عند الرفض (انظر action_reject أدناه) - يُخرج
    # السجل المرفوض من القوائم النشطة الافتراضية دون حذفه (سجل التدقيق
    # يبقى كاملاً)، ويبقى متاحاً عبر فلتر "مؤرشف" المعياري في Odoo.
    active = fields.Boolean(default=True)

    state = fields.Selection(
        selection=[
            ('draft', 'مسودة'),
            ('under_review', 'تحت المراجعة'),
            ('confirmed', 'مؤكدة'),
            ('done', 'منفّذة'),
            ('rejected', 'مرفوضة'),
            ('cancel', 'ملغاة'),
        ],
        string='الحالة', default='draft', tracking=True, copy=False,
    )
    rejection_reason = fields.Text(string='سبب الرفض', copy=False)
    # ثغرة حقيقية اكتُشفت من الاستخدام الفعلي: "إرجاع للتصحيح" يعيد
    # الحالة نفسها (مثال: under_review) التي تحملها أيضاً السجلات التي
    # لم تُراجَع بعد للمرة الأولى - و_get_editable_states() تقفل الحقول
    # الحساسة (الموظف/المبلغ...) في أي حالة غير "مسودة" (طلب صريح سابق:
    # "القفل يبدأ فور إرسال للمراجعة"). فكان "إرجاع للتصحيح" يُرجع الحالة
    # فعلياً لكن يبقي الحقول مقفولة - يُفرغ الميزة من هدفها الوحيد
    # (التصحيح الفعلي). هذا الحقل يميّز "أُرجعت للتصحيح تحديداً" عن
    # "لم تُراجَع بعد للمرة الأولى" رغم تطابق state في الحالتين - يُضبَط
    # True في action_return_to_previous_stage() أدناه، ويُعاد False
    # تلقائياً فور إعادة المرحلة التالية فعلياً (action_confirm() هنا،
    # أو action_pm_approve()/action_confirm() في advance.py) - أي أن
    # نافذة التصحيح تُغلَق تلقائياً بمجرد إعادة الاعتماد، بما يحافظ على
    # القاعدة الأصلية (القفل فور المراجعة) لكل الحالات الأخرى.
    returned_for_correction = fields.Boolean(
        string='أُرجعت للتصحيح', default=False, copy=False,
        help='تُضبَط تلقائياً عند "إرجاع للتصحيح" - تسمح مؤقتاً بتعديل '
             'الحقول الحساسة (الموظف/المبلغ...) حتى إعادة الاعتماد.',
    )

    def _get_settlement_taxes(self):
        """ضريبة المشتريات الافتراضية للشركة - مصدر واحد لكل السجلات
        (قرار صريح: الأبسط بدل ضريبة لكل نوع).

        لكن للمشتريات وحدها: السجلات التي تُنفَّذ بفاتورة مورد (التأمين
        الطبي، والرسوم الحكومية حين تُصدَر كفاتورة). أما صرف النقد
        لموظف - السلفة قرض يُسترد، وتصفية المندوب صرف مستحق له - فليس
        شراءً من مورد ولا ضريبة عليه. تعميم ضريبة المشتريات عليها كان
        يضخّم سلفة 1000 إلى 1150 ويقيّد الـ150 ذمةً على الموظف."""

        # المتعاون يُعلَّم على سجله في الموارد البشرية عند إنشائه من مسار
        # التوظيف المبسّط - فيُملأ "نوع الموظف" تلقائياً بدل أن يتذكّره
        # المحاسب في كل سلفة (والنوع هو ما يُبنى عليه الفرز والتقارير).
        employee_record = self.employee_id.sudo()
        if employee_record and 'is_freelancer' in employee_record._fields \
                and employee_record.is_freelancer:
            self.employee_category = 'freelancer'
        self.ensure_one()
        if not self._uses_vendor_bill():
            return self.env['account.tax']
        company = self.company_id or self.env.company
        return company.account_purchase_tax_id

    @api.depends('amount', 'company_id')
    def _compute_tax_amount(self):
        """الضريبة كانت تُكتب يدوياً، فتختلف عن حساب أودو ويختلف القيد
        عن السجل. صارت تُحسب من الضريبة نفسها بـcompute_all - وهي التي
        تحسب بها أودو فاتورة المورد حرفياً، فلا فرق في الهللات."""
        for rec in self:
            taxes = rec._get_settlement_taxes()
            if not taxes:
                # خارج مسار فاتورة المورد لا حساب تلقائي إطلاقاً -
                # تبقى القيمة كما أدخلها المحاسب (صفر افتراضاً)، وهو
                # السلوك الذي كان قائماً قبل الحساب التلقائي. التصفير
                # هنا كان يمسح ضريبةً مُدخَلة يدوياً (تحويلات المركبات)
                # بمجرد تعديل المبلغ.
                rec.tax_amount = rec.tax_amount or 0.0
                continue
            if not rec.amount:
                rec.tax_amount = 0.0
                continue
            currency = rec.currency_id or rec.company_id.currency_id
            result = taxes.compute_all(
                rec.amount, currency=currency, quantity=1.0,
                partner=rec._get_settlement_vendor() or None,
            )
            rec.tax_amount = result['total_included'] - result['total_excluded']

    @api.depends('amount', 'tax_amount')
    def _compute_total_amount(self):
        for rec in self:
            rec.total_amount = (rec.amount or 0.0) + (rec.tax_amount or 0.0)

    @api.constrains('amount', 'tax_amount')
    def _check_amount_not_negative(self):
        """يمنع أي مبلغ سالب في أي حالة - لا يوجد سيناريو مشروع لمبلغ/
        ضريبة سالبين هنا (كانت ثغرة حقيقية: لا يوجد أي تحقق سابقاً، يمكن
        تمرير مبلغ سالب حتى مرحلة "منفّذة" وإنشاء قيد محاسبي فعلي به)."""
        for rec in self:
            if rec.amount and rec.amount < 0:
                raise UserError('المبلغ لا يمكن أن يكون سالباً.')
            if rec.tax_amount and rec.tax_amount < 0:
                raise UserError('مبلغ الضريبة لا يمكن أن يكون سالباً.')

    def _check_amount_positive_before_submit(self):
        """يتحقق من أن المبلغ موجب فعلياً (وليس صفراً أو فارغاً) قبل
        إرسال السجل للمراجعة - النماذج التي تُسمّي إجراء الإرسال بأسلوب
        مختلف (advance.py: state مختلف) تستدعيها صراحة قبل تنفيذ
        الانتقال."""
        for rec in self:
            if not rec.amount or rec.amount <= 0:
                raise UserError('يجب تحديد مبلغ أكبر من صفر قبل إرسال السجل للمراجعة.')

    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = self.env['ir.attachment'].search_count([
                ('res_model', '=', rec._name), ('res_id', '=', rec.id),
            ])

    def _compute_prepaid_line_count(self):
        for rec in self:
            rec.prepaid_line_count = self.env['bank.settlement.prepaid.line'].search_count([
                ('res_model', '=', rec._name), ('res_id', '=', rec.id),
            ])

    def action_post_due_prepaid_lines(self):
        """ترحيل كل أسطر الاستحقاق المستحقة الآن يدوياً - بديل مباشر
        للمهمة المجدولة (المعطَّلة تلقائياً في بيئات Odoo.sh غير
        الإنتاجية)، وأي خطأ يظهر فوراً بدل بقاء السطر "لم يستحق بعد"
        بلا تفسير."""
        self.ensure_one()
        self._check_group(
            'bank_settlement.group_bank_settlement_reviewer',
            'bank_settlement.group_bank_settlement_manager',
        )
        today = fields.Date.context_today(self)
        due = self.env['bank.settlement.prepaid.line'].sudo().search([
            ('res_model', '=', self._name), ('res_id', '=', self.id),
            ('state', '=', 'draft'), ('period_end_date', '<=', today),
        ])
        if not due:
            raise UserError(_(
                'لا توجد فترات مستحقة الآن - كل الفترات المتبقية لم تنتهِ بعد.'
            ))
        due._post_entry()
        self.message_post(body=_(
            'رُحّلت %s فترة مستحقة يدوياً.'
        ) % len(due))

    def action_cancel_prepaid_schedule(self):
        """إيقاف ما تبقّى من جدول استحقاق "الدفعة المقدمة" - يُلغي كل
        الأسطر التي لم تُرحَّل بعد فلا تُرحَّل مستقبلاً (مندوب غادر، رسوم
        عُكست، جدول بُني بالخطأ). القيود المُرحَّلة فعلاً لا تُمَس.

        تنبيه محاسبي: الرصيد المتبقي في حساب "المصروفات المدفوعة مقدماً"
        لا يُعالَج تلقائياً - يحتاج قيد تسوية/إقفال يدوياً من المحاسب،
        لأن وجهته تختلف حسب الحالة (مصروف فوري، مطالبة على المندوب،
        استرداد من الجهة)."""
        self.ensure_one()
        self._check_group('bank_settlement.group_bank_settlement_manager')
        remaining = self.env['bank.settlement.prepaid.line'].sudo().search([
            ('res_model', '=', self._name), ('res_id', '=', self.id),
            ('state', '=', 'draft'),
        ])
        if not remaining:
            raise UserError(_('لا توجد أسطر استحقاق قابلة للإيقاف.'))
        total = sum(remaining.mapped('amount'))
        remaining.action_cancel_line()
        self.message_post(body=_(
            'أُوقف ما تبقّى من جدول استحقاق الدفعة المقدمة: %(count)s سطراً '
            'بإجمالي %(total)s. الرصيد المتبقي في حساب المصروفات المدفوعة '
            'مقدماً يحتاج قيد تسوية يدوياً.'
        ) % {'count': len(remaining), 'total': total})

    def action_view_prepaid_lines(self):
        """يفتح جدول استحقاق "الدفعة المقدمة" الخاص بهذا السجل - انظر
        prepaid_schedule.py."""
        self.ensure_one()
        return {
            'name': 'جدول استحقاق الدفعة المقدمة',
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.prepaid.line',
            'view_mode': 'list,form',
            'domain': [('res_model', '=', self._name), ('res_id', '=', self.id)],
        }

    def _fill_employee_derived_vals(self, vals):
        """يشتق المشروع/الشركة من الموظف المحدَّد في vals['employee_id']
        صراحة، بنفس منطق _onchange_employee_id أعلاه - لكن من جهة
        الخادم مباشرة، بدل الاعتماد فقط على onchange في نموذج الواجهة.
        ضروري لأن onchange وحده لا يكفي: (1) الحقل قد لا يكون معروضاً في
        كل الشاشات فيُهمَل التحديث المرئي عند الحفظ، (2) create()/write()
        القادمة من RPC/API مباشرة لا تمر بـ onchange إطلاقاً."""
        if not vals.get('employee_id'):
            return
        # sudo() لنفس سبب _onchange_employee_id أعلاه - create()/write()
        # يُنفَّذان باسم المستخدم الفعلي (وليس onchange وحده)، فبلا sudo()
        # هنا كان أي "مستخدم" سداد بنكي عادي (بلا hr.group_hr_user) سيفشل
        # بمجرد محاولة إنشاء سجل بموظف محدَّد.
        employee = self.env['hr.employee'].sudo().browse(vals['employee_id'])
        if 'project_id' not in vals and employee.project_id:
            vals['project_id'] = employee.project_id.id
        if 'company_id' not in vals and employee.company_id:
            vals['company_id'] = employee.company_id.id

    @api.model_create_multi
    def create(self, vals_list):
        internal = is_internal(self.env, self._STATE_WRITE_KEY)
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self._get_sequence_code_for_create(vals)
            self._fill_employee_derived_vals(vals)
            # الإنشاء في حالة متقدّمة مباشرةً يتخطّى سلسلة الاعتماد كما
            # يتخطّاها تغيير الحالة بـwrite - السجل الجديد يبدأ مسودة
            # دائماً، ويتقدّم بأزرار الاعتماد وحدها.
            if not internal and vals.get('state') not in (None, False, 'draft'):
                raise UserError(
                    'لا يمكن إنشاء سجل سداد في حالة متقدّمة مباشرةً - '
                    'يبدأ السجل مسودة ويتقدّم بأزرار الاعتماد.'
                )
        return super().create(vals_list)

    def _get_locked_fields_after_approval(self):
        """الحقول التي تُحدِّد هوية الطرف والمبلغ الفعلي للسداد - لا يجوز
        تعديلها بعد اعتماد المدير العام (تأكيد) فما فوق، بغض النظر عمّن
        أنشأ السجل أو من يحاول التعديل، وبغض النظر عن وجود قيد محاسبي من
        عدمه بعد - وإلا أصبحت الموافقة نفسها بلا معنى (يُعتمَد على مبلغ/
        شخص، ثم يُغيَّران بعد الاعتماد مباشرة). النماذج الفرعية التي لها
        حقول هوية/مبلغ إضافية خاصة بها (نوع الرسوم، الجهة، السيارة...)
        تُضيفها هنا عبر تجاوز هذه الدالة.

        ملاحظة: linked_account_id/journal_id/transfer_date/bank_reference
        ليست هنا عمداً - لها نافذة تعديل خاصة تبدأ بعد الاعتماد تحديداً
        (انظر _get_bank_fields_editable_state أدناه)، بما أنها بيانات
        السداد الفعلي (خاصة بالمحاسب وقت الصرف تحديداً) ولا تظهر أصلاً
        في الواجهة قبل ذلك - لا معنى لقفلها بنفس شرط "مسودة/تحت
        المراجعة" كباقي الحقول هنا."""
        # project_id (المنصة) مقفول هنا مع employee_id عمداً - يُشتق تلقائياً
        # من منصة الموظف المختار (انظر _fill_employee_derived_vals/
        # _onchange_employee_id أعلاه)، وحساب المنصة التحليلي (analytic_
        # account_id) يُحسَب منه مباشرة - فالسماح بتعديله يدوياً بعد
        # الاعتماد يُتيح تغيير العزل المالي بين المنصات (كيتا/هنقرستيشن/
        # جاهز) لسجل مُعتمَد فعلاً، رغم قفل الموظف نفسه.
        # company_id: ثغرة حقيقية اكتُشفت بمراجعة شاملة (تدقيق صلاحيات
        # Studio) - كان الحقل يظهر readonly="1" في كل الشاشات (تسهيل
        # واجهة فقط)، بلا أي حماية فعلية من جهة الخادم؛ تعديله مباشرة
        # (عبر RPC، أو بعد إزالة قيد الواجهة عبر Studio) كان يغيّر الفرع/
        # الشركة المحاسبية لسجل مُعتمَد فعلاً بلا أي مانع. يُشتق تلقائياً
        # من فرع الموظف فقط (انظر _fill_employee_derived_vals)، ولا يُشترط
        # تعديله يدوياً منفصلاً عنه أصلاً.
        # is_prepaid/prepaid_days/prepaid_category_id: ثغرة حقيقية - كانت
        # مفتوحة للتعديل حتى بعد التنفيذ، رغم أن جدول الاستحقاق كامل
        # يكون قد بُني منها فعلاً (عدد الأيام والحسابات ودفتر اليومية).
        # تعديلها بعدها لا يغيّر الجدول المبني إطلاقاً، فيصبح رأس السجل
        # يقول شيئاً وجدوله يقول شيئاً آخر - أسوأ من منع التعديل.
        return [
            'employee_id', 'employee_category', 'project_id', 'amount',
            'tax_amount', 'company_id',
            'is_prepaid', 'prepaid_days', 'prepaid_category_id',
        ]

    prepaid_start_date = fields.Date(
        string='بداية تغطية الدفعة المقدمة', readonly=True, copy=False,
        help='التاريخ الفعلي الذي بُني منه جدول الاستحقاق - يُحسب مرة '
             'واحدة عند أول إتمام ويُثبَّت، فلا يزحف عند إعادة الإتمام '
             'بعد تصحيح.',
    )

    def _get_prepaid_coverage_start(self):
        """تاريخ بدء تغطية الدفعة المقدمة - تاريخ التحويل افتراضياً.
        يتجاوزه bank.settlement.government.fee لرسوم التجديد (إقامة/كرت
        عمل) فيبدأ من اليوم التالي لانتهاء الوثيقة."""
        self.ensure_one()
        return self.transfer_date or fields.Date.context_today(self)

    def _resolve_prepaid_start_date(self):
        """يُثبِّت تاريخ البدء عند أول إتمام ثم يُعيده كما هو دائماً.

        التثبيت ضروري لا تحسيني: مصدر التاريخ قد يكون حقلاً *نُحدِّثه
        نحن* بعد الإتمام (تاريخ انتهاء الإقامة يُدفَع لنهاية التغطية) -
        فإعادة الحساب عند إتمام ثانٍ بعد تصحيح كانت ستقرأ التاريخ الجديد
        فتزحف التغطية سنةً كاملة إلى الأمام في كل تصحيح."""
        self.ensure_one()
        if not self.prepaid_start_date:
            self.with_context(
                bank_settlement_skip_approval_lock=INTERNAL,
            ).prepaid_start_date = self._get_prepaid_coverage_start()
        return self.prepaid_start_date

    def _get_type_default_account(self):
        """حساب المصروف الافتراضي من *نوع* السجل - يتجاوزه كل نموذج له نوع
        يحمل حساباً (الرسوم الحكومية، التأمين الطبي)."""
        return self.env['account.account']

    def _get_expense_account(self):
        """الحساب الذي يُقيَّد عليه المصروف فعلاً: "الحساب المرتبط" إن
        حُدِّد، وإلا حساب النوع الافتراضي.

        الاحتياط وقت الاستخدام (لا الاعتماد وحده) يغطي سجلات اعتُمدت قبل
        إضافة الحساب الافتراضي للأنواع، وأي مسار لا يمر بـaction_confirm."""
        self.ensure_one()
        return self.linked_account_id or self._get_type_default_account()

    def _get_done_state(self):
        """اسم حالة "منفّذ" في هذا النموذج - السلفة تسمّيها "paid" (تم
        الصرف)، فتُجاوزها. كل منطق ما-بعد-التنفيذ (الإرجاع للتصحيح،
        إلغاء التنفيذ) يمرّ من هنا بدل مقارنة نصية بـ'done'."""
        return 'done'

    def _get_editable_states(self):
        """الحالات التي يُسمح فيها بتعديل الحقول الحساسة أعلاه - "مسودة"
        فقط، أي أن القفل يبدأ فور "إرسال للمراجعة" مباشرة، قبل أي اعتماد
        فعلي - بناءً على طلب صريح (بنفس قاعدة السلفة والتي كانت أشد من
        بقية الشاشات، عُمِّمت الآن على الجميع)."""
        return ('draft',)

    def _get_correction_editable_fields(self):
        """من بين حقول _get_locked_fields_after_approval() أعلاه، هذه
        فقط التي يُسمح بتعديلها أثناء نافذة "إرجاع للتصحيح" المؤقتة
        (returned_for_correction=True) - طلب صريح: "فقط يتعدل المبلغ...
        اما الاسم فلا يفتح" - أي أن هوية الموظف/المنصة تبقى مقفولة
        دائماً (لا تُصحَّح بهذه الطريقة؛ لو كان الموظف خاطئاً من الأساس
        فالحل رفض السجل وإنشاء سجل صحيح جديد)، ويُقتصر التصحيح المؤقت
        على المبلغ فقط. النموذج الفرعي الذي يستخدم اسماً بديلاً للمبلغ
        (representative_settlement.py: settlement_amount) يُضيفه هنا."""
        return ['amount']

    # دفتر اليومية/الحساب المرتبط/تاريخ التحويل/رقم السداد البنكي - كلها
    # بيانات السداد الفعلي التي يُدخلها المحاسب تحديداً وقت صرف المبلغ
    # فعلياً، لا قبل ذلك (طلب صريح: "تاريخ التحويل... خاص بالمحاسبة عند
    # صرف المبلغ - خليه مفعل لآخر خطوة وبعدها اغلقه بعد تم الصرف").
    _BANK_FIELDS = ('linked_account_id', 'journal_id', 'transfer_date', 'bank_reference')

    def _get_locked_bank_fields(self):
        """الحقول ضمن _BANK_FIELDS التي لا تزال مقفولة فعلياً حتى مرحلة
        الاعتماد - النموذج الفرعي يمكنه استثناء حقل منها بتجاوز هذه
        الدالة (مثال: government_fee.py يستثني bank_reference، لأنه
        متعلق أصلاً بمن يرفع الطلب نفسه - طلب صريح: "خلي رقم السداد
        مفتوح من البداية" - وليس بالمحاسب وقت الصرف كباقي حقول السداد)."""
        return self._BANK_FIELDS

    def _get_bank_fields_editable_state(self):
        """الحالة الوحيدة التي يُسمح فيها بتحديد بيانات السداد الفعلي
        (دفتر اليومية، الحساب المرتبط، تاريخ التحويل، رقم السداد البنكي)
        - بعد اعتماد المدير العام تحديداً (وهي أول مرة تظهر فيها بالواجهة
        أصلاً، انظر الشاشات المختلفة) وقبل تسجيل السداد/التحويل الفعلي
        (بعدها تُستخدَم قيمها لإنشاء القيد المحاسبي، فلا معنى لتغييرها).
        النماذج التي تُسمّي حالة الاعتماد باسم مختلف (advance.py:
        'approved' بدل 'confirmed') تُجاوز هذه الدالة."""
        return 'confirmed'

    _STATE_WRITE_KEY = 'bank_settlement_state_write'

    def _write_state(self, vals):
        """المعبر الوحيد لتغيير حالة سجل السداد.

        الحارس في write() يرفض أي تغيير حالة لا يمر من هنا، فلا يستطيع
        مستخدم يملك صلاحية الكتابة أن يقفز بالسجل إلى "تم الصرف"
        بـwrite مباشر عبر RPC متجاوزاً موافقة مسؤول المشروع واعتماد
        المدير العام (ثغرة مُثبتة بفحص مباشر)."""
        return self.with_context(**{self._STATE_WRITE_KEY: INTERNAL}).write(vals)

    def write(self, vals):
        if 'state' in vals and not is_internal(self.env, self._STATE_WRITE_KEY):
            raise UserError(
                'لا يمكن تغيير حالة سجل السداد بالكتابة المباشرة - '
                'استخدم أزرار الإرسال/الموافقة/الاعتماد، فكل انتقال '
                'يمر بفحص صلاحيته ويُسجَّل في سجل التتبع.'
            )
        skip_lock = is_internal(self.env, 'bank_settlement_skip_approval_lock')
        locked = self._get_locked_fields_after_approval()
        # يُتجاوز القفل عمداً لعملية نظامية واحدة: إكمال حقل الموظف
        # تلقائياً بمجرد إنشاء سجله الرسمي (hr.employee) في recruitment_
        # workflow - يستهدف نفس الشخص المرشّح بالضبط (لا تغيير فعلي "لمن")،
        # وليس تعديلاً يدوياً حقيقياً. انظر bank_settlement/models/
        # recruitment_request.py: _create_employee().
        locked_in_vals = [f for f in vals if f in locked]
        if locked_in_vals and not skip_lock:
            for rec in self:
                if rec.state in rec._get_editable_states():
                    continue
                # أثناء نافذة "إرجاع للتصحيح" المؤقتة، يُسمح فقط بتعديل
                # الحقول ضمن _get_correction_editable_fields() (المبلغ
                # تحديداً) - هوية الموظف/المنصة تبقى مقفولة دائماً حتى
                # لو أُرجع السجل للتصحيح (طلب صريح).
                correction_fields = (
                    rec._get_correction_editable_fields() if rec.returned_for_correction else ()
                )
                disallowed = [f for f in locked_in_vals if f not in correction_fields]
                if disallowed:
                    raise UserError(
                        'لا يمكن تعديل بيانات السداد الأساسية (الموظف/'
                        'المنصة) بعد اعتماد المدير العام. استخدم "إرجاع '
                        'للتصحيح" لتعديل المبلغ فقط، أو ارفض السجل وأنشئ '
                        'سجلاً جديداً صحيحاً إن كان الموظف نفسه خاطئاً.'
                    )
        if any(f in vals for f in self._get_locked_bank_fields()) and not skip_lock:
            for rec in self:
                # نافذة "إرجاع للتصحيح" تفتح بيانات السداد البنكي مؤقتاً
                # أيضاً (رقم السداد/الحساب المرتبط/دفتر اليومية) - طلب
                # صريح - وليس فقط حالة "مؤكدة" القياسية.
                if rec.state != rec._get_bank_fields_editable_state() and not rec.returned_for_correction:
                    raise UserError(
                        'بيانات السداد الفعلي (دفتر اليومية، الحساب المرتبط، '
                        'تاريخ التحويل، رقم السداد البنكي) لا يمكن تحديدها '
                        'إلا بعد اعتماد المدير العام مباشرة، وقبل تسجيل '
                        'السداد/التحويل الفعلي (أو أثناء "إرجاع للتصحيح").'
                    )
        self._fill_employee_derived_vals(vals)
        res = super().write(vals)
        if 'state' in vals:
            for rec in self:
                rec._schedule_stage_activity()
        return res

    def _get_first_group_user(self, group_xmlid):
        group = self.env.ref(group_xmlid, raise_if_not_found=False)
        return group.all_user_ids[:1] if group else self.env['res.users']

    def _get_stage_responsible_user(self):
        """المستخدم الذي يجب تنبيهه بضرورة اتخاذ إجراء في الحالة الحالية -
        كان السداد البنكي بلا أي إشعار فعلي إطلاقاً سابقاً (يجب تفقّد
        القوائم يدوياً). النماذج التي تُسمّي حالاتها بأسماء مختلفة
        (advance.py) تُجاوز هذه الدالة."""
        self.ensure_one()
        if self.state == 'under_review':
            return self._get_first_group_user('bank_settlement.group_bank_settlement_manager')
        if self.state == 'confirmed':
            return self._get_first_group_user('bank_settlement.group_bank_settlement_reviewer')
        if self.state == 'rejected':
            return self.create_uid
        return self.env['res.users']

    def _schedule_stage_activity(self):
        """يُنهي أي نشاط سابق متعلق بهذا السجل (الحالة تغيّرت، فالإجراء
        المطلوب سابقاً لم يعد ذا قيمة) ثم يجدول تنبيهاً جديداً لصاحب
        القرار في الحالة الجديدة (إن وُجد)، بقناتين معاً:
        1. نشاط (Activity/To-Do) - يبقى ظاهراً حتى يُنجَز، في شاشة
           "الأنشطة" المنفصلة (لا يظهر في صندوق الدردشة/الجرس).
        2. رسالة مباشرة في صندوق الدردشة (Discuss/الجرس) - أسرع للملاحظة
           لكن يمكن تجاهلها أو ضياعها بسهولة، طلب صريح بالإضافة للنشاط
           وليس بديلاً عنه."""
        self.ensure_one()
        self.activity_ids.action_feedback(feedback='تغيّرت حالة السجل')
        user = self._get_stage_responsible_user()
        if not user:
            return
        self.activity_schedule(
            act_type_xmlid='mail.mail_activity_data_todo',
            summary='مطلوب إجراؤك: %s' % self.name,
            user_id=user.id,
        )
        if user.partner_id:
            self.message_post(
                body='مطلوب إجراؤك على %s.' % self.name,
                partner_ids=user.partner_id.ids,
            )

    def unlink(self):
        # سجلات السداد البنكي سجل تدقيق ومراجعة دائم - يُمنع حذفها نهائياً
        # بعد مغادرة "مسودة" (حتى لممن يملك صلاحية الحذف على مستوى ir.
        # model.access، مثل مدير عام السداد البنكي)، حفاظاً على أثر كامل
        # لكل سجل رُفع للمراجعة أو اعتُمد أو نُفِّذ فعلياً - بنفس مبدأ
        # recruitment_workflow.recruitment_request.unlink(). "إرجاع للتصحيح"
        # هو البديل الوحيد لمن غادر "مسودة" ضمن سير العمل الطبيعي. يُتجاوز
        # الشرط عمداً عبر نفس سياق تجاوز القفل العام
        # (bank_settlement_skip_approval_lock) في حالة نظامية واحدة محدَّدة
        # فقط، وليس حذفاً يدوياً حراً: حذف سجل "الرسوم الحكومية" غير
        # المسدَّد بعد عند "إرجاع للتصحيح" من recruitment_workflow (انظر
        # bank_settlement/models/recruitment_request.py:
        # _unlock_gov_fee_for_correction).
        if not is_internal(self.env, 'bank_settlement_skip_approval_lock'):
            for rec in self:
                if rec.state != 'draft':
                    raise UserError(
                        'لا يمكن حذف هذا السجل نهائياً بعد مغادرة "مسودة" - '
                        'للحفاظ على سجل تدقيق ومراجعة كامل. استخدم "رفض" '
                        'أو "إرجاع للتصحيح" بدلاً من ذلك إن احتجت إيقافه.'
                    )
        return super().unlink()

    def _get_sequence_code_for_create(self, vals):
        """كل نموذج فرعي يجب أن يحدد كود التسلسل الخاص به."""
        seq_code = self._sequence_code()
        return self.env['ir.sequence'].next_by_code(seq_code) or 'New'

    def _sequence_code(self):
        raise NotImplementedError(
            'يجب تعريف _sequence_code() في كل نموذج فرعي'
        )

    # -- انتقالات الحالة ----------------------------------------------------
    def _check_group(self, *group_xmlids):
        """طبقة حماية من جهة الخادم للانتقالات الحساسة - لا تعتمد فقط على
        إخفاء الأزرار في الواجهة (والتي يمكن تجاوزها عبر RPC/API مباشرة)."""
        self.ensure_one()
        # الاعتماد المباشر من الإدارة يتخطى هذا الفحص وحده. آمن رغم أن
        # _check_group تحرس أيضاً إجراءات غير الاعتماد (رفض، إرجاع، إلغاء
        # تنفيذ): السياق لا يُضبط إلا داخل action_direct_approve، التي لا
        # تستدعي سوى خطوات الاعتماد (_get_direct_approval_step).
        if self._is_approval_override_active():
            return
        if not any(self.env.user.has_group(g) for g in group_xmlids):
            raise UserError('ليست لديك الصلاحية للقيام بهذا الإجراء.')

    # -- الاعتماد المباشر من الإدارة (الطلبات الطائرة) --------------------
    # نفس المجموعة المستخدمة في سير التوظيف (هذا الموديول يعتمد عليه):
    # صلاحية واحدة مقصودة تُمنح بالاسم، لا يملكها أي مستوى تلقائياً.
    _APPROVAL_OVERRIDE_GROUP = 'recruitment_workflow.group_approval_override'

    direct_approval_user_id = fields.Many2one(
        'res.users', string='اعتُمد مباشرةً بواسطة', readonly=True, copy=False,
    )
    direct_approval_date = fields.Datetime(
        string='تاريخ الاعتماد المباشر', readonly=True, copy=False,
    )
    direct_approval_reason = fields.Text(
        string='سبب الاعتماد المباشر', readonly=True, copy=False,
    )

    def _is_approval_override_active(self):
        """داخل اعتماد مباشر *ومن يملك التجاوز فعلاً* - الشرطان معاً: السياق
        وحده يمكن تمريره من أي عميل RPC فلا يمنح شيئاً دون المجموعة، والمجموعة
        وحدها لا تتخطى القيود في الأزرار العادية."""
        return bool(
            is_internal(self.env, 'bank_settlement_direct_approval')
            and self.env.user.has_group(self._APPROVAL_OVERRIDE_GROUP)
        )

    def _get_direct_approval_step(self):
        """خطوة الاعتماد التالية من الحالة الحالية، أو None عند بلوغ أول حالة
        تنفيذية ("مؤكدة" - حيث يُدخل المحاسب بيانات السداد ويُتمّ). يتجاوزها
        advance.py لسلسلة حالاته المختلفة."""
        self.ensure_one()
        return {
            'draft': self.action_submit_review,
            'under_review': self.action_confirm,
        }.get(self.state)

    def action_open_direct_approval_wizard(self):
        self.ensure_one()
        self._check_can_direct_approve()
        return {
            'name': _('اعتماد مباشر من الإدارة'),
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.direct.approval.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_res_model': self._name, 'default_res_id': self.id},
        }

    def _check_can_direct_approve(self):
        self.ensure_one()
        if not self.env.user.has_group(self._APPROVAL_OVERRIDE_GROUP):
            raise UserError(_('الاعتماد المباشر يتطلب صلاحية "تجاوز صلاحيات الاعتماد".'))
        if not self._get_direct_approval_step():
            raise UserError(_(
                'الاعتماد المباشر متاح قبل اكتمال الاعتماد فقط - هذا السجل '
                'تجاوزه بالفعل.'
            ))

    def action_direct_approve(self, reason=False):
        """يعبر كل خطوات الاعتماد دفعة واحدة ويتوقف عند أول حالة تنفيذية.

        يمر عبر نفس أزرار الاعتماد العادية لا بكتابة الحالة مباشرةً - فتسري
        متطلبات البيانات (المبلغ موجب قبل الإرسال...) والآثار الجانبية
        (تعبئة حساب النوع الافتراضي عند الاعتماد، والإشعارات). المتخطَّى
        فقط "مَن يحق له" (_check_group) وقاعدة "مسؤول مشروع الموظف تحديداً"
        في السلفة. ولا يُتمّ السجل: الصرف والترحيل المحاسبي يبقيان للمحاسب."""
        if not reason or not reason.strip():
            raise UserError(_('يجب توضيح سبب الاعتماد المباشر.'))
        for rec in self:
            rec._check_can_direct_approve()
            selection = dict(rec._fields['state'].selection)
            start = selection.get(rec.state, rec.state)
            passed = []
            approver = rec.with_context(bank_settlement_direct_approval=INTERNAL)
            for _step in range(6):  # سقف أمان
                step = approver._get_direct_approval_step()
                if not step:
                    break
                passed.append(selection.get(approver.state, approver.state))
                step()
            rec.with_context(bank_settlement_skip_approval_lock=INTERNAL).write({
                'direct_approval_user_id': self.env.user.id,
                'direct_approval_date': fields.Datetime.now(),
                'direct_approval_reason': reason,
            })
            rec.message_post(body=_(
                '<b>اعتماد مباشر من الإدارة</b> بواسطة %(user)s<br/>'
                'من "%(start)s" إلى "%(end)s"، متخطياً: %(steps)s<br/>'
                'السبب: %(reason)s'
            ) % {
                'user': self.env.user.name,
                'start': start,
                'end': selection.get(rec.state, rec.state),
                'steps': '، '.join(passed) or '—',
                'reason': reason,
            })
        return True

    def action_submit_review(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError('يمكن إرسال السجلات في حالة "مسودة" فقط للمراجعة.')
        self._check_amount_positive_before_submit()
        self._write_state({'state': 'under_review'})

    def action_confirm(self):
        """التأكيد (تحت المراجعة -> مؤكدة) - يقتصر على المدير العام، حسب
        سير العمل الفعلي المطلوب."""
        for rec in self:
            if rec.state != 'under_review':
                raise UserError('يمكن تأكيد السجلات في حالة "تحت المراجعة" فقط.')
            rec._check_group('bank_settlement.group_bank_settlement_manager')
        # إعادة الاعتماد فعلياً تُغلق نافذة التصحيح المؤقتة (returned_for_
        # correction) - انظر شرحها عند تعريف الحقل أعلاه.
        self._write_state({'state': 'confirmed', 'returned_for_correction': False})
        # تعبئة "الحساب المرتبط" من حساب النوع الافتراضي في هذه اللحظة
        # تحديداً لا قبلها: حقول السداد مقفولة حتى "مؤكدة"
        # (_get_bank_fields_editable_state)، فهذه أول لحظة يُسمح فيها
        # بكتابتها - وهي أيضاً أول لحظة يراها المحاسب، فيجدها معبّأة
        # ويستطيع تغييرها قبل الإتمام. لا تُدهَس قيمة اختارها يدوياً.
        for rec in self:
            if not rec.linked_account_id:
                default = rec._get_type_default_account()
                if default:
                    rec.linked_account_id = default

    def action_done(self):
        """إتمام السداد/التحويل — ينشئ القيد المحاسبي إن لم يكن موجوداً
        (أو القيد الأولي + جدول استحقاق "دفعة مقدمة" كامل إن كان
        is_prepaid مفعَّلاً - انظر _create_prepaid_schedule). متاح
        للمحاسب فما فوق (بعد اعتماد المدير العام مسبقاً)."""
        for rec in self:
            if rec.state != 'confirmed':
                raise UserError('يجب تأكيد السجل أولاً قبل إتمامه.')
            rec._check_group(
                'bank_settlement.group_bank_settlement_reviewer',
                'bank_settlement.group_bank_settlement_manager',
            )
            if rec.is_prepaid:
                rec._ensure_prepaid_schedule_posted()
            else:
                rec._ensure_settlement_move_posted()
        self._write_state({'state': 'done'})

    def _prepaid_schedule_base(self):
        """المبلغ الذي يُستهلك على الفترات = ما دخل حساب "المصروفات
        المدفوعة مقدماً" فعلاً.

        في مسار فاتورة المورد مع ضريبة، يدخل الحساب *الصافي* وحده
        (الضريبة سطر مستقل: ضريبة مدخلات تُسترد، لا أصل يُستهلك شهرياً)،
        بينما القيد المباشر يُدخل الإجمالي كاملاً. استهلاك الإجمالي في
        الحالة الأولى كان يُخرج رصيد الحساب سالباً بقيمة الضريبة بالضبط
        عند آخر فترة - عيب أدخلَته إضافةُ الضريبة، كشفه تشغيل
        الاختبارات على قاعدة فيها شجرة حسابات."""
        self.ensure_one()
        if self._uses_vendor_bill() and self.tax_amount and self._get_settlement_taxes():
            return self.amount
        return self.total_amount

    def _compute_prepaid_schedule_lines(self, start_date, end_date, total_amount):
        """يبني جدول استهلاك دقيق بالأيام (وليس بتقريب شهري) - لكل شهر
        تقويمي يتقاطع مع [start_date, end_date]، يُحسَب مبلغه بنسبة عدد
        أيام التداخل الفعلي مع إجمالي أيام الفترة كاملة، مهما كان عدد
        الأيام (90، 180، 270، أو أي رقم آخر) ومهما كان يوم البداية.
        السطر الأخير يمتص فرق التقريب (Rounding) ليبقى المجموع مطابقاً
        تماماً للمبلغ الإجمالي دائماً. يُعيد قائمة
        (period_start, period_end, amount)."""
        total_days = (end_date - start_date).days + 1
        if total_days <= 0:
            raise UserError(_('فترة تغطية الدفعة المقدمة غير صحيحة.'))
        currency_decimals = self.currency_id.decimal_places
        lines = []
        cur = start_date
        remaining_amount = total_amount
        while cur <= end_date:
            month_last_day = calendar.monthrange(cur.year, cur.month)[1]
            month_end = cur.replace(day=month_last_day)
            period_end = min(month_end, end_date)
            days_in_period = (period_end - cur).days + 1
            if period_end >= end_date:
                amount = remaining_amount  # السطر الأخير: يمتص فرق التقريب
            else:
                amount = round(total_amount * days_in_period / total_days, currency_decimals)
            remaining_amount -= amount
            lines.append((cur, period_end, amount))
            cur = period_end + timedelta(days=1)
        return lines

    def _create_prepaid_schedule(self):
        """يسجّل السداد الفعلي فوراً (مديناً حساب "المصروفات المدفوعة
        مقدماً"، دائناً دفتر اليومية البنكي المحدَّد كالمعتاد) بكامل
        المبلغ، ثم يبني جدول استحقاق دوري دقيق بالأيام
        (bank.settlement.prepaid.line - انظر _compute_prepaid_schedule_
        lines للحساب، وprepaid_schedule.py._post_entry للتوزيع التحليلي
        الديناميكي حسب منصة المندوب عند ترحيل كل سطر). يعيد قيد السداد
        الأولي (id) ليُخزَّن في move_id، بنفس دور _create_settlement_move
        للسجلات غير المدفوعة مقدماً."""
        self.ensure_one()
        if not self.prepaid_category_id:
            raise UserError(_('يجب تحديد "فئة الدفعة المقدمة" أولاً.'))
        if self.prepaid_days <= 0:
            raise UserError(_('يجب تحديد "عدد أيام التغطية" أولاً (أكبر من صفر).'))
        if not self.employee_id:
            raise UserError(_('يجب تحديد الموظف/المندوب أولاً.'))
        # الدفتر مطلوب للقيد المباشر وحده - مسار الفاتورة يتحقق من نوعه
        # (مشتريات) في _get_settlement_bill_vals، ويقبل تركه فارغاً
        # ليُستخدَم دفتر المشتريات الافتراضي.
        if not self._uses_vendor_bill() and not self.journal_id:
            raise UserError(
                'لا يمكن إنشاء القيد المحاسبي بدون تحديد "دفتر اليومية البنكي".'
            )
        # قيود الاستحقاق تُبنى بحقلي مدين/دائن مباشرة، وهما بعملة الشركة
        # دائماً - فلو كانت عملة السجل مختلفة لسُجّلت المبالغ بقيمتها
        # الرقمية كما هي بعملة الشركة (خطأ صامت في قيمة القيد). يُمنع
        # صراحة بدل التسجيل الخاطئ.
        company_currency = self.company_id.currency_id or self.env.company.currency_id
        if self.currency_id and company_currency and self.currency_id != company_currency:
            raise UserError(_(
                'الدفعة المقدمة مدعومة بعملة الشركة (%(company)s) فقط - '
                'هذا السجل بعملة %(record)s. سجّله بعملة الشركة، أو '
                'أنشئه كمصروف فوري عادي بدل الدفعة المقدمة.'
            ) % {
                'company': company_currency.name,
                'record': self.currency_id.name,
            })
        start_date = self._resolve_prepaid_start_date()
        end_date = start_date + timedelta(days=self.prepaid_days - 1)
        schedule = self._compute_prepaid_schedule_lines(
            start_date, end_date, self._prepaid_schedule_base())

        # المستند الأولي (قيد مباشر أو فاتورة مورد) يُرحَّل فوراً: المبلغ
        # التزم به فعلاً بمجرد "تم"، ويجب أن يظهر في رصيد "المصروفات
        # المدفوعة مقدماً" بلا انتظار ترحيل يدوي - ثغرة حقيقية اكتُشفت
        # من الاستخدام الفعلي. انظر _get_prepaid_initial_doc_vals لبنيته.
        move = self.env['account.move'].sudo().create(
            self._get_prepaid_initial_doc_vals(start_date))
        move.with_context(
            bank_settlement_internal_move_write=INTERNAL).action_post()

        self._build_prepaid_lines(schedule)
        self._push_employee_document_expiry(end_date)
        return move.id

    def _build_prepaid_lines(self, schedule):
        """ينشئ أسطر جدول الاستحقاق من الجدول المحسوب - فُصلت عن
        _create_prepaid_schedule لأنها تُستدعى أيضاً عند إعادة بناء
        الجدول بعد تصحيح المبلغ."""
        self.ensure_one()
        Line = self.env['bank.settlement.prepaid.line'].sudo()
        for index, (period_start, period_end, amount) in enumerate(schedule):
            # فترة يتلاشى مبلغها بالتقريب (حالة حدّية) - لا تُنشأ أصلاً
            # بدل أن تنتظر المهمة المجدولة لتلغيها لاحقاً.
            if not amount:
                continue
            Line.create({
                'res_model': self._name,
                'res_id': self.id,
                'sequence': index + 1,
                'name': '%s/%s' % (self.name, index + 1),
                'employee_id': self.employee_id.id,
                'category_id': self.prepaid_category_id.id,
                'company_id': self.company_id.id,
                'currency_id': self.currency_id.id,
                'period_start_date': period_start,
                'period_end_date': period_end,
                'amount': amount,
            })

    def _get_prepaid_initial_doc_vals(self, start_date):
        """المستند الأولي للدفعة المقدمة - قيد مباشر أو فاتورة مورد.

        في الحالتين الطرف المدين هو حساب "المصروفات المدفوعة مقدماً" من
        الفئة (لا حساب المصروف الفعلي)، ويُستنفَد تدريجياً بقيود
        الاستحقاق الشهرية. الفرق في الطرف الدائن فقط: البنك (خرج النقد
        فوراً) أو ذمم المورد (استحقاق يُسدَّد لاحقاً) - وهي الحالة
        القياسية لمصروف مدفوع مقدماً يُصدر به المورد فاتورة.

        analytic_distribution: False صراحة على الطرفين - حركة بين
        حسابَي ميزانية لا مصروف بعد، فلا معنى لتوزيعها تحليلياً؛
        والتصريح (بدل تركه فارغاً) يمنع نموذج
        account.analytic.distribution.model العام (يُحدِّثه
        recruitment_workflow.hr_employee._sync_partner_analytic_
        distribution عند كل نقل منصة) من ملئه تلقائياً بتوزيع غير
        مقصود - انظر نفس الثغرة في prepaid_schedule.py._post_entry."""
        self.ensure_one()
        category = self.prepaid_category_id
        if self._uses_vendor_bill():
            return self._get_settlement_bill_vals(
                expense_account=category.prepaid_account_id, date=start_date)
        return {
            'journal_id': self.journal_id.id,
            'company_id': self.company_id.id,
            'is_bank_settlement_move': True,
            'date': start_date,
            'ref': self.name,
            'line_ids': [
                (0, 0, {
                    'name': self.name,
                    'account_id': category.prepaid_account_id.id,
                    'partner_id': self._get_settlement_partner_id(),
                    'debit': self.total_amount,
                    'credit': 0.0,
                    'analytic_distribution': False,
                }),
                (0, 0, {
                    'name': self.name,
                    'account_id': self._get_outstanding_payment_account().id,
                    'debit': 0.0,
                    'credit': self.total_amount,
                    'analytic_distribution': False,
                }),
            ],
        }


    def _get_returnable_stages(self):
        """قائمة مرتبة (من الأقرب للحالة الحالية إلى الأبعد) بأزواج
        (كود الحالة، اسمها المعروض) تمثّل كل المراحل السابقة (غير
        "مسودة") التي يصح اختيارها كوجهة عبر "إرجاع للتصحيح" - بنفس
        مبدأ اختيار المرحلة المستهدفة في recruitment_workflow (حيث
        يختار المستخدم المرحلة صراحة من قائمة، بدل خطوة واحدة ثابتة).
        "مسودة" نفسها ليست ضمن القائمة - "إرجاع للتصحيح" يُبقي أي موافقة
        أسبق من المرحلة المختارة قائمة كما هي، بعكس العودة الكاملة
        لمسودة (كانت أداة منفصلة، أُلغيت عمداً: يُعتمَد فقط على "إرجاع
        للتصحيح" لتصحيح مرحلة واحدة، أو "رفض" لسجل يحتاج بداية جديدة
        بالكامل).

        النماذج الأربعة الأساسية المستخدمة لسلسلة الحالات المشتركة هنا
        (draft -> under_review -> confirmed -> done) لها خيار واحد فقط
        ذو معنى: confirmed -> under_review. advance.py له سلسلة حالات
        مختلفة (5 حالات، وموافقتان منفصلتان) فيُجاوز هذه الدالة بخيارين."""
        self.ensure_one()
        selection = dict(self._fields['state'].selection)
        # من "منفّذ": يعود لما *قبل* اعتماد المدير العام - طلب صريح، حتى
        # يُراجَع السجل من جديد كاملاً لا أن يُصحَّح المبلغ وحده. ويُعاد
        # قيده لمسودة ليقبل التعديل ثم يُرحَّل من جديد عند الإتمام
        # (انظر _unpost_settlement_move و_refresh_and_post_settlement_move).
        if self.state in (self._get_done_state(), 'confirmed'):
            return [('under_review', selection.get('under_review'))]
        return []

    def _get_previous_stage(self):
        """أقرب مرحلة سابقة (أول عنصر في _get_returnable_stages) - تُستخدم
        كقيمة افتراضية عند عدم اختيار مرحلة مستهدفة صراحة."""
        self.ensure_one()
        stages = self._get_returnable_stages()
        return stages[0][0] if stages else False

    def action_open_return_wizard(self):
        """يفتح معالج "إرجاع للتصحيح" (يفرض اختيار المرحلة المستهدفة
        وتسجيل السبب) - الزر في الواجهة يستدعي هذه الدالة بدل
        action_return_to_previous_stage مباشرة، بنفس نمط باقي المعالجات
        أعلاه."""
        self.ensure_one()
        if not self._get_returnable_stages():
            raise UserError('لا توجد مرحلة سابقة يمكن الرجوع إليها من الحالة الحالية.')
        return {
            'name': 'إرجاع للتصحيح',
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.return.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_res_model': self._name, 'default_res_id': self.id},
        }

    def action_return_to_previous_stage(self, target_state=False, reason=False):
        """التراجع الفعلي إلى مرحلة سابقة مختارة (target_state) - أو
        أقرب مرحلة سابقة تلقائياً إن لم تُحدَّد (_get_previous_stage)،
        للتوافق مع الاستدعاء المباشر بلا معالج. تُبقي أي موافقة أسبق من
        المرحلة المختارة قائمة كما هي (مثال: اختيار "وافق مسؤول المشروع"
        في سلفة يُلغي اعتماد المدير العام فقط، ويُبقي موافقة مسؤول
        المشروع سارية). تتطلب صلاحية مدير عام السداد البنكي وسبباً
        إجبارياً، ولا تُستدعى مباشرة من زر بالواجهة - تمر حصراً عبر
        bank.settlement.return.wizard (انظر action_open_return_wizard
        أعلاه)، الذي يقيّد الاختيار فعلياً لقائمة _get_returnable_stages
        فقط (طبقة حماية إضافية من جهة الخادم هنا أيضاً، دفاعاً ضد أي
        استدعاء RPC مباشر بمرحلة غير صالحة)."""
        if not reason:
            raise UserError('يجب توضيح سبب الإرجاع للتصحيح.')
        for rec in self:
            returnable_codes = [code for code, _label in rec._get_returnable_stages()]
            chosen = target_state or (returnable_codes[0] if returnable_codes else False)
            if not chosen or chosen not in returnable_codes:
                raise UserError('لا يمكن الإرجاع لهذه المرحلة من الحالة الحالية.')
            rec._check_group('bank_settlement.group_bank_settlement_manager')
        for rec in self:
            returnable_codes = [code for code, _label in rec._get_returnable_stages()]
            chosen = target_state or returnable_codes[0]
            old_state_label = dict(rec._fields['state'].selection).get(rec.state, rec.state)
            new_state_label = dict(rec._fields['state'].selection).get(chosen, chosen)
            rec.message_post(
                body='تم إرجاع السجل للتصحيح من "%s" إلى "%s" (مع الحفاظ على '
                     'أي موافقة أسبق للمرحلة المختارة).<br/>السبب: %s'
                     % (old_state_label, new_state_label, reason)
            )
            # الإرجاع من "منفّذ" تحديداً يُعيد قيد السداد لمسودة ليقبل
            # القيم الجديدة، ثم يُرحَّل من جديد عند الإتمام - بدل بقائه
            # مرحَّلاً بقيم قديمة بينما السجل عاد للمراجعة.
            if rec.state == rec._get_done_state():
                rec._unpost_settlement_move()
            rec._write_state({'state': chosen, 'returned_for_correction': True})

    # ما الذي يحتاج تصحيحاً ← إلى أين يرجع السجل.
    #
    # كان المعالج يسأل "إلى أي مرحلة تُرجعه؟" - وهو سؤالٌ عن آلية
    # النظام لا عن العمل. والمحاسبُ يعرف ما الخطأ ولا يعرف أيَّ مرحلةٍ
    # تُقابله، فيختار بالحدس: يُسقط اعتماداتٍ بلا داعٍ، أو يُبقي ما كان
    # يجب إسقاطه فيُعدَّل المبلغُ بلا أن يراه المدير.
    #
    # فصار يُسأل عمّا يعرفه، والنظامُ يُترجم. ومعه تصير سياسةُ إعادة
    # الاعتماد **مفروضةً لا متَّبَعة**: من يحتاج تعديل المبلغ لا يملك
    # أن يبقى حيث اعتمادُ المدير قائم.
    # خياران لا ثلاثة. كان ثالثٌ اسمُه "بياناتٌ تمسّ الموافقات كلها"،
    # ولم يكن يفتح بياناً زائداً: نافذةُ التصحيح تفتح **المبلغ** وحدَه
    # أياً كانت الوجهة، فكان نسخةً من "المبلغ" بعمق اعتمادٍ مختلف -
    # واسمُه يُوحي بغير ذلك. وفي الشاشات الأربع ذات الاعتماد الواحد
    # كان يؤدّي إلى المرحلة نفسِها حرفياً.
    #
    # والوجهةُ قرارُ صاحب العمل: **المبلغُ مسؤوليةُ مسؤول المشروع** -
    # فمن عدّله رجع إليه أولاً ثم إلى المدير العام، لا إلى المدير
    # العام وحده فوق موافقةِ مشروعٍ بُنيت على مبلغٍ آخر.
    CORRECTION_SCOPES = [
        ('bank', 'بيانات التحويل (التاريخ/البنك/رقم السداد) — بلا إعادة اعتماد'),
        ('amount', 'المبلغ — بإعادة الاعتماد من البداية'),
    ]

    def _get_correction_targets(self):
        """المرحلةُ المقابلةُ لكل نطاقِ تصحيح.

        السلسلةُ هنا (draft → under_review → confirmed → done) لها
        اعتمادٌ واحد، فتعديلُ المبلغ وما يمسّ الموافقات سواء. والسلفة
        لها اعتمادان فتُجاوزها.
        """
        self.ensure_one()
        return {
            'bank': self._get_bank_fields_editable_state(),
            'amount': 'under_review',
        }

    def _resolve_correction_target(self, scope):
        """يُترجم النطاق إلى مرحلة، ويرفض بنصٍّ مفهومٍ إن تعذّر."""
        self.ensure_one()
        target = self._get_correction_targets().get(scope)
        if not target:
            raise UserError(_('اختر ما الذي يحتاج تصحيحاً.'))
        if target == self.state:
            # أي: بياناتُ التحويل مفتوحةٌ الآن أصلاً. إرجاعٌ إلى الحالة
            # نفسها لا معنى له، وقولُ ذلك أنفعُ من رفضٍ غامض.
            raise UserError(_(
                'لا حاجة للإرجاع: السجل %(name)s في مرحلة "%(state)s" '
                'وهذه البيانات قابلة للتعديل الآن مباشرةً من البطاقة.'
            ) % {'name': self.name,
                 'state': dict(self._fields['state'].selection).get(
                     self.state, self.state)})
        returnable = [code for code, _label in self._get_returnable_stages()]
        if target not in returnable:
            raise UserError(_(
                'لا يمكن إرجاع السجل %(name)s لتصحيح هذا النوع من حالته '
                'الحالية "%(state)s".'
            ) % {'name': self.name,
                 'state': dict(self._fields['state'].selection).get(
                     self.state, self.state)})
        return target

    def action_return_for_correction(self, target_state=False, reason=False):
        """الزرُّ الواحد: يُجرّب النظيف، فإن تعذّر عكس - ويقول لماذا.

        كان في الشاشة زرّان، والسؤالُ الذي يفرّق بينهما تقنيٌّ لا يعرف
        المحاسبُ جوابه: هل الفترةُ المحاسبيةُ مقفلة؟ وهل الدفترُ
        مُؤمَّنٌ بالتجزئة؟ فيختار بالحدس، فتتراكم قيودٌ عكسيةٌ حيث كان
        إلغاءُ الترحيل ممكناً - وقع فعلاً: سبعةُ قيودٍ على سلفةٍ تحتاج
        واحداً.

        فصار النظامُ هو من يُجرّب: إلغاءُ الترحيل أولاً داخل حاجز، فإن
        رفضته أودو رُدَّ ما جرى وعُكس القيدُ بدلاً منه - ويُكتب سببُ
        أودو نفسُه في المحادثة، فلا يُخفى **لماذا** اختُلف المسار.

        والالتقاطُ محصورٌ بحالة الإتمام: ما دونها لا قيدَ فيه، فأيُّ
        خطأ هناك خطأٌ حقيقيٌّ يجب أن يظهر لا أن يُبتلع.
        """
        for rec in self:
            if rec.state != rec._get_done_state():
                rec.action_return_to_previous_stage(
                    target_state=target_state, reason=reason)
                continue
            try:
                with rec.env.cr.savepoint():
                    rec.action_return_to_previous_stage(
                        target_state=target_state, reason=reason)
                continue
            except UserError as error:
                blocked = str(error)
            rec.action_reverse_and_correct(reason=reason)
            rec.message_post(body=_(
                'تعذّر إلغاء ترحيل القيد، فعُكس بدلاً منه. سببُ المنع: '
                '%(why)s'
            ) % {'why': blocked})
        return True

    def action_open_reject_wizard(self):
        """يفتح معالج "رفض" (يفرض تسجيل السبب) - الزر في الواجهة يستدعي
        هذه الدالة بدل action_reject مباشرة."""
        self.ensure_one()
        return {
            'name': 'رفض السجل',
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_res_model': self._name, 'default_res_id': self.id},
        }

    def action_reject(self, reason=False):
        """رفض السجل - يتطلب سبباً إجبارياً. يُستخدم عند اكتشاف محاسب/
        مدير عام السداد البنكي أن بيانات السجل خاطئة جوهرياً (تحتاج
        بداية جديدة بالكامل من مُنشئه، وليس مجرد تصحيح مرحلة واحدة -
        استخدم "إرجاع للتصحيح" لذلك بدلاً منه). لا تُستدعى مباشرة من زر
        بالواجهة - تمر حصراً عبر bank.settlement.reject.wizard الذي
        يفرض تمرير السبب (انظر action_open_reject_wizard أعلاه)، بنفس
        مبدأ "رفض" في recruitment_workflow.recruitment_request.

        يؤرشف السجل تلقائياً (active=False) عند الرفض - طلب صريح: سجل
        مرفوض يخرج من القوائم النشطة الافتراضية (يبقى متاحاً عبر فلتر
        "مؤرشف" المعياري للتدقيق)، بدل البقاء ظاهراً بشكل دائم بحالة
        "مرفوضة" وسط بقية السجلات النشطة."""
        if not reason:
            raise UserError('يجب إدخال سبب الرفض.')
        for rec in self:
            if rec.state in ('done', 'cancel', 'rejected'):
                raise UserError(
                    'لا يمكن رفض سجل بحالة "%s".'
                    % dict(rec._fields['state'].selection).get(rec.state, rec.state)
                )
            rec._check_group(
                'bank_settlement.group_bank_settlement_reviewer',
                'bank_settlement.group_bank_settlement_manager',
            )
        for rec in self:
            rec.message_post(body='تم رفض السجل.<br/>السبب: %s' % reason)
        self._write_state({'state': 'rejected', 'rejection_reason': reason, 'active': False})

    def _unpost_settlement_move(self):
        """يعيد قيد السداد المرحَّل إلى مسودة ليقبل التصحيح.

        هذا هو المسار الذي طلبته الإدارة صراحةً: تصحيح القيد نفسه بدل
        تركه مرحَّلاً وإضافة قيد عكسي بجانبه - فتبقى الدفاتر نظيفة بقيد
        واحد صحيح لكل عملية صرف.

        يتعذّر في حالتين حقيقيتين لا حيلة فيهما (فترة محاسبية مقفلة، أو
        دفتر يومية مُؤمَّن بالتجزئة/hash): أودو نفسها تمنع إلغاء ترحيل
        القيد حينها - ولهذا يبقى مسار "إلغاء التنفيذ وتصحيح" (قيد عكسي)
        قائماً كبديل، فهو يعمل في الحالتين."""
        self.ensure_one()
        # الدفعة المقدمة: الفيصل هو هل استُحقّت فترة فعلاً أم لا.
        # - لم يُرحَّل أي سطر بعد: لا أثر في الدفاتر سوى المستند الأولي،
        #   فيُعامَل معاملة أي سجل عادي - يُلغى ترحيله ويُهدَم الجدول،
        #   ويُعاد بناؤهما معاً بالمبلغ المصحَّح عند الإتمام.
        # - رُحّل سطر أو أكثر: صارت في الدفاتر قيود استهلاك قائمة بذاتها
        #   لا يصح محوها بإلغاء ترحيل، فالتصحيح حينها بالعكس لا بالهدم.
        if self.is_prepaid:
            Line = self.env['bank.settlement.prepaid.line'].sudo()
            posted = Line.search_count([
                ('res_model', '=', self._name), ('res_id', '=', self.id),
                ('state', '=', 'posted'),
            ])
            if posted:
                raise UserError(_(
                    'استُحقّت %(count)s فترة من جدول هذه الدفعة المقدمة '
                    'ورُحّلت قيودها فعلاً - لا يصح إلغاء ترحيل المستند '
                    'الأولي وتركها قائمة. استخدم "إلغاء التنفيذ وتصحيح": '
                    'يعكس المستند الأولي ويعكس الفترات المرحَّلة ويوقف ما '
                    'تبقّى، معاً في خطوة واحدة.'
                ) % {'count': posted})
            # يُهدَم الجدول كاملاً: أسطره مشتقّة من المبلغ والأيام، وسيُعاد
            # بناؤها من القيم المصحَّحة عند الإتمام (لا تُعدَّل في مكانها -
            # عدد الفترات نفسه قد يتغيّر).
            Line.search([
                ('res_model', '=', self._name), ('res_id', '=', self.id),
            ]).unlink()
        move = self.move_id.sudo()
        if not move or move.state != 'posted':
            return
        move.with_context(bank_settlement_internal_move_write=INTERNAL).button_draft()

    def _refresh_and_post_settlement_move(self, vals=None):
        """يحدّث قيد السداد المسودة بالقيم الحالية للسجل ثم يرحّله -
        وإلا رُحّل القيد بقيمه القديمة بعد تصحيح السجل، فلا معنى
        للتصحيح أصلاً.

        vals: تمرّرها الدفعة المقدمة (قيدها الأولي مبني على حساب
        المصروفات المدفوعة مقدماً لا الحساب المرتبط)."""
        self.ensure_one()
        move = self.move_id.sudo()
        vals = vals or self._get_settlement_move_vals()
        # أودو تمنع تغيير دفتر يومية قيد سبق ترحيله ما لم يُمسَح رقمه
        # (فجوة في التسلسل). فنمسحه عند الضرورة فقط - أي حين تغيّر
        # الدفتر أو انتقل التاريخ لفترة أخرى؛ وتصحيح المبلغ وحده (وهو
        # الغالب) يُبقي الرقم كما هو بلا أي فجوة.
        new_date = vals.get('date')
        period_changed = bool(
            move.date and new_date
            and (move.date.year, move.date.month) != (new_date.year, new_date.month)
        )
        if move.journal_id.id != vals.get('journal_id') or period_changed:
            move.name = '/'
        move.write({
            'journal_id': vals['journal_id'],
            'date': new_date,
            'ref': vals.get('ref'),
            # (5,) تمسح البنود القديمة قبل كتابة الجديدة - وإلا تراكمت
            # بنود المبلغ القديم مع الجديد في نفس القيد.
            'line_ids': [(5, 0, 0)] + vals['line_ids'],
        })
        move.with_context(
            bank_settlement_internal_move_write=INTERNAL).action_post()

    def _ensure_prepaid_schedule_posted(self):
        """ينشئ المستند الأولي وجدول الاستحقاق، أو - بعد "إرجاع
        للتصحيح" - يحدّث المستند المسودة بالقيم الجديدة ويرحّله ويعيد
        بناء الجدول منها.

        الجدول يُعاد بناؤه لا يُعدَّل: أسطره مشتقّة من المبلغ وعدد الأيام
        وتاريخ البدء، وعدد الفترات نفسه قد يتغيّر بتغيّرها."""
        self.ensure_one()
        if not self.move_id:
            self.move_id = self._create_prepaid_schedule()
            return
        if self.move_id.sudo().state != 'draft':
            return
        # المستند عاد مسودة من التصحيح - نهدم أي بقايا جدول (يُهدَم
        # أصلاً وقت الإرجاع، وهذا احتياط لو وصل السجل هنا بمسار آخر)
        # ثم نبني كل شيء من القيم الحالية.
        self.env['bank.settlement.prepaid.line'].sudo().search([
            ('res_model', '=', self._name), ('res_id', '=', self.id),
        ]).unlink()
        start_date = self._resolve_prepaid_start_date()
        end_date = start_date + timedelta(days=self.prepaid_days - 1)
        schedule = self._compute_prepaid_schedule_lines(
            start_date, end_date, self._prepaid_schedule_base())
        if self._uses_vendor_bill():
            self._refresh_and_post_settlement_bill(
                expense_account=self.prepaid_category_id.prepaid_account_id,
                date=start_date)
        else:
            self._refresh_and_post_settlement_move(
                vals=self._get_prepaid_initial_doc_vals(start_date))
        self._build_prepaid_lines(schedule)
        self._push_employee_document_expiry(end_date)

    def _push_employee_document_expiry(self, coverage_end):
        """يدفع تاريخ انتهاء الوثيقة على ملف الموظف لنهاية التغطية
        الجديدة بعد تجديدها.

        يُقدِّم فقط ولا يُرجِع أبداً: التاريخ الفعلي يأتي من أبشر/مقيم وقد
        يكون أبعد مما تحسبه مدة التغطية المدخلة، فلا يجوز أن يدهسه تجديد
        لاحق بتاريخ أقرب. الخطّاف فارغ هنا ويتجاوزه النموذج الذي يعرف
        أي وثيقة يجدّد (الرسوم الحكومية)."""
        return

    def _ensure_settlement_move_posted(self):
        """ينشئ مستند السداد ويرحّله، أو - إن كان موجوداً كمسودة بعد
        "إرجاع للتصحيح" - يحدّثه بالقيم الجديدة ويرحّله.

        المستند إما قيد مباشر أو فاتورة مورد حسب طبيعة السجل
        (_uses_vendor_bill) - والمساران متماثلان تماماً من حيث دورة
        الحياة: إنشاء وترحيل، ثم إعادة لمسودة وتحديث وترحيل عند
        التصحيح."""
        self.ensure_one()
        is_bill = self._uses_vendor_bill()
        if not self.move_id:
            self.move_id = (
                self._create_settlement_bill() if is_bill
                else self._create_settlement_move()
            )
            return
        if self.move_id.sudo().state == 'draft':
            if is_bill:
                self._refresh_and_post_settlement_bill()
            else:
                self._refresh_and_post_settlement_move()

    # -- إلغاء التنفيذ وتصحيحه -------------------------------------------
    # لم يكن هناك أي مسار تصحيح بعد "منفّذ" إطلاقاً: القيد لا يُحذف ولا
    # يُرجَع لمسودة (عمداً - سجل تدقيق)، والسجل نفسه لا يُحذف ولا يُرفض
    # (action_reject ترفض "منفّذ") ولا يُرجَع للتصحيح (_get_returnable_
    # stages ترجع فارغة منها)، ومبلغه مقفول. فخطأ واحد من المحاسب كان
    # يعني سجلاً مجمَّداً بمبلغ خاطئ في الدفاتر إلى الأبد - أو الالتفاف
    # عليه بإلغاء القيد يدوياً، وهو ما أُغلق الآن (account_move.py).
    #
    # الحل محاسبياً ليس فتح التعديل على قيد مرحَّل - بل عكسه: يبقى الأصل
    # والعكسي كلاهما في الدفاتر (أثر التدقيق كامل) وصافي أثرهما صفر، ثم
    # يعود السجل لمرحلة "مؤكدة" قابلة للتصحيح فيصحَّح المبلغ ويُتَمّ من
    # جديد بقيد صحيح - أو يُرفض إن كان الخطأ في الموظف نفسه (الرفض يصير
    # متاحاً تلقائياً بمجرد مغادرة "منفّذ").

    def action_open_reverse_wizard(self):
        """يفتح معالج "إلغاء التنفيذ وتصحيح" (يفرض تسجيل السبب) - بنفس
        نمط معالجَي الإرجاع والرفض."""
        self.ensure_one()
        if self.state != self._get_done_state():
            raise UserError(_(
                'هذا الإجراء خاص بالسجلات المنفَّذة فعلاً - استخدم "إرجاع '
                'للتصحيح" أو "رفض" قبل التنفيذ.'
            ))
        return {
            'name': _('إلغاء التنفيذ وتصحيح'),
            'type': 'ir.actions.act_window',
            'res_model': 'bank.settlement.reverse.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_res_model': self._name, 'default_res_id': self.id},
        }

    def _reverse_settlement_move(self, reason):
        """يعكس قيد السداد المرحَّل ويطابقه مع الأصل (صافي الأثر صفر).

        is_bank_settlement_move على القيد العكسي يُضبط صراحةً: الحقل
        معرَّف copy=False فينسخه العكس بـFalse، فيختفي القيد العكسي عن
        موظفي السداد البنكي (قاعدة ir.rule) *ويدخل* قسم "ذمم الموظفين"
        في كشف حساب الموظف كقيد يدوي غريب لا صلة له بالسجل - بينما
        الأصل مستثنى منه. أي أن الكشف كان سيعرض العكس وحده بلا أصله."""
        self.ensure_one()
        move = self.move_id.sudo()
        if not move:
            return self.env['account.move']
        if move.state == 'draft':
            # قيد قديم لم يُرحَّل بعد (سجلات ما قبل الترحيل الفوري) - لا
            # شيء يُعكَس محاسبياً؛ يُلغى ويبقى للتدقيق.
            move.with_context(bank_settlement_internal_move_write=INTERNAL).button_cancel()
            return self.env['account.move']
        if move.state == 'cancel':
            return self.env['account.move']
        reverse = move._reverse_moves([{
            'date': fields.Date.context_today(self),
            'ref': _('عكس %(name)s - %(reason)s') % {'name': move.name, 'reason': reason},
        }], cancel=True)
        reverse.is_bank_settlement_move = True
        return reverse

    def _reverse_prepaid_schedule(self, reason):
        """يوقف ما تبقّى من جدول الاستحقاق ويعكس ما رُحِّل منه فعلاً -
        وإلا بقيت قيود فترات دفعة مقدمة أُلغي أصلها قائمةً في الدفاتر."""
        self.ensure_one()
        Line = self.env['bank.settlement.prepaid.line'].sudo()
        lines = Line.search([('res_model', '=', self._name), ('res_id', '=', self.id)])
        draft_lines = lines.filtered(lambda l: l.state == 'draft')
        posted_lines = lines.filtered(lambda l: l.state == 'posted')
        if draft_lines:
            draft_lines.action_cancel_line()
        for line in posted_lines:
            line._reverse_posted_entry(reason)
        return len(draft_lines), len(posted_lines)

    def action_reverse_and_correct(self, reason=False):
        """إلغاء تنفيذ سجل منفَّذ بقيد عكسي، وإعادته لمرحلة "مؤكدة"
        قابلة للتصحيح. لا تُستدعى مباشرة من زر بالواجهة - تمر حصراً عبر
        bank.settlement.reverse.wizard الذي يفرض السبب."""
        if not reason:
            raise UserError(_('يجب توضيح سبب إلغاء التنفيذ.'))
        for rec in self:
            if rec.state != rec._get_done_state():
                raise UserError(_('هذا الإجراء خاص بالسجلات المنفَّذة فعلاً.'))
            rec._check_group('bank_settlement.group_bank_settlement_manager')
        for rec in self:
            original = rec.move_id
            reverse = rec._reverse_settlement_move(reason)
            body = _(
                'أُلغي تنفيذ السجل وأُعيد لمرحلة "مؤكدة" للتصحيح.<br/>'
                'السبب: %(reason)s'
            ) % {'reason': reason}
            if original:
                body += _('<br/>القيد الأصلي: %s') % original.name
            if reverse:
                body += _('<br/>القيد العكسي: %s (مطابَق مع الأصل)') % reverse.name
            elif original:
                body += _('<br/>القيد الأصلي كان مسودة فأُلغي (لا حاجة لعكسه).')
            if rec.is_prepaid:
                cancelled, reversed_count = rec._reverse_prepaid_schedule(reason)
                body += _(
                    '<br/>جدول الدفعة المقدمة: أُوقف %(cancelled)s سطراً لم '
                    'يُرحَّل، وعُكس %(reversed)s سطراً مُرحَّلاً. رصيد حساب '
                    'المصروفات المدفوعة مقدماً يحتاج مراجعة يدوية.'
                ) % {'cancelled': cancelled, 'reversed': reversed_count}
            rec.message_post(body=body)
            # فصل القيد الأصلي: الإتمام التالي ينشئ قيداً صحيحاً جديداً
            # (action_done تتخطى الإنشاء إن كان move_id موجوداً). الأصل
            # والعكسي يبقيان في الدفاتر ومسجَّلين في المحادثة أعلاه.
            # الحالة من الخطّاف لا نصاً حرفياً: سلسلة السلفة تسمّي حالة
            # اعتماد المدير العام "approved" لا "confirmed"، وقيد
            # _check_state_values يرفض "confirmed" عليها - فكان الزر
            # يفشل دائماً على السلف بخطأ "حالة مؤكدة غير صالحة".
            rec.with_context(
                bank_settlement_skip_approval_lock=INTERNAL,
                **{rec._STATE_WRITE_KEY: INTERNAL}
            ).write({
                'move_id': False,
                'state': rec._get_bank_fields_editable_state(),
                'returned_for_correction': True,
            })

    def _get_settlement_partner_id(self):
        """الشريك المستخدَم على سطر القيد المحاسبي - افتراضياً شريك
        الموظف الشخصي إن كان محدَّداً. النماذج الفرعية قد تتجاوزها إن
        احتاجت شريكاً آخر (مثال: bank.settlement.government.fee يفضّل
        حقل partner_id صريحاً قد يُضبط قبل وجود سجل الموظف الرسمي)."""
        self.ensure_one()
        return self.employee_id._get_personal_partner().id if self.employee_id else False

    # -- مسار فاتورة المشتريات ------------------------------------------
    # بعض المدفوعات ليست صرفاً نقدياً مباشراً بل *استحقاق* على مورد
    # حقيقي يُصدر فاتورة (التأمين الطبي، وبعض الجهات الحكومية التي تمر
    # عبر مكتب/وسيط): مدين مصروف / دائن ذمم دائنة للمورد - ثم تُسدَّد
    # الفاتورة لاحقاً بدفعة تُقفل الذمة. بخلاف القيد المباشر الذي يعني
    # أن النقد خرج من البنك فوراً.

    def _uses_vendor_bill(self):
        """هل يُنفَّذ هذا السجل كفاتورة مورد بدل قيد مباشر؟ خطّاف يتجاوزه
        كل نموذج حسب طبيعته (التأمين الطبي دائماً، والرسوم الحكومية حسب
        اختيار المستخدم في كل سجل)."""
        return False

    def _get_settlement_vendor(self):
        """المورد الذي تُسجَّل عليه الفاتورة - يُعرّفه النموذج الفرعي."""
        return self.env['res.partner']

    def _get_settlement_bill_vals(self, expense_account=None, date=None):
        """قيم فاتورة المورد - مشتقة من قيم السجل الحالية، بنفس منطق
        _get_settlement_move_vals للقيد المباشر.

        حساب بند الفاتورة يُكتَب صراحةً بدل تركه لاشتقاق أودو التلقائي:
        الاشتقاق يعتمد على إعدادات الشركة/المنتج، وحين لا يجد حساباً
        صالحاً ينتهي ببند على حساب دائن فترفضه أودو بالكامل ("Any
        journal item on a payable account must have a due date") - وهو
        ما كان يحدث فعلياً في التأمين الطبي.

        expense_account: يتجاوز "الحساب المرتبط" - تمرّره الدفعة المقدمة
        لتضع حساب "المصروفات المدفوعة مقدماً" من فئتها مكانه، فالفاتورة
        حينها لا تُسجّل مصروفاً بعد بل أصلاً يُستهلَك شهرياً."""
        self.ensure_one()
        vendor = self._get_settlement_vendor()
        if not vendor:
            raise UserError(_('يجب تحديد المورد أولاً لإنشاء فاتورة المشتريات.'))
        account = expense_account or self._get_expense_account()
        if not account:
            raise UserError(_(
                'لا يمكن إنشاء فاتورة المشتريات بدون تحديد "الحساب المرتبط" '
                '(حساب المصروف الذي تُسجَّل عليه) - أو ضبط حساب مصروف '
                'افتراضي على نوع السجل.'
            ))
        # سجل معفى (المحاسب صفّر ضريبته): يُبنى بالإجمالي بلا ضريبة
        # كما كان - فلا تُفرض ضريبة على رسوم حكومية معفاة.
        taxes = (self._get_settlement_taxes() if self.tax_amount
                 else self.env['account.tax'])
        vals = {
            'move_type': 'in_invoice',
            'partner_id': vendor.id,
            # الشركة صراحة من شركة السجل - انظر نفس المنطق في القيد المباشر.
            'company_id': self.company_id.id,
            'is_bank_settlement_move': True,
            'ref': self.name,
            'invoice_date': date or self.transfer_date or fields.Date.context_today(self),
            'invoice_line_ids': [(0, 0, {
                'name': self.name,
                'quantity': 1,
                # الضريبة كانت تذوب داخل حساب المصروف: السطر كان
                # يُبنى بالإجمالي بلا أي ضريبة، فلا ضريبة مدخلات
                # تُسجَّل ولا تظهر في الإقرار. صار السطر بالمبلغ
                # الصافي وضريبته، فتبنيها أودو سطر ضريبة مستقلاً
                # ويبقى الإجمالي كما هو.
                'price_unit': self.amount if taxes else self.total_amount,
                'tax_ids': [(6, 0, taxes.ids)] if taxes else [(5, 0, 0)],
                'account_id': account.id,
                # الدفعة المقدمة: لا توزيع تحليلي على الفاتورة - هي حركة
                # بين حسابَي ميزانية (أصل مقابل التزام) ولا مصروف بعد؛
                # التوزيع يأتي على قيود الاستهلاك الشهرية حسب منصة
                # المندوب وقت كل فترة. والتصريح بـFalse (لا تركه فارغاً)
                # يمنع نموذج التوزيع التحليلي العام من ملئه تلقائياً -
                # انظر الشرح في _create_prepaid_schedule.
                'analytic_distribution': (
                    False if expense_account else (
                        {str(self.analytic_account_id.id): 100}
                        if self.analytic_account_id else False
                    )
                ),
            })],
        }
        # فاتورة المورد تحتاج دفتر *مشتريات* - دفتر بنكي يرفضه أودو. إن
        # لم يُحدَّد دفتر مشتريات صراحةً تختار أودو الافتراضي، وإن حُدِّد
        # دفتر من نوع آخر نوضّح السبب بدل تركه يفشل برسالة عامة.
        if self.journal_id:
            if self.journal_id.type != 'purchase':
                raise UserError(_(
                    'دفتر اليومية المحدَّد "%s" من نوع "%s" - وفاتورة '
                    'المشتريات تحتاج دفتر مشتريات. اختر دفتر مشتريات، أو '
                    'اتركه فارغاً ليُستخدَم دفتر المشتريات الافتراضي.'
                ) % (self.journal_id.display_name, self.journal_id.type))
            vals['journal_id'] = self.journal_id.id
        return vals

    def _create_settlement_bill(self):
        """ينشئ فاتورة المورد ويرحّلها - الترحيل الفوري بنفس قرار القيد
        المباشر: الاستحقاق واقع فعلاً ويجب أن يظهر في الذمم الدائنة."""
        self.ensure_one()
        # sudo(): نفس منطق القيد المباشر - الصلاحية محكومة بـ_check_group
        # قبل الوصول هنا، ولا يجوز اشتراط عضوية محاسبية أصلية بأودو.
        move = self.env['account.move'].sudo().create(self._get_settlement_bill_vals())
        move.with_context(
            bank_settlement_internal_move_write=INTERNAL).action_post()
        return move.id

    def _refresh_and_post_settlement_bill(self, expense_account=None, date=None):
        """يحدّث فاتورة مسودة عادت من "إرجاع للتصحيح" بالقيم الجديدة ثم
        يرحّلها - نظير _refresh_and_post_settlement_move للقيد المباشر،
        لكن على invoice_line_ids لا line_ids (بنود الفاتورة، وأودو تبني
        منها سطر الذمم الدائنة تلقائياً).

        expense_account/date: تمرّرهما الدفعة المقدمة (حساب المصروفات
        المدفوعة مقدماً وتاريخ بدء التغطية) - انظر
        _ensure_prepaid_schedule_posted."""
        self.ensure_one()
        move = self.move_id.sudo()
        vals = self._get_settlement_bill_vals(
            expense_account=expense_account, date=date)
        new_date = vals.get('invoice_date')
        period_changed = bool(
            move.invoice_date and new_date
            and (move.invoice_date.year, move.invoice_date.month)
            != (new_date.year, new_date.month)
        )
        if (vals.get('journal_id') and move.journal_id.id != vals['journal_id']) or period_changed:
            move.name = '/'
        write_vals = {
            'partner_id': vals['partner_id'],
            'invoice_date': new_date,
            'ref': vals.get('ref'),
            'invoice_line_ids': [(5, 0, 0)] + vals['invoice_line_ids'],
        }
        if vals.get('journal_id'):
            write_vals['journal_id'] = vals['journal_id']
        move.write(write_vals)
        move.with_context(
            bank_settlement_internal_move_write=INTERNAL).action_post()

    def _create_settlement_move(self):
        """ينشئ قيد محاسبي (account.move) لتوثيق عملية السداد، بدفتر
        اليومية البنكي المحدَّد صراحة وحسابه المقابل الرسمي، مع توزيع
        تحليلي على حساب المنصة المشتق من الموظف/المشروع."""
        self.ensure_one()
        if not self._get_expense_account():
            raise UserError(
                'لا يمكن إنشاء القيد المحاسبي بدون تحديد "الحساب المرتبط" '
                '(أو حساب مصروف افتراضي على نوع السجل).'
            )
        if not self.journal_id:
            raise UserError(
                'لا يمكن إنشاء القيد المحاسبي بدون تحديد "دفتر اليومية البنكي".'
            )

        move_vals = self._get_settlement_move_vals()
        # sudo(): إنشاء القيد نفسه لا يجب أن يشترط عضوية "مستخدم/محاسب
        # السداد البنكي" في إحدى مجموعات المحاسبة الأصلية بـ Odoo (فوترة،
        # محاسب Odoo نفسه...) - الصلاحية الفعلية لهذا الإجراء محكومة بالفعل عبر
        # _check_group في action_done قبل الوصول هنا. اشتراط عضوية
        # محاسبية حقيقية كان يفتح لهم أيضاً رؤية بقية تطبيق المحاسبة
        # (عملاء/موردين/فواتير) رغم أنهم لا يحتاجونها.
        move = self.env['account.move'].sudo().create(move_vals)
        # الترحيل الفوري - طلب صريح: "الرسوم للدفعات العادية ترحّل مباشرة
        # مثل الدفعات المقدمة". كان القيد يبقى مسودة إلى أجل غير مسمى،
        # فلا ينعكس في أي رصيد ولا تقرير محاسبي رغم أن المبلغ صُرف فعلاً
        # وأن السجل يقول "منفّذ" - وهي نفس المشكلة التي ظهرت في الدفعة
        # المقدمة وعولجت هناك بالترحيل الفوري.
        #
        # نتركه يفشل بخطأ أودو الأصلي عند تعذّر الترحيل (تاريخ ضمن فترة
        # مقفلة مثلاً) بدل ابتلاعه: الأمر كله في معاملة واحدة، فيتراجع
        # السجل عن "منفّذ" ويرى المحاسب السبب الحقيقي بنصه.
        move.with_context(
            bank_settlement_internal_move_write=INTERNAL).action_post()
        return move.id


    def _get_outstanding_payment_account(self):
        """حساب المدفوعات المعلقة - لا حساب البنك.

        كان الدائن يقيَّد على حساب الدفتر البنكي مباشرة، فينقص رصيد
        البنك في الدفاتر قبل أن يظهر الخصم في كشف البنك، ولا يبقى شيء
        تُطابَق به حركة الكشف لاحقاً.

        الترتيب هو نفسه الذي تستعمله أودو في مدفوعاتها
        (account.payment._get_outstanding_account) حتى تُطابِق هذه
        القيودَ أداةُ المطابقة البنكية كما تُطابق مدفوعات أودو."""
        self.ensure_one()
        journal = self.journal_id
        company = self.company_id or self.env.company
        account = journal._bank_settlement_outstanding_account(company=company)
        if account:
            return account

        # لا حساب معلّق مضبوطاً: لا نوقف الصرف (أودو نفسها تفشل هنا في
        # قاعدة بلا شجرة حسابات)، ولا نرجع للبنك بصمت - نرجع إليه
        # ونكتب السبب في محادثة السجل، فيراه المحاسب على السجل نفسه لا
        # في سجل خادم لا يفتحه أحد.
        self.sudo().message_post(body=_(
            'تنبيه: لم يُعثر على حساب "المدفوعات المعلقة" لشركة %(company)s، '
            'فقُيِّد الطرف المقابل على حساب البنك مباشرة. لتفعيل المطابقة '
            'البنكية حدّد الحساب من: المحاسبة ← الإعدادات ← حسابات '
            'المدفوعات المعلقة، أو على طريقة الدفع في دفتر %(journal)s.'
        ) % {'company': company.display_name,
             'journal': journal.display_name})
        _logger.warning(
            'السداد البنكي %s: لا حساب مدفوعات معلقة لشركة %s - قُيِّد على '
            'حساب البنك مباشرة.', self.name, company.display_name)
        return journal.default_account_id

    def _get_settlement_move_vals(self):
        """قيم قيد السداد مشتقةً من قيم السجل *الحالية* - فُصلت عن
        الإنشاء لأنها تُستخدَم أيضاً لتحديث قيد مسودة عاد من "إرجاع
        للتصحيح" بالقيم الجديدة (انظر _refresh_and_post_settlement_move)."""
        self.ensure_one()
        return {
            'journal_id': self.journal_id.id,
            # نضبط الشركة صراحة من شركة السجل نفسها (المُشتقة من المشروع/
            # الحساب التحليلي) بدل تركها تُحسب تلقائياً من الشركة النشطة
            # في جلسة من يضغط الزر - حتى يُسجَّل القيد دائماً على الفرع
            # الصحيح بشكل حتمي، حتى لو استخدم دفتر يومية الشركة الرئيسية
            # المشتركة (انظر domain حقل journal_id أعلاه).
            'company_id': self.company_id.id,
            # يُستخدم لحصر رؤية "مستخدم/محاسب" السداد البنكي على قيودهم
            # فقط عبر ir.rule - دون كشف بقية قيود المحاسبة في الشركة.
            'is_bank_settlement_move': True,
            'date': self.transfer_date or fields.Date.context_today(self),
            'ref': self.name,
            'line_ids': [
                (0, 0, {
                    'name': self.name,
                    'account_id': self._get_expense_account().id,
                    'partner_id': self._get_settlement_partner_id(),
                    'debit': self.total_amount,
                    'credit': 0.0,
                    'analytic_distribution': (
                        {str(self.analytic_account_id.id): 100}
                        if self.analytic_account_id else False
                    ),
                }),
                (0, 0, {
                    'name': self.name,
                    'account_id': self._get_outstanding_payment_account().id,
                    'debit': 0.0,
                    'credit': self.total_amount,
                }),
            ],
        }

    def action_view_move(self):
        """يفتح القيد/الفاتورة المحاسبية الرئيسية المرتبطة بهذا السداد -
        بدون هذا الزر، القيد يُنشأ فعلياً عند الإتمام لكن لا توجد وسيلة
        مباشرة للوصول إليه من شاشة السداد نفسها."""
        self.ensure_one()
        if not self.move_id:
            raise UserError('لا يوجد قيد محاسبي مرتبط بعد.')
        return {
            'name': 'القيد المحاسبي',
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.move_id.id,
            'view_mode': 'form',
        }

    def action_view_attachments(self):
        self.ensure_one()
        return {
            'name': 'المرفقات',
            'type': 'ir.actions.act_window',
            'res_model': 'ir.attachment',
            'view_mode': 'list,form',
            'domain': [('res_model', '=', self._name), ('res_id', '=', self.id)],
            'context': {'default_res_model': self._name, 'default_res_id': self.id},
        }
