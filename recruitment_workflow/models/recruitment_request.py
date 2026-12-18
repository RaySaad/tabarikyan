# -*- coding: utf-8 -*-
import logging
import re

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError
from .internal_context import INTERNAL, is_internal

from .saudi_iban import normalize_iban, saudi_iban_error

_logger = logging.getLogger(__name__)


class RecruitmentRequest(models.Model):
    _name = 'recruitment.request'
    _description = 'طلب التوظيف'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'recruitment.workflow.analytic.mixin']
    _order = 'create_date desc, id desc'
    _rec_name = 'name'

    # ------------------------------------------------------------------
    # الحقول الأساسية
    # ------------------------------------------------------------------
    name = fields.Char(
        string='رقم الطلب',
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: _('جديد'),
        tracking=True,
    )
    employee_name = fields.Char(
        string='اسم الموظف',
        required=True,
        tracking=True,
    )
    identification_id = fields.Char(
        string='رقم الهوية / الإقامة',
        required=True,
        tracking=True,
        help='يجب أن يتكون من 10 أرقام ويبدأ بالرقم 1 أو 2.',
    )
    # يُلتقط هنا لأنه معروف عند نقل الكفالة (المرشّح يحمل إقامة سارية
    # بالفعل)، ويُنقل لسجل الموظف عبر _build_employee_vals - نفس مسار
    # رقم الإقامة والجواز. البديل كان إدخاله يدوياً على ملف الموظف بعد
    # إنشائه، فيُنسى ثم يتعذّر بناء جدول رسوم التجديد لاحقاً.
    iqama_expiry_date = fields.Date(
        string='تاريخ انتهاء الإقامة',
        tracking=True,
        help='يُنقل تلقائياً لملف الموظف عند إنشائه - ويُبنى عليه جدول '
             '"الدفعة المقدمة" لرسوم تجديد الإقامة، ويُنبَّه قبله '
             'بالمدة المحددة في الإعدادات.',
    )
    mobile = fields.Char(
        string='رقم الجوال',
        required=True,
        tracking=True,
        help='رقم جوال سعودي: 05XXXXXXXX أو 9665XXXXXXXX أو +9665XXXXXXXX.',
    )
    # الإلزامُ انتقل من الحقل إلى قيدٍ يفرّق بين المسارين: المتعاون
    # مسارُه مبسَّطٌ عمداً - "الاسم والجوال ورقم الهوية" كما تقول لافتةُ
    # الشاشة نفسها - فطلبُ بريدٍ منه يناقض اللافتة ويوقف التسجيل على
    # بيانٍ لا نحتاجه. والكفالةُ تحتاجه: يصير بريدَ العمل على سجل
    # الموظف، وتُرسل إليه قوالبُ المراحل.
    email = fields.Char(string='البريد الإلكتروني', tracking=True)

    # --- بيانات الهوية الموسّعة (حسب البروبوزل) ---
    id_expiry_date = fields.Date(
        string='تاريخ انتهاء الهوية / الإقامة (ميلادي)',
        tracking=True,
    )
    id_expiry_date_hijri = fields.Char(
        string='تاريخ انتهاء الهوية / الإقامة (هجري)',
        compute='_compute_id_expiry_hijri',
        store=True,
        readonly=True,
        help='يُحسب تلقائياً من التاريخ الميلادي.',
    )
    passport_no = fields.Char(string='رقم الجواز', tracking=True)

    # --- البيانات الشخصية (تُربط بسجل الموظف) ---
    country_id = fields.Many2one(
        'res.country', string='الجنسية', tracking=True,
    )
    gender = fields.Selection(
        selection=[
            ('male', 'ذكر'),
            ('female', 'أنثى'),
            ('other', 'أخرى'),
        ],
        string='الجنس',
        tracking=True,
    )
    marital = fields.Selection(
        selection=[
            ('single', 'أعزب'),
            ('married', 'متزوج'),
        ],
        string='الحالة الاجتماعية',
        tracking=True,
    )

    # --- الحساب البنكي ---
    iban = fields.Char(string='رقم الآيبان (IBAN)', tracking=True)
    bank_id = fields.Many2one('res.bank', string='البنك')

    # --- العنوان الوطني ---
    short_national_address = fields.Char(
        string='العنوان الوطني المختصر',
        help='الرمز المختصر للعنوان الوطني السعودي (مثال: RRRD2929) - 4 '
             'أحرف تليها 4 أرقام.',
    )

    # نظام العمل والتطبيق الرئيسي (يحدد في الطلب الجديد)
    compensation_type_id = fields.Many2one(
        'recruitment.compensation.type',
        string='نظام العمل',
        tracking=True,
        help='نظام العمل/الأجر الذي سيعمل به المندوب (بالطلبات، بالعمولة، '
             'راتب ثابت...). تُفلتَر الخيارات المتاحة هنا تلقائياً حسب '
             'المشروع/المنصة المختارة أعلاه.',
    )
    # حقل مساعد (related) فقط لبناء domain حقل compensation_type_id في
    # الواجهة - لا يمكن استخدام project_id.compensation_type_ids مباشرة
    # داخل domain (لا يدعمه محرّك النطاقات في المتصفح لحقول Many2many).
    project_compensation_type_ids = fields.Many2many(
        related='project_id.compensation_type_ids',
        string='أنظمة العمل المتاحة على المنصة',
    )
    main_application = fields.Char(
        string='التطبيق الرئيسي',
        tracking=True,
        help='التطبيق الرئيسي الذي سيعمل عليه الموظف.',
    )

    # الوظيفة والمشروع
    job_id = fields.Many2one('hr.job', string='الوظيفة', tracking=True)
    department_id = fields.Many2one(
        'hr.department', string='القسم', tracking=True,
    )
    project_manager_id = fields.Many2one(
        'res.users',
        string='مسؤول المشروع',
        tracking=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string='المشروع / المنصة',
        tracking=True,
        help='المنصة التي سيعمل عليها المندوب (مثال: كيتا، هنقرستيشن). '
             'تُستخدم لفصل المتابعة والحسابات (Analytic Account) لكل منصة، '
             'ولفلترة سيارات الأسطول التابعة لنفس المنصة.',
    )
    # ملاحظة: حقل analytic_account_id يأتي من recruitment.workflow.analytic.mixin
    # (models/recruitment_analytic_mixin.py) ويُحسب تلقائياً من project_id.

    # ------------------------------------------------------------------
    # رسوم التوظيف (مرحلة "تم السداد") - تُرفع كفاتورة مورد حقيقية
    # ------------------------------------------------------------------
    fee_cost_type_id = fields.Many2one(
        'hr.employee.cost.type',
        string='نوع الرسوم',
        tracking=True,
        help='نوع الرسوم المطلوب سدادها (تأشيرة، رسوم توظيف، إلخ) - يحدد '
             'الحساب المحاسبي ودفتر اليومية المستخدم عند إصدار الفاتورة.',
    )
    fee_partner_id = fields.Many2one(
        'res.partner',
        string='الجهة المستفيدة (المورّد)',
        tracking=True,
        help='الجهة التي ستُصدَر لها فاتورة المورد (مكتب استقدام، جهة حكومية...).',
    )
    fee_amount = fields.Monetary(string='مبلغ الرسوم', currency_field='currency_id', tracking=True)
    fee_move_id = fields.Many2one(
        'account.move',
        string='فاتورة الرسوم',
        readonly=True,
        copy=False,
    )
    fee_payment_state = fields.Selection(
        related='fee_move_id.payment_state',
        string='حالة سداد الرسوم',
        readonly=True,
    )

    # -- رسوم نقل الكفالة الحكومية (المبلغ الإجمالي فقط - لا يُتتبَّع
    # تقسيم حصة الموظف من هذا النظام) ------------------------------------
    gov_fee_amount = fields.Monetary(
        string='مبلغ الرسوم الحكومية الإجمالي', currency_field='currency_id', tracking=True,
        help='إجمالي رسوم نقل الكفالة الحكومية (تُسدَّد للجهة الحكومية '
             'خارج هذا النظام - هذا فقط لتسجيل المبلغ).',
    )
    gov_fee_settled = fields.Boolean(
        string='تمت تسوية الرسوم الحكومية', default=False, copy=False,
        help='يُضبط تلقائياً بعد تسجيل الرسوم الحكومية - يمنع تكرار '
             'العملية لهذا الطلب.',
    )

    # الحالة والمرحلة
    stage_id = fields.Many2one(
        'recruitment.stage',
        string='المرحلة',
        group_expand='_read_group_stage_ids',
        tracking=True,
        copy=False,
        index=True,
        default=lambda self: self._default_stage_id(),
        # الافتراضي في أودو لحقل غير إلزامي هو ondelete='set null' - يعني
        # حذف مرحلة مرتبطة بطلبات فعلية كان سيُفرغ حقل المرحلة فيها بصمت
        # بدل منع الحذف، مما يُسقط كل فحص صلاحيات الموافقة عن تلك الطلبات
        # تحديداً (stage.code فارغ = "مرحلة غير تقييمية" في _check_approval_
        # rights). restrict يمنع الحذف بالكامل طالما توجد طلبات مرتبطة.
        ondelete='restrict',
    )
    stage_code = fields.Char(related='stage_id.code', string='رمز المرحلة', store=True)
    state = fields.Selection(
        selection=[
            ('in_progress', 'قيد التنفيذ'),
            ('done', 'مكتمل'),
            ('rejected', 'مرفوض'),
        ],
        string='الحالة',
        default='in_progress',
        tracking=True,
        copy=False,
    )
    rejection_reason = fields.Text(string='سبب الرفض', tracking=True, copy=False)

    # المرفقات
    attachment_line_ids = fields.One2many(
        'recruitment.request.attachment',
        'request_id',
        string='المرفقات',
        copy=False,
    )
    attachments_complete = fields.Boolean(
        string='المرفقات مكتملة',
        compute='_compute_attachments_complete',
        store=True,
    )
    attachment_progress = fields.Float(
        string='نسبة اكتمال المرفقات',
        compute='_compute_attachments_complete',
        store=True,
    )

    # الأسطول / السيارة
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='السيارة المخصصة',
        tracking=True,
        copy=False,
        domain="[('recruitment_state', '=', 'available')]",
    )
    fleet_owner_company_id = fields.Many2one(
        'res.company', string='شركة الأسطول',
        compute='_compute_fleet_owner_company_id',
        # مخزَّن لأن قاعدة الصلاحيات تحتاجه: الأسطول شركة مستقلة، وطلب
        # السيارة يخص شركة الفرع - فبلا هذا الحقل في القاعدة لا يرى
        # الأسطول الطلب أصلاً ولا يستطيع تفويضه.
        store=True, precompute=True,
        help='الشركة المالكة للمركبات - مركباتها متاحة لكل الفروع.',
    )
    car_source = fields.Selection(
        selection=[
            ('company', 'سيارة من الشركة'),
            ('delegate', 'سيارة المندوب الخاصة'),
        ],
        string='مصدر السيارة', default='company', required=True,
        tracking=True, copy=False,
        help='"سيارة المندوب الخاصة": المندوب يعمل على سيارته، فلا تُحجَز '
             'له سيارة من الأسطول ولا تُطلب. يفوّض قسم الأسطول الطلب '
             'بهذا الخيار فيمضي الطلب في مراحله.',
    )
    car_requested = fields.Boolean(
        string='تم طلب سيارة',
        tracking=True,
        copy=False,
    )
    car_request_state = fields.Selection(
        selection=[
            ('none', 'لا يوجد طلب'),
            ('requested', 'تم إرسال الطلب للأسطول'),
            ('waiting', 'في طابور الانتظار'),
            ('received', 'تم استلام الطلب من الأسطول'),
            ('authorized', 'تم التفويض'),
        ],
        string='حالة طلب السيارة',
        default='none',
        tracking=True,
        copy=False,
    )
    car_request_date = fields.Datetime(
        string='تاريخ طلب السيارة', readonly=True, copy=False,
        help='لحظة إرسال الطلب للأسطول - وهي أساس الأقدمية في الطابور.',
    )
    car_request_urgent = fields.Boolean(
        string='طلب سيارة عاجل', readonly=True, copy=False, tracking=True,
        help='يرفعه مسؤول المشروع وحده - يتقدّم الطلب به على الأقدم منه.',
    )
    car_waiting_days = fields.Integer(
        string='أيام الانتظار', compute='_compute_car_waiting_days',
        help='منذ إرسال الطلب حتى التفويض.',
    )

    @api.depends('car_request_date', 'car_request_state')
    def _compute_car_waiting_days(self):
        now = fields.Datetime.now()
        for rec in self:
            if rec.car_request_date and rec.car_request_state in (
                    'requested', 'waiting', 'received'):
                rec.car_waiting_days = (now - rec.car_request_date).days
            else:
                rec.car_waiting_days = 0

    # العقد
    # ملاحظة: نموذج hr.contract غير موجود في Community (خاص بـ Payroll/Enterprise).
    # نستخدم حقل Reference بدلاً من Many2one حتى لا يفشل تحميل الموديول
    # عندما تكون وحدة العقود غير مثبتة، مع الحفاظ على إمكانية الربط عند توفرها.
    contract_ref = fields.Reference(
        selection='_selection_contract_model',
        string='العقد',
        readonly=True,
        copy=False,
    )
    contract_id_int = fields.Integer(
        string='معرّف العقد',
        readonly=True,
        copy=False,
        help='معرّف رقمي للعقد المرتبط (للاستخدام الداخلي).',
    )
    has_contract = fields.Boolean(
        string='يوجد عقد',
        compute='_compute_has_contract',
    )
    # ondelete='restrict': بدونها الافتراضي 'set null' (الحقل غير required) -
    # حذف سجل الموظف كان يُفرغ هذا الحقل بصمت على طلب توظيف قد يكون منتهياً
    # (state=done) منذ زمن، فيفقد الرابط الرسمي الوحيد لسجل HR الفعلي رغم
    # أن الطلب نفسه سجل تدقيق دائم يُمنع حذفه أصلاً (انظر unlink() أدناه) -
    # نفس فئة الثغرة المكتشفة في bank_settlement_mixin.employee_id.
    employee_id = fields.Many2one(
        'hr.employee',
        string='الموظف (سجل HR)',
        readonly=True,
        copy=False,
        ondelete='restrict',
    )
    # يُضبط تلقائياً True فقط عند الإنشاء من "طلب استقدام" (bank_settlement -
    # موظف يُستقدَم من الخارج وليس نقل كفالة من كفيل آخر). الرسوم الحكومية
    # مسدَّدة والموظف منشأ مسبقاً هناك قبل وجود طلب التوظيف هذا أصلاً، فهذا
    # العلم يتحكم بثلاثة أشياء فقط أينما ظهر أدناه: (1) تخطي مراحل نقل
    # الكفالة الثلاث (تم السداد/جاري النقل/تم النقل) في _next_stage()، (2)
    # تخطي فحص تكرار رقم الهوية واشتراط المشروع عند "طلب جديد" (نُفِّذا
    # مسبقاً هناك، والمشروع يُشترط بدلاً من ذلك عند مغادرة "مراجعة مسؤول
    # المشروع")، (3) قفل حقلي الاسم/رقم الهوية في الواجهة (ثابتان بمجرد
    # ربطهما بسجل موظف حقيقي فعلي). لا يُنشئ أي مسار جديد لإنشاء الموظف -
    # employee_id مضبوط منذ البداية فيكفي الحارس الموجود أصلاً في
    # _create_employee() (if self.employee_id: return) لمنع أي تكرار.
    is_import_request = fields.Boolean(
        string='طلب استقدام', default=False, copy=False, readonly=True,
    )
    # المتعاون (فريلانسر): لا كفالة تُنقل ولا رسوم حكومية تُسدَّد ولا عقد
    # ولا مسير رواتب - فمسار التوظيف الكامل (تسع مراحل مبنية حول نقل
    # الكفالة) لا ينطبق عليه. بنفس آلية is_import_request أعلاه تماماً:
    # علَم يتخطّى المراحل غير المنطبقة بدل مسار موازٍ أو نموذج جديد.
    # النتيجة خطوتان: رفع البيانات (اسم/جوال/هوية) ثم موافقة العمليات
    # التي تُنشئ سجل الموظف وتُغلق الطلب.
    is_freelancer = fields.Boolean(
        string='متعاون (فريلانسر)', default=False, copy=False, tracking=True,
        help='مسار مبسّط: بلا مرفقات إجبارية، وبلا مراحل نقل الكفالة '
             'والرسوم، وبلا عقد. يُنشأ سجل الموظف عند الموافقة ليمكن '
             'صرف سلفته فوراً.',
    )
    # تصنيف الطلب: حقل عرض محسوب من العلَمين أعلاه - وهما يبقيان المصدر
    # الوحيد للمنطق (لا شيء في سير العمل يقرأ هذا الحقل). الغرض أن يكون
    # النوع ظاهراً بخانة واحدة في القائمة والكانبان والبحث والتجميع، بدل
    # أن يُستنتج من خانتي تأشير لا تظهران في القوائم إطلاقاً. مخزَّن
    # ليُفرز ويُجمَّع عليه في قاعدة البيانات بلا حساب في كل عرض.
    request_type = fields.Selection(
        selection=[
            ('regular', 'توظيف عادي'),
            ('import', 'استقدام'),
            ('freelancer', 'متعاون (فريلانسر)'),
        ],
        string='نوع الطلب',
        compute='_compute_request_type', store=True, readonly=True,
        help='يُحسب تلقائياً: "متعاون" إن كان الطلب لمتعاون، و"استقدام" '
             'إن كان طلب استقدام، وإلا "توظيف عادي".',
    )
    # المتعاون يعود كفالة: طلبٌ جديد بنفس البيانات، وطلب التعاون يبقى
    # مغلقاً كما كان. لا نُعيد كتابة الأول: نوع الطلب حقل مخزَّن، ورفع
    # العلَم عليه كان يُغيّر عدد المتعاونين في تقارير الأشهر الماضية
    # بأثرٍ رجعي - ويُخفي من الأرشيف أنه عمل متعاوناً أصلاً.
    origin_request_id = fields.Many2one(
        'recruitment.request', string='محوَّل من طلب', readonly=True,
        copy=False, index=True, ondelete='set null',
        help='طلب التعاون الذي نشأ عنه هذا الطلب.')
    converted_request_ids = fields.One2many(
        'recruitment.request', 'origin_request_id',
        string='طلبات نشأت عنه')
    converted_count = fields.Integer(compute='_compute_converted_count')

    candidate_partner_id = fields.Many2one(
        'res.partner', string='جهة اتصال المرشّح', readonly=True, copy=False,
        help='جهة اتصال خفيفة تمثّل المرشّح قبل إنشاء سجل الموظف الرسمي - '
             'تُنشأ عند أول حاجة إليها (تفويض سيارة، تسجيل رسوم حكومية، '
             'إلخ) عبر _get_or_create_candidate_partner()، وتُعاد نفسها '
             'في كل استخدام لاحق بدل إنشاء جهات اتصال مكررة - ثم تُعاد '
             'استخدامها كجهة اتصال العمل الرسمية للموظف عند إنشائه.',
    )
    contract_start_date = fields.Date(
        string='تاريخ بدء العقد',
        default=fields.Date.context_today,
    )
    wage = fields.Monetary(string='الراتب', currency_field='currency_id', tracking=True)
    currency_id = fields.Many2one(
        'res.currency',
        string='العملة',
        default=lambda self: self.env.company.currency_id,
    )

    company_id = fields.Many2one(
        'res.company',
        string='الشركة',
        default=lambda self: self.env.company,
    )
    color = fields.Integer(string='اللون')
    active = fields.Boolean(string='نشط', default=True)

    # ------------------------------------------------------------------
    # الافتراضيات
    # ------------------------------------------------------------------
    @api.model
    def _default_stage_id(self):
        return self.env['recruitment.stage'].search(
            [('code', '=', 'new')], limit=1,
        ) or self.env['recruitment.stage'].search([], order='sequence', limit=1)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return self.env['recruitment.stage'].search([], order='sequence')

    # ------------------------------------------------------------------
    # التعبئة التلقائية عند اختيار المشروع/المنصة
    # ------------------------------------------------------------------
    @api.onchange('project_id')
    def _onchange_project_id(self):
        """يقترح مسؤول المشروع (من project.project.user_id) والوظيفة
        والقسم (من الوظيفة الافتراضية المضبوطة على المنصة) تلقائياً عند
        اختيار المشروع - تبقى قابلة للتعديل يدوياً بعد ذلك.

        الشركة استثناء: تُشتَق **حصراً** من شركة المشروع المختار (الحقل
        للعرض فقط في الواجهة، لا يُعدَّل يدوياً) - فلا تتغيّر أبداً إلا
        بتغيير المشروع نفسه، لضمان تطابق الطلب مع الشركة الصحيحة دائماً.
        """
        if self.project_id.company_id:
            self.company_id = self.project_id.company_id
        # نظام العمل مرتبط بالمنصة (domain في الواجهة) - إن كان النظام
        # المختار سابقاً غير متاح على المنصة الجديدة (أو أُفرغ المشروع)
        # نفرغه حتى لا يبقى محتفظاً بقيمة لم تعد صالحة. وإن كانت المنصة
        # تدعم نظاماً واحداً فقط، نقترحه تلقائياً.
        available_compensation = self.project_id.compensation_type_ids
        if self.compensation_type_id and self.compensation_type_id not in available_compensation:
            self.compensation_type_id = False
        if len(available_compensation) == 1:
            self.compensation_type_id = available_compensation

        if not self.project_id:
            return
        if self.project_id.user_id:
            self.project_manager_id = self.project_id.user_id
        if self.project_id.default_job_id:
            self.job_id = self.project_id.default_job_id
            self.department_id = self.project_id.default_job_id.department_id
        # القسم المباشر على المشروع له الأولوية دائماً على قسم الوظيفة
        # الافتراضية - أدق لأنه لا يعتمد على وجود وظيفة افتراضية أصلاً.
        if self.project_id.department_id:
            self.department_id = self.project_id.department_id

    # ------------------------------------------------------------------
    # الحسابات
    # ------------------------------------------------------------------
    @api.depends('attachment_line_ids.file', 'attachment_line_ids.required')
    def _compute_attachments_complete(self):
        for rec in self:
            required_lines = rec.attachment_line_ids.filtered('required')
            if not required_lines:
                rec.attachments_complete = True
                rec.attachment_progress = 100.0
                continue
            uploaded = required_lines.filtered(lambda l: bool(l.file))
            rec.attachment_progress = (len(uploaded) / len(required_lines)) * 100.0
            rec.attachments_complete = len(uploaded) == len(required_lines)

    @api.depends('id_expiry_date')
    def _compute_id_expiry_hijri(self):
        """تحويل تاريخ الانتهاء الميلادي إلى هجري.

        يستخدم خوارزمية حسابية مدمجة (تقويم إسلامي مدني/جدولي) لا تحتاج
        أي مكتبة خارجية، فتعمل مباشرة على أي خادم.
        """
        for rec in self:
            if not rec.id_expiry_date:
                rec.id_expiry_date_hijri = False
                continue
            try:
                hy, hm, hd = self._gregorian_to_hijri(
                    rec.id_expiry_date.year,
                    rec.id_expiry_date.month,
                    rec.id_expiry_date.day,
                )
                months = [
                    'محرم', 'صفر', 'ربيع الأول', 'ربيع الآخر',
                    'جمادى الأولى', 'جمادى الآخرة', 'رجب', 'شعبان',
                    'رمضان', 'شوال', 'ذو القعدة', 'ذو الحجة',
                ]
                rec.id_expiry_date_hijri = '%d %s %d هـ' % (
                    hd, months[hm - 1], hy,
                )
            except Exception:
                rec.id_expiry_date_hijri = False

    @staticmethod
    def _gregorian_to_hijri(gy, gm, gd):
        """تحويل تاريخ ميلادي إلى هجري (تقويم إسلامي جدولي).

        خوارزمية قياسية تعتمد على الأيام اليوليانية (Julian Day Number)،
        دقيقة بفارق يوم واحد كحد أقصى عن رؤية الهلال الفعلية.
        """
        # ميلادي -> اليوم اليولياني
        a = (14 - gm) // 12
        y = gy + 4800 - a
        m = gm + 12 * a - 3
        jdn = (gd + (153 * m + 2) // 5 + 365 * y + y // 4
               - y // 100 + y // 400 - 32045)
        # اليوم اليولياني -> هجري
        l = jdn - 1948440 + 10632
        n = (l - 1) // 10631
        l = l - 10631 * n + 354
        j = ((10985 - l) // 5316) * ((50 * l) // 17719) \
            + (l // 5670) * ((43 * l) // 15238)
        l = (l - ((30 - j) // 15) * ((17719 * j) // 50)
             - (j // 16) * ((15238 * j) // 43) + 29)
        hm = (24 * l) // 709
        hd = l - (709 * hm) // 24
        hy = 30 * n + j - 30
        return hy, hm, hd

    def action_recompute_hijri(self):
        """زر لإعادة حساب التاريخ الهجري يدوياً."""
        self._compute_id_expiry_hijri()
        return True

    # ------------------------------------------------------------------
    # التحقق من القيود (الكنترول)
    # ------------------------------------------------------------------
    @api.constrains('identification_id')
    def _check_identification_id(self):
        for rec in self:
            if not rec.identification_id:
                continue
            value = rec.identification_id.strip()
            if not value.isdigit():
                raise ValidationError(_(
                    'رقم الهوية يجب أن يحتوي على أرقام فقط.'
                ))
            if len(value) != 10:
                raise ValidationError(_(
                    'رقم الهوية يجب أن يتكون من 10 أرقام بالضبط (تم إدخال %s رقم).'
                ) % len(value))
            if value[0] not in ('1', '2'):
                raise ValidationError(_(
                    'رقم الهوية يجب أن يبدأ بالرقم 1 (مواطن) أو 2 (مقيم).'
                ))

    @api.constrains('iban')
    def _check_iban(self):
        """الآيبان اختياري هنا، لكن متى أُدخل يجب أن يكون سليماً - منه يُنشأ
        الحساب البنكي في ملف الموظف (_create_employee_bank_account)."""
        for rec in self:
            error = saudi_iban_error(rec.iban)
            if error:
                raise ValidationError(error)

    @api.constrains('mobile')
    def _check_mobile(self):
        # التصنيف السعودي: 05XXXXXXXX | 9665XXXXXXXX | +9665XXXXXXXX
        pattern = re.compile(r'^(?:(?:\+?966)|0)5\d{8}$')
        for rec in self:
            if not rec.mobile:
                continue
            value = rec.mobile.strip().replace(' ', '').replace('-', '')
            if not pattern.match(value):
                raise ValidationError(_(
                    'رقم الجوال غير صالح. يجب أن يكون رقم جوال سعودي صحيح '
                    'يبدأ بـ 05 أو 9665 أو +9665 ويتكون من العدد الصحيح من الأرقام.'
                ))

    @api.constrains('short_national_address')
    def _check_short_national_address(self):
        pattern = re.compile(r'^[A-Za-z]{4}\d{4}$')
        for rec in self:
            if not rec.short_national_address:
                continue
            if not pattern.match(rec.short_national_address.strip()):
                raise ValidationError(_(
                    'صيغة العنوان الوطني المختصر غير صحيحة. يجب أن يتكون من '
                    '4 أحرف إنجليزية تليها 4 أرقام (مثال: RRRD2929).'
                ))

    # القيد كان unique(identification_id) مطلقاً: طلبٌ واحد لكل شخص
    # **إلى الأبد**. وهو يمنع ما يجب منعه (توظيفان متوازيان لنفس الرجل)،
    # لكنه يمنع معه ما لا معنى لمنعه: متعاونٌ يعود بكفالة، وموظفٌ انتهت
    # خدمته ثم عاد بعد سنتين - كلاهما كان مستحيلاً بنيوياً، بلا سبب.
    #
    # صار الحرس على المفتوح وحده: **طلبٌ مفتوحٌ واحد لكل شخص**. فيبقى
    # المنع الحقيقي قائماً، ويُسمح بسجلٍّ تاريخيّ مغلق بجانب طلبٍ جديد.
    #
    # فهرس جزئي لا models.Constraint: الأخيرة تُنتج قيد جدول لا يقبل
    # شرط WHERE. والفهرس في قاعدة البيانات هو الحارس الحقيقي ضد
    # السباق وضد نداء RPC مباشر؛ وقيد Python أدناه للرسالة المفهومة.
    _OPEN_IDENTIFICATION_INDEX = 'recruitment_request_open_identification_uniq'

    def init(self):
        super().init()
        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS %s
            ON recruitment_request (identification_id)
            WHERE state = 'in_progress'
              AND active IS TRUE
              AND identification_id IS NOT NULL
        """ % self._OPEN_IDENTIFICATION_INDEX)

    def _assert_identification_free(self, identification, ignore=None):
        """يرفع رسالةً مفهومة قبل أن يرفعها PostgreSQL برسالةٍ خام.

        الفهرس هو الحارس الحقيقي (السباق، نداء RPC مباشر)، لكنه يُطلق
        UniqueViolation **قبل** أن يصل أودو إلى @api.constrains - فيرى
        المستخدم خطأ قاعدة بيانات بالإنجليزية بدل سبب يُفهم. فالفحص
        هنا، قبل الإدراج.

        وللـsearch فائدة ثانية مقصودة: يُفرغ الكتابات المعلّقة على
        هذه الحقول، فتُرى حالة الطلب المغلق في نفس المعاملة صحيحةً -
        وبدونها كانت قاعدة البيانات ترى طلباً أُغلق للتوّ مفتوحاً.
        """
        if not identification:
            return
        domain = [('identification_id', '=', identification),
                  ('state', '=', 'in_progress')]
        if ignore:
            domain.append(('id', 'not in', ignore.ids))
        other = self.sudo().search(domain, limit=1)
        if other:
            raise ValidationError(_(
                'يوجد طلب توظيف مفتوح بالفعل بنفس رقم الهوية '
                '(%(id)s): %(ref)s.\n'
                'رقم الهوية يمثّل شخصاً واحداً، ولا يُفتح له طلبان في '
                'وقت واحد. أغلق الطلب القائم أو ألغه أولاً.'
            ) % {'id': identification, 'ref': other.name})

    @api.constrains('identification_id', 'state', 'active')
    def _check_one_open_request_per_identification(self):
        for rec in self:
            if not rec.identification_id:
                continue
            if rec.state != 'in_progress' or not rec.active:
                continue
            # search يستثني المؤرشف افتراضياً - وهو نفس شرط الفهرس.
            other = self.search([
                ('id', '!=', rec.id),
                ('identification_id', '=', rec.identification_id),
                ('state', '=', 'in_progress'),
            ], limit=1)
            if other:
                raise ValidationError(_(
                    'يوجد طلب توظيف مفتوح بالفعل بنفس رقم الهوية '
                    '(%(id)s): %(ref)s.\n'
                    'رقم الهوية يمثّل شخصاً واحداً، ولا يُفتح له طلبان '
                    'في وقت واحد. أغلق الطلب القائم أو ألغه أولاً.'
                ) % {'id': rec.identification_id, 'ref': other.name})

    def _check_duplicate_employee(self):
        """فحص تكرار رقم الهوية ضد سجلات الموظفين الحالية.

        حسب البروبوزل: يُفحص ضد hr.employee.identification_id و
        l10n_sa_employee_code (إن وُجد حقل الكود السعودي).
        """
        self.ensure_one()
        if not self.identification_id:
            return
        # active_test=False: البحث الافتراضي في أودو يستثني الموظفين
        # المؤرشفين (مثلاً موظف سابق انتهت خدمته) - كان هذا يسمح بتسلل
        # طلب توظيف جديد بنفس رقم هوية موظف قديم مؤرشف دون أن يُكتشف
        # التكرار إطلاقاً هنا (طلب صريح: تفعيل المطابقة مع المؤرشف أيضاً).
        Employee = self.env['hr.employee'].sudo().with_context(active_test=False)
        emp_fields = Employee._fields
        domain = ['|', ('identification_id', '=', self.identification_id)]
        if 'l10n_sa_employee_code' in emp_fields:
            domain.append(('l10n_sa_employee_code', '=', self.identification_id))
        else:
            # إزالة عامل OR الزائد إن لم يوجد الحقل الثاني
            domain = [('identification_id', '=', self.identification_id)]
        existing = Employee.search(domain, limit=1)
        # موظف هذا الطلب نفسه ليس تكراراً: المتعاون الذي يعود كفالة له
        # سجل موظف مُنشأ في مسار التعاون، ويحمل نفس رقم الهوية بالضرورة.
        # بلا هذا الاستثناء يتوقّف الطلب المحوَّل عند أول خطوة برسالة
        # "يوجد موظف مسجّل بالفعل" - فيصير الزر بلا فائدة.
        if existing and self.employee_id and existing == self.employee_id:
            return
        if existing:
            raise UserError(_(
                'يوجد موظف مسجّل بالفعل بنفس رقم الهوية (%(id)s): %(emp)s.\n'
                'لا يمكن متابعة الطلب لتفادي التكرار.'
            ) % {'id': self.identification_id, 'emp': existing.name})

    # ------------------------------------------------------------------
    # إنشاء السجل
    # ------------------------------------------------------------------
    def _fill_project_derived_vals(self, vals):
        """يشتق مسؤول المشروع/الشركة/الوظيفة/القسم/نظام العمل من المشروع
        المحدد في vals['project_id'] ويضيفها لـvals مباشرة (بدون تجاوز أي
        قيمة مُمرَّرة صراحة أصلاً).

        هذا هو نفس منطق _onchange_project_id، لكن onchange لا يُستدعى
        تلقائياً في مسارين: (1) create() المباشر بمعزل عن نموذج الواجهة
        (تحكم تسجيل الموقع الإلكتروني العام، أو أي API/سكربت آخر)، (2)
        حتى من داخل نموذج الواجهة نفسه، لأن هذه الحقول كلها readonly، وقد
        لا يُرسلها المتصفح ضمن قيم الحفظ حتى لو حدّثها onchange بصرياً
        فقط. فنضمن الاشتقاق هنا صراحة في كلا create() و write()، بغض
        النظر عن مصدر الإنشاء/التعديل أو سلوك المتصفح.
        """
        if not vals.get('project_id'):
            return
        project = self.env['project.project'].browse(vals['project_id'])
        if 'company_id' not in vals and project.company_id:
            vals['company_id'] = project.company_id.id
        if 'project_manager_id' not in vals and project.user_id:
            vals['project_manager_id'] = project.user_id.id
        department_explicitly_given = 'department_id' in vals
        if 'job_id' not in vals and project.default_job_id:
            vals['job_id'] = project.default_job_id.id
            if not department_explicitly_given:
                vals['department_id'] = project.default_job_id.department_id.id
        # القسم المباشر على المشروع له الأولوية دائماً على قسم الوظيفة
        # الافتراضية أعلاه - أدق لأنه لا يعتمد على وجود وظيفة افتراضية.
        if not department_explicitly_given and project.department_id:
            vals['department_id'] = project.department_id.id
        if 'compensation_type_id' not in vals:
            available_compensation = project.compensation_type_ids
            if len(available_compensation) == 1:
                vals['compensation_type_id'] = available_compensation.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('active', True)                     and vals.get('state', 'in_progress') == 'in_progress':
                self._assert_identification_free(vals.get('identification_id'))
            if not vals.get('name') or vals['name'] == _('جديد'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'recruitment.request'
                ) or _('جديد')
            self._fill_project_derived_vals(vals)
            if vals.get('iban'):
                vals['iban'] = normalize_iban(vals['iban'])
        records = super().create(vals_list)
        for rec in records:
            rec._populate_attachment_lines()
        return records

    def _populate_attachment_lines(self):
        """تعبئة سطور المرفقات من أنواع المرفقات المفعّلة."""
        self.ensure_one()
        if self.attachment_line_ids:
            return
        types = self.env['recruitment.attachment.type'].search([])
        lines = [(0, 0, {
            'attachment_type_id': t.id,
            'sequence': t.sequence,
        }) for t in types]
        if lines:
            self.attachment_line_ids = lines

    # ------------------------------------------------------------------
    # منطق الانتقال بين المراحل
    # ------------------------------------------------------------------
    def _get_stage_by_code(self, code):
        return self.env['recruitment.stage'].search([('code', '=', code)], limit=1)

    # مراحل نقل الكفالة الحكومية - لا معنى لها لطلب استقدام (الموظف
    # يُستقدَم من الخارج، ليس منقولاً من كفيل آخر): الرسوم مسدَّدة والموظف
    # منشأ مسبقاً في "طلب استقدام" قبل وجود طلب التوظيف هذا أصلاً.
    _IMPORT_SKIPPED_STAGE_CODES = ('paid', 'sponsorship_transfer', 'sponsorship_done')

    # المتعاون: يبقى له "طلب جديد" ثم "مراجعة مدير العمليات" ثم الإغلاق.
    # تُتخطّى مراجعة مسؤول المشروع واعتماد المدير العام (قرار صريح:
    # خطوتان)، ومراحل السداد ونقل الكفالة (لا وجود لها أصلاً)، ومرحلة
    # طلب السيارة (تمنع الانتقال بلا سيارة مخصَّصة - والمتعاون قد يعمل
    # بمركبته؛ ويبقى زر "طلب سيارة" متاحاً له في أي مرحلة).
    _FREELANCER_SKIPPED_STAGE_CODES = (
        'project_review', 'gm_approval', 'paid',
        'sponsorship_transfer', 'sponsorship_done', 'car_request',
    )

    def _skipped_stage_codes(self):
        self.ensure_one()
        if self.is_freelancer:
            return self._FREELANCER_SKIPPED_STAGE_CODES
        if self.is_import_request:
            return self._IMPORT_SKIPPED_STAGE_CODES
        return ()

    def _next_stage(self):
        self.ensure_one()
        stages = self.env['recruitment.stage'].search([], order='sequence')
        stage_ids = stages.ids
        skipped = self._skipped_stage_codes()
        if self.stage_id.id in stage_ids:
            idx = stage_ids.index(self.stage_id.id) + 1
            while idx < len(stage_ids) and stages[idx].code in skipped:
                idx += 1
            if idx < len(stage_ids):
                return stages[idx]
        return False

    def _validate_stage_exit(self, current_stage):
        """التحقق من شروط الخروج من المرحلة الحالية قبل الانتقال."""
        self.ensure_one()
        # المتعاون بلا مرفقات إجبارية (قرار صريح): يُرفع له الاسم والجوال
        # ورقم الهوية فقط. ويبقى رفع أي مرفق اختيارياً كالمعتاد.
        if current_stage.require_attachments and not self.is_freelancer \
                and not self.attachments_complete:
            missing = self.attachment_line_ids.filtered(
                lambda l: l.required and not l.file
            ).mapped('attachment_type_id.name')
            raise UserError(_(
                'لا يمكن الانتقال للمرحلة التالية. المرفقات الإجبارية غير مكتملة.\n'
                'المرفقات الناقصة:\n- %s'
            ) % '\n- '.join(missing))

        # فحص تكرار الموظف عند الخروج من المرحلة الأولى (الطلب الجديد) -
        # يُستثنى طلب الاستقدام: فُحص مسبقاً في "طلب استقدام" (bank_
        # settlement) قبل إنشاء سجل الموظف نفسه هناك.
        if current_stage.code == 'new' and not self.is_import_request:
            self._check_duplicate_employee()

        # طلب الاستقدام: اختيار المشروع/المنصة مؤجَّل عمداً عن "طلب جديد"
        # إلى مرحلة "مراجعة مسؤول المشروع" (الشرط أدناه) بدلاً من هنا.
        # المشروع غير مشروط على المتعاون: قد يعمل بلا منصة محدَّدة. وإن
        # حُدِّد فهو الذي يحدد مسؤول المشروع المعتمِد لسلفه لاحقاً.
        if current_stage.require_project and not self.project_id \
                and not self.is_freelancer \
                and not (self.is_import_request and current_stage.code == 'new'):
            raise UserError(_(
                'لا يمكن الانتقال للمرحلة التالية. يجب تحديد المشروع/المنصة '
                '(مثال: كيتا، هنقرستيشن) التي سيعمل عليها المندوب أولاً.'
            ))

        if current_stage.code == 'project_review' and self.is_import_request \
                and not self.project_id:
            raise UserError(_(
                'لا يمكن الانتقال للمرحلة التالية. يجب تحديد المشروع/المنصة '
                '(مثال: كيتا، هنقرستيشن) التي سيعمل عليها المندوب أولاً.'
            ))

        # نضمن وجود حساب تحليلي على المشروع المختار هنا بالذات - هذه اللحظة
        # التي يحتاج فيها موديول التوظيف فعلياً لفصل المتابعة والحسابات،
        # وليس عند إنشاء أي مشروع آخر بالنظام لا علاقة له بالتوظيف.
        if current_stage.require_project and self.project_id and not self.project_id.account_id:
            self.project_id._create_default_analytic_account()

        # ملاحظة: كان هنا سابقاً تحقق يشترط "إصدار فاتورة الرسوم" (آلية
        # "رسوم التوظيف" القديمة - فاتورة مورّد خارجي، fee_amount/
        # fee_move_id/action_create_fee_bill) قبل مغادرة مرحلة "تم
        # السداد". حُذف الزر والحقول من كل الشاشات نهائياً (آلية معطّلة
        # بالكامل من الواجهة)، لكن هذا التحقق البرمجي بقي موجوداً بالخطأ -
        # فأي طلب له قيمة قديمة في fee_amount (من قبل حذف الزر) كان يعلق
        # للأبد: يطلب النظام إجراءً عبر زر لم يعد موجوداً إطلاقاً في أي
        # شاشة (ثغرة حقيقية اكتُشفت من شكوى مستخدم فعلية).

        # مرحلة "تم السداد": طلب صريح - يجب تحديد مبلغ الرسوم الحكومية
        # (gov_fee_amount) إلزامياً قبل مغادرتها (وليس اختيارياً كما كان
        # سابقاً - كان بالإمكان تجاوز هذه المرحلة بمبلغ صفري/فارغ، وهو ما
        # لا معنى له: كل طلب توظيف حقيقي يترتب عليه رسوم حكومية لنقل
        # الكفالة). التسجيل/التسوية الفعلية تبقى في مرحلة "جاري نقل
        # الكفالة" التالية (الشرط أدناه) - هنا فقط نلزم بوجود المبلغ نفسه.
        if current_stage.code == 'paid' and self.gov_fee_amount <= 0:
            raise UserError(_(
                'لا يمكن الانتقال للمرحلة التالية. يجب تحديد "مبلغ الرسوم '
                'الحكومية الإجمالي" أولاً (رسوم نقل الكفالة).'
            ))

        # مرحلة "جاري نقل الكفالة": يجب تسجيل الرسوم الحكومية/تسويتها فعلياً
        # قبل المتابعة (زر "تسجيل الرسوم الحكومية") - يشمل ذلك تسوية حصة
        # الموظف إن وُجدت (فاتورة أو سلفة حسب طريقة السداد المختارة)، لا
        # يُشترط سداد فعلي بعد - فقط التسجيل. الشرط الآن دائماً صحيح عملياً
        # (self.gov_fee_amount > 0 مضمون من قفل مرحلة "تم السداد" أعلاه)،
        # لكن يبقى محتفَظاً به كشرط صريح مستقل - دفاعاً عن أي طلب قديم
        # (أُنشئ قبل هذا الإلزام) قد يصل لهذه المرحلة بمبلغ صفري فعلاً.
        if current_stage.code == 'sponsorship_transfer' and self.gov_fee_amount > 0 \
                and not self.gov_fee_settled:
            raise UserError(_(
                'لا يمكن الانتقال للمرحلة التالية. يجب تسجيل الرسوم '
                'الحكومية أولاً (زر "تسجيل الرسوم الحكومية").'
            ))

        if current_stage.require_car:
            # سيارة المندوب الخاصة تفي بشرط المرحلة: لا سيارة أسطول
            # تُخصَّص أصلاً، وبدون هذا الاستثناء يعلق الطلب هنا رغم
            # اعتماد الأسطول له.
            if not self.vehicle_id and self.car_source != 'delegate':
                raise UserError(_(
                    'لا يمكن الانتقال للمرحلة التالية. يجب تخصيص سيارة متاحة من الأسطول.\n'
                    'في حال عدم توفر سيارة لا يمكن متابعة الطلب.'
                ))
            if self.car_request_state != 'authorized':
                raise UserError(_(
                    'لا يمكن الانتقال للمرحلة التالية. طلب السيارة لم يُعتمد بعد.\n'
                    'يجب أن يوافق مسؤول الأسطول على الطلب (تفويض السيارة) أولاً.'
                ))

    def action_next_stage(self):
        for rec in self:
            rec._validate_stage_exit(rec.stage_id)
            next_stage = rec._next_stage()
            if not next_stage:
                raise UserError(_('هذه هي المرحلة الأخيرة، لا توجد مرحلة تالية.'))
            rec._on_enter_stage(next_stage)
        return True

    # المشروع/المنصة قابل للتعديل فقط في "طلب جديد" (اختياره الأول) و
    # "مراجعة مسؤول المشروع" (قد يحتاج مسؤول المشروع تصحيحه قبل موافقته
    # هو نفسه) - يُقفل تماماً بعد ذلك. لا معنى للسماح بتغيير المنصة بعد
    # موافقة مسؤول المشروع/مدير العمليات/المدير العام عليها تحديداً.
    _PROJECT_EDITABLE_STAGE_CODES = ('new', 'project_review')

    def write(self, vals):
        if vals.get('iban'):
            vals['iban'] = normalize_iban(vals['iban'])
        if {'identification_id', 'state', 'active'} & set(vals):
            for rec in self:
                identification = vals.get('identification_id',
                                          rec.identification_id)
                state = vals.get('state', rec.state)
                active = vals.get('active', rec.active)
                if active and state == 'in_progress':
                    rec._assert_identification_free(identification,
                                                    ignore=rec)
        # ثغرة حقيقية اكتُشفت من بلاغ مستخدم مباشر: project_id (المنصة)
        # كان بلا أي حماية إطلاقاً - لا readonly بالواجهة في أي مرحلة، ولا
        # قيد من جهة الخادم - قابل للتعديل في أي وقت من أي مرحلة. وأخطر من
        # ذلك: بما أن تغييره يُشتق معه تلقائياً company_id/project_manager_id
        # (انظر _fill_project_derived_vals أدناه) ضمن نفس عملية الحفظ، كان
        # هذا يتيح تغيير الشركة/مسؤول المشروع خلسة عبر project_id نفسه -
        # متجاوزاً الحمايتين المخصَّصتين لهما أدناه تماماً (تفحصان فقط
        # التعديل المباشر بمعزل عن project_id، وليس التعديل المشتق منه).
        if 'project_id' in vals:
            for rec in self:
                # لا نرفض إعادة كتابة *نفس* المشروع الحالي بلا تغيير فعلي -
                # ثغرة حقيقية اكتُشفت من الاستخدام الفعلي: project.project.
                # _sync_recruitment_requests_in_progress() تكتب project_id
                # ضمن vals كلما تغيّر مسؤول المشروع/الشركة على المشروع نفسه
                # (لضمان اشتقاق project_manager_id/company_id معه بأمان -
                # انظر الشرح أعلاه) - بنفس القيمة الحالية بالضبط، فكان هذا
                # يمنع تلك المزامنة التلقائية بالكامل لأي طلب تجاوز "مراجعة
                # مسؤول المشروع"، رغم أن المنصة نفسها لم تتغيّر إطلاقاً.
                if vals['project_id'] == rec.project_id.id:
                    continue
                if rec.stage_code and rec.stage_code not in self._PROJECT_EDITABLE_STAGE_CODES:
                    raise UserError(_(
                        'لا يمكن تعديل "المشروع/المنصة" بعد مرحلة "مراجعة '
                        'مسؤول المشروع".\n'
                        'إن كانت المنصة خاطئة، استخدم "إرجاع للتصحيح" '
                        'لإرجاع الطلب لمرحلة "مراجعة مسؤول المشروع" أولاً.'
                    ))
        # project_manager_id يُشتَق تلقائياً من project_id.user_id فقط (عبر
        # _onchange_project_id) ويُحفظ ضمن نفس عملية الحفظ التي تغيّر
        # project_id. أي محاولة لتغييره بمعزل عن project_id (مثلاً عبر RPC
        # مباشر بعد تجاوز readonly في الواجهة) تعني محاولة انتحال هوية
        # مسؤول المشروع المخصّص للموافقة على project_review/car_request -
        # وهو بالضبط ما يمنعه _STAGE_ASSIGNED_USER_FIELD، فنمنعها هنا بصرامة.
        if 'project_manager_id' in vals and 'project_id' not in vals:
            raise UserError(_(
                'لا يمكن تعديل "مسؤول المشروع" مباشرة على طلب التوظيف.\n'
                'يُشتق تلقائياً من مسؤول المشروع/المنصة المختارة - لتصحيحه، '
                'عدّل المسؤول على شاشة المشروع نفسه.'
            ))
        # نفس منطق project_manager_id أعلاه بالضبط - ثغرة حقيقية اكتُشفت
        # بمراجعة شاملة (تدقيق صلاحيات Studio): company_id يظهر readonly="1"
        # في الشاشة (تسهيل واجهة فقط)، بلا أي حماية فعلية من جهة الخادم -
        # تعديله مباشرة (RPC، أو بعد إزالة قيد الواجهة عبر Studio) كان
        # يغيّر فرع/شركة الطلب المحاسبية بمعزل عن المشروع الفعلي المختار،
        # رغم اشتقاقه تلقائياً منه حصراً (انظر _fill_project_derived_vals).
        if 'company_id' in vals and 'project_id' not in vals:
            raise UserError(_(
                'لا يمكن تعديل "الشركة" مباشرة على طلب التوظيف.\n'
                'تُشتق تلقائياً من المشروع/المنصة المختارة - لتصحيحها، '
                'عدّل المشروع نفسه أو شركته.'
            ))
        # عند تغيير project_id نشتق الحقول المرتبطة به (الشركة/مسؤول
        # المشروع/الوظيفة...) صراحة أيضاً - انظر شرح _fill_project_derived_vals
        # أعلاه لماذا هذا ضروري حتى من داخل نموذج الواجهة نفسه.
        self._fill_project_derived_vals(vals)
        # عند تغيير المرحلة يدوياً (Kanban drag & drop، شريط الحالة القابل
        # للنقر، أو أي استدعاء write() مباشر عبر RPC) نسمح فقط بالانتقال
        # خطوة واحدة للأمام (المرحلة التالية مباشرة)، مع التحقق من شروط
        # الخروج وصلاحية الموافقة على تلك الخطوة. القفز عدة مراحل دفعة واحدة
        # ممنوع تماماً - حتى لو كانت كل الشروط الوسيطة مستوفاة وامتلك
        # المستخدم كل الصلاحيات - لضمان مرور كل موافقة كحدث منفصل موثّق.
        # أما الإرجاع لمرحلة سابقة فممنوع بالكامل عبر هذا المسار: يجب أن يمر
        # حصراً عبر معالج "إرجاع للتصحيح" (action_return_to_stage).
        if 'stage_id' in vals and not is_internal(self.env, 'skip_stage_validation'):
            new_stage = self.env['recruitment.stage'].browse(vals['stage_id'])
            for rec in self:
                if not rec.stage_id or new_stage == rec.stage_id:
                    continue
                if new_stage.sequence > rec.stage_id.sequence:
                    # نمنع القفز أكثر من مرحلة واحدة دفعة واحدة (مثلاً بالضغط
                    # على فقاعة متقدمة في شريط الحالة القابل للنقر) - حتى لو
                    # كانت كل الشروط الوسيطة مستوفاة تقنياً. الانتقال يجب أن
                    # يمر خطوة بخطوة عبر الأزرار الصريحة (موافقة/الانتقال
                    # للمرحلة التالية) لضمان تسجيل كل موافقة كحدث منفصل.
                    if new_stage != rec._next_stage():
                        raise UserError(_(
                            'لا يمكن القفز عدة مراحل دفعة واحدة.\n'
                            'استخدم أزرار الموافقة/الانتقال للمرحلة التالية '
                            'للتنقل خطوة بخطوة.'
                        ))
                    rec._validate_stage_exit(rec.stage_id)
                    rec._check_approval_rights(rec.stage_id)
                else:
                    # الإرجاع لمرحلة سابقة (مثلاً بالضغط على فقاعة سابقة في
                    # شريط الحالة القابل للنقر) مسموح فقط عبر معالج "إرجاع
                    # للتصحيح" (action_return_to_stage) الذي يفرض تسجيل سبب
                    # الإرجاع وإشعار المسؤولين - وليس بنقرة مباشرة تتجاوز ذلك.
                    raise UserError(_(
                        'لا يمكن إرجاع الطلب لمرحلة سابقة بهذه الطريقة.\n'
                        'استخدم زر "إرجاع للتصحيح" لتسجيل سبب الإرجاع.'
                    ))
        res = super().write(vals)
        if 'stage_id' in vals:
            for rec in self:
                rec._apply_stage_side_effects()
        return res

    def _on_enter_stage(self, stage):
        self.ensure_one()
        self.stage_id = stage.id  # write() سيطبق التحقق والآثار الجانبية

    def _apply_stage_side_effects(self):
        """تطبيق الآثار الجانبية عند دخول مرحلة معينة."""
        self.ensure_one()
        # أنهِ أي نشاط (Activity) سابق متعلق بهذا الطلب - المرحلة تغيّرت
        # فالإجراء المطلوب سابقاً لم يعد ذا قيمة.
        self.activity_ids.action_feedback(feedback=_('انتقل الطلب لمرحلة أخرى'))

        code = self.stage_id.code or ''
        if code == 'sponsorship_done':
            # متعاونٌ عاد بكفالة: الآن فقط يُرفع العلَم عن ملفه - لا
            # لحظة فتح الطلب. قبل اكتمال النقل هو متعاونٌ حقيقةً.
            # وبلا رفعه يتمّ النقل ويُوقَّع العقد، ثم يكتشف المحاسب في
            # آخر الشهر أن الراتب لا يُحتسب له: _check_payroll_eligible
            # ترفض كل من عليه هذا العلَم.
            employee = self.employee_id.sudo()
            if self.origin_request_id and employee                     and 'is_freelancer' in employee._fields                     and employee.is_freelancer:
                employee.is_freelancer = False
                self.message_post(body=_(
                    'رُفعت صفة "متعاون" عن %s بعد اكتمال نقل الكفالة - '
                    'صار يدخل مسير الرواتب.') % employee.display_name)
            # تم نقل الكفالة => إنشاء سجل الموظف الرسمي (hr.employee) فوراً،
            # بدل الانتظار حتى "مباشرة العمل" (طلب صريح): قد تحتاج الشركة
            # صرف سلفة للموظف قبل استلام السيارة حتى، والسلفة (bank_
            # settlement.advance) تتطلب سجل hr.employee فعلي موجود مسبقاً -
            # لا يمكن ربطها بمرشّح لم يُنشأ سجله الرسمي بعد.
            self._create_employee()
        elif code == 'started':
            if self.is_freelancer:
                # المتعاون ليس على مسير الرواتب، فلا عقد له (قرار صريح) -
                # يُنشأ سجل الموظف وحده ليصحّ صرف سلفته وتسجيل حركته.
                employee = self._create_employee()
                self.message_post(body=_(
                    'تمت الموافقة وأُنشئ سجل المتعاون %s. لا عقد ولا مسير '
                    'رواتب - مستحقاته تُصرف من السداد البنكي.'
                ) % employee.display_name)
            else:
                # تم مباشرة العمل => إنشاء عقد أوتوماتيك (سجل الموظف نفسه
                # غالباً موجود مسبقاً من "sponsorship_done" أعلاه -
                # _create_contract يستدعي _create_employee داخلياً وهي
                # متكررة الاستدعاء بأمان، فتُعيد نفس السجل دون تكرار).
                self._create_contract()
            self.state = 'done'
        elif self.stage_id.is_closing_stage:
            self.state = 'done'

        # جدولة إشعار (Activity) لصاحب القرار بالمرحلة الجديدة - بحيث يصله
        # تنبيه بأي تطبيق فاتحه (Accounting/Fleet/إلخ) بدون ما يحتاج يتصفح
        # موديول التوظيف بنفسه للانتباه إن فيه شيء ينتظره.
        self._schedule_stage_activity()

    # ------------------------------------------------------------------
    # إشعارات تلقائية (Activities) لأصحاب القرار حسب المرحلة/الحدث
    # ------------------------------------------------------------------
    _STAGE_RESPONSIBLE_GROUP = {
        'project_review': ('recruitment_workflow.group_recruitment_workflow_project_manager',
                            'مطلوب مراجعتك: طلب توظيف جديد بانتظار مراجعة مسؤول المشروع'),
        'operations_review': ('recruitment_workflow.group_recruitment_workflow_operations',
                               'مطلوب مراجعتك: طلب توظيف بانتظار مراجعة مدير العمليات'),
        'gm_approval': ('recruitment_workflow.group_recruitment_workflow_gm',
                         'مطلوب اعتمادك: طلب توظيف بانتظار اعتماد المدير العام'),
        # لم تكن "طلب سيارة" مُدرَجة هنا سابقاً - بلا أي إشعار إطلاقاً رغم
        # اشتراطها موافقة مسؤول المشروع المحدَّد تحديداً (انظر
        # _STAGE_ASSIGNED_USER_FIELD أدناه)، بنفس فئة الثغرة التي أُصلحت
        # هنا لمرحلة "project_review".
        'car_request': ('recruitment_workflow.group_recruitment_workflow_project_manager',
                         'مطلوب منك: طلب توظيف بانتظار إنهاء طلب السيارة'),
    }

    def _schedule_activity_for_group(self, group_xmlid, summary, note=False):
        """يجدول نشاط (Activity) لأول مستخدم بالمجموعة المحددة. لا يفشل لو
        المجموعة أو المستخدمون غير موجودين (بيئة إعداد ناقصة)."""
        self.ensure_one()
        group = self.env.ref(group_xmlid, raise_if_not_found=False)
        # all_user_ids يشمل المستخدمين المنضمين مباشرة والمستخدمين الذين
        # يملكون هذه الصلاحية عبر التوارث (implied_ids) - مثلاً مدير سير
        # العمل يجب أن يصله إشعار مهمة "مدير العمليات" حتى لو لم يُضَف
        # صراحة لمجموعة مدير العمليات.
        if not group or not group.all_user_ids:
            return
        self._schedule_activity_for_user(group.all_user_ids[0], summary, note=note)

    def _schedule_activity_for_user(self, user, summary, note=False):
        self.ensure_one()
        if not user:
            return
        self.activity_schedule(
            act_type_xmlid='mail.mail_activity_data_todo',
            summary=summary,
            note=note or '',
            user_id=user.id,
        )

    def _schedule_stage_activity(self):
        self.ensure_one()
        entry = self._STAGE_RESPONSIBLE_GROUP.get(self.stage_id.code or '')
        if not entry:
            return
        group_xmlid, summary = entry
        note = _('الطلب: %s - المندوب: %s') % (self.name, self.employee_name or '')
        # إن كانت هذه المرحلة تشترط موافقة الشخص المعيّن تحديداً (مسؤول
        # المشروع المحدَّد على هذا الطلب بالذات - انظر _STAGE_ASSIGNED_
        # USER_FIELD/_check_approval_rights)، يصله الإشعار هو تحديداً -
        # وليس أول عضو عشوائي بالمجموعة (كان هذا يعني سابقاً إمكانية وصول
        # الإشعار لشخص لا يملك حتى صلاحية الموافقة على هذا الطلب بالذات،
        # بينما الشخص المخوَّل الفعلي لا يعرف شيئاً - ثغرة حقيقية).
        assigned_field = self._STAGE_ASSIGNED_USER_FIELD.get(self.stage_id.code or '')
        assigned_user = self[assigned_field] if assigned_field else False
        if assigned_user:
            self._schedule_activity_for_user(assigned_user, summary, note=note)
        else:
            self._schedule_activity_for_group(group_xmlid, summary, note=note)

    # ------------------------------------------------------------------
    # الموافقة / الرفض
    # ------------------------------------------------------------------
    # خريطة المرحلة ← المجموعة المخوّلة بالموافقة عليها
    _STAGE_APPROVAL_GROUP = {
        'project_review': 'recruitment_workflow.group_recruitment_workflow_project_manager',
        'operations_review': 'recruitment_workflow.group_recruitment_workflow_operations',
        'gm_approval': 'recruitment_workflow.group_recruitment_workflow_gm',
        # إنهاء مرحلة "طلب سيارة" (بعد تفويض الأسطول) مخصّص لمسؤول المشروع
        # فقط - يطابق تقييد زر "إنهاء طلب السيارة والمتابعة" في الواجهة.
        'car_request': 'recruitment_workflow.group_recruitment_workflow_project_manager',
        # نقل الكفالة ومتابعته حتى الاكتمال مسؤولية قسم الموارد البشرية.
        'sponsorship_transfer': 'recruitment_workflow.group_recruitment_workflow_hr',
        'sponsorship_done': 'recruitment_workflow.group_recruitment_workflow_hr',
        # "تم السداد" تؤكد سداد الرسوم فعلياً (شرط مالي حقيقي محمي أصلاً في
        # _validate_stage_exit) - لكن "من يحق له الضغط" لم يكن مقيَّداً
        # كبقية المراحل التقييمية؛ نفس مستوى مراجعة العمليات.
        'paid': 'recruitment_workflow.group_recruitment_workflow_operations',
    }

    # المراحل التي يجب أن يوافق عليها الشخص المعيّن تحديداً على هذا الطلب
    # (حقل مسؤول المشروع الخاص بالمشروع/المنصة نفسها) - وليس أي عضو آخر في
    # مجموعة "مسؤول المشروع"، حتى لو كان مديراً عاماً أو مديراً كامل
    # الصلاحيات. إن لم يكن الحقل معيّناً بعد، يُكتفى بالتحقق من المجموعة.
    _STAGE_ASSIGNED_USER_FIELD = {
        'project_review': 'project_manager_id',
        'car_request': 'project_manager_id',
    }

    def _check_approval_rights(self, stage=None):
        """التحقق من أن المستخدم الحالي مخوّل بالموافقة على المرحلة المحددة
        (المرحلة الحالية افتراضياً).

        طبقة حماية ثانية بعد إخفاء الأزرار في الواجهة، تمنع تجاوز الصلاحية
        عبر استدعاء الدالة مباشرة أو الكتابة المباشرة على stage_id (RPC/API).
        """
        self.ensure_one()
        # الاعتماد المباشر من الإدارة يتخطى هذا الفحص وحده - لا متطلبات
        # البيانات (_validate_stage_exit) ولا الآثار الجانبية. انظر
        # action_direct_approve و_is_approval_override_active.
        if self._is_approval_override_active():
            return
        stage = stage or self.stage_id
        group_xmlid = self._STAGE_APPROVAL_GROUP.get(stage.code or '')
        if not group_xmlid:
            return  # مرحلة غير تقييمية، لا قيد

        assigned_field = self._STAGE_ASSIGNED_USER_FIELD.get(stage.code or '')
        assigned_user = self[assigned_field] if assigned_field else False
        if assigned_user:
            if self.env.user != assigned_user:
                raise UserError(_(
                    'ليست لديك الصلاحية للموافقة على هذه المرحلة (%(stage)s).\n'
                    'هذه المرحلة تتطلب موافقة "%(assignee)s" تحديداً (مسؤول '
                    'المشروع المعيّن على هذا الطلب).'
                ) % {'stage': stage.name, 'assignee': assigned_user.name})
            return

        # لا يوجد شخص معيّن بعد لهذه المرحلة - نكتفي بالتحقق من المجموعة
        # (المدير العام والمدير الكامل يملكان الصلاحية عبر التوارث)
        if not self.env.user.has_group(group_xmlid):
            raise UserError(_(
                'ليست لديك الصلاحية للموافقة على هذه المرحلة (%s).\n'
                'هذه المرحلة تتطلب صلاحية المستوى المناسب.'
            ) % stage.name)

    def _check_group(self, *group_xmlids):
        """يتحقق أن المستخدم الحالي ضمن إحدى المجموعات المحددة. طبقة حماية
        من جهة الخادم للأفعال الحساسة، لا تعتمد فقط على إخفاء الأزرار في
        الواجهة (والتي يمكن تجاوزها عبر RPC/API مباشرة)."""
        self.ensure_one()
        if not any(self.env.user.has_group(g) for g in group_xmlids):
            raise UserError(_('ليست لديك الصلاحية للقيام بهذا الإجراء.'))

    def _send_stage_mail(self, template_xmlid):
        """يرسل قالب البريد المحدد للمرشّح إن كان بريده الإلكتروني معروفاً.
        لا يفشل الإجراء الأساسي (موافقة/رفض) إن تعذّر الإرسال."""
        self.ensure_one()
        if not self.email:
            return
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            return
        template.send_mail(self.id, force_send=False)

    # ------------------------------------------------------------------
    # الاعتماد المباشر من الإدارة (الطلبات الطائرة)
    # ------------------------------------------------------------------
    # المراحل التي يعبرها الاعتماد المباشر - مراحل *اعتماد* فقط. يتوقف عند
    # أول مرحلة خارجها ("تم السداد") لأن ما بعدها مراحل تنفيذية لها آثار
    # حقيقية (سداد الرسوم فعلياً، نقل الكفالة، إنشاء الموظف، تفويض السيارة)
    # لا قرارات موافقة.
    _DIRECT_APPROVAL_STAGE_CODES = ('new', 'project_review', 'operations_review', 'gm_approval')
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
        """هل نحن داخل اعتماد مباشر *ومن يملك التجاوز فعلاً*؟

        الشرطان معاً لا أحدهما: السياق وحده يمكن تمريره من أي عميل RPC،
        فلا يمنح شيئاً دون المجموعة. والمجموعة وحدها لا تكفي أيضاً - صاحب
        التجاوز يعتمد عبر الأزرار العادية كأي مستخدم، ولا يتخطى القيود إلا
        حين يطلب ذلك صراحةً بسبب مسجَّل."""
        return bool(
            is_internal(self.env, 'recruitment_direct_approval')
            and self.env.user.has_group(self._APPROVAL_OVERRIDE_GROUP)
        )

    def action_open_direct_approval_wizard(self):
        self.ensure_one()
        self._check_can_direct_approve()
        return {
            'name': _('اعتماد مباشر من الإدارة'),
            'type': 'ir.actions.act_window',
            'res_model': 'recruitment.direct.approval.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _check_can_direct_approve(self):
        self.ensure_one()
        if not self.env.user.has_group(self._APPROVAL_OVERRIDE_GROUP):
            raise UserError(_('الاعتماد المباشر يتطلب صلاحية "تجاوز صلاحيات الاعتماد".'))
        if (self.stage_id.code or '') not in self._DIRECT_APPROVAL_STAGE_CODES:
            raise UserError(_(
                'الاعتماد المباشر متاح لمراحل الاعتماد فقط - الطلب تجاوزها '
                'بالفعل (المرحلة الحالية: %s).'
            ) % self.stage_id.name)

    def action_direct_approve(self, reason=False):
        """يعبر كل مراحل الاعتماد دفعة واحدة، ويتوقف عند أول مرحلة تنفيذية.

        يمر خطوة بخطوة عبر نفس مسار الموافقة العادي (action_approve) - لا
        يكتب المرحلة الأخيرة مباشرةً - فتبقى كل خطوة مسجَّلة، وتسري
        متطلبات البيانات عند مغادرة كل مرحلة (_validate_stage_exit:
        المرفقات، المنصة وحسابها التحليلي...)، وتُنفَّذ آثارها الجانبية
        (الإشعارات، ومزامنة طلبات الاستقدام في السداد البنكي). الشيء
        الوحيد المتخطَّى هو "مَن يحق له الاعتماد" (_check_approval_rights)
        - بما فيه قاعدة "مسؤول المشروع المعيّن تحديداً" التي كانت تمنع حتى
        المدير العام."""
        if not reason or not reason.strip():
            raise UserError(_('يجب توضيح سبب الاعتماد المباشر.'))
        for rec in self:
            rec._check_can_direct_approve()
            start_stage = rec.stage_id
            passed = []
            approver = rec.with_context(recruitment_direct_approval=INTERNAL)
            # سقف أمان: عدد مراحل الاعتماد + هامش - يمنع حلقة لا نهائية لو
            # أُعيد ترتيب المراحل بشكل غير متوقع من الإعدادات.
            for _step in range(len(self._DIRECT_APPROVAL_STAGE_CODES) + 2):
                if (approver.stage_id.code or '') not in self._DIRECT_APPROVAL_STAGE_CODES:
                    break
                passed.append(approver.stage_id.name)
                approver.action_approve()
            rec.write({
                'direct_approval_user_id': self.env.user.id,
                'direct_approval_date': fields.Datetime.now(),
                'direct_approval_reason': reason,
            })
            if passed:
                rec._send_stage_mail('recruitment_workflow.mail_template_request_approved')
            rec.message_post(body=_(
                '<b>اعتماد مباشر من الإدارة</b> بواسطة %(user)s<br/>'
                'من مرحلة "%(start)s" إلى "%(end)s"، متخطياً موافقات: %(stages)s<br/>'
                'السبب: %(reason)s'
            ) % {
                'user': self.env.user.name,
                'start': start_stage.name,
                'end': rec.stage_id.name,
                'stages': '، '.join(passed) or '—',
                'reason': reason,
            })
        return True

    def action_approve(self):
        """موافقة على المرحلة الحالية والانتقال للتالية."""
        for rec in self:
            rec._check_approval_rights()
            rec.message_post(
                body=_('تمت الموافقة على المرحلة: %s') % rec.stage_id.name,
            )
            rec.action_next_stage()
            # في الاعتماد المباشر تُرسَل رسالة واحدة في نهايته لا رسالة لكل
            # مرحلة متخطّاة - وإلا وصلت المرشّح ٣-٤ رسائل "تمت الموافقة"
            # متتالية في نفس الثانية.
            if not is_internal(self.env, 'recruitment_direct_approval'):
                rec._send_stage_mail('recruitment_workflow.mail_template_request_approved')
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        return {
            'name': _('رفض الطلب'),
            'type': 'ir.actions.act_window',
            'res_model': 'recruitment.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def action_open_return_wizard(self):
        """فتح مساعد الإرجاع لمرحلة سابقة للتصحيح."""
        self.ensure_one()
        if self.stage_id.sequence <= self.env['recruitment.stage'].search(
            [], order='sequence', limit=1,
        ).sequence:
            raise UserError(_(
                'هذا الطلب في المرحلة الأولى، لا توجد مرحلة سابقة للإرجاع إليها.'
            ))
        return {
            'name': _('إرجاع للتصحيح'),
            'type': 'ir.actions.act_window',
            'res_model': 'recruitment.return.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def action_return_to_stage(self, target_stage, reason):
        """إرجاع الطلب لمرحلة سابقة مع تسجيل السبب وإشعار المسؤولين.

        الطلب يبقى حياً (لا أرشفة)؛ فقط يعود خطوة/خطوات للتصحيح.

        متاح لمدير العمليات فما فوق دائماً، أو لمسؤول المشروع **المعيّن
        تحديداً على هذا الطلب** (مثلاً لطلب وثائق ناقصة من المرشّح) - وليس
        لأي مسؤول مشروع آخر في النظام، بنفس فلسفة _STAGE_ASSIGNED_USER_FIELD.
        """
        self.ensure_one()
        is_assigned_pm = self.project_manager_id and self.env.user == self.project_manager_id
        if not is_assigned_pm and not self.env.user.has_group(
            'recruitment_workflow.group_recruitment_workflow_operations',
        ):
            raise UserError(_('ليست لديك الصلاحية للقيام بهذا الإجراء.'))
        old_stage = self.stage_id
        # يفتح حقل مبلغ الرسوم الحكومية للتعديل مجدداً إن كان مقفولاً -
        # وإلا يبقى "إرجاع للتصحيح" بلا معنى فعلي لو كان الخطأ في المبلغ
        # نفسه (انظر _unlock_gov_fee_for_correction أدناه؛ bank_settlement
        # تتجاوزها لمعالجة السجل المرتبط بالسداد البنكي أو منع الإرجاع
        # كلياً إن سُدِّدت الرسوم فعلاً - يجب أن يحدث هذا قبل تغيير المرحلة
        # حتى يُوقَف الإرجاع بالكامل إن رُفض).
        self._unlock_gov_fee_for_correction()
        # السماح بالكتابة رغم أن الوجهة مرحلة سابقة (نتجاوز فحص الانتقال للأمام)
        self.with_context(skip_stage_validation=INTERNAL).write({
            'stage_id': target_stage.id,
        })
        # إعادة الحالة لقيد التنفيذ إن كانت مرفوضة
        if self.state == 'rejected':
            self.state = 'in_progress'
        self.message_post(
            body=_(
                'تم إرجاع الطلب من مرحلة "%(from)s" إلى مرحلة "%(to)s" للتصحيح.\n'
                'السبب: %(reason)s'
            ) % {
                'from': old_stage.name,
                'to': target_stage.name,
                'reason': reason,
            },
            subtype_xmlid='mail.mt_comment',
        )
        return True

    def action_reject(self, reason=None):
        """رفض الطلب - مدير العمليات فما فوق يستطيع الرفض من أي مرحلة
        موافقة. استثناءان إضافيان:
        (1) مسؤول المشروع المعيّن تحديداً على هذا الطلب يستطيع الرفض من
            المرحلة الأولى فقط (قبل رفع أي مرفقات) - ليفحص شروط الأهلية
            مبكراً قبل إضاعة وقت المرشّح في رفع المستندات.
        (2) الموارد البشرية تستطيع الرفض من مرحلتي نقل الكفالة تحديداً -
            يغطي حالة رفض الموظف نفسه لنقل الكفالة فعلياً في تلك المرحلة.
        """
        for rec in self:
            stage_code = rec.stage_id.code or ''
            is_assigned_pm_at_new = (
                stage_code == 'new'
                and rec.project_manager_id
                and rec.env.user == rec.project_manager_id
            )
            is_hr_at_sponsorship = (
                stage_code in ('sponsorship_transfer', 'sponsorship_done')
                and rec.env.user.has_group('recruitment_workflow.group_recruitment_workflow_hr')
            )
            if not is_assigned_pm_at_new and not is_hr_at_sponsorship:
                rec._check_group('recruitment_workflow.group_recruitment_workflow_operations')
            rec.write({
                'state': 'rejected',
                'rejection_reason': reason or rec.rejection_reason,
            })
            rec.message_post(
                body=_('تم رفض الطلب في مرحلة %(stage)s. السبب: %(reason)s') % {
                    'stage': rec.stage_id.name,
                    'reason': reason or _('غير محدد'),
                },
            )
            # تحرير السيارة المخصصة عند الرفض
            rec._release_vehicle()
            rec._send_stage_mail('recruitment_workflow.mail_template_request_rejected')
            # أرشفة الطلب المرفوض (يختفي من القائمة النشطة)
            rec.active = False
        return True

    def unlink(self):
        # طلبات التوظيف سجل تدقيق ومراجعة دائم - يُمنع حذفها نهائياً حتى
        # لممن يملك صلاحية الحذف على مستوى ir.model.access (مثلاً المدير
        # الفني عبر الواجهة التقنية)، حفاظاً على السجل التاريخي الكامل.
        # الأرشفة (عبر الرفض أو الإجراءات المخصصة) هي البديل الوحيد.
        raise UserError(_(
            'لا يمكن حذف طلبات التوظيف نهائياً - للحفاظ على سجل تدقيق '
            'ومراجعة كامل. استخدم "رفض" لأرشفة الطلب بدلاً من ذلك.'
        ))

    def action_reset_to_draft(self):
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_operations')
            rec.with_context(skip_stage_validation=INTERNAL).write({
                'state': 'in_progress',
                'rejection_reason': False,
                'stage_id': rec._default_stage_id().id,
                'active': True,  # إعادة تفعيله من الأرشيف
            })
            rec.message_post(body=_('تمت إعادة تفعيل الطلب من الأرشيف وإرجاعه للبداية.'))
        return True

    # ------------------------------------------------------------------
    # المتعاون يعود كفالة
    # ------------------------------------------------------------------
    # الحقول المنقولة: هوية الشخص وبياناته وحدها. لا رسوم ولا سيارة ولا
    # عقد ولا مرحلة - تلك وقائع الطلب الأول، ونسخُها يجعل الطلب الجديد
    # يبدو منفَّذاً قبل أن يبدأ.
    _CONVERT_COPIED_FIELDS = (
        'employee_name', 'identification_id', 'iqama_expiry_date',
        'mobile', 'email', 'id_expiry_date', 'passport_no', 'country_id',
        'gender', 'marital', 'iban', 'bank_id', 'short_national_address',
        'compensation_type_id', 'main_application', 'job_id',
        'department_id', 'project_manager_id', 'project_id', 'company_id',
        'currency_id', 'candidate_partner_id', 'employee_id',
    )

    @api.depends('converted_request_ids')
    def _compute_converted_count(self):
        for rec in self:
            rec.converted_count = len(rec.converted_request_ids)

    def _convert_blocked_reason(self):
        """لماذا لا يصلح هذا الطلب للتحويل - برسالة تُقرأ لا بصمت."""
        self.ensure_one()
        if not self.is_freelancer:
            return _('هذا الطلب ليس طلب متعاون.')
        if not self.employee_id:
            return _('لا سجل موظف لهذا المتعاون بعد - أكمل مساره أولاً.')
        open_children = self.converted_request_ids.filtered(
            lambda req: req.state == 'in_progress')
        if open_children:
            return _('له طلب توظيف قائم بالفعل: %s.') % ', '.join(
                open_children.mapped('name'))
        # البريدُ غيرُ مطلوبٍ من المتعاون، ومطلوبٌ للكفالة. فمن حُوِّل
        # بلا بريدٍ كان الطلبُ الجديد يسقط بخطأ قيدٍ لا يدلّ على ما
        # يُفعل - فيُقال له هنا بنصّه.
        if not self.email:
            return _(
                'البريد الإلكتروني مطلوب لطلب الكفالة - أضفه على طلب '
                'التعاون هذا أولاً ثم أعد المحاولة.')
        return ''

    def action_convert_freelancer_to_sponsored(self):
        """ينشئ طلب توظيف بكفالة بنفس بيانات المتعاون.

        طلب التعاون يبقى مغلقاً كما هو - هذا ما حدث فعلاً: تعاونٌ
        انتهى، ثم توظيفٌ بدأ. والطلب الجديد يحمل **سجل الموظف نفسه**،
        فلا يُنشأ موظفٌ ثانٍ: `_create_employee` تُعيد الموجود، فيُرقَّى
        في مكانه عند "تم نقل الكفالة".
        """
        self.ensure_one()
        self._check_group(
            'recruitment_workflow.group_recruitment_workflow_operations')
        blocked = self._convert_blocked_reason()
        if blocked:
            raise UserError(blocked)

        values = {}
        for field_name in self._CONVERT_COPIED_FIELDS:
            field = self._fields.get(field_name)
            if not field:
                continue
            value = self[field_name]
            if field.type == 'many2one':
                values[field_name] = value.id or False
            else:
                values[field_name] = value
        values.update({
            'is_freelancer': False,
            'is_import_request': False,
            'origin_request_id': self.id,
        })

        # إفراغ قبل الإنشاء: الفهرس الجزئي يحرس "طلبٌ مفتوحٌ واحد لكل
        # شخص"، وPostgreSQL يفحصه لحظة الإدراج. فإن أُغلق طلب التعاون
        # في نفس المعاملة ولم تُكتب حالته بعد، رأته قاعدة البيانات
        # مفتوحاً فرفضت الطلب الجديد - والسبب توقيتٌ لا تكرار.
        self.flush_recordset(['state', 'active', 'identification_id'])
        new_request = self.with_context(
            recruitment_skip_freelancer_lock=INTERNAL).create(values)

        # المرفقات المرفوعة تُنقل نسخاً: إعادة طلبها من الرجل مرة ثانية
        # بلا سبب - وهي نفسها الهوية والجواز اللذان رُفعا قبل أشهر.
        for line in self.attachment_line_ids.filtered('file'):
            target = new_request.attachment_line_ids.filtered(
                lambda rec, line=line:
                    rec.attachment_type_id == line.attachment_type_id)
            if target:
                target[:1].write({'file': line.file,
                                  'file_name': line.file_name})

        body = _(
            'المتعاون %(name)s يعود بكفالة: أُنشئ طلب التوظيف '
            '<a href="#" data-oe-model="recruitment.request" '
            'data-oe-id="%(id)d">%(ref)s</a> بنفس بياناته.'
        ) % {'name': self.employee_name or '',
             'id': new_request.id, 'ref': new_request.name}
        self.message_post(body=body)
        new_request.message_post(body=_(
            'طلب توظيف بكفالة، محوَّل من طلب التعاون '
            '<a href="#" data-oe-model="recruitment.request" '
            'data-oe-id="%(id)d">%(ref)s</a>. سجل الموظف نفسه مرتبط به، '
            'فلا يُنشأ سجل ثانٍ.'
        ) % {'id': self.id, 'ref': self.name})
        _logger.info('حُوّل المتعاون %s من الطلب %s إلى الطلب %s.',
                     self.employee_name, self.name, new_request.name)

        return {
            'type': 'ir.actions.act_window',
            'name': _('طلب التوظيف الجديد'),
            'res_model': 'recruitment.request',
            'res_id': new_request.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_converted_requests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('طلبات نشأت عن هذا الطلب'),
            'res_model': 'recruitment.request',
            'view_mode': 'list,form',
            'domain': [('origin_request_id', '=', self.id)],
        }

    def action_unarchive_request(self):
        """إعادة تفعيل الطلب المؤرشف دون تغيير مرحلته."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_operations')
            rec.active = True
            rec.message_post(body=_('تمت إعادة الطلب من الأرشيف.'))
        return True

    # ------------------------------------------------------------------
    # رسوم التوظيف - إصدار فاتورة مورد حقيقية بدل تأكيد يدوي
    # ------------------------------------------------------------------
    @api.onchange('fee_cost_type_id')
    def _onchange_fee_cost_type_id(self):
        if self.fee_cost_type_id and self.fee_cost_type_id.partner_id and not self.fee_partner_id:
            self.fee_partner_id = self.fee_cost_type_id.partner_id

    def action_create_fee_bill(self):
        """يصدر فاتورة مورد (Vendor Bill) بمبلغ رسوم التوظيف، موزّعة تحليلياً
        على مشروع/منصة الطلب. من هذه اللحظة، اعتماد الفاتورة وسدادها تصير
        مسؤولية فريق المحاسبة بالكامل من داخل تطبيق المحاسبة (Accounting)،
        دون أي حاجة للرجوع لموديول التوظيف."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_operations')
            if rec.fee_move_id:
                raise UserError(_('تم إصدار فاتورة الرسوم لهذا الطلب من قبل.'))
            if not rec.fee_amount or rec.fee_amount <= 0:
                raise UserError(_('حدد مبلغ الرسوم قبل إصدار الفاتورة.'))
            if not rec.fee_cost_type_id:
                raise UserError(_('حدد نوع الرسوم قبل إصدار الفاتورة.'))
            if not rec.fee_partner_id:
                raise UserError(_('حدد الجهة المستفيدة (المورّد) قبل إصدار الفاتورة.'))
            if not rec.project_id:
                raise UserError(_('حدد المشروع/المنصة أولاً.'))
            if not rec.project_id.account_id:
                rec.project_id._create_default_analytic_account()

            distribution = {}
            if rec.analytic_account_id:
                distribution = {str(rec.analytic_account_id.id): 100.0}

            line_fields = self.env['account.move.line']._fields
            line_vals = {
                'name': _('رسوم %s - %s') % (rec.fee_cost_type_id.name, rec.employee_name or rec.name),
                'quantity': 1.0,
                'price_unit': rec.fee_amount,
            }
            if rec.fee_cost_type_id.expense_account_id and 'account_id' in line_fields:
                line_vals['account_id'] = rec.fee_cost_type_id.expense_account_id.id
            if 'analytic_distribution' in line_fields and distribution:
                line_vals['analytic_distribution'] = distribution
            elif 'analytic_account_id' in line_fields and rec.analytic_account_id:
                line_vals['analytic_account_id'] = rec.analytic_account_id.id

            move_vals = {
                'move_type': 'in_invoice',
                'partner_id': rec.fee_partner_id.id,
                'invoice_date': fields.Date.context_today(rec),
                'ref': _('رسوم توظيف - %s') % rec.name,
                'company_id': rec.company_id.id if 'company_id' in rec._fields else self.env.company.id,
                'invoice_line_ids': [(0, 0, line_vals)],
            }
            if rec.fee_cost_type_id.journal_id:
                move_vals['journal_id'] = rec.fee_cost_type_id.journal_id.id

            move = self.env['account.move'].sudo().create(move_vals)
            rec.fee_move_id = move.id
            rec.message_post(body=_(
                'تم إصدار فاتورة رسوم %(move)s (مسودة) لفريق المحاسبة لمراجعتها '
                'واعتمادها وسدادها من تطبيق المحاسبة مباشرة.'
            ) % {'move': move.display_name})
            rec._schedule_activity_for_group(
                'recruitment_workflow.group_recruitment_workflow_accountant',
                'مطلوب منك: فاتورة رسوم توظيف بانتظار المراجعة والسداد',
                note=_('الطلب: %s - المبلغ: %s') % (rec.name, rec.fee_amount),
            )

    def _unlock_gov_fee_for_correction(self):
        """يُعاد ضبط قفل الرسوم الحكومية عند "إرجاع للتصحيح" - يفتح حقل
        المبلغ (gov_fee_amount) للتعديل مجدداً (readonly="gov_fee_settled"
        في العرض). النماذج الفرعية (bank_settlement) تتجاوز هذه الدالة
        لمعالجة أي سجل "رسوم حكومية" مرتبط بالسداد البنكي أولاً - تحذفه
        إن لم تُسدَّد الرسوم فعلاً بعد، أو تمنع "إرجاع للتصحيح" كلياً
        (بإثارة استثناء) إن كانت قد سُدِّدت فعلاً - قبل استدعاء super()
        هنا.

        طلب الاستقدام مستثنى بالكامل: رسومه مسدَّدة عمداً ونهائياً منذ
        اللحظة الأولى لإنشاء طلب التوظيف (سُدِّدت في "طلب استقدام" *قبل*
        وجوده أصلاً) - وليست شيئاً يُفترض أن "إرجاع للتصحيح" يفتحه هنا
        إطلاقاً. بدون هذا الاستثناء، كان "إرجاع للتصحيح" يُمنَع بالكامل
        لهذه الطلبات في *كل* مرحلة (حتى تصحيحات لا علاقة لها بالرسوم
        كالمشروع/المرفقات) - ثغرة حقيقية اكتُشفت من الاستخدام الفعلي،
        لأن bank_settlement._unlock_gov_fee_for_correction يفحص فقط حالة
        الرسوم المرتبطة بمعزل عن المرحلة المُراد الإرجاع إليها."""
        self.ensure_one()
        if self.is_import_request:
            return
        if self.gov_fee_settled:
            self.gov_fee_settled = False

    def action_register_gov_fee(self):
        """يسجّل الرسوم الحكومية لنقل الكفالة على هذا الطلب - المبلغ
        الإجمالي فقط (لا تُتتبَّع حصة الموظف من هذا النظام). ينشئ سجلاً
        مرتبطاً في السداد البنكي (bank_settlement) إن كان مثبتاً - انظر
        تجاوز هذه الدالة هناك."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_hr')
            if rec.gov_fee_settled:
                raise UserError(_('تم تسجيل الرسوم الحكومية لهذا الطلب من قبل.'))
            if not rec.gov_fee_amount or rec.gov_fee_amount <= 0:
                raise UserError(_(
                    'حدد المبلغ الإجمالي للرسوم الحكومية قبل التسجيل.'
                ))
            rec.gov_fee_settled = True

    # ------------------------------------------------------------------
    # منطق طلب السيارة (التكامل مع الأسطول)
    # ------------------------------------------------------------------
    # القيمة من الإعدادات لا من حقول السجل، و@depends على company_id
    # يضمن حسابها عند الإنشاء؛ وتغيير شركة الأسطول نفسها يُعيد حسابها
    # لكل الطلبات (انظر res.company.write).
    @api.depends('company_id')
    def _compute_fleet_owner_company_id(self):
        owner = self.env['res.company']._get_fleet_owner_company()
        for rec in self:
            rec.fleet_owner_company_id = owner

    @api.constrains('car_source', 'vehicle_id')
    def _check_car_source(self):
        """سيارة مندوب خاصة وسيارة أسطول مخصَّصة في طلب واحد تناقض:
        إحداهما محجوزة في الأسطول باسم مندوب لا يستعملها."""
        for rec in self:
            if rec.car_source == 'delegate' and rec.vehicle_id:
                raise ValidationError(_(
                    'لا يمكن الجمع بين "سيارة المندوب الخاصة" وسيارة مخصَّصة '
                    'من الأسطول (%s). احذف السيارة المخصَّصة أو أعد المصدر '
                    'إلى "سيارة من الشركة".'
                ) % rec.vehicle_id.display_name)

    @api.constrains('vehicle_id', 'company_id')
    def _check_vehicle_company(self):
        """طلب صريح: لا يُسمح بربط طلب توظيف بسيارة تابعة لفرع آخر عن فرع
        الطلب/الموظف نفسه (مثال: طلب على فرع "اللوجستية 1" لا يجوز ربطه
        بسيارة تابعة لفرع آخر). domain حقل vehicle_id في شاشة الأسطول
        (view_recruitment_request_form_fleet) يمنع هذا أصلاً من الواجهة
        العادية، لكن ذلك مجرد تسهيل قابل للتجاوز عبر RPC/API مباشر - هذا
        هو التحقق الملزم الفعلي من جهة الخادم. سيارة بلا فرع محدَّد
        (company_id فارغ - "متاحة لكل الفروع") مستثناة عمداً، مطابقةً
        لنفس منطق الـdomain."""
        fleet_owner = self.env['res.company']._get_fleet_owner_company()
        for rec in self:
            # مركبة شركة الأسطول متاحة لمناديب كل الفروع: هي المالك
            # المركزي الذي يؤجّرها لهم - وبدون هذا الاستثناء تفرغ
            # قائمة السيارات تماماً بعد نقل الملكية إليها.
            if rec.vehicle_id.company_id and rec.vehicle_id.company_id == fleet_owner:
                continue
            if rec.vehicle_id and rec.company_id and rec.vehicle_id.company_id \
                    and rec.vehicle_id.company_id != rec.company_id:
                raise ValidationError(_(
                    'لا يمكن ربط الطلب بسيارة "%s" - تابعة لفرع "%s"، بينما '
                    'الطلب على فرع "%s".'
                ) % (
                    rec.vehicle_id.display_name,
                    rec.vehicle_id.company_id.display_name,
                    rec.company_id.display_name,
                ))

    def _available_vehicle_domain(self):
        """المركبات التي تصلح لهذا الطلب الآن.

        نطاق واحد يستعمله الإرسال والاستلام ومطابقة الطابور - كان
        مكرراً في موضعين فاختلّت الرسالة عن الواقع حين تغيّر أحدهما."""
        self.ensure_one()
        domain = [('recruitment_state', '=', 'available')]
        if self.project_id:
            domain += ['|', ('project_id', '=', self.project_id.id),
                       ('project_id', '=', False)]
        # مركبة الأسطول متاحة لكل الفروع، ومركبة الفرع لفرعها وحده.
        owner = self.env['res.company']._get_fleet_owner_company()
        companies = [cid for cid in (self.company_id.id, owner.id) if cid]
        if companies:
            domain += ['|', ('company_id', 'in', companies),
                       ('company_id', '=', False)]
        return domain

    def _has_available_vehicle(self):
        self.ensure_one()
        if self.car_source == 'delegate':
            return True
        return bool(self.env['fleet.vehicle'].sudo().search_count(
            self._available_vehicle_domain()))

    def action_mark_car_urgent(self):
        """رفع الطلب إلى "عاجل" - لمسؤول المشروع وحده.

        الطابور بالأقدمية، والاستعجال هو الاستثناء الوحيد عليها: قرار
        تشغيلي يملكه صاحب المنصة لا الأسطول، وإلا صار ترتيب الطابور
        بيد من ينفّذه."""
        for rec in self:
            rec._check_group(
                'recruitment_workflow.group_recruitment_workflow_project_manager')
            if not rec.car_requested or rec.car_request_state == 'authorized':
                raise UserError(_(
                    'لا يُرفع إلى عاجل إلا طلب سيارة قائم لم يُفوَّض بعد.'))
            if rec.car_request_urgent:
                raise UserError(_('الطلب مرفوع إلى عاجل مسبقاً.'))
            rec.car_request_urgent = True
            rec.message_post(body=_(
                'رُفع طلب السيارة إلى **عاجل** بواسطة مسؤول المشروع - '
                'يتقدّم في طابور الأسطول على الأقدم منه.'))
            rec._schedule_activity_for_group(
                'recruitment_workflow.group_recruitment_workflow_fleet',
                _('عاجل: طلب سيارة رُفعت أولويته'),
                note=_('الطلب: %s - المندوب: %s') % (
                    rec.name, rec.employee_name or ''),
            )

    def action_unmark_car_urgent(self):
        for rec in self:
            rec._check_group(
                'recruitment_workflow.group_recruitment_workflow_project_manager')
            if not rec.car_request_urgent:
                continue
            rec.car_request_urgent = False
            rec.message_post(body=_('أُعيد طلب السيارة إلى الأولوية العادية.'))

    @api.model
    def _match_waiting_car_requests(self, vehicle, limit=None):
        """الطلبات المنتظرة التي تصلح لها هذه المركبة - الأقدم أولاً.

        الترتيب: العاجل قبل العادي، ثم تاريخ الطلب. لا وزن للفرع ولا
        للمنصة: قرار صريح بأن الأقدمية وحدها تحكم."""
        if not vehicle or vehicle.recruitment_state != 'available':
            return self.browse()
        owner = self.env['res.company']._get_fleet_owner_company()
        requests = self.sudo().search([
            ('car_requested', '=', True),
            ('car_request_state', 'in', ('requested', 'waiting')),
            ('car_source', '!=', 'delegate'),
            ('state', 'not in', ('done', 'rejected')),
        ], order='car_request_urgent desc, car_request_date asc, id asc')
        matching = requests.filtered(lambda r: (
            (not vehicle.project_id or vehicle.project_id == r.project_id)
            and (not vehicle.company_id
                 or vehicle.company_id == r.company_id
                 or vehicle.company_id == owner)
        ))
        return matching[:limit] if limit else matching

    @api.model
    def _notify_vehicle_available(self, vehicle):
        """تنبيه الأسطول بأن مركبة تحرّرت وهناك من ينتظرها.

        بلا هذا التنبيه كان الطلب ينام في الطابور إلى أن يتذكره أحد:
        لا شيء في النظام كان يربط تحرّر مركبة بطلب منتظر."""
        request = self._match_waiting_car_requests(vehicle, limit=1)
        if not request:
            return self.browse()
        request.message_post(body=_(
            'توفّرت مركبة مناسبة: %(vehicle)s. الطلب أقدم ما في الطابور '
            '%(urgent)sمنذ %(days)s يوماً.'
        ) % {'vehicle': vehicle.display_name,
             'urgent': _('(عاجل) ') if request.car_request_urgent else '',
             'days': request.car_waiting_days})
        request._schedule_activity_for_group(
            'recruitment_workflow.group_recruitment_workflow_fleet',
            _('توفّرت سيارة لطلب منتظر: %s') % vehicle.display_name,
            note=_('الطلب: %s - المندوب: %s') % (
                request.name, request.employee_name or ''),
        )
        return request

    @api.model
    def _cron_check_car_request_queue(self):
        """شبكة أمان يومية: مركبة قد تصير متاحة بمسار لا يمر بالكتابة
        المعتادة (استيراد، تصحيح مباشر)، فيبقى الطابور بلا تنبيه."""
        waiting = self.sudo().search([
            ('car_requested', '=', True),
            ('car_request_state', 'in', ('requested', 'waiting')),
            ('car_source', '!=', 'delegate'),
            ('state', 'not in', ('done', 'rejected')),
        ], order='car_request_urgent desc, car_request_date asc, id asc')
        notified = 0
        for request in waiting:
            # نشاط مفتوح = الأسطول منبَّه أصلاً، فلا نكرّر عليه يومياً.
            if request.activity_ids:
                continue
            if not request._has_available_vehicle():
                continue
            request._schedule_activity_for_group(
                'recruitment_workflow.group_recruitment_workflow_fleet',
                _('طلب سيارة في الانتظار وتوجد مركبة متاحة'),
                note=_('الطلب: %s - منتظر منذ %s يوماً') % (
                    request.name, request.car_waiting_days),
            )
            notified += 1
        return notified

    def action_send_car_request(self):
        """إرسال طلب سيارة لقسم الأسطول - مسؤول المشروع يطلب سيارة فقط، ولا
        يختار سيارة محدَّدة؛ اختيار السيارة تحديداً مسؤولية قسم الأسطول عند
        الاستلام/التفويض (انظر action_fleet_authorize).

        عدم توفر سيارة حالياً لا يمنع إرسال الطلب - فقط ننبّه مسؤول المشروع
        بذلك، والطلب يُرفع لقسم الأسطول بأي حال ليتابعوه فور توفر سيارة
        مناسبة (بدل حجب الطلب بالكامل حتى تتوفر سيارة سلفاً)."""
        self.ensure_one()
        self._check_group('recruitment_workflow.group_recruitment_workflow_project_manager')
        # النطاق في _available_vehicle_domain: موحَّد مع الاستلام ومطابقة
        # الطابور، وإلا ظهر تنبيه "لا توجد سيارات" مخالفاً لما يراه
        # الأسطول في قائمته.
        no_vehicles_available = not self._has_available_vehicle()

        self.write({
            'car_requested': True,
            'car_request_state': 'requested',
            'car_request_date': fields.Datetime.now(),
        })
        self.message_post(body=_('تم إرسال طلب سيارة إلى قسم الأسطول.') + (
            _(' تنبيه: لا توجد سيارة متاحة حالياً - سيتابع الأسطول الطلب فور توفرها.')
            if no_vehicles_available else ''
        ))
        self._schedule_activity_for_group(
            'recruitment_workflow.group_recruitment_workflow_fleet',
            'مطلوب منك: طلب سيارة جديد بانتظار الاستلام والتخصيص',
            note=_('الطلب: %s') % self.name,
        )
        if no_vehicles_available:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('لا توجد سيارات متاحة حالياً'),
                    'message': _(
                        'تم إرسال الطلب لقسم الأسطول رغم ذلك، وسيتابعونه فور توفر سيارة مناسبة.'
                    ),
                    'type': 'warning',
                    'sticky': True,
                    # 'next': ثغرة حقيقية لاحظها المستخدم فعلياً: بدون هذا،
                    # زر "طلب سيارة" يبقى ظاهراً على الشاشة حتى بعد الضغط
                    # عليه فعلياً (رغم أن car_requested صار True) - ولا
                    # يختفي إلا بتحديث الصفحة يدوياً (F5). السبب: إرجاع أي
                    # action صريح (كهذا الإشعار) من زر type="object" يُلغي
                    # إعادة تحميل السجل التلقائية التي تحدث افتراضياً (فقط
                    # عند إرجاع None/True بلا action) - انظر
                    # doActionButton في web/static/src/webclient/actions/
                    # action_service.js: action غير صريح => act_window_close
                    # => onClose => reload السجل، بعكس action صريح كهذا.
                    # تسلسل 'next': act_window_close يُعيد تفعيل نفس مسار
                    # إعادة التحميل هذا بعد عرض الإشعار مباشرة، بدل تحديث
                    # كامل للصفحة (tag: 'reload' كان سيعمل لكنه أثقل بلا داعٍ).
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

    def action_fleet_receive(self):
        """قسم الأسطول يستلم الطلب - أو يُدرجه في الطابور إن لم تتوفر
        مركبة.

        الاستلام يُعاد من حالة الانتظار كذلك: حين تتحرّر مركبة يضغط
        الأسطول الزر نفسه فيخرج الطلب من الطابور."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_fleet')
            if rec.car_request_state not in ('requested', 'waiting'):
                raise UserError(_('لا يوجد طلب سيارة بانتظار الاستلام.'))
            if not rec._has_available_vehicle():
                was_waiting = rec.car_request_state == 'waiting'
                rec.car_request_state = 'waiting'
                if not was_waiting:
                    rec.message_post(body=_(
                        'لا مركبة متاحة تناسب الطلب الآن - أُدرج في طابور '
                        'الانتظار بترتيب الأقدمية، ويُنبَّه الأسطول فور '
                        'تحرّر مركبة مناسبة.'))
                continue
            rec.car_request_state = 'received'
            rec.message_post(body=_('تم استلام طلب السيارة من قسم الأسطول.'))

    def action_fleet_authorize(self):
        """قسم الأسطول يختار السيارة المحدَّدة (حقل vehicle_id) ثم يفوّضها
        => يعود الطلب لمسؤول المشروع."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_fleet')
            if rec.car_request_state != 'received':
                raise UserError(_('يجب استلام الطلب أولاً قبل التفويض.'))
            if rec.car_source == 'delegate':
                # المندوب على سيارته: لا سيارة تُحجَز ولا حالة مركبة
                # تتغيّر ولا سائق مستقبلي يُربط - يُسجَّل القرار فقط
                # ليمضي الطلب في مراحله.
                rec.car_request_state = 'authorized'
                rec.message_post(body=_(
                    'تم التفويض: المندوب يعمل على سيارته الخاصة - لم تُخصَّص '
                    'سيارة من الأسطول.'
                ))
                continue
            if not rec.vehicle_id:
                raise UserError(_('يجب اختيار سيارة متاحة قبل التفويض.'))
            rec.car_request_state = 'authorized'
            rec.vehicle_id.write({'recruitment_state': 'assigned'})
            # نربط السيارة بالمرشّح كـ"سائق مستقبلي" (حقل Fleet القياسي) فور
            # التفويض مباشرة - وليس فقط عند إنشاء سجل الموظف لاحقاً - حتى
            # تظهر السيارة محجوزة بوضوح داخل تطبيق Fleet نفسه من هذه اللحظة.
            candidate_partner = rec._get_or_create_candidate_partner()
            if candidate_partner:
                rec.vehicle_id.sudo().future_driver_id = candidate_partner.id
            # إن كان سجل الموظف موجوداً مسبقاً (الحالة المعتادة الآن - يُنشأ
            # عند "تم نقل الكفالة"، قبل هذه المرحلة) نُرقّيه لـ"سائق" فعلي
            # فوراً، بدل انتظار مرحلة "مباشرة العمل" اللاحقة (انظر شرح كامل
            # في _promote_vehicle_driver).
            rec._promote_vehicle_driver()
            rec.message_post(body=_(
                'تم تفويض السيارة. الطلب الآن لدى مسؤول المشروع للمتابعة.'
            ))
            # رسالة في المحادثة وحدها كانت تعني أن مسؤول المشروع يكتشف
            # التفويض بالصدفة - الطلب ينتظر خطوته هو، فيصله نشاط.
            if rec.project_manager_id:
                rec._schedule_activity_for_user(
                    rec.project_manager_id,
                    _('تم تفويض السيارة - أنهِ مرحلة طلب السيارة'),
                    note=_('الطلب: %(name)s - المركبة: %(vehicle)s') % {
                        'name': rec.name,
                        'vehicle': rec.vehicle_id.display_name or ''},
                )

    def _get_formatted_employee_name(self):
        """اسم الموظف بالتنسيق الموحّد "الاسم|رقم الهوية" - طلب صريح: يظهر
        حرفياً في كل مكان (سجل الموظف نفسه، جهة اتصال المرشّح الخفيفة
        candidate_partner_id، وبالتالي أي مكان يعرضها مباشرة كحقل "السائق"
        في Fleet) - وليس فقط سجل الموظف الرسمي وحده."""
        self.ensure_one()
        name = self.employee_name
        if self.identification_id:
            name = '%s|%s' % (name, self.identification_id)
        return name

    def _get_or_create_candidate_partner(self):
        """يوجد أو ينشئ partner خفيف يمثّل المرشّح قبل إنشاء سجل الموظف
        الرسمي - يُستخدم لربطه كـ"سائق مستقبلي" على السيارة فور التفويض
        (Fleet)، أو كشريك على سجلات مالية مبكرة (الرسوم الحكومية مثلاً في
        bank_settlement)، ثم يُعاد استخدامه لاحقاً كجهة اتصال العمل
        الرسمية للموظف بدل إنشاء partner مكرر (انظر _create_employee).

        يُخزَّن في candidate_partner_id فور إنشائه أول مرة، ويُعاد نفسه في
        كل استدعاء لاحق - بغض النظر عن الجهة المستدعية - لضمان استخدام
        نفس الشريك في كل مكان بدل تكراره (كان يُعاد إنشاؤه في كل استدعاء
        قبل ربط سيارة فعلياً، لأن الاعتماد كان فقط على حقلي السيارة)."""
        self.ensure_one()
        if self.candidate_partner_id:
            return self.candidate_partner_id
        # سجل الموظف الرسمي قد يكون موجوداً مسبقاً الآن (يُنشأ عند "تم نقل
        # الكفالة"، أسبق من مرحلة السيارة/الرسوم الحكومية أحياناً) دون أن
        # يمر الطلب بعد بأي مصدر آخر كان يُنشئ جهة اتصال المرشّح - نعيد
        # استخدام جهة اتصال العمل الخاصة به إن وُجدت، بدل إنشاء partner
        # منفصل عنها تماماً (كان هذا يُظهر "السائق" في Fleet باسم مختلف
        # كلياً عن اسم الموظف الرسمي - ثغرة حقيقية لاحظها المستخدم فعلياً).
        if self.employee_id and 'work_contact_id' in self.employee_id._fields \
                and self.employee_id.sudo().work_contact_id:
            self.candidate_partner_id = self.employee_id.sudo().work_contact_id.id
            return self.candidate_partner_id
        if self.vehicle_id.future_driver_id:
            self.candidate_partner_id = self.vehicle_id.future_driver_id.id
            return self.candidate_partner_id
        if self.vehicle_id.driver_id:
            self.candidate_partner_id = self.vehicle_id.driver_id.id
            return self.candidate_partner_id
        Partner = self.env['res.partner'].sudo()
        partner_fields = Partner._fields
        # ملاحظة: لا نضبط type='private' - هذه القيمة لم تعد موجودة ضمن
        # خيارات res.partner.type في أودو 19 (تبقى contact/invoice/
        # delivery/other فقط)؛ الافتراضي 'contact' مناسب هنا.
        partner_vals = {'name': self._get_formatted_employee_name()}
        # الحقل mobile حُذف من res.partner في أودو 19 (بقي phone فقط) - نتحقق
        # قبل الكتابة بدل افتراض وجوده، بنفس أسلوب set_if المستخدم في بقية
        # الموديول للتعامل مع اختلاف الحقول بين الإصدارات.
        if 'mobile' in partner_fields:
            partner_vals['mobile'] = self.mobile
        elif 'phone' in partner_fields:
            partner_vals['phone'] = self.mobile
        if self.email and 'email' in partner_fields:
            partner_vals['email'] = self.email
        partner = Partner.create(partner_vals)
        self.candidate_partner_id = partner.id
        # سجل الموظف قد يكون موجوداً مسبقاً بلا جهة اتصال عمل بعد (حالة
        # نادرة) - نربطها به مباشرة كذلك، حتى لا يبقى منفصلاً عن partner
        # المرشّح الذي أنشأناه للتو.
        if self.employee_id and 'work_contact_id' in self.employee_id._fields \
                and not self.employee_id.sudo().work_contact_id:
            self.employee_id.sudo().work_contact_id = partner.id
        return partner

    def _release_vehicle(self):
        self.ensure_one()
        if self.vehicle_id and self.vehicle_id.recruitment_state in ('reserved', 'assigned'):
            # نُفرغ حقلي السائق/السائق المستقبلي القياسيين أيضاً - وإلا بقيت
            # السيارة تظهر "محجوزة" لهذا المرشّح في تطبيق Fleet رغم رفض طلبه.
            self.vehicle_id.sudo().write({
                'recruitment_state': 'available',
                'future_driver_id': False,
                'driver_id': False,
            })

    # ------------------------------------------------------------------
    # إنشاء العقد الأوتوماتيكي
    # ------------------------------------------------------------------
    def _build_employee_vals(self):
        """يبني قاموس القيم لإنشاء/تحديث سجل الموظف من حقول طلب التوظيف.

        مُستخرجة من _create_employee() لتُستخدم في مسارين: الإنشاء
        المباشر هنا (Employee.create(...))، ومزامنة الحقول الإضافية
        لطلبات الاستقدام (employee.write(...) عبر bank_settlement -
        الموظف هناك يُنشأ مبكراً ببيانات أساسية فقط، ثم تُستكمل بقية
        الحقول لاحقاً على نفس السجل بنفس هذه الخريطة بالضبط).

        يطبّق خريطة الحقول الموسّعة حسب البروبوزل، ويضيف كل حقل فقط
        إن كان موجوداً في نموذج hr.employee (اعتماد مرن مع التخصيصات).
        """
        self.ensure_one()
        emp_fields = self.env['hr.employee']._fields

        employee_name = self._get_formatted_employee_name()
        employee_vals = {'name': employee_name}

        def set_if(field_name, value):
            if value and field_name in emp_fields:
                employee_vals[field_name] = value

        # إعادة استخدام جهة اتصال المرشّح (candidate_partner_id) - إن وُجدت
        # من أي مصدر سابق (تفويض سيارة، تسجيل رسوم حكومية...) - كجهة
        # اتصال العمل الرسمية للموظف الجديد، بدل إنشاء partner مكرر له.
        if self.candidate_partner_id:
            set_if('work_contact_id', self.candidate_partner_id.id)
            # نطابق اسم جهة الاتصال نفسها مع نفس التنسيق (الاسم|رقم الهوية) -
            # قد تكون أُنشئت قبل هذا التنسيق (سجل قديم) أو باسم لم يُحدَّث بعد،
            # فتظهر بدون رقم الهوية في أي مكان يعرضها مباشرة (حقل "السائق" في
            # Fleet مثلاً) رغم أنها هي نفسها جهة اتصال العمل الرسمية للموظف -
            # ثغرة حقيقية لاحظها المستخدم فعلياً.
            if self.candidate_partner_id.name != employee_name:
                self.candidate_partner_id.sudo().name = employee_name

        set_if('is_freelancer', self.is_freelancer)
        set_if('mobile_phone', self.mobile)
        set_if('work_email', self.email)
        set_if('job_id', self.job_id.id)
        set_if('department_id', self.department_id.id)
        set_if('company_id', self.company_id.id)
        set_if('identification_id', self.identification_id)
        set_if('iqama_expiry_date', self.iqama_expiry_date)
        # كود الموظف السعودي إن وُجد (l10n_sa)
        set_if('l10n_sa_employee_code', self.identification_id)
        # المشروع/المنصة (كيتا، هنقرستيشن...) - يُضبط أيضاً بعد الإنشاء عبر
        # _set_platform لضمان فتح سجل تاريخي (platform history) صحيح
        set_if('project_id', self.project_id.id)
        set_if('country_id', self.country_id.id)
        # الحقل أُعيدت تسميته من gender إلى sex في نواة hr منذ Odoo 19 -
        # نجرّب الاسمين حتى يعمل على أي إصدار/تخصيص محتمل يستخدم الاسم القديم.
        set_if('gender', self.gender)
        set_if('sex', self.gender)
        set_if('marital', self.marital)
        set_if('passport_id', self.passport_no)
        return employee_vals

    def _create_employee(self):
        """إنشاء سجل الموظف في الموارد البشرية إن لم يكن موجوداً."""
        self.ensure_one()
        if self.employee_id:
            return self.employee_id

        Employee = self.env['hr.employee'].sudo()
        emp_fields = Employee._fields
        employee_vals = self._build_employee_vals()

        employee = Employee.create(employee_vals)
        self.employee_id = employee.id

        # فتح أول سطر في سجل تاريخ المنصات للموظف (إن كان الحقل متوفراً، أي أن
        # موديول ربط المنصات مُثبّت)
        if self.project_id and 'project_id' in emp_fields \
                and hasattr(employee, '_open_platform_history'):
            employee._open_platform_history(
                self.project_id,
                note=_('فتح تلقائي عند إنشاء سجل الموظف من طلب التوظيف %s') % self.name,
            )

        # ترقية "السائق المستقبلي" إلى "السائق" الفعلي على السيارة، إن كانت
        # سيارة مفوَّضة أصلاً وقت إنشاء الموظف - غالباً غير متوفرة هنا الآن
        # (سجل الموظف يُنشأ عند "تم نقل الكفالة"، قبل مرحلة طلب السيارة)،
        # فتُنفَّذ الترقية عندها من action_fleet_authorize نفسها بدلاً (انظر
        # _promote_vehicle_driver) - هذا الاستدعاء هنا يبقى كحل احتياطي
        # يغطي أي حالة نادرة صار فيها تفويض السيارة سابقاً لإنشاء الموظف.
        self._promote_vehicle_driver(employee)

        # ربط الحساب البنكي (IBAN) إن وُجد - محاط بحماية حتى لا يفشل الإنشاء
        try:
            self._create_employee_bank_account(employee)
        except Exception:
            self.message_post(body=_(
                'تم إنشاء الموظف لكن تعذّر ربط الحساب البنكي تلقائياً. '
                'يُرجى إضافة الآيبان يدوياً في سجل الموظف.'
            ))
        return employee

    # الحالات التي يُتيح لها هذا الزر ظهوره: من "تم نقل الكفالة" فصاعداً
    # (نفس المرحلة التي أصبحت تُنشئ الموظف تلقائياً - انظر
    # _apply_stage_side_effects) - غطاء أمان لطلبات قديمة تجاوزت هذه
    # المرحلة *قبل* إضافة الإنشاء التلقائي (لم يكن موجوداً بعد)، فبقيت
    # بلا سجل موظف رسمي رغم تقدّمها لمراحل لاحقة. "إرجاع للتصحيح" ليس
    # حلاً هنا: يُمنع تماماً إن كانت الرسوم الحكومية سُدِّدت فعلاً
    # (bank_settlement._unlock_gov_fee_for_correction) - عن قصد، لحماية
    # قيد محاسبي منفَّذ فعلاً، وليس عائقاً يجب الالتفاف عليه.
    @api.constrains('email', 'is_freelancer')
    def _check_email_required_for_sponsored(self):
        """البريد مطلوبٌ لمسار الكفالة لا للمتعاون."""
        for rec in self:
            if not rec.is_freelancer and not rec.email:
                raise ValidationError(_(
                    'البريد الإلكتروني مطلوب في طلب الكفالة - يصير بريدَ '
                    'العمل على سجل الموظف وتُرسل إليه إشعارات المراحل. '
                    '(وهو غير مطلوب في مسار المتعاون.)'))

    @api.constrains('is_freelancer')
    def _check_freelancer_locked_after_new(self):
        """تحويل طلب قائم إلى "متعاون" (أو العكس) بعد مغادرة "طلب جديد"
        يغيّر المراحل المتخطّاة تحت قدميه، فيقفز أو يعود بلا معنى."""
        for rec in self:
            if rec.stage_id.code != 'new' and rec.state == 'in_progress' \
                    and not is_internal(
                        self.env, 'recruitment_skip_freelancer_lock'):
                raise UserError(_(
                    'لا يمكن تغيير "متعاون" بعد مغادرة مرحلة "طلب جديد" - '
                    'المسار يختلف بالكامل. أنشئ طلباً جديداً بالنوع الصحيح.'))

    _EMPLOYEE_CREATABLE_STAGE_CODES = ('sponsorship_done', 'car_request', 'started')

    def action_create_employee_now(self):
        """ينشئ سجل الموظف الرسمي (hr.employee) يدوياً لطلب تجاوز مرحلة
        "تم نقل الكفالة" فعلاً دون أن يُنشأ له سجل موظف - غالباً طلب
        قديم سبق نشر الإنشاء التلقائي لهذه المرحلة. لا يغيّر مرحلة
        الطلب نفسها ولا يفتح أي قفل مالي؛ فقط يُكمِل ما كان يُفترض أن
        يحدث تلقائياً."""
        for rec in self:
            rec._check_group('recruitment_workflow.group_recruitment_workflow_hr')
            if rec.employee_id:
                raise UserError(_('يوجد سجل موظف مرتبط بهذا الطلب أصلاً.'))
            if rec.stage_code not in rec._EMPLOYEE_CREATABLE_STAGE_CODES:
                raise UserError(_(
                    'لا يمكن إنشاء سجل الموظف قبل مرحلة "تم نقل الكفالة" '
                    'على الأقل.'
                ))
        for rec in self:
            employee = rec._create_employee()
            rec.message_post(body=_(
                'تم إنشاء سجل الموظف يدوياً (%s) - الطلب تجاوز مرحلة '
                '"تم نقل الكفالة" دون إنشائه تلقائياً.'
            ) % employee.display_name)

    def _promote_vehicle_driver(self, employee=False):
        """ترقية "السائق المستقبلي" (future_driver_id) إلى "السائق" الفعلي
        (driver_id) على السيارة - حقلا Fleet القياسيان، بخلاف حقلنا المخصَّص
        recruitment_state المستخدَم داخلياً فقط لفلترة التوفر. driver_id هو
        ما تعرضه واجهات Fleet نفسها.

        تُستدعى من مكانين حسب أيهما يقع أولاً زمنياً (سجل الموظف صار يُنشأ
        عند "تم نقل الكفالة"، أي غالباً *قبل* تفويض السيارة الآن):
        - action_fleet_authorize(): إن كان سجل الموظف موجوداً مسبقاً.
        - _create_employee(): إن كانت السيارة مفوَّضة مسبقاً (حالة نادرة/
          احتياطية بعد التغيير أعلاه)."""
        self.ensure_one()
        employee = employee or self.employee_id
        if not (self.vehicle_id and employee):
            return
        driver_partner = self.vehicle_id.future_driver_id or self._get_employee_partner(employee)
        if driver_partner:
            self.vehicle_id.sudo().write({
                'driver_id': driver_partner.id,
                'future_driver_id': False,
            })

    def _get_employee_partner(self, employee):
        """يحاول إيجاد partner الموظف الشخصي (لربط حساب بنكي أو تخصيص سيارة
        كسائق) بعدة طرق احتياطية حسب ما هو متوفر في نظامك."""
        emp_fields = employee._fields
        if 'work_contact_id' in emp_fields and employee.work_contact_id:
            return employee.work_contact_id
        if 'address_home_id' in emp_fields and employee.address_home_id:
            return employee.address_home_id
        if employee.user_id and employee.user_id.partner_id:
            return employee.user_id.partner_id
        return False

    def _create_employee_bank_account(self, employee):
        """إنشاء/ربط حساب بنكي (res.partner.bank) بالموظف من الآيبان."""
        self.ensure_one()
        if not self.iban:
            return False
        emp_fields = employee._fields
        partner = self._get_employee_partner(employee)

        if not partner:
            partner = self.env['res.partner'].sudo().create({
                'name': self.employee_name,
            })
            if 'work_contact_id' in emp_fields:
                employee.work_contact_id = partner.id
            elif 'address_home_id' in emp_fields:
                employee.address_home_id = partner.id

        Bank = self.env['res.partner.bank'].sudo()
        existing = Bank.search([
            ('acc_number', '=', self.iban),
            ('partner_id', '=', partner.id),
        ], limit=1)
        if not existing:
            bank_vals = {
                'acc_number': self.iban,
                'partner_id': partner.id,
            }
            if self.bank_id and 'bank_id' in Bank._fields:
                bank_vals['bank_id'] = self.bank_id.id
            existing = Bank.create(bank_vals)
        # أودو 19 استبدلت bank_account_id على الموظف بـbank_account_ids -
        # فكان الحساب يُنشأ على جهة الاتصال دون ربطه بالموظف، فتظهر خانة
        # "الحسابات البنكية" في ملفه فارغة رغم وجود الحساب فعلاً.
        if 'bank_account_ids' in emp_fields and existing not in employee.sudo().bank_account_ids:
            employee.sudo().bank_account_ids = [(4, existing.id)]
        return existing

    def _get_contract_model_name(self):
        """تحديد اسم نموذج العقد المتاح وقت التشغيل.

        - om_hr_payroll (Community): يقدّم نموذج 'hr.contract'.
        - Odoo 19 القياسي/Enterprise: أعاد تسمية العقد إلى 'hr.version'.
        نرجّح hr.contract لتوافق om_hr_payroll المثبّت، ثم hr.version.
        """
        for model_name in ('hr.contract', 'hr.version'):
            if model_name in self.env:
                return model_name
        return False

    def _create_contract(self):
        """إنشاء العقد أوتوماتيكياً.

        اعتماد مرن يكتشف نموذج العقد المتاح وقت التشغيل:
        'hr.contract' (om_hr_payroll) أو 'hr.version' (Odoo 19 القياسي).
        إن لم يتوفر أي منهما نكتفي بإنشاء سجل الموظف وتسجيل ملاحظة دون خطأ.
        """
        self.ensure_one()
        if self.contract_ref:
            return self.contract_ref

        employee = self._create_employee()

        model_name = self._get_contract_model_name()
        if not model_name:
            self.message_post(body=_(
                'تم إنشاء سجل الموظف %s. لم يُعثر على نموذج عقد (Payroll) على هذا '
                'النظام، لذا لم يُنشأ عقد تلقائي. يمكن تثبيت وحدة العقود/الرواتب '
                'لتفعيل الإنشاء التلقائي للعقود.'
            ) % self.employee_name)
            return False

        Contract = self.env[model_name].sudo()
        contract_fields = Contract._fields

        contract_vals = {}
        # اسم العقد: قد يكون الحقل name أو contract_reference حسب الإصدار
        if 'name' in contract_fields:
            contract_vals['name'] = _('عقد - %s') % self.employee_name
        if 'employee_id' in contract_fields:
            contract_vals['employee_id'] = employee.id
        # wage حقل مطلوب في om_hr_payroll؛ نضمن قيمة غير سالبة
        if 'wage' in contract_fields:
            contract_vals['wage'] = self.wage or 0.0
        if 'date_start' in contract_fields:
            contract_vals['date_start'] = (
                self.contract_start_date or fields.Date.context_today(self)
            )
        if 'contract_date_start' in contract_fields:
            contract_vals['contract_date_start'] = (
                self.contract_start_date or fields.Date.context_today(self)
            )
        if 'company_id' in contract_fields:
            contract_vals['company_id'] = self.company_id.id
        if self.job_id and 'job_id' in contract_fields:
            contract_vals['job_id'] = self.job_id.id
        if self.department_id and 'department_id' in contract_fields:
            contract_vals['department_id'] = self.department_id.id
        # ربط المشروع/المنصة بالعقد إن كان الحقل متوفراً.
        # ملاحظة: لا يوجد حقل تحليلي (analytic_distribution/analytic_account_id)
        # على العقد/الإصدار في Odoo Enterprise Payroll (تحقّقنا من ذلك على
        # البيئة الفعلية) - التوزيع التحليلي هناك يُدار على مستوى قواعد
        # الراتب (Salary Rules) نفسها عند الترحيل المحاسبي، وليس حقلاً على
        # العقد. لذا لا نحاول ربطه هنا لتفادي كود ميت يوحي بميزة غير فعّالة.
        if self.project_id and 'project_id' in contract_fields:
            contract_vals['project_id'] = self.project_id.id

        # ساعات العمل (resource_calendar_id) - حقل إجباري في hr.version بـ Odoo 19
        if 'resource_calendar_id' in contract_fields:
            calendar = False
            if self.department_id and 'resource_calendar_id' in self.department_id._fields:
                calendar = self.department_id.resource_calendar_id
            if not calendar:
                calendar = self.company_id.resource_calendar_id \
                    if 'resource_calendar_id' in self.company_id._fields else False
            if not calendar:
                calendar = self.env['resource.calendar'].sudo().search(
                    [('company_id', 'in', [self.company_id.id, False])], limit=1,
                )
            if calendar:
                contract_vals['resource_calendar_id'] = calendar.id

        # مصدر إدخالات العمل (إجباري في hr.version) - نضبطه على جدول العمل
        if 'work_entry_source' in contract_fields:
            we_field = contract_fields['work_entry_source']
            we_sel = we_field.selection
            if callable(we_sel):
                we_sel = we_sel(Contract)
            we_keys = [k for k, _v in (we_sel or [])]
            if 'calendar' in we_keys:
                contract_vals['work_entry_source'] = 'calendar'
            elif we_keys:
                contract_vals['work_entry_source'] = we_keys[0]

        # حالة العقد: 'open' = ساري (موجودة في om_hr_payroll؛ قد لا توجد في hr.version)
        if 'state' in contract_fields:
            state_field = contract_fields['state']
            valid = dict(state_field.selection or []) if hasattr(state_field, 'selection') else {}
            if not valid or 'open' in valid:
                contract_vals['state'] = 'open'
        # الهيكل الراتبي إن وُجد (اختياري)
        if 'struct_id' in contract_fields and 'hr.payroll.structure' in self.env:
            struct = self.env['hr.payroll.structure'].sudo().search([], limit=1)
            if struct:
                contract_vals['struct_id'] = struct.id

        # تعبئة أي حقول إجبارية أخرى لم تُملأ بعد، بقيم افتراضية آمنة،
        # لضمان نجاح إنشاء العقد في أي إصدار/تخصيص (hr.version في Odoo 19 له
        # حقول إجبارية إضافية مثل ساعات العمل ونوع العقد).
        contract_vals = self._fill_required_contract_fields(
            Contract, contract_vals,
        )

        contract = False
        if model_name == 'hr.version':
            # في Odoo 19 يُنشأ للموظف إصدار (version) تلقائياً عند إنشائه.
            # لا يُسمح بإصدارين مفعّلين بنفس تاريخ السريان، لذا نحدّث الإصدار
            # الحالي للموظف بدل إنشاء واحد جديد.
            existing_version = self._get_employee_current_version(employee)
            if existing_version:
                # نكتب فقط القيم التي أدخلها المستخدم فعلاً، ونترك الحقول
                # التي ملأها النظام تلقائياً (ساعات العمل، نوع العقد...) كما هي.
                vf = existing_version._fields
                update_vals = {}
                if 'wage' in vf:
                    update_vals['wage'] = self.wage or 0.0
                if self.job_id and 'job_id' in vf:
                    update_vals['job_id'] = self.job_id.id
                if self.department_id and 'department_id' in vf:
                    update_vals['department_id'] = self.department_id.id
                start = self.contract_start_date or fields.Date.context_today(self)
                if 'contract_date_start' in vf:
                    update_vals['contract_date_start'] = start
                elif 'date_start' in vf:
                    update_vals['date_start'] = start
                if update_vals:
                    existing_version.write(update_vals)
                contract = existing_version
        if not contract:
            contract = Contract.create(contract_vals)

        self.contract_ref = '%s,%s' % (model_name, contract.id)
        self.contract_id_int = contract.id
        self.message_post(
            body=_('تم إنشاء/تحديث العقد %s أوتوماتيكياً وربطه بالموظف %s.') % (
                contract.display_name, self.employee_name,
            ),
        )
        return contract

    def _get_employee_current_version(self, employee):
        """إيجاد الإصدار الحالي (hr.version) للموظف في Odoo 19."""
        emp_fields = employee._fields
        for fname in ('current_version_id', 'version_id'):
            if fname in emp_fields and employee[fname]:
                return employee[fname].sudo()
        # بحث احتياطي مباشر في hr.version
        if 'hr.version' in self.env:
            version = self.env['hr.version'].sudo().search(
                [('employee_id', '=', employee.id)],
                order='date_version desc', limit=1,
            )
            return version
        return False

    def _fill_required_contract_fields(self, Contract, vals):
        """يكتشف الحقول الإجبارية غير المملوءة ويضع لها قيماً افتراضية آمنة.

        يتعامل مع الأنواع الشائعة: many2one (أول سجل متاح)، selection (أول
        خيار)، تواريخ (اليوم)، أرقام (0)، نصوص (شرطة). يتجاهل الحقول المحسوبة
        والمرتبطة وغير المخزّنة.
        """
        self.ensure_one()
        defaults = Contract.default_get(list(Contract._fields.keys()))
        for fname, field in Contract._fields.items():
            if fname in vals:
                continue
            if not getattr(field, 'required', False):
                continue
            # تجاهل الحقول المحسوبة/المرتبطة (تُملأ تلقائياً)
            if field.compute or field.related:
                continue
            # إن كان للحقل قيمة افتراضية من النظام، نتركها
            if defaults.get(fname) not in (None, False):
                continue
            ftype = field.type
            try:
                if ftype == 'many2one':
                    rec = self.env[field.comodel_name].sudo().search([], limit=1)
                    if rec:
                        vals[fname] = rec.id
                elif ftype in ('selection',):
                    sel = field.selection
                    if callable(sel):
                        sel = sel(Contract)
                    if sel:
                        vals[fname] = sel[0][0]
                elif ftype in ('date',):
                    vals[fname] = fields.Date.context_today(self)
                elif ftype in ('datetime',):
                    vals[fname] = fields.Datetime.now()
                elif ftype in ('integer', 'float', 'monetary'):
                    vals[fname] = 0
                elif ftype in ('char', 'text'):
                    vals[fname] = '-'
                elif ftype == 'boolean':
                    vals[fname] = False
            except Exception:
                # في حال تعذّر إيجاد قيمة، نتجاهل ونترك Odoo يتعامل معها
                continue
        return vals

    def action_view_contract(self):
        self.ensure_one()
        self._check_group('recruitment_workflow.group_recruitment_workflow_operations')
        if not self.contract_ref:
            raise UserError(_('لا يوجد عقد مرتبط بهذا الطلب.'))
        return {
            'name': _('العقد'),
            'type': 'ir.actions.act_window',
            'res_model': self.contract_ref._name,
            'res_id': self.contract_ref.id,
            'view_mode': 'form',
        }

    @api.model
    def _selection_contract_model(self):
        """خيارات حقل Reference: نماذج العقود المتوفرة فقط."""
        options = []
        if 'hr.contract' in self.env:
            options.append(('hr.contract', _('عقد عمل')))
        if 'hr.version' in self.env:
            options.append(('hr.version', _('إصدار العقد')))
        return options

    @api.depends('contract_ref')
    def _compute_has_contract(self):
        for rec in self:
            rec.has_contract = bool(rec.contract_ref)

    @api.depends('is_freelancer', 'is_import_request')
    def _compute_request_type(self):
        """ترتيب الأولوية هنا هو نفسه في _skipped_stage_codes() بالضبط:
        المتعاون أولاً - فلو حمل طلبٌ العلَمين (لا يحدث عملياً: علَم
        الاستقدام يُضبط من bank_settlement وحده) لظهر التصنيف مطابقاً
        للمسار الذي يسلكه الطلب فعلاً، لا مخالفاً له."""
        for rec in self:
            if rec.is_freelancer:
                rec.request_type = 'freelancer'
            elif rec.is_import_request:
                rec.request_type = 'import'
            else:
                rec.request_type = 'regular'
