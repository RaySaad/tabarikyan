# -*- coding: utf-8 -*-
"""الفترة (شهرٌ عادةً) وبطاقة أداء كل موظفٍ فيها.

البطاقة تجمع أيام الموظف من **كل** المنصات: من يعمل على Keeta صباحاً
وعلى تطبيقٍ آخر مساءً يُقاس عملُه كلُّه. والحسابات غير المربوطة لا
بطاقة لها - أداؤها معلّقٌ حتى تُربط، ثم يدخل بإعادة الحساب.

الفترة المقفلة لا يُعاد حسابها: بطاقتها صارت أساس مكافأةٍ أو خصم.

ومع البطاقات تُحسب المستحقات (courier.kpi.pay) بخطة الراتب السارية لمنصة
كل حسابٍ ومدينته.
"""
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from .daily import SUM_FIELDS
from .indicator import counted_orders, norm_city

CARD_FIELDS = ('orders_delivered', 'present_days', 'required_days',
               'worked_hours', 'required_hours', 'late_count',
               'missed_punches')


class CourierKpiPeriod(models.Model):
    _name = 'courier.kpi.period'
    _description = 'KPI Period'
    _order = 'date_from desc'

    name = fields.Char(string='Period', required=True)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    state = fields.Selection(
        [('open', 'Open'), ('closed', 'Closed')], string='Status',
        default='open', required=True)
    computed_at = fields.Datetime(string='Last Computed', readonly=True)
    scorecard_ids = fields.One2many(
        'courier.kpi.scorecard', 'period_id', string='Scorecards')
    scorecard_count = fields.Integer(compute='_compute_scorecard_count')

    _dates_uniq = models.Constraint(
        'unique(company_id, date_from, date_to)',
        'This period already exists for the company.')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError(
                    _('The period cannot end before it starts.'))

    def _compute_scorecard_count(self):
        counts = dict(self.env['courier.kpi.scorecard']._read_group(
            [('period_id', 'in', self.ids)], ['period_id'], ['__count']))
        for rec in self:
            rec.scorecard_count = counts.get(rec, 0)

    def action_compute(self):
        if self.filtered(lambda p: p.state == 'closed'):
            raise UserError(_('A closed period is not recomputed. Reopen it '
                              'first.'))
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        indicators, bands = Indicator.search([]), Band.search([])
        Daily = self.env['courier.kpi.daily'].sudo()
        for period in self:
            domain = [('company_id', '=', period.company_id.id),
                      ('date', '>=', period.date_from),
                      ('date', '<=', period.date_to)]
            main = Daily._main_accounts(domain)
            targets = {}
            groups = Daily._read_group(
                domain + [('employee_id', '!=', False)],
                ['employee_id'],
                ['%s:sum' % f for f in SUM_FIELDS]
                + ['platform_id:array_agg_distinct'])
            period.scorecard_ids.sudo().unlink()
            vals_list = []
            for row in groups:
                employee, sums, platform_ids = row[0], row[1:-1], row[-1]
                agg = dict(zip(SUM_FIELDS, sums))
                # أهداف الموظف: منصة حسابه الرئيسي ومدينته، يوم بداية الفترة.
                account = main.get(employee.id)
                scope = (account.platform_id.id if account else False,
                         norm_city(account.city if account else ''))
                if scope not in targets:
                    targets[scope] = Indicator._targets(
                        period.date_from, scope[0], scope[1], indicators)
                score, lines = Indicator._score(agg, indicators,
                                                targets[scope])
                platforms = self.env['courier.kpi.platform'].browse(
                    set(platform_ids))
                vals = {f: agg[f] for f in CARD_FIELDS}
                vals['orders_delivered'] = counted_orders(agg)
                vals.update({
                    'period_id': period.id,
                    'employee_id': employee.id,
                    'score': score or 0.0,
                    'has_score': score is not None,
                    'band_id': Band._for_score(score, bands).id,
                    'platform_names': ', '.join(platforms.mapped('name')),
                    'line_ids': [(0, 0, {
                        'indicator_id': ind.id,
                        'value': value or 0.0,
                        'has_value': value is not None,
                        'target': target,
                        'achievement': ach or 0.0,
                        'weight': weight,
                        'contribution': contribution,
                    }) for ind, value, ach, weight, contribution, target
                        in lines],
                })
                vals_list.append(vals)
            cards = self.env['courier.kpi.scorecard'].sudo().create(vals_list)
            ranked = cards.filtered('has_score').sorted(
                lambda c: (-c.score, -c.orders_delivered))
            for rank, card in enumerate(ranked, 1):
                card.rank = rank
            self.env['courier.kpi.pay']._build(period, cards, Daily, main)
            period.computed_at = fields.Datetime.now()
        return True

    def action_close(self):
        self.write({'state': 'closed'})

    def action_reopen(self):
        self.write({'state': 'open'})

    def action_open_scorecards(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'courier_kpi.action_courier_kpi_scorecard')
        action['domain'] = [('period_id', '=', self.id)]
        return action

    @api.model
    def _month_period(self, company, day):
        start = day.replace(day=1)
        end = start + relativedelta(months=1, days=-1)
        period = self.search([('company_id', '=', company.id),
                              ('date_from', '=', start),
                              ('date_to', '=', end)], limit=1)
        if not period:
            period = self.create({
                'name': start.strftime('%Y-%m'),
                'date_from': start, 'date_to': end,
                'company_id': company.id,
            })
        return period

    @api.model
    def _cron_compute_current(self):
        """كل ليلة: الشهر الجاري، والسابق ما دام مفتوحاً - فبيانات آخر
        أيامه تصل متأخرةً في أول الشهر الجديد."""
        today = fields.Date.context_today(self)
        for company in self.env['res.company'].search([]):
            current = self._month_period(company, today)
            previous = self.search([
                ('company_id', '=', company.id),
                ('date_to', '=', today.replace(day=1) - relativedelta(days=1)),
                ('state', '=', 'open'),
            ])
            (current | previous).filtered(
                lambda p: p.state == 'open').action_compute()


class CourierKpiScorecard(models.Model):
    _name = 'courier.kpi.scorecard'
    _description = 'Courier Scorecard'
    _order = 'period_id desc, rank, id'
    _rec_name = 'employee_id'

    period_id = fields.Many2one(
        'courier.kpi.period', string='Period', required=True,
        ondelete='cascade', index=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True,
        ondelete='cascade')
    company_id = fields.Many2one(
        related='period_id.company_id', store=True, string='Company')
    date_from = fields.Date(related='period_id.date_from', string='From')
    date_to = fields.Date(related='period_id.date_to', string='To')
    platform_names = fields.Char(string='Platforms')
    orders_delivered = fields.Integer(string='Delivered Orders')
    present_days = fields.Float(string='Attended Days')
    required_days = fields.Float(string='Scheduled Days')
    worked_hours = fields.Float(string='Attended Hours')
    required_hours = fields.Float(string='Scheduled Hours')
    late_count = fields.Integer(string='Late Arrivals')
    missed_punches = fields.Integer(string='Missed Check-ins/outs')
    score = fields.Float(string='Score', digits=(16, 1))
    has_score = fields.Boolean(string='Scored')
    rank = fields.Integer(string='Rank')
    band_id = fields.Many2one('courier.kpi.band', string='Band')
    band_color = fields.Integer(related='band_id.color', string='Band Color')
    line_ids = fields.One2many(
        'courier.kpi.scorecard.line', 'scorecard_id', string='KPIs')
    pay_ids = fields.One2many(
        'courier.kpi.pay', 'scorecard_id', string='Pay',
        groups='courier_kpi.group_kpi_manager')
    currency_id = fields.Many2one(related='company_id.currency_id')
    pay_total = fields.Monetary(
        string='Total Pay', compute='_compute_pay_total',
        groups='courier_kpi.group_kpi_manager')

    def _compute_pay_total(self):
        totals = dict(self.env['courier.kpi.pay'].sudo()._read_group(
            [('scorecard_id', 'in', self.ids)], ['scorecard_id'],
            ['total:sum']))
        for rec in self:
            rec.pay_total = totals.get(rec, 0.0)

    _period_employee_uniq = models.Constraint(
        'unique(period_id, employee_id)',
        'The employee already has a scorecard in this period.')


class CourierKpiScorecardLine(models.Model):
    _name = 'courier.kpi.scorecard.line'
    _description = 'Courier Scorecard KPI'
    _order = 'id'

    scorecard_id = fields.Many2one(
        'courier.kpi.scorecard', required=True, ondelete='cascade',
        index=True)
    indicator_id = fields.Many2one(
        'courier.kpi.indicator', string='KPI', required=True,
        ondelete='cascade')
    value = fields.Float(string='Actual', digits=(16, 2))
    has_value = fields.Boolean(string='Measured')
    target = fields.Float(string='Target', digits=(16, 2))
    achievement = fields.Float(string='Achievement %', digits=(16, 1))
    weight = fields.Float(string='Weight')
    contribution = fields.Float(string='Contribution', digits=(16, 2))
