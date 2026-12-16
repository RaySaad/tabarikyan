# -*- coding: utf-8 -*-
"""أرقام لوحة المؤشرات لأي مدى تاريخ - من السطر اليومي مباشرةً.

اللوحة لا تقرأ البطاقات المحفوظة: من يختار «آخر 7 أيام» يريد أرقامها
الآن لا أرقام آخر حسابٍ شهري. والدرجة تُحسب بدالة البطاقة نفسها
(_score)، فلا يختلف رقمٌ في اللوحة عن رقمه في البطاقة لنفس المدى.
"""
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .daily import SUM_FIELDS

MAX_DAYS = 400
TOP = 10


class CourierKpiDashboard(models.AbstractModel):
    _name = 'courier.kpi.dashboard'
    _description = 'Courier KPI Dashboard'

    @api.model
    def get_data(self, date_from, date_to, platform_id=False):
        start = fields.Date.to_date(date_from)
        end = fields.Date.to_date(date_to)
        if not start or not end or end < start:
            raise UserError(_('Choose a valid date range.'))
        if (end - start).days > MAX_DAYS:
            raise UserError(_('Choose a range of at most %s days.', MAX_DAYS))
        domain = [('date', '>=', start), ('date', '<=', end),
                  ('company_id', 'in', self.env.companies.ids)]
        account_domain = [('company_id', 'in', self.env.companies.ids)]
        if platform_id:
            domain.append(('platform_id', '=', int(platform_id)))
            account_domain.append(('platform_id', '=', int(platform_id)))

        Daily = self.env['courier.kpi.daily']
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        indicators, bands = Indicator.search([]), Band.search([])
        sums = ['%s:sum' % f for f in SUM_FIELDS]

        [total] = Daily._read_group(
            domain, [], sums + ['employee_id:count_distinct',
                                'account_id:count_distinct'])
        totals = dict(zip(SUM_FIELDS, total[:len(SUM_FIELDS)]))
        [unlinked] = Daily._read_group(
            domain + [('employee_id', '=', False)], [],
            ['orders_delivered:sum', 'account_id:count_distinct'])

        series = {day: (0, 0.0, 0.0, 0) for day in self._days(start, end)}
        for day, orders, worked, required, couriers in Daily._read_group(
                domain, ['date:day'],
                ['orders_delivered:sum', 'worked_hours:sum',
                 'required_hours:sum', 'employee_id:count_distinct']):
            series[fields.Date.to_date(day)] = (orders, worked, required,
                                                couriers)

        platforms = []
        for platform, orders, worked, required, couriers in Daily._read_group(
                domain, ['platform_id'],
                ['orders_delivered:sum', 'worked_hours:sum',
                 'required_hours:sum', 'account_id:count_distinct']):
            platforms.append({
                'id': platform.id,
                'name': platform.name,
                'orders': orders,
                'couriers': couriers,
                'hours_rate': self._pct(worked, required),
            })
        platforms.sort(key=lambda p: -p['orders'])

        cards = []
        for row in Daily._read_group(
                domain + [('employee_id', '!=', False)], ['employee_id'],
                sums):
            employee, agg = row[0], dict(zip(SUM_FIELDS, row[1:]))
            score, _lines = Indicator._score(agg, indicators)
            band = Band._for_score(score, bands)
            cards.append({
                'employee_id': employee.id,
                'name': employee.display_name,
                'score': None if score is None else round(score, 1),
                'band': band.name or '',
                'band_color': band.color or 0,
                'orders': agg['orders_delivered'],
                'present_days': agg['present_days'],
                'orders_per_day': round(
                    agg['orders_delivered'] / agg['present_days'], 1)
                if agg['present_days'] else None,
                'hours_rate': self._pct(agg['worked_hours'],
                                        agg['required_hours']),
                'late_count': agg['late_count'],
            })
        scored = sorted((c for c in cards if c['score'] is not None),
                        key=lambda c: (-c['score'], -c['orders']))
        band_counts = []
        for band in bands.sorted('min_score', reverse=True):
            band_counts.append({
                'name': band.name,
                'color': band.color,
                'count': sum(1 for c in scored if c['band'] == band.name),
            })

        Account = self.env['courier.kpi.account']
        return {
            'date_from': fields.Date.to_string(start),
            'date_to': fields.Date.to_string(end),
            'totals': {
                'couriers': total[-2],
                'accounts': total[-1],
                'orders': totals['orders_delivered'],
                'present_days': totals['present_days'],
                'orders_per_day': round(totals['orders_delivered']
                                        / totals['present_days'], 1)
                if totals['present_days'] else None,
                'hours_rate': self._pct(totals['worked_hours'],
                                        totals['required_hours']),
                'presence_rate': self._pct(totals['present_days'],
                                           totals['required_days']),
                'late_count': totals['late_count'],
                'missed_punches': totals['missed_punches'],
                'avg_score': round(sum(c['score'] for c in scored)
                                   / len(scored), 1) if scored else None,
                'unlinked_orders': unlinked[0],
                'unlinked_accounts_with_data': unlinked[1],
                'review_count': Account.search_count(
                    account_domain + [('link_state', '=', 'review')]),
                'unlinked_count': Account.search_count(
                    account_domain + [('link_state', '=', 'unlinked')]),
            },
            'series': [{
                'date': fields.Date.to_string(day),
                'orders': orders,
                'hours_rate': self._pct(worked, required),
                'couriers': couriers,
            } for day, (orders, worked, required, couriers)
                in sorted(series.items())],
            'platforms': platforms,
            'top': scored[:TOP],
            'bottom': list(reversed(scored[-TOP:])) if len(scored) > TOP
            else [],
            'bands': band_counts,
            'agent_alerts': self.env['courier.kpi.platform']._agent_alerts(),
            'platform_options': [
                {'id': p.id, 'name': p.name}
                for p in self.env['courier.kpi.platform'].search([])],
        }

    @staticmethod
    def _days(start, end):
        day = start
        while day <= end:
            yield day
            day += timedelta(days=1)

    @staticmethod
    def _pct(numerator, denominator):
        if not denominator:
            return None
        return round(numerator / denominator * 100, 1)
