# -*- coding: utf-8 -*-
import logging
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class FleetRentalContract(models.Model):
    """عقد تأجير مركبة من شركة الأسطول إلى فرع التشغيل.

    يصدر بموافقة الأسطول نفسها على طلب السيارة - خطوة واحدة لا
    دورتا اعتماد: الضغط على "تفويض السيارة" يخصّص المركبة ويُصدر
    العقد سارياً في آنٍ واحد.

    وهو سجل **الاستخدام** لا الملكية: المركبة تبقى في دفاتر شركة
    الأسطول، والعقد يقول أي فرع يستعملها ومن متى إلى متى وبأي أجرة -
    وعليه يُحتسب التحميل الشهري.

    **ويؤجَّر لعميلٍ بالعقد نفسه لا بنموذجٍ ثانٍ.** والمستأجر حقلان
    لا حقلٌ متقلّب: `company_id` للفرع و`partner_id` للعميل، واحدٌ
    منهما لا غير. وبهذا تسري عليه الحُرّاسُ القائمةُ بلا سطرٍ جديد -
    منعُ التقاطع، ومنعُ الأرشفة، وحسابُ "راكدة" - لأنها تقرأ الجدول
    لا نوعَ المستأجر. وتحميلُ الفروع لا يراه: `_generate_rent_lines`
    يبحث بـcompany_id، وعقدُ العميل بلا شركة.

    والفرقُ الوحيد في مآل المال: الفرعُ قيدٌ داخلي (رقمٌ ضريبيٌّ
    واحدٌ للمجموعة)، والعميلُ فاتورةٌ ضريبيةٌ كاملة.
    """
    _name = 'fleet.rental.contract'
    _description = 'عقد تأجير مركبة لفرع'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(
        string='رقم العقد', required=True, copy=False, readonly=True,
        default=lambda self: _('جديد'),
    )
    fleet_company_id = fields.Many2one(
        'res.company', string='المؤجِّر (الأسطول)', required=True, readonly=True,
        default=lambda self: self.env['res.company']._get_fleet_owner_company(),
    )
    # لم يعد إلزامياً: عقدُ العميل بلا شركة - والقيدُ أدناه يُلزم
    # بأحد المستأجرَين لا بالاثنين ولا بلا واحد.
    company_id = fields.Many2one(
        'res.company', string='المستأجر (الفرع)', tracking=True,
    )
    partner_id = fields.Many2one(
        'res.partner', string='المستأجر (عميل)', tracking=True,
        ondelete='restrict', index=True,
        help='عميلٌ من خارج المجموعة. يُفوتَر فاتورةً ضريبيةً كاملة، '
             'ولا يدخل تحميل أجرة الفروع.',
    )
    is_customer_rental = fields.Boolean(
        string='تأجير لعميل', compute='_compute_is_customer_rental',
        store=True, help='للفرز والتصفية - يُشتقّ من وجود المستأجر العميل.',
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='المركبة', required=True, tracking=True,
        ondelete='restrict',
    )
    employee_id = fields.Many2one(
        'hr.employee', string='المندوب', tracking=True, ondelete='restrict',
        help='السائق الذي سُلِّمت له المركبة - للتوثيق وتحديد المسؤولية.',
    )
    recruitment_request_id = fields.Many2one(
        'recruitment.request', string='طلب السيارة', readonly=True, copy=False,
    )
    date_start = fields.Date(
        string='تاريخ التسليم', required=True, tracking=True,
        default=fields.Date.context_today,
    )
    date_end = fields.Date(
        string='تاريخ الإرجاع', tracking=True, copy=False,
        help='يُضبط تلقائياً عند سحب المركبة أو الحادث أو خروج المندوب - '
             'وتتوقف الأجرة من يومه.',
    )
    monthly_rate = fields.Monetary(
        string='الأجرة الشهرية', required=True, tracking=True,
        help='تُقترح من بطاقة المركبة وتبقى قابلة للتعديل قبل الإصدار.',
    )
    # كانت related='company_id.currency_id'، وعقدُ العميل بلا شركة -
    # فكانت تبقى فارغةً فيُعرض المبلغُ بلا عملة. والمؤجِّر هو البديل
    # الصحيح: هو من يقبض.
    currency_id = fields.Many2one(
        'res.currency', string='العملة', compute='_compute_currency_id')
    state = fields.Selection(
        selection=[
            ('active', 'ساري'),
            ('ended', 'منتهٍ'),
            ('cancel', 'ملغى'),
        ],
        string='الحالة', default='active', required=True, tracking=True, copy=False,
    )
    end_reason = fields.Char(string='سبب الإنهاء', readonly=True, copy=False)
    note = fields.Text(string='ملاحظات')

    # ------------------------------------------------------------------
    # العدّاد: ما يُحسم به النزاعُ عند الإرجاع
    # ------------------------------------------------------------------
    # حقلان على العقد لا نموذجٌ مستقل: القراءةُ مرتبطةٌ بهذا العقد
    # بعينه، ولا معنى لها خارجه. وأودو تملك fleet.vehicle.odometer
    # لتاريخ المركبة كلِّه - وهذان طرفا هذه المدة وحدها.
    odometer_out = fields.Float(
        string='عدّاد التسليم (كم)', tracking=True, digits=(12, 0),
        help='قراءةُ العدّاد ساعةَ خروج المركبة. تُكتب في العقد المطبوع '
             'ويوقّع عليها المستأجر.',
    )
    odometer_in = fields.Float(
        string='عدّاد الإرجاع (كم)', tracking=True, digits=(12, 0),
        help='قراءةُ العدّاد ساعةَ عودة المركبة.',
    )
    distance_km = fields.Float(
        string='المسافة المقطوعة (كم)', compute='_compute_distance_km',
        store=True, digits=(12, 0),
    )

    # ------------------------------------------------------------------
    # الفاتورة - للعميل وحده
    # ------------------------------------------------------------------
    move_ids = fields.One2many(
        'account.move', 'fleet_rental_contract_id', string='الفواتير',
        readonly=True)
    move_count = fields.Integer(string='عدد الفواتير',
                                compute='_compute_move_count')
    invoiced_until = fields.Date(
        string='مفوتَرٌ حتى', compute='_compute_invoiced_until', store=True,
        copy=False,
        help='آخرُ يومٍ صدرت عنه فاتورة. الفاتورةُ التالية تبدأ من '
             'اليوم الذي يليه - فلا تُفوتَر مدةٌ مرتين.',
    )

    # ------------------------------------------------------------------
    # المحسوبات
    # ------------------------------------------------------------------
    @api.depends('move_ids.state', 'move_ids.fleet_rental_date_to')
    def _compute_invoiced_until(self):
        """آخرُ يومٍ غطّته فاتورةٌ قائمة - **محسوبٌ لا مكتوب**.

        كان يُكتب كتابةً مستقلّة عند إصدار الفاتورة. والفاتورةُ تُنشأ
        مسودّةً، ولا مانعَ من حذفها - فمن حذفها بقي الشهرُ مختوماً
        "مفوتَراً" ورفضت الدالةُ إصدارَه ثانية: إيرادُ شهرٍ يختفي بلا
        خطأٍ ولا أثر. وحساباً من الفواتير نفسها لا يمكن أن يكذب: حُذفت
        الفاتورةُ أو أُلغيت، رجعت المدةُ قابلةً للفوترة من تلقائها.
        """
        for rec in self:
            dates = rec.move_ids.filtered(
                lambda m: m.state != 'cancel' and m.fleet_rental_date_to
            ).mapped('fleet_rental_date_to')
            rec.invoiced_until = max(dates) if dates else False

    @api.depends('partner_id')
    def _compute_is_customer_rental(self):
        for rec in self:
            rec.is_customer_rental = bool(rec.partner_id)

    @api.depends('company_id', 'fleet_company_id')
    def _compute_currency_id(self):
        for rec in self:
            rec.currency_id = (rec.company_id or rec.fleet_company_id
                               or self.env.company).currency_id

    @api.depends('odometer_out', 'odometer_in')
    def _compute_distance_km(self):
        for rec in self:
            both = rec.odometer_in and rec.odometer_out
            rec.distance_km = (max(0.0, rec.odometer_in - rec.odometer_out)
                               if both else 0.0)

    def _compute_move_count(self):
        for rec in self:
            rec.move_count = len(rec.move_ids)

    # ------------------------------------------------------------------
    # القيود
    # ------------------------------------------------------------------
    # **قيدُ قاعدةِ بياناتٍ لا فحصُ بايثون وحده**: @api.constrains لا
    # يُطلق إلا على الحقول الواردة في vals - وعقدٌ يُنشأ بلا ذكرٍ
    # للمستأجرَين أصلاً كان يمرّ من الفحص صامتاً، وهو أخطرُ الحالات:
    # مركبةٌ تخرج من الأسطول ولا يُحمَّل أحدٌ أجرتها، لا فرعٌ بقيدٍ ولا
    # عميلٌ بفاتورة. والقيدُ هنا لا يُفلت منه إنشاءٌ ولا sudo ولا استيراد.
    _one_tenant = models.Constraint(
        'CHECK ((company_id IS NULL) <> (partner_id IS NULL))',
        'عقد التأجير له مستأجر واحد لا غير: فرعٌ أو عميل - لا الاثنان، '
        'ولا بلا مستأجر.',
    )

    @api.constrains('odometer_out', 'odometer_in')
    def _check_odometer(self):
        """عدّادُ الإرجاع لا يقلّ عن عدّاد التسليم: العدّاد لا يرجع
        إلى الوراء، ورقمٌ أصغرُ خطأُ إدخالٍ يُحتسب عليه نزاعٌ."""
        for rec in self:
            if rec.odometer_out < 0 or rec.odometer_in < 0:
                raise ValidationError(_(
                    'قراءةُ العدّاد في العقد %s سالبة.') % rec.name)
            if (rec.odometer_in and rec.odometer_out
                    and rec.odometer_in < rec.odometer_out):
                raise ValidationError(_(
                    'عدّادُ الإرجاع (%(in)s) أقلُّ من عدّاد التسليم '
                    '(%(out)s) في العقد %(name)s - العدّاد لا يرجع.'
                ) % {'in': rec.odometer_in, 'out': rec.odometer_out,
                     'name': rec.name})

    @api.constrains('vehicle_id', 'company_id', 'fleet_company_id')
    def _check_parties(self):
        """المؤجِّر مالك المركبة، والمستأجر غيره.

        بلا هذا القيد يستطيع من يملك تعديل المركبات نقل ملكيتها إلى
        فرعه ثم "تأجيرها" لنفسه: عقد من الشركة إلى نفسها، وقيد محاسبي
        مدينه ودائنه شركة واحدة، وأجرة لا تصل الأسطول."""
        for rec in self:
            owner = rec.vehicle_id.company_id
            if owner and rec.fleet_company_id and owner != rec.fleet_company_id:
                raise ValidationError(_(
                    'المركبة %(vehicle)s مملوكة لـ%(owner)s لا لشركة '
                    'الأسطول %(fleet)s - لا يصح تأجيرها بهذا العقد.'
                ) % {'vehicle': rec.vehicle_id.display_name,
                     'owner': owner.display_name,
                     'fleet': rec.fleet_company_id.display_name})
            if rec.company_id == rec.fleet_company_id:
                raise ValidationError(_(
                    'المستأجر هو المؤجِّر نفسه (%s) - العقد بلا معنى '
                    'ويولّد قيداً من الشركة إلى نفسها.'
                ) % rec.company_id.display_name)
            # وشريكُ شركةٍ في المجموعة ليس "عميلاً من الخارج": فاتورةٌ
            # ضريبيةٌ إلى شركةٍ تحمل الرقمَ الضريبيَّ نفسه مخالفة،
            # وهذا كلُّ سببِ كون تحميل الفروع قيداً داخلياً.
            if (rec.partner_id
                    and rec.partner_id == rec.fleet_company_id.partner_id):
                raise ValidationError(_(
                    'المستأجر "%s" هو شركة الأسطول نفسها - لا تُفوتَر '
                    'الشركة لنفسها.') % rec.partner_id.display_name)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for rec in self:
            if rec.date_end and rec.date_end < rec.date_start:
                raise ValidationError(_(
                    'تاريخ الإرجاع قبل تاريخ التسليم في العقد %s.') % rec.name)

    @api.constrains('vehicle_id', 'date_start', 'date_end', 'state')
    def _check_no_overlap(self):
        """مركبة واحدة لا تكون لدى فرعين في اليوم نفسه - وإلا حُمِّلت
        أجرتها مرتين.

        والعقدُ بلا تاريخِ إرجاع **مفتوحٌ إلى الأبد**، لا منتهٍ يومَ
        بدئه: معظمُ عقودنا كذلك، فالمندوبُ يبقى بالسيارة بلا موعدِ
        إرجاعٍ معلوم. وكانت النهايةُ الفارغة تُقرأ `date_start`، فلا
        يرى الفحصُ إلا ما بدأ قبل العقد الجديد - ويمرّ عقدان مفتوحان
        على مركبةٍ واحدة إن أُنشئ المتأخّرُ بدايةً أولاً.
        """
        for rec in self.filtered(lambda c: c.state == 'active'):
            domain = [
                ('id', '!=', rec.id),
                ('vehicle_id', '=', rec.vehicle_id.id),
                ('state', '=', 'active'),
                ('date_start', '<=', rec.date_end or date.max),
            ]
            for other in self.sudo().search(domain):
                if not other.date_end or other.date_end > rec.date_start:
                    raise ValidationError(_(
                        'المركبة "%(vehicle)s" مرتبطة بعقد ساري آخر '
                        '(%(contract)s) يتقاطع مع هذه الفترة.'
                    ) % {'vehicle': rec.vehicle_id.display_name,
                         'contract': other.name})

    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        if self.vehicle_id and not self.monthly_rate:
            self.monthly_rate = self.vehicle_id.rental_monthly_rate

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == _('جديد'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'fleet.rental.contract') or _('جديد')
            if not vals.get('fleet_company_id'):
                vals['fleet_company_id'] = self.env['res.company'] \
                    ._get_fleet_owner_company().id
        records = super().create(vals_list)
        records._mark_vehicles_rented_out()
        return records

    # ------------------------------------------------------------------
    # بوّابةُ الإتاحة
    # ------------------------------------------------------------------
    def _mark_vehicles_rented_out(self):
        """المركبةُ المؤجَّرةُ لعميلٍ تخرج من المتاح للتوظيف.

        **وهذه هي الفجوةُ الوحيدةُ التي احتاجت كوداً**: عقدُ الفرع
        تُدير حالتَه طلباتُ التوظيف نفسها ('assigned')، وعقدُ العميل
        لا يمرّ بها - فكانت السيارةُ تبقى 'available' وهي عند مستأجرٍ
        في مدينةٍ أخرى، فتُسنَد لمندوبٍ يذهب ليستلمها فلا يجدها.
        """
        for rec in self.filtered(
                lambda c: c.state == 'active' and c.partner_id
                and c.vehicle_id):
            vehicle = rec.vehicle_id.sudo()
            if vehicle.recruitment_state == 'available':
                vehicle.write({'recruitment_state': 'rented_out'})

    def _release_vehicles(self):
        """وتعود متاحةً عند الإرجاع - إن لم تكن صارت شيئاً آخر.

        والشرطُ مقصود: سيارةٌ رجعت بحادثٍ فضُبطت "تحت الإصلاح" ثم
        أُنهي عقدُها لا تُعاد "متاحة" فتُسنَد لمندوبٍ وهي في الورشة.
        ولا نُعيد إلا ما ختمناه نحن.
        """
        for rec in self.filtered(lambda c: c.partner_id and c.vehicle_id):
            vehicle = rec.vehicle_id.sudo()
            if vehicle.recruitment_state == 'rented_out':
                # والكتابةُ نفسها تُنبّه أقدمَ طلبٍ ينتظر مركبة -
                # محمولةٌ في fleet.vehicle.write، فلا تُستدعى هنا.
                vehicle.write({'recruitment_state': 'available'})

    def unlink(self):
        charged = self.env['fleet.branch.rental.charge.line'].sudo().search([
            ('contract_id', 'in', self.ids),
        ], limit=1)
        if charged:
            raise UserError(_(
                'لا يمكن حذف عقد حُمِّلت أجرته (%s) - ألغِه بدل حذفه.'
            ) % charged.contract_id.name)
        return super().unlink()

    # ------------------------------------------------------------------
    def action_end(self, reason=False, date_end=None):
        """إنهاء العقد: الأجرة تتوقف من هذا التاريخ."""
        date_end = date_end or fields.Date.context_today(self)
        for rec in self:
            if rec.state != 'active':
                continue
            rec.write({
                'date_end': date_end,
                'end_reason': reason or _('إرجاع المركبة'),
                'state': 'ended',
            })
            rec.message_post(body=_('انتهى العقد في %(date)s - %(reason)s')
                             % {'date': date_end, 'reason': rec.end_reason})
            rec._release_vehicles()
        return True

    def action_cancel(self):
        for rec in self:
            charged = self.env['fleet.branch.rental.charge.line'].sudo().search([
                ('contract_id', '=', rec.id),
                ('charge_id.state', '=', 'posted'),
            ], limit=1)
            if charged:
                raise UserError(_(
                    'العقد %(name)s حُمِّلت أجرته في %(charge)s - أنهِه بدل '
                    'إلغائه، أو ألغِ التحميل أولاً.'
                ) % {'name': rec.name, 'charge': charged.charge_id.name})
            # ونظيرُه في جانب العميل: كان غائباً. فاتورةٌ ضريبيةٌ
            # مُرحَّلةٌ ومفسوحةٌ من زاتكا تشير إلى عقدٍ "ملغى" تناقضٌ
            # لا يُشرح لمراجع، والمركبةُ تُحرَّر وهي عند مستأجرٍ دفع.
            invoiced = rec.move_ids.filtered(lambda m: m.state == 'posted')
            if invoiced:
                raise UserError(_(
                    'العقد %(name)s صدرت فاتورتُه %(move)s ورُحِّلت - '
                    'أنهِه بدل إلغائه، أو اعكس الفاتورة أولاً.'
                ) % {'name': rec.name, 'move': invoiced[0].name})
        self.write({'state': 'cancel'})
        self._release_vehicles()

    def action_print(self):
        self.ensure_one()
        return self.env.ref(
            'fleet_branch_rental.action_report_fleet_rental_contract'
        ).report_action(self)

    # ------------------------------------------------------------------
    # الفوترة - للعميل وحده
    # ------------------------------------------------------------------
    @api.model
    def _rental_amount(self, monthly_rate, date_from, date_to_exclusive):
        """(المبلغ، أشهرٌ كاملة، أيامٌ باقية) للمدة [من، إلى).

        **أشهرٌ كاملةٌ بأجرتها، وما بقي بالأيام على ثلاثين.** والقسمةُ
        على ثلاثين للكسر وحده مقصودة: من استأجر شهراً يدفع الأجرة
        الشهرية كما وقّع - لا 31/30 منها في مارس و28/30 في فبراير.
        وتحميلُ الفروع يقسم على أيام الشهر لأنه تحميلٌ شهريٌّ لفترةٍ
        محاسبيةٍ بعينها، وهذا عقدٌ يمتدّ عبر الأشهر - فاختلف الحساب
        لاختلاف السؤال، لا سهواً.

        دالةٌ نقيّة: تُحسب وتُختبر بلا قاعدة بيانات.
        """
        if date_to_exclusive <= date_from:
            return 0.0, 0, 0
        months, cursor = 0, date_from
        while cursor + relativedelta(months=1) <= date_to_exclusive:
            cursor += relativedelta(months=1)
            months += 1
        days = (date_to_exclusive - cursor).days
        amount = monthly_rate * months + (monthly_rate / 30.0) * days
        return amount, months, days

    def _invoice_period(self):
        """(من، إلى شاملاً) المدةُ التي لم تُفوتَر بعد، أو (False, False).

        ويومُ الإرجاع لا يُحتسب - كما في تحميل الفروع تماماً: هو أولُ
        يومٍ عادت فيه المركبة إلى المؤجِّر. ولولا ذلك لتضاعف يومٌ في
        كل عقدٍ يليه.
        """
        self.ensure_one()
        start = (self.invoiced_until + timedelta(days=1)
                 if self.invoiced_until else self.date_start)
        last = (self.date_end - timedelta(days=1) if self.date_end
                else fields.Date.context_today(self))
        if not start or last < start:
            return False, False
        return start, last

    def action_create_invoice(self):
        """فاتورةٌ ضريبيةٌ للمدة التي لم تُفوتَر.

        ولا تمرّ بأمر بيع: زاتكا تتعلّق بـaccount.move لا بأمر البيع،
        فالفسحُ ورمزُ الاستجابة والتسلسل تأتي كما تأتي لأي فاتورة -
        وأمرُ البيع كان سيجلب كتالوجَ منتجاتٍ وقوائمَ أسعارٍ ومسارَ
        عروضٍ لا حاجة إليها، ويضع التأجيرَ في موضعين.
        """
        self.ensure_one()
        # **أولُ سطر.** الدالةُ تُنشئ وتكتب بـsudo، وزرُّ النموذج
        # يُنادى عبر call_kw الذي لا يفحص شيئاً (web/controllers/
        # dataset.py). فبلا هذا السطر يفتح موظفُ أسطولٍ لا يملك إلا
        # القراءةَ عقداً، يضغط الزرّ، فتصدر فاتورةٌ ضريبيةٌ باسم
        # الشركة - و`groups` على الزرّ تُخفيه عن عينه لا عن نداء RPC.
        self.check_access('write')
        start, last = self._invoice_period()
        if not start:
            raise UserError(_(
                'لا مدةَ غيرَ مفوترة في العقد %s - آخرُ ما فُوتر حتى '
                '%s.') % (self.name, self.invoiced_until or '-'))
        move = self._create_rental_invoice(start, last)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
        }

    def _create_rental_invoice(self, start, last):
        """جسدُ الفوترة - يُنادى من الزرّ ومن المجدول معاً.

        والحارسُ ليس هنا بل في الزرّ: المجدولُ يعمل باسم النظام ولا
        معنى لأن يفحص صلاحيةَ نفسه. ووضعُه هنا كان سيُسقط كلَّ فوترةٍ
        تلقائية.
        """
        self.ensure_one()
        if not self.partner_id:
            raise UserError(_(
                'العقد %s لفرعٍ لا لعميل: أجرةُ الفروع قيدٌ داخليٌّ لا '
                'فاتورة - رقمُنا الضريبيُّ واحد. انظر "تحميل أجرة '
                'الفروع".') % self.name)
        if self.state == 'cancel':
            raise UserError(_('العقد %s ملغى.') % self.name)

        product = self.fleet_company_id.sudo()._get_fleet_rental_config(
            'fleet_rental_product_id')
        if not product:
            raise UserError(_(
                'لم يُحدَّد صنفُ خدمةِ التأجير. اضبطه في الإعدادات ← '
                'الإعدادات العامة ← «أجرة الأسطول للفروع» ← «صنف فاتورة '
                'تأجير العملاء». ومنه يُؤخذ حسابُ الإيراد ونسبةُ '
                'الضريبة - فلا نُخمّنهما.'))

        amount, months, days = self._rental_amount(
            self.monthly_rate, start, last + timedelta(days=1))
        if amount <= 0:
            raise UserError(_('أجرةُ العقد %s صفر.') % self.name)

        parts = []
        if months:
            parts.append(_('%s شهراً') % months)
        if days:
            parts.append(_('%s يوماً') % days)
        label = _(
            'أجرة تأجير المركبة %(vehicle)s - %(period)s (من %(start)s '
            'إلى %(end)s)'
        ) % {'vehicle': self.vehicle_id.display_name,
             'period': ' و'.join(parts) or '-',
             'start': start, 'end': last}

        move = self.env['account.move'].sudo().with_company(
            self.fleet_company_id
        ).create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_date': fields.Date.context_today(self),
            'fleet_rental_contract_id': self.id,
            'fleet_rental_date_from': start,
            'fleet_rental_date_to': last,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': label,
                'quantity': 1.0,
                # السعرُ محسوبٌ لا كميةٌ في سعرٍ: سطرٌ واحدٌ بمبلغٍ
                # واحدٍ أوضحُ على المستأجر من "30.4 × يوم".
                'price_unit': amount,
            })],
        })
        # ولا كتابةَ لـinvoiced_until: يُعاد حسابُه من الفاتورة التي
        # أُنشئت للتوّ.
        self.message_post(body=_(
            'صدرت الفاتورة %(move)s عن المدة من %(start)s إلى %(end)s.'
        ) % {'move': move.name or _('مسودة'), 'start': start, 'end': last})
        return move

    def _whole_months_due(self, today=None):
        """(من، إلى) آخرِ شهرٍ **كاملٍ** انقضى ولم يُفوتَر، أو (False, False).

        ولماذا لا نستعمل `_invoice_period` في المجدول: تلك تُفوتر حتى
        اليوم، وهو ما يريده من يضغط الزرّ بيده. أما التلقائيُّ فيجب أن
        يُفوتر **أشهراً كاملةً** وحدَها:

        - عقدٌ بدأ في ١٥ مارس شهرُه من ١٥ إلى ١٥. فلو فُوتر في الأول
          من أبريل لجاءت فاتورتُه الأولى سبعةَ عشرَ يوماً بسعر اليوم،
          ثم شهراً كاملاً - وهو خلافُ ما وقّع عليه.
        - ولو تعطّل الخادمُ ثلاثةَ أيام ثم فُوتر "حتى اليوم" لانزاح
          يومُ الشهر ثلاثةً، ثم ثلاثةً أخرى - فيُفقد التاريخُ بعد سنة.

        فالحدُّ يُحسب من يوم العقد لا من يوم التشغيل: المجدولُ يوميّ،
        والفوترةُ شهريةٌ لكلِّ عقدٍ بتاريخه هو. وتأخُّرُه لا يُزيحه،
        ويُدرك ما فات إن غاب أشهراً.
        """
        self.ensure_one()
        today = today or fields.Date.context_today(self)
        start = (self.invoiced_until + timedelta(days=1)
                 if self.invoiced_until else self.date_start)
        if not start:
            return False, False
        # آخرُ حدٍّ شهريٍّ انقضى تماماً. و`<=` على اليومِ التالي: شهرُ
        # [١٥ مارس، ١٥ أبريل) يغطّي أيامَ ١٥ مارس حتى ١٤ أبريل، فيتمّ
        # يومَ الرابعَ عشرَ لا الخامسَ عشر.
        months = 0
        while start + relativedelta(months=months + 1) <= today + timedelta(days=1):
            months += 1
        if not months:
            return False, False
        last = start + relativedelta(months=months) - timedelta(days=1)
        # ولا نتجاوز يومَ الإرجاع في عقدٍ حُدّد له تاريخ.
        if self.date_end and last >= self.date_end:
            last = self.date_end - timedelta(days=1)
        if last < start:
            return False, False
        return start, last

    @api.model
    def _cron_invoice_customer_rentals(self, today=None):
        """فوترةُ عقود العملاء تلقائياً - مسودّاتٍ لا مُرحَّلة.

        **ولا تُرحَّل:** الترحيلُ يُرسلها إلى زاتكا للفسح، ورقمٌ خاطئٌ
        بعده لا يُحذف بل يُعكَس بإشعارٍ دائن. فتُنشأ مسودّةً تظهر في
        قائمة "فواتير العملاء ← مسودة" حيث ينظر المحاسبُ أصلاً.

        وعقودُ الفروع لا تُمسّ: أجرتُها قيدٌ داخليٌّ له مستندُه.
        """
        # و`today` معاملٌ لا ثابت: يُشغَّل يدوياً للّحاق بما فات،
        # ويُختبَر بلا ترقيعِ ساعةِ النظام.
        today = today or fields.Date.context_today(self)
        contracts = self.sudo().search([
            ('partner_id', '!=', False),
            ('state', 'in', ('active', 'ended')),
        ])
        created = 0
        for contract in contracts:
            if contract.state == 'ended':
                # العقدُ المنتهي يُفوتر ذيلَه كلَّه ولو كان أياماً:
                # الشهرُ الكاملُ لن يأتي، وانتظارُه يعني أجرةً لا
                # تُطالَب بها أبداً.
                start, last = contract._invoice_period()
            else:
                start, last = contract._whole_months_due(today)
            if not start:
                continue
            # حاجزٌ لكلِّ عقد: عقدٌ بلا صنفِ خدمةٍ مضبوطٍ يرفع UserError،
            # وبلا الحاجز يُرجِع الاستثناءُ فواتيرَ العقود السليمة معه -
            # فيُفقد شهرُ أسطولٍ كاملٍ بسبب عقدٍ واحدٍ ناقصِ الإعداد.
            try:
                with self.env.cr.savepoint():
                    contract._create_rental_invoice(start, last)
                created += 1
            except (UserError, ValidationError) as error:
                _logger.warning(
                    'تعذّرت فوترةُ العقد %s تلقائياً (%s إلى %s): %s',
                    contract.name, start, last, error)
        if created:
            _logger.info('الفوترةُ التلقائية: صدرت %d فاتورةَ تأجير.',
                         created)
        return created

    def action_view_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('فواتير العقد %s') % self.name,
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('fleet_rental_contract_id', '=', self.id)],
            'context': {'create': False},
        }

    # ------------------------------------------------------------------
    @api.model
    def _issue_for_assignment(self, vehicle, company, employee=False,
                              request=False, date_start=None):
        """يُصدر عقداً سارياً عند تخصيص مركبة لفرع - تُستدعى من موافقة
        الأسطول على طلب السيارة ومن تنفيذ طلب تغيير المركبة."""
        owner = self.env['res.company']._get_fleet_owner_company()
        if not owner:
            # خروج صامت كان يعني: الفرع يوافق على طلب السيارة ولا
            # يُصدَر عقد ولا تُحمَّل أجرة ولا يعرف أحد السبب.
            _logger.warning(
                'لم يُصدَر عقد تأجير للمركبة %s: لم تُحدَّد شركة الأسطول '
                '(is_fleet_owner) على أي شركة.',
                vehicle.display_name if vehicle else '-')
            return self.browse()
        if not vehicle or not company or company == owner:
            return self.browse()
        date_start = date_start or fields.Date.context_today(self)
        existing = self.sudo().search([
            ('vehicle_id', '=', vehicle.id),
            ('company_id', '=', company.id),
            ('state', '=', 'active'),
        ], limit=1)
        if existing:
            return existing
        # **ولا يُنهى عقدُ عميلٍ صامتاً**: "السيارة انتقلت فعلاً"
        # صحيحةٌ بين فرعين - كلاهما داخل المجموعة والسيارةُ انتقلت
        # حقاً. وهي باطلةٌ مع مستأجرٍ دفع شهراً مقدَّماً: السيارةُ في
        # يده، وإنهاءُ عقده هنا يقطع فاتورتَه ويُسلّم مركبتَه لمندوب.
        # والبوّابةُ تمنع هذا أصلاً (rented_out ليست available)، وهذا
        # حارسٌ ثانٍ لمن يستدعي الدالة مباشرةً بـsudo.
        out = self.sudo().search([
            ('vehicle_id', '=', vehicle.id), ('state', '=', 'active'),
            ('partner_id', '!=', False),
        ], limit=1)
        if out:
            raise UserError(_(
                'المركبة %(vehicle)s مؤجَّرةٌ للعميل %(partner)s بالعقد '
                '%(contract)s. أنهِ عقده أولاً - ولا تُسحب منه مركبةٌ '
                'دفع أجرتها.'
            ) % {'vehicle': vehicle.display_name,
                 'partner': out.partner_id.display_name,
                 'contract': out.name})
        # عقد سارٍ لمركبة عند فرع آخر يُنهى أولاً: السيارة انتقلت فعلاً.
        self.sudo().search([
            ('vehicle_id', '=', vehicle.id), ('state', '=', 'active'),
        ]).action_end(_('تسليم المركبة لفرع آخر'), date_start)
        return self.sudo().create({
            'company_id': company.id,
            'vehicle_id': vehicle.id,
            'employee_id': employee and employee.id or False,
            'recruitment_request_id': request and request.id or False,
            'date_start': date_start,
            'monthly_rate': vehicle.rental_monthly_rate,
        })

    @api.model
    def _end_for_vehicle(self, vehicle, reason=False, date_end=None):
        contracts = self.sudo().search([
            ('vehicle_id', '=', vehicle.id), ('state', '=', 'active')])
        return contracts.action_end(reason, date_end)
