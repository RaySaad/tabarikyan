# -*- coding: utf-8 -*-
"""تعريف المؤشرات وطريقة الدرجة - من الإعدادات لا من الكود.

الدرجة = مجموع (الوزن × نسبة التحقيق) ÷ مجموع الأوزان × 100.
ونسبة التحقيق = الفعلي ÷ الهدف، أو الهدف ÷ الفعلي لما الأقلُّ فيه أفضل
(التأخير)، مسقوفةً بحدٍّ (120% افتراضاً) حتى لا يُغطّي تفوّقٌ في مؤشرٍ
واحد تقصيراً في البقية.

والدالة نفسها تحسب بطاقة الشهر وأرقام اللوحة لأي مدى تاريخ: لا
حسابان يختلفان.

والهدف يتغيّر مع الوقت ويختلف بين المنصات والمدن: الهدف الافتراضي على
المؤشر، وكل تغييرٍ سطرٌ له تاريخ بداية ونطاق (courier.kpi.target). فتغييرُ
هدف الشهر القادم لا يمسّ أرقام الشهر الماضي.
"""
from collections import defaultdict
from datetime import date

from odoo import api, fields, models

METRICS = [
    ('orders_total', 'Delivered orders'),
    ('orders_per_day', 'Orders per attended day'),
    ('presence_rate', 'Attended days %'),
    ('hours_rate', 'Attended hours %'),
    ('late_rate', 'Late arrivals per 100 attended days'),
    ('missed_punch_rate', 'Missed punches per 100 attended days'),
    ('ontime_rate', 'On-time delivery %'),
    ('major_delay_rate', 'Major delays per 100 orders'),
    ('negative_feedback_rate', 'Negative feedback per 100 orders'),
    ('premark_rate', 'Pre-marked deliveries per 100 orders'),
    ('fast30_rate', 'Delivered within 30 min %'),
    ('avg_delivery_minutes', 'Average delivery minutes'),
]
LOWER_IS_BETTER = {'late_rate', 'missed_punch_rate', 'major_delay_rate',
                   'negative_feedback_rate', 'premark_rate',
                   'avg_delivery_minutes'}


# من يكتب «كل المدن» في حقل المدينة يقصد تركه فارغاً - وقد حدث: خطةٌ
# بمدينة «كل المدن» لم تسرِ على أحد.
ALL_CITIES = {'كل المدن', 'جميع المدن', 'الكل', 'الجميع', 'كل', 'all',
              'all cities', 'any', '*', '-'}


def norm_city(city):
    """«  riyadh » و«Riyadh» مدينةٌ واحدة: المسافات والحالة لا تُفرّق.
    و«كل المدن» وأخواتها فراغٌ: تسري على كل المدن."""
    city = ' '.join((city or '').split()).lower()
    return '' if city in ALL_CITIES else city


def effective(records, day, platform_id, city):
    """السجل الساري يوم `day` لمندوبٍ على تلك المنصة في تلك المدينة.

    الأخصّ نطاقاً أولاً - المنصة والمدينة، ثم المنصة، ثم المدينة، ثم
    الكل - ثم الأحدث بدايةً. فهدفٌ خاصٌّ بـKeeta الرياض لا يلغيه تغييرٌ
    عامٌّ أحدث منه؛ من أراد ذلك غيّر السطر الخاص.
    """
    city = norm_city(city)
    best, best_key = None, None
    for rec in records:
        if rec.platform_id and rec.platform_id.id != platform_id:
            continue
        rec_city = norm_city(rec.city)
        if rec_city and rec_city != city:
            continue
        start = rec.date_from or date.min
        if start > day:
            continue
        if 'date_to' in rec._fields and rec.date_to and rec.date_to < day:
            continue
        key = (bool(rec.platform_id), bool(rec_city), start, rec.id)
        if best_key is None or key > best_key:
            best, best_key = rec, key
    return best


def _ratio(numerator, denominator, factor=1.0):
    if not denominator:
        return None
    return numerator / denominator * factor


def counted_orders(agg):
    """الطلبات التي يُقاس بها المندوب: بالوردية أو بالتقويم كما في منصته
    (kpi_orders). مجاميعُ بلا هذا الحقل - مبنيةٌ باليد - طلباتُها المسلَّمة."""
    if 'kpi_orders' in agg:
        return agg.get('kpi_orders') or 0
    return agg.get('orders_delivered') or 0


def metric_value(metric, agg):
    """قيمة المؤشر من مجاميع السطر اليومي، أو None إن لم يكن له مقام."""
    get = lambda key: agg.get(key) or 0.0
    if metric == 'orders_total':
        return counted_orders(agg)
    if metric == 'orders_per_day':
        # أيام الحضور إن وُجدت، وإلا أيام النشاط: منصةٌ بلا حضور لا تُحرم
        # من مؤشر الإنتاجية.
        return _ratio(counted_orders(agg),
                      get('present_days') or get('active_days'))
    if metric == 'presence_rate':
        return _ratio(get('present_days'), get('required_days'), 100)
    if metric == 'hours_rate':
        return _ratio(get('worked_hours'), get('required_hours'), 100)
    if metric == 'late_rate':
        return _ratio(get('late_count'), get('present_days'), 100)
    if metric == 'missed_punch_rate':
        return _ratio(get('missed_punches'), get('present_days'), 100)
    # مؤشرات التوصيل: على الطلبات المسندة أو المسلّمة كما تحسبها المنصة
    # (نسبة الوقت = غير المتأخر ÷ المسند).
    if metric == 'ontime_rate':
        pushed = get('orders_pushed')
        return _ratio(pushed - get('late_orders'), pushed, 100)
    if metric == 'major_delay_rate':
        return _ratio(get('major_delay_orders'), get('orders_pushed'), 100)
    if metric == 'negative_feedback_rate':
        return _ratio(get('negative_feedback_orders'),
                      get('orders_delivered') if get('orders_pushed') else 0,
                      100)
    if metric == 'premark_rate':
        return _ratio(get('premarked_orders'),
                      get('orders_delivered') if get('orders_pushed') else 0,
                      100)
    if metric == 'fast30_rate':
        return _ratio(get('orders_30min'),
                      get('orders_delivered') if get('orders_pushed') else 0,
                      100)
    if metric == 'avg_delivery_minutes':
        return _ratio(get('delivery_minutes'),
                      get('orders_delivered') if get('delivery_minutes')
                      else 0)
    return None


def achievement(value, target, lower_is_better, cap):
    """نسبة التحقيق بين 0 والسقف. صفرُ تأخيرٍ تحقيقٌ كامل حتى السقف."""
    if value is None or target <= 0:
        return None
    if lower_is_better:
        ratio = cap if value <= 0 else target / value
    else:
        ratio = value / target
    return max(0.0, min(cap, ratio))


class CourierKpiRecomputeMixin(models.AbstractModel):
    """إعدادٌ يُغيّر الأرقام: حفظُه يعيد حساب الفترات المفتوحة فوراً.

    البطاقة تحفظ الهدف ساعة حسابها. فمن غيّر الهدف ولم يُعِد الحساب رأى
    البطاقة على الهدف القديم حتى الليلة - وظنّ التغيير لم يُحفظ. والفترة
    المقفلة لا تُمسّ.
    """
    _name = 'courier.kpi.recompute.mixin'
    _description = 'Recompute open KPI periods on change'
    # الحقول التي تُغيّر الأرقام؛ None: أي حقل.
    _recompute_fields = None

    def _recompute_open_periods(self):
        if self.env.context.get('kpi_no_recompute'):
            return
        periods = self.env['courier.kpi.period'].sudo().search(
            [('state', '=', 'open')])
        periods.action_compute()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._recompute_open_periods()
        return records

    def write(self, vals):
        result = super().write(vals)
        if self._recompute_fields is None \
                or set(vals) & set(self._recompute_fields):
            self._recompute_open_periods()
        return result

    def unlink(self):
        result = super().unlink()
        # لا يقرأ من السجلات المحذوفة شيئاً: يكفيه self.env.
        self.browse()._recompute_open_periods()
        return result


class CourierKpiIndicator(models.Model):
    _name = 'courier.kpi.indicator'
    _inherit = ['courier.kpi.recompute.mixin']
    _recompute_fields = ('target', 'weight', 'cap', 'metric', 'active')
    _description = 'Courier KPI'
    _order = 'sequence, id'

    name = fields.Char(string='KPI', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    metric = fields.Selection(METRICS, string='Measure', required=True)
    lower_is_better = fields.Boolean(
        string='Lower Is Better', compute='_compute_lower_is_better')
    target = fields.Float(
        string='Default Target', required=True, default=1.0,
        help='Used when no target change applies. To change the target from '
             'a date onward, or for one platform or city, add a target '
             'change: past months keep the target they were measured by.')
    target_ids = fields.One2many(
        'courier.kpi.target', 'indicator_id', string='Target Changes')
    weight = fields.Float(string='Weight', required=True, default=1.0)
    cap = fields.Float(
        string='Cap %', required=True, default=120.0,
        help='The highest achievement one KPI can reach, so that excelling '
             'in one measure does not hide a shortfall in the others.')

    _target_positive = models.Constraint(
        'CHECK(target > 0)', 'The target must be greater than zero.')
    _weight_positive = models.Constraint(
        'CHECK(weight > 0)', 'The weight must be greater than zero.')
    _cap_positive = models.Constraint(
        'CHECK(cap >= 100)', 'The cap must be at least 100%.')

    @api.depends('metric')
    def _compute_lower_is_better(self):
        for rec in self:
            rec.lower_is_better = rec.metric in LOWER_IS_BETTER

    @api.model
    def _targets(self, day, platform_id=False, city='', indicators=None):
        """{id المؤشر: الهدف} الساري يوم `day` لتلك المنصة والمدينة."""
        indicators = indicators if indicators is not None \
            else self.search([])
        changes = defaultdict(list)
        for change in self.env['courier.kpi.target'].sudo().search(
                [('indicator_id', 'in', indicators.ids)]):
            changes[change.indicator_id.id].append(change)
        return {ind.id: (effective(changes[ind.id], day, platform_id, city)
                         or ind).target
                for ind in indicators}

    @api.model
    def _score(self, agg, indicators=None, targets=None):
        """(الدرجة أو None، [(المؤشر، الفعلي، التحقيق%، الوزن، المساهمة،
        الهدف)]). targets: {id المؤشر: الهدف}، وإلا الهدف الافتراضي."""
        indicators = indicators if indicators is not None \
            else self.search([])
        targets = targets or {}
        lines, total_weight, total = [], 0.0, 0.0
        for ind in indicators:
            target = targets.get(ind.id, ind.target)
            value = metric_value(ind.metric, agg)
            ach = achievement(value, target,
                              ind.metric in LOWER_IS_BETTER, ind.cap / 100.0)
            contribution = 0.0
            if ach is not None:
                total_weight += ind.weight
                contribution = ind.weight * ach
                total += contribution
            lines.append((ind, value, None if ach is None else ach * 100,
                          ind.weight, contribution, target))
        score = None if not total_weight else total / total_weight * 100
        return score, lines


class CourierKpiTarget(models.Model):
    """تغيير هدف: من تاريخٍ، لمنصةٍ أو مدينةٍ أو للكل."""
    _name = 'courier.kpi.target'
    _inherit = ['courier.kpi.recompute.mixin']
    _description = 'KPI Target Change'
    _order = 'indicator_id, date_from desc, id desc'

    indicator_id = fields.Many2one(
        'courier.kpi.indicator', string='KPI', required=True,
        ondelete='cascade', index=True)
    metric = fields.Selection(related='indicator_id.metric')
    date_from = fields.Date(
        string='Effective From',
        help='Periods starting on or after this date use this target. '
             'Empty: from the beginning.')
    platform_id = fields.Many2one(
        'courier.kpi.platform', string='Platform', ondelete='cascade',
        help='Empty: all platforms.')
    city = fields.Char(
        string='City',
        help='As the platform writes it, e.g. Riyadh. Empty: all cities.')
    target = fields.Float(string='Target', required=True)

    _target_positive = models.Constraint(
        'CHECK(target > 0)', 'The target must be greater than zero.')


class CourierKpiBand(models.Model):
    """شرائح الأداء: ممتاز وجيد ... - ومنها تُبنى المكافآت في مرحلة الرواتب."""
    _name = 'courier.kpi.band'
    _inherit = ['courier.kpi.recompute.mixin']
    _recompute_fields = ('min_score',)
    _description = 'Performance Band'
    _order = 'min_score desc'

    name = fields.Char(string='Band', required=True, translate=True)
    min_score = fields.Float(string='From Score', required=True)
    color = fields.Integer(string='Color')

    @api.model
    def _for_score(self, score, bands=None):
        if score is None:
            return self.browse()
        bands = bands if bands is not None else self.search([])
        for band in bands.sorted('min_score', reverse=True):
            if score >= band.min_score:
                return band
        return self.browse()
