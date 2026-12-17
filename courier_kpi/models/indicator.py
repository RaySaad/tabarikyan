# -*- coding: utf-8 -*-
"""تعريف المؤشرات وطريقة الدرجة - من الإعدادات لا من الكود.

الدرجة = مجموع (الوزن × نسبة التحقيق) ÷ مجموع الأوزان × 100.
ونسبة التحقيق = الفعلي ÷ الهدف، أو الهدف ÷ الفعلي لما الأقلُّ فيه أفضل
(التأخير)، مسقوفةً بحدٍّ (120% افتراضاً) حتى لا يُغطّي تفوّقٌ في مؤشرٍ
واحد تقصيراً في البقية.

والدالة نفسها تحسب بطاقة الشهر وأرقام اللوحة لأي مدى تاريخ: لا
حسابان يختلفان.
"""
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


def _ratio(numerator, denominator, factor=1.0):
    if not denominator:
        return None
    return numerator / denominator * factor


def metric_value(metric, agg):
    """قيمة المؤشر من مجاميع السطر اليومي، أو None إن لم يكن له مقام."""
    get = lambda key: agg.get(key) or 0.0
    if metric == 'orders_total':
        return get('orders_delivered')
    if metric == 'orders_per_day':
        # أيام الحضور إن وُجدت، وإلا أيام النشاط: منصةٌ بلا حضور لا تُحرم
        # من مؤشر الإنتاجية.
        return _ratio(get('orders_delivered'),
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


class CourierKpiIndicator(models.Model):
    _name = 'courier.kpi.indicator'
    _description = 'Courier KPI'
    _order = 'sequence, id'

    name = fields.Char(string='KPI', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    metric = fields.Selection(METRICS, string='Measure', required=True)
    lower_is_better = fields.Boolean(
        string='Lower Is Better', compute='_compute_lower_is_better')
    target = fields.Float(string='Target', required=True, default=1.0)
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
    def _score(self, agg, indicators=None):
        """(الدرجة أو None، [(المؤشر، الفعلي، التحقيق%، الوزن، المساهمة)])."""
        indicators = indicators if indicators is not None \
            else self.search([])
        lines, total_weight, total = [], 0.0, 0.0
        for ind in indicators:
            value = metric_value(ind.metric, agg)
            ach = achievement(value, ind.target,
                              ind.metric in LOWER_IS_BETTER, ind.cap / 100.0)
            contribution = 0.0
            if ach is not None:
                total_weight += ind.weight
                contribution = ind.weight * ach
                total += contribution
            lines.append((ind, value, None if ach is None else ach * 100,
                          ind.weight, contribution))
        score = None if not total_weight else total / total_weight * 100
        return score, lines


class CourierKpiBand(models.Model):
    """شرائح الأداء: ممتاز وجيد ... - ومنها تُبنى المكافآت في مرحلة الرواتب."""
    _name = 'courier.kpi.band'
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
