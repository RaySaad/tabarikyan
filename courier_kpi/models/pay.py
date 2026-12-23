# -*- coding: utf-8 -*-
"""خطط الراتب ومستحقات المندوب في كل فترة.

مدير التشغيل يبني الخطة من مكوّناتٍ كلُّها اختيارية - ما لا يُستعمل يبقى
صفراً:

- راتب ثابت: كاملاً دائماً، أو عند بلوغ تارقت الطلبات، أو بنسبة الطلبات
  إلى التارقت، أو بنسبة أيام الحضور.
- يومية بتارقتٍ يومي: يومٌ بلغ فيه المندوب التارقت (في ورديته على منصات
  الوردية) باليومية كاملة، ويومٌ دونه بطلباته × سعر الطلب.
- شرائح سعر الطلب بأرقام الطلبات: جدولٌ عند بلوغ التارقت وجدولٌ دونه،
  وكلٌّ منهما: كل طلبٍ بسعر شريحته، أو كل الطلبات بسعر الشريحة التي بلغها.
- شرط جودة: دون حدٍّ أدنى (التسليم في الوقت 90% مثلاً) يُحسب المندوب
  بمبلغٍ لكل طلبٍ بدل الثابت والشرائح، وتبقى الخصومات.
- خصمٌ لكل طلبٍ ناقص عن التارقت.
- مبلغٌ لكل وحدة من أي عدد: يوم حضور، ساعة، تأخير، شكوى... والسالب خصم.
- مكافأةٌ أو خصمٌ حسب شريحة الأداء.

والخطة لمنصةٍ ومدينة (أو للكل) ولها تاريخ بداية: الراتب يتغيّر من وقتٍ
لآخر بخطةٍ جديدة تبدأ من شهرها، والأشهر السابقة تبقى على خطتها. والفترة
المقفلة لا يُعاد حسابها أصلاً.
"""
from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .daily import SUM_FIELDS
from .indicator import (METRICS, counted_orders, effective, metric_value,
                        norm_city)

# الأعداد التي يُسعَّر كلٌّ منها بمبلغٍ للوحدة.
UNIT_MEASURES = [
    ('orders_delivered', 'Delivered order'),
    ('present_days', 'Attended day'),
    ('worked_hours', 'Attended hour'),
    ('late_count', 'Late arrival'),
    ('late_minutes', 'Late minute'),
    ('early_leave_count', 'Early leave'),
    ('missed_punches', 'Missed check-in/out'),
    ('orders_cancelled', 'Cancelled order'),
    ('late_orders', 'Late order'),
    ('major_delay_orders', 'Major delay order'),
    ('premarked_orders', 'Pre-marked delivery'),
    ('negative_feedback_orders', 'Negative feedback'),
    ('positive_feedback_orders', 'Positive feedback'),
    ('complaint_orders', 'Complaint'),
    ('absent_days', 'Unexcused absent day'),
]
TIER_MODES = [
    ('progressive', 'Each order at the amount of its bracket'),
    ('flat', 'All orders at the amount of the bracket reached'),
]
# مؤشراتٌ نسبتُها أعلى أفضل: تصلح شرطَ جودةٍ بحدٍّ أدنى.
QUALITY_METRICS = [(key, label) for key, label in METRICS
                   if key in ('ontime_rate', 'fast30_rate', 'presence_rate',
                              'hours_rate')]


# هيكل رواتب كيمارت كما أرسله التشغيل (الأمثلة التي أكّدها المستخدم في
# TestKeemartPolicy).
KEEMART_PLAN = {
    'name': 'Keemart - هيكل رواتب المناديب',
    'company_id': False,
    'orders_target': 650,
    'fixed_amount': 2300,
    'fixed_rule': 'target',
    'tier_mode': 'progressive',
    'tier_ids': [(0, 0, {'when': 'reached', 'from_order': n, 'amount': a})
                 for n, a in ((651, 4.0), (701, 4.5), (801, 5.0))],
    'missed_tier_mode': 'flat',
    'missed_tier_ids': [(0, 0, {'when': 'missed', 'from_order': n,
                                'amount': a})
                        for n, a in ((1, 1.0), (501, 2.0), (551, 2.5),
                                     (601, 3.0))],
    'quality_metric': 'ontime_rate',
    'quality_min': 90.0,
    'quality_amount': 1.5,
    'unit_ids': [(0, 0, {'measure': 'late_count', 'amount': -100.0}),
                 (0, 0, {'measure': 'absent_days', 'amount': -300.0})],
    'note': 'مع التارقت (650 طلباً = 25 يومياً × 26 يوماً): 2,300 '
            '(أساسي 500 + بدل ساعات وحافز 1,800)، ثم كل طلبٍ بسعر '
            'شريحته: 651-700 بـ4، 701-800 بـ4.5، 801 فأكثر بـ5.\n'
            'دون التارقت (نموذج 2): كل الطلبات بسعر الشريحة التي بلغها: '
            'حتى 500 بـ1، 501-550 بـ2، 551-600 بـ2.5، 601-649 بـ3.\n'
            'التسليم في الوقت دون 90%: 1.50 لكل توصيلة ناجحة، وتبقى '
            'الخصومات.\n'
            'خصم 100 لكل تأخير، و300 لكل يوم غيابٍ بلا إذن (يُعفي '
            'المشرف المأذون من الأداء اليومي).',
}


def tier_amount(count, tiers, mode):
    """مبلغ `count` طلباً على الشرائح [(من الطلب رقم، السعر)] مرتّبةً.

    progressive: كل طلبٍ بسعر شريحته (كضريبة الدخل). flat: كل الطلبات
    بسعر أعلى شريحةٍ بلغها العدد. ما قبل أول شريحةٍ بلا مبلغ.
    """
    if count <= 0 or not tiers:
        return 0.0
    if mode == 'flat':
        rate = 0.0
        for start, price in tiers:
            if count >= start:
                rate = price
        return count * rate
    total = 0.0
    for i, (start, price) in enumerate(tiers):
        end = tiers[i + 1][0] - 1 if i + 1 < len(tiers) else count
        n = min(count, end) - start + 1
        if n > 0:
            total += n * price
    return total


class CourierKpiPayPlan(models.Model):
    _name = 'courier.kpi.pay.plan'
    _inherit = ['courier.kpi.recompute.mixin']
    _description = 'Courier Pay Plan'
    _order = 'date_from desc, id desc'

    name = fields.Char(string='Plan', required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Company', index=True,
        help='Empty: all companies.')
    currency_id = fields.Many2one(
        'res.currency', compute='_compute_currency_id')
    platform_id = fields.Many2one(
        'courier.kpi.platform', string='Platform', ondelete='restrict',
        help='Empty: all platforms.')
    city = fields.Char(
        string='City',
        help='As the platform writes it, e.g. Riyadh. Empty: all cities.')
    date_from = fields.Date(
        string='Effective From', required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
        help='Periods starting on or after this date use this plan, until '
             'a newer plan for the same platform and city starts. Earlier '
             'periods keep their own plan.')
    date_to = fields.Date(
        string='Until', help='Empty: until a newer plan replaces it.')

    orders_target = fields.Integer(
        string='Monthly Orders Target',
        help='Delivered orders expected in the period. Zero: no target.')
    fixed_amount = fields.Monetary(string='Fixed Salary')
    fixed_rule = fields.Selection(
        [('always', 'Always in full'),
         ('target', 'Only when the orders target is reached'),
         ('orders', 'In proportion to orders ÷ target'),
         ('days', 'In proportion to attended ÷ scheduled days')],
        string='Fixed Salary Is Paid', required=True, default='always')
    shortfall_amount = fields.Monetary(
        string='Deduction per Missing Order',
        help='Deducted for every order below the target.')
    tier_mode = fields.Selection(
        TIER_MODES, string='Bracket Pricing', required=True,
        default='progressive')
    tier_ids = fields.One2many(
        'courier.kpi.pay.tier', 'plan_id', string='Order Brackets',
        domain=[('when', '=', 'reached')], context={'default_when': 'reached'},
        copy=True,
        help='Used when the orders target is reached, or always if the plan '
             'has no target.')
    missed_tier_mode = fields.Selection(
        TIER_MODES, string='Bracket Pricing Below Target', required=True,
        default='flat')
    missed_tier_ids = fields.One2many(
        'courier.kpi.pay.tier', 'plan_id',
        string='Order Brackets Below Target',
        domain=[('when', '=', 'missed')], context={'default_when': 'missed'},
        copy=True,
        help='Used instead of the order brackets when the orders target is '
             'missed. Empty: the order brackets apply in both cases.')
    # يومياً: من بلغ التارقت في يومه (في ورديته على منصات الوردية) أخذ
    # يوميته كاملة، ومن قصّر عنه حُسب يومُه بالطلب.
    daily_target = fields.Integer(
        string='Daily Orders Target',
        help='Orders in a day - in the shift, on platforms counted by shift - '
             'that earn the full daily wage. Zero: no daily pay.')
    daily_amount = fields.Monetary(
        string='Daily Wage on Target',
        help='Paid for every day the courier reaches the daily target.')
    daily_order_amount = fields.Monetary(
        string='Amount per Order Below the Daily Target',
        help='A day below the daily target is paid per order instead of the '
             'daily wage.')
    quality_metric = fields.Selection(
        QUALITY_METRICS, string='Quality Condition',
        help='If the courier falls below the minimum, his fixed salary, '
             'daily pay and order brackets are replaced by an amount per '
             'delivered order. Amounts per unit and band amounts still '
             'apply.')
    quality_min = fields.Float(string='Minimum %')
    quality_amount = fields.Monetary(
        string='Amount per Order Below the Minimum')
    unit_ids = fields.One2many(
        'courier.kpi.pay.unit', 'plan_id', string='Amounts per Unit',
        copy=True)
    band_ids = fields.One2many(
        'courier.kpi.pay.band', 'plan_id', string='Performance Band Amounts',
        copy=True)
    note = fields.Text(string='Notes')

    _fixed_positive = models.Constraint(
        'CHECK(fixed_amount >= 0)', 'The fixed salary cannot be negative.')
    _shortfall_positive = models.Constraint(
        'CHECK(shortfall_amount >= 0)',
        'Write the deduction per missing order as a positive amount.')
    _target_positive = models.Constraint(
        'CHECK(orders_target >= 0)', 'The orders target cannot be negative.')
    _daily_positive = models.Constraint(
        'CHECK(daily_target >= 0 AND daily_amount >= 0 '
        'AND daily_order_amount >= 0)',
        'The daily target and its amounts cannot be negative.')

    @api.depends('company_id')
    def _compute_currency_id(self):
        for plan in self:
            plan.currency_id = (plan.company_id
                                or self.env.company).currency_id

    @api.constrains('date_from', 'date_to', 'orders_target', 'fixed_rule',
                    'missed_tier_ids', 'platform_id', 'city', 'company_id',
                    'active', 'daily_target', 'daily_amount',
                    'daily_order_amount')
    def _check_plan(self):
        for plan in self:
            if plan.date_to and plan.date_to < plan.date_from:
                raise ValidationError(
                    _('The plan cannot end before it starts.'))
            if not plan.daily_target and (plan.daily_amount
                                          or plan.daily_order_amount):
                raise ValidationError(_(
                    'Plan %s has a daily wage: set the daily orders target.',
                    plan.name))
            if not plan.orders_target and (
                    plan.fixed_rule in ('target', 'orders')
                    or plan.missed_tier_ids):
                raise ValidationError(_(
                    'Plan %s counts against the orders target: set the '
                    'monthly orders target.', plan.name))
            if not plan.active:
                continue
            twins = self.search([
                ('id', '!=', plan.id),
                ('platform_id', '=', plan.platform_id.id),
                ('date_from', '=', plan.date_from),
            ]).filtered(lambda p: norm_city(p.city) == norm_city(plan.city)
                        and (not p.company_id or not plan.company_id
                             or p.company_id == plan.company_id))
            if twins:
                raise ValidationError(_(
                    'Plans %(a)s and %(b)s start on the same day for the '
                    'same platform and city: it is not clear which one '
                    'applies.', a=plan.name, b=twins[0].name))

    def action_new_version(self):
        """نسخةٌ تبدأ أول الشهر القادم: يُعدَّل فيها ما تغيّر وحده."""
        self.ensure_one()
        start = fields.Date.context_today(self).replace(day=1) \
            + relativedelta(months=1)
        if start <= self.date_from:
            start = self.date_from + relativedelta(months=1)
        plan = self.copy({'date_from': start, 'date_to': False,
                          'name': self.name})
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': plan.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def _pay(self, agg, band=None, days=()):
        """المستحقات من مجاميع الفترة: {المكوّن: المبلغ} والتفصيل نصّاً.
        days: طلبات كل يومٍ من أيام الفترة، لليومية."""
        self.ensure_one()
        get = lambda key: agg.get(key) or 0.0
        # الخطة تُسعّر الطلبات التي يُقاس بها المندوب (بالوردية في Keeta)؛
        # ونسب الجودة تبقى على مسلَّم لوحة التوصيل.
        orders = int(counted_orders(agg))
        target = self.orders_target
        reached = not target or orders >= target
        lines = []

        fixed = self.fixed_amount
        if fixed and self.fixed_rule == 'target':
            fixed = fixed if reached else 0.0
        elif fixed and self.fixed_rule == 'orders':
            fixed = fixed * min(1.0, orders / target)
        elif fixed and self.fixed_rule == 'days' and get('required_days'):
            fixed = fixed * min(1.0, get('present_days')
                                / get('required_days'))
        if self.fixed_amount:
            lines.append(_('Fixed salary: %s', self._money(fixed)))

        # اليومية يوماً بيوم: يومٌ بلغ التارقت باليومية كاملة، ويومٌ دونه
        # بطلباته × سعر الطلب.
        daily, days_hit = 0.0, 0
        if self.daily_target:
            below_days, below_orders = 0, 0
            for count in days:
                if count >= self.daily_target:
                    days_hit += 1
                elif count:
                    below_days += 1
                    below_orders += count
            on_target = days_hit * self.daily_amount
            below = below_orders * self.daily_order_amount
            daily = on_target + below
            lines.append(_(
                'Days on the daily target of %(t)s: %(n)s × %(rate)s = '
                '%(amount)s', t=self.daily_target, n=days_hit,
                rate=self._money(self.daily_amount),
                amount=self._money(on_target)))
            if below_days:
                lines.append(_(
                    'Days below the daily target: %(d)s, %(n)s orders × '
                    '%(rate)s = %(amount)s', d=below_days, n=below_orders,
                    rate=self._money(self.daily_order_amount),
                    amount=self._money(below)))

        # الشرائح بأرقام الطلبات نفسها (651، 701...): ما قبل أول شريحةٍ بلا
        # مبلغ. وجدول «دون التارقت» يحلّ محلّ الأول إن وُجد وفات التارقت.
        brackets, mode = self.tier_ids, self.tier_mode
        if not reached and self.missed_tier_ids:
            brackets, mode = self.missed_tier_ids, self.missed_tier_mode
        tiers = [(t.from_order, t.amount)
                 for t in brackets.sorted('from_order')]
        orders_amount = tier_amount(orders, tiers, mode)
        if tiers:
            lines.append(_('Orders: %(n)s → %(amount)s', n=orders,
                           amount=self._money(orders_amount)))

        shortfall = 0.0
        if target and self.shortfall_amount and orders < target:
            shortfall = -(target - orders) * self.shortfall_amount
            lines.append(_('Missing orders: %(n)s × %(rate)s = %(amount)s',
                           n=target - orders,
                           rate=self._money(self.shortfall_amount),
                           amount=self._money(shortfall)))

        # شرط الجودة: دون الحد يُستبدل الثابت والشرائح بمبلغٍ لكل طلب،
        # وتبقى الخصومات بعده. بلا بياناتٍ للمؤشر لا يُطبَّق - ويُذكر.
        quality_value, quality_failed = None, False
        if self.quality_metric:
            label = dict(self._fields['quality_metric']._description_selection(
                self.env)).get(self.quality_metric)
            quality_value = metric_value(self.quality_metric, agg)
            if quality_value is None:
                lines.append(_('%s: no data, the condition was not applied.',
                               label))
            elif quality_value < self.quality_min:
                quality_failed = True
                fixed, shortfall, daily = 0.0, 0.0, 0.0
                orders_amount = orders * self.quality_amount
                lines = [_('%(what)s %(value)s below %(min)s: %(n)s × '
                           '%(rate)s = %(amount)s', what=label,
                           value=round(quality_value, 1),
                           min=round(self.quality_min, 1), n=orders,
                           rate=self._money(self.quality_amount),
                           amount=self._money(orders_amount))]

        units = 0.0
        labels = dict(self.env['courier.kpi.pay.unit']._fields['measure']
                      ._description_selection(self.env))
        for unit in self.unit_ids:
            by_orders = unit.measure == 'orders_delivered'
            count = orders if by_orders else get(unit.measure)
            if not count:
                continue
            amount = count * unit.amount
            units += amount
            lines.append(_('%(what)s: %(n)s × %(rate)s = %(amount)s',
                           what=labels.get(unit.measure, unit.measure),
                           n=round(count, 2), rate=self._money(unit.amount),
                           amount=self._money(amount)))

        band_amount = 0.0
        if band:
            line = self.band_ids.filtered(lambda b: b.band_id == band)[:1]
            band_amount = line.amount
            if line:
                lines.append(_('%(band)s band: %(amount)s', band=band.name,
                               amount=self._money(band_amount)))

        return {
            'fixed_amount': fixed,
            'daily_amount': daily,
            'days_on_target': days_hit,
            'orders_amount': orders_amount,
            'shortfall_amount': shortfall,
            'unit_amount': units,
            'band_amount': band_amount,
            'quality_value': quality_value or 0.0,
            'quality_failed': quality_failed,
            'total': fixed + daily + orders_amount + shortfall + units
            + band_amount,
            'details': '\n'.join(lines),
        }

    def _money(self, amount):
        return '{:,.2f}'.format(amount)

    @api.model
    def _ensure_keemart_plan(self):
        """خطة «هيكل رواتب المناديب - كيمارت» كما أرسلها التشغيل: تُنشأ إن
        لم تكن، وتُفعَّل إن كانت مؤرشفةً ولا خطةَ فعّالة تتعارض معها.
        لكل الشركات، وعلى منصة Keeta التي عليها حسابات المناديب."""
        Plan = self.sudo().with_context(active_test=False,
                                        kpi_no_recompute=True)
        plan = self.env.ref('courier_kpi.pay_plan_keemart',
                            raise_if_not_found=False)
        platform = plan.platform_id if plan else self._keemart_platform()
        if not platform:
            return Plan
        start = plan.date_from if plan else \
            fields.Date.context_today(self).replace(day=1)
        clash = Plan.search([
            ('active', '=', True), ('platform_id', '=', platform.id),
            ('date_from', '=', start),
        ]).filtered(lambda p: p != plan and not (p.city or '').strip())
        if plan:
            if not plan.active and not clash:
                plan.with_context(kpi_no_recompute=True).active = True
            return plan
        plan = Plan.create(dict(KEEMART_PLAN, platform_id=platform.id,
                                date_from=start, active=not clash))
        # مرجعٌ بقي بعد حذف الخطة يمنع إعادة إنشائه.
        self.env['ir.model.data'].sudo().search([
            ('module', '=', 'courier_kpi'),
            ('name', '=', 'pay_plan_keemart')]).unlink()
        self.env['ir.model.data'].sudo().create({
            'module': 'courier_kpi', 'name': 'pay_plan_keemart',
            'model': plan._name, 'res_id': plan.id, 'noupdate': True,
        })
        return plan

    @api.model
    def _keemart_platform(self):
        """منصة Keeta التي عليها أكثر حسابات المناديب، وإلا منصة Keeta
        الأصلية في الموديول."""
        counts = self.env['courier.kpi.account'].sudo()._read_group(
            [('platform_id.adapter', '=', 'keeta')], ['platform_id'],
            ['__count'])
        if counts:
            return max(counts, key=lambda r: r[1])[0]
        return self.env.ref('courier_kpi.platform_keeta',
                            raise_if_not_found=False) \
            or self.env['courier.kpi.platform'].sudo().search(
                [('adapter', '=', 'keeta')], limit=1)

    @api.model
    def _for(self, company, day, platform_id, city, plans=None):
        plans = plans if plans is not None else self.search(
            self._company_domain(company))
        return effective(plans, day, platform_id, city) or self.browse()

    @api.model
    def _company_domain(self, company):
        return ['|', ('company_id', '=', False),
                ('company_id', '=', company.id)]

    @api.model
    def _why_none(self, company, day, platform, city):
        """لماذا لا تسري خطةٌ على هذا الحساب: سببٌ لكل خطة، حتى لا يبقى
        «لا توجد خطة» لغزاً حين تكون الخطة أمام المستخدم."""
        reasons = []
        for plan in self.with_context(active_test=False).search([]):
            if not plan.active:
                why = _('archived')
            elif plan.company_id and plan.company_id != company:
                why = _('company %s', plan.company_id.name)
            elif plan.platform_id and plan.platform_id != platform:
                why = _('platform %s', plan.platform_id.name)
            elif norm_city(plan.city) and \
                    norm_city(plan.city) != norm_city(city):
                why = _('city %s', plan.city)
            elif plan.date_from > day:
                why = _('starts %s', plan.date_from)
            elif plan.date_to and plan.date_to < day:
                why = _('ended %s', plan.date_to)
            else:
                continue
            reasons.append('%s: %s' % (plan.name, why))
        message = _('No pay plan covers %(platform)s in %(city)s for '
                    '%(company)s on %(day)s.', platform=platform.name or '-',
                    city=city or '-', company=company.name, day=day)
        if reasons:
            message = '\n'.join([message, _('Plans not applied:')] + reasons)
        return message


class CourierKpiPayTier(models.Model):
    _name = 'courier.kpi.pay.tier'
    _description = 'Pay Plan Order Bracket'
    _order = 'from_order, id'

    plan_id = fields.Many2one(
        'courier.kpi.pay.plan', required=True, ondelete='cascade',
        index=True)
    currency_id = fields.Many2one(related='plan_id.currency_id')
    when = fields.Selection(
        [('reached', 'Target reached'), ('missed', 'Target missed')],
        string='Applies When', required=True, default='reached')
    from_order = fields.Integer(
        string='From Order', required=True, default=1,
        help='The bracket runs from this order up to the one before the '
             'next bracket.')
    amount = fields.Monetary(string='Amount per Order', required=True)

    _from_positive = models.Constraint(
        'CHECK(from_order >= 1)', 'A bracket starts from order 1 or later.')
    _from_uniq = models.Constraint(
        'unique(plan_id, "when", from_order)',
        'Two brackets of the plan start from the same order.')


class CourierKpiPayUnit(models.Model):
    _name = 'courier.kpi.pay.unit'
    _description = 'Pay Plan Amount per Unit'
    _order = 'id'

    plan_id = fields.Many2one(
        'courier.kpi.pay.plan', required=True, ondelete='cascade',
        index=True)
    currency_id = fields.Many2one(related='plan_id.currency_id')
    measure = fields.Selection(UNIT_MEASURES, string='For Each',
                               required=True)
    amount = fields.Monetary(
        string='Amount', required=True,
        help='Positive adds to the pay; negative is a deduction.')

    _measure_uniq = models.Constraint(
        'unique(plan_id, measure)', 'This item is already priced in the plan.')


class CourierKpiPayBand(models.Model):
    _name = 'courier.kpi.pay.band'
    _description = 'Pay Plan Band Amount'
    _order = 'id'

    plan_id = fields.Many2one(
        'courier.kpi.pay.plan', required=True, ondelete='cascade',
        index=True)
    currency_id = fields.Many2one(related='plan_id.currency_id')
    band_id = fields.Many2one('courier.kpi.band', string='Band',
                              required=True, ondelete='cascade')
    amount = fields.Monetary(
        string='Amount', required=True,
        help='Positive is a bonus; negative is a deduction.')

    _band_uniq = models.Constraint(
        'unique(plan_id, band_id)', 'This band already has an amount.')


class CourierKpiPay(models.Model):
    """مستحقات حساب مندوبٍ في فترة. مكافأة الشريحة مرةً واحدة للموظف:
    على حسابه الأكثر طلباتٍ في الفترة."""
    _name = 'courier.kpi.pay'
    _description = 'Courier Pay'
    _order = 'period_id desc, employee_id, id'

    period_id = fields.Many2one(
        'courier.kpi.period', string='Period', required=True,
        ondelete='cascade', index=True)
    scorecard_id = fields.Many2one(
        'courier.kpi.scorecard', string='Scorecard', required=True,
        ondelete='cascade', index=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True,
        ondelete='cascade')
    account_id = fields.Many2one(
        'courier.kpi.account', string='Courier Account', ondelete='set null')
    platform_id = fields.Many2one('courier.kpi.platform', string='Platform')
    city = fields.Char(string='City')
    company_id = fields.Many2one(
        related='period_id.company_id', store=True, string='Company')
    currency_id = fields.Many2one(related='company_id.currency_id')
    plan_id = fields.Many2one(
        'courier.kpi.pay.plan', string='Pay Plan', ondelete='set null')
    orders_delivered = fields.Integer(string='Delivered Orders')
    present_days = fields.Float(string='Attended Days')
    orders_target = fields.Integer(string='Orders Target')
    fixed_amount = fields.Monetary(string='Fixed Salary')
    daily_amount = fields.Monetary(string='Daily Pay')
    days_on_target = fields.Integer(string='Days on Daily Target')
    orders_amount = fields.Monetary(string='Orders Amount')
    shortfall_amount = fields.Monetary(string='Missing Orders Deduction')
    unit_amount = fields.Monetary(string='Other Items')
    band_id = fields.Many2one('courier.kpi.band', string='Band')
    band_amount = fields.Monetary(string='Band Amount')
    quality_value = fields.Float(string='Quality %', digits=(16, 1))
    quality_failed = fields.Boolean(string='Below Quality Minimum')
    total = fields.Monetary(string='Total')
    details = fields.Text(string='Calculation')

    @api.model
    def _build(self, period, cards, Daily, main):
        """سطور المستحقات لبطاقات الفترة من أيامها، حساباً حساباً.
        main: {id الموظف: حسابه الرئيسي} - عليه وحده مبلغ الشريحة."""
        Plan = self.env['courier.kpi.pay.plan'].sudo()
        plans = Plan.search(Plan._company_domain(period.company_id))
        by_employee = {card.employee_id.id: card for card in cards}
        domain = [('company_id', '=', period.company_id.id),
                  ('date', '>=', period.date_from),
                  ('date', '<=', period.date_to),
                  ('employee_id', 'in', list(by_employee))]
        rows = Daily._read_group(domain, ['employee_id', 'account_id'],
                                 ['%s:sum' % f for f in SUM_FIELDS])
        # طلبات كل حسابٍ يوماً بيوم، لليومية. اليوم يوم بداية الوردية.
        per_day = defaultdict(list)
        for account, _day, orders in Daily._read_group(
                domain, ['account_id', 'date:day'], ['kpi_orders:sum']):
            per_day[account.id].append(orders)
        vals_list = []
        for employee, account, *sums in rows:
            agg = dict(zip(SUM_FIELDS, sums))
            card = by_employee[employee.id]
            band = card.band_id if main.get(employee.id) == account \
                else self.env['courier.kpi.band']
            plan = Plan._for(period.company_id, period.date_from,
                             account.platform_id.id, account.city, plans)
            vals = {
                'period_id': period.id,
                'scorecard_id': card.id,
                'employee_id': employee.id,
                'account_id': account.id,
                'platform_id': account.platform_id.id,
                'city': account.city,
                'plan_id': plan.id,
                'orders_delivered': int(counted_orders(agg)),
                'present_days': agg['present_days'],
                'orders_target': plan.orders_target,
                'band_id': band.id,
            }
            if plan:
                vals.update(plan._pay(agg, band, per_day[account.id]))
            else:
                vals['details'] = Plan._why_none(
                    period.company_id, period.date_from, account.platform_id,
                    account.city)
            vals_list.append(vals)
        return self.sudo().create(vals_list)
