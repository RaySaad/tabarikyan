# -*- coding: utf-8 -*-
"""أرقام لوحة المؤشرات لأي مدى تاريخ - من السطر اليومي مباشرةً.

اللوحة لا تقرأ البطاقات المحفوظة: من يختار «آخر 7 أيام» يريد أرقامها
الآن لا أرقام آخر حسابٍ شهري. والدرجة تُحسب بدالة البطاقة نفسها
(_score)، فلا يختلف رقمٌ في اللوحة عن رقمه في البطاقة لنفس المدى.

وكلُّ رقمٍ رئيسي يُقارن بالفترة السابقة المساوية له طولاً: «149 طلباً»
وحدها لا تقول أهو تحسّنٌ أم تراجع.
"""
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .daily import SUM_FIELDS
from .indicator import norm_city

MAX_DAYS = 400
MAX_COURIERS = 1000

# أعداد لوحة التوصيل. تُجمع من الأيام التي وصلت فيها بيانات توصيل فقط
# (orders_pushed > 0)، فلا يدخل يومُ حضورٍ بلا مؤشراتٍ في المقام.
DELIVERY_FIELDS = ('orders_pushed', 'orders_delivered', 'late_orders',
                   'major_delay_orders', 'premarked_orders',
                   'negative_feedback_orders', 'positive_feedback_orders',
                   'complaint_orders', 'orders_30min', 'delivery_minutes')


def _pct(numerator, denominator):
    if not denominator:
        return None
    return round(numerator / denominator * 100, 1)


def _per(numerator, denominator):
    if not denominator:
        return None
    return round(numerator / denominator, 1)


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
        platform_id = int(platform_id) if platform_id else False
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        indicators, bands = Indicator.search([]), Band.search([])

        current = self._period(start, end, platform_id, indicators, bands)
        length = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        previous = self._period(prev_end - timedelta(days=length - 1),
                                prev_end, platform_id, indicators, bands,
                                light=True)

        account_domain = [('company_id', 'in', self.env.companies.ids)]
        if platform_id:
            account_domain.append(('platform_id', '=', platform_id))
        Account = self.env['courier.kpi.account']
        totals = dict(current['totals'],
                      review_count=Account.search_count(
                          account_domain + [('link_state', '=', 'review')]),
                      unlinked_count=Account.search_count(
                          account_domain + [('link_state', '=', 'unlinked')]))
        return {
            'date_from': fields.Date.to_string(start),
            'date_to': fields.Date.to_string(end),
            'previous_from': fields.Date.to_string(
                prev_end - timedelta(days=length - 1)),
            'previous_to': fields.Date.to_string(prev_end),
            'totals': totals,
            'previous': previous['totals'],
            'series': current['series'],
            'platforms': current['platforms'],
            'couriers': current['couriers'],
            'top': current['couriers'][:10],
            'bands': current['bands'],
            'has_attendance': bool(totals['required_hours']
                                   or totals['present_days']),
            'attendance': self._attendance_day(end, platform_id),
            'delivery': dict(
                self._delivery(start, end, platform_id),
                previous=self._delivery(
                    prev_end - timedelta(days=length - 1), prev_end,
                    platform_id, light=True)['totals']),
            'agent_alerts': self.env['courier.kpi.platform']._agent_alerts(),
            'sync': self._sync_state(),
            'platform_options': [
                {'id': p.id, 'name': p.name}
                for p in self.env['courier.kpi.platform'].search([])],
        }

    def _period(self, start, end, platform_id, indicators, bands,
                light=False):
        """أرقام مدى واحد. light: المجاميع وحدها، للمقارنة بالفترة السابقة."""
        Daily = self.env['courier.kpi.daily']
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        domain = [('date', '>=', start), ('date', '<=', end),
                  ('company_id', 'in', self.env.companies.ids)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        sums = ['%s:sum' % f for f in SUM_FIELDS]

        [total] = Daily._read_group(
            domain, [], sums + ['employee_id:count_distinct',
                                'account_id:count_distinct'])
        agg = dict(zip(SUM_FIELDS, total[:len(SUM_FIELDS)]))
        [unlinked] = Daily._read_group(
            domain + [('employee_id', '=', False)], [],
            ['orders_delivered:sum', 'account_id:count_distinct'])

        # أهداف كل موظف بمنصة حسابه الرئيسي ومدينته، يوم بداية المدى.
        main = Daily._main_accounts(domain)
        targets = {}
        couriers = []
        for row in Daily._read_group(
                domain + [('employee_id', '!=', False)], ['employee_id'],
                sums + ['platform_id:array_agg_distinct'],
                limit=MAX_COURIERS):
            employee = row[0]
            card = dict(zip(SUM_FIELDS, row[1:1 + len(SUM_FIELDS)]))
            account = main.get(employee.id)
            scope = (account.platform_id.id if account else platform_id,
                     norm_city(account.city if account else ''))
            if scope not in targets:
                targets[scope] = Indicator._targets(start, scope[0], scope[1],
                                                    indicators)
            score, _lines = Indicator._score(card, indicators,
                                             targets[scope])
            band = Band._for_score(score, bands)
            days = card['present_days'] or card['active_days']
            couriers.append({
                'employee_id': employee.id,
                'name': employee.display_name,
                'platform_ids': [p for p in row[-1] if p],
                'score': None if score is None else round(score, 1),
                'band': band.name or '',
                'band_color': band.color or 0,
                'orders': card['orders_delivered'],
                'days': days,
                'orders_per_day': _per(card['orders_delivered'], days),
                'hours_rate': _pct(card['worked_hours'],
                                   card['required_hours']),
                'ontime_rate': _pct(card['orders_pushed']
                                    - card['late_orders'],
                                    card['orders_pushed']),
                'late_count': card['late_count'],
                'missed_punches': card['missed_punches'],
            })
        couriers.sort(key=lambda c: (c['score'] is None, -(c['score'] or 0),
                                     -c['orders']))
        rank = 0
        for card in couriers:
            if card['score'] is not None:
                rank += 1
                card['rank'] = rank
            else:
                card['rank'] = None
        scored = [c for c in couriers if c['score'] is not None]
        days = agg['present_days'] or agg['active_days']
        totals = {
            'couriers': total[-2],
            'accounts': total[-1],
            'orders': agg['orders_delivered'],
            'present_days': agg['present_days'],
            'active_days': agg['active_days'],
            'required_hours': agg['required_hours'],
            'orders_per_day': _per(agg['orders_delivered'], days),
            'hours_rate': _pct(agg['worked_hours'], agg['required_hours']),
            'presence_rate': _pct(agg['present_days'], agg['required_days']),
            'late_count': agg['late_count'],
            'missed_punches': agg['missed_punches'],
            'avg_score': round(sum(c['score'] for c in scored)
                               / len(scored), 1) if scored else None,
            'unlinked_orders': unlinked[0],
            'unlinked_accounts_with_data': unlinked[1],
        }
        if light:
            return {'totals': totals}

        series = {day: (0, 0.0, 0.0, 0) for day in self._days(start, end)}
        for day, orders, worked, required, active in Daily._read_group(
                domain, ['date:day'],
                ['orders_delivered:sum', 'worked_hours:sum',
                 'required_hours:sum', 'employee_id:count_distinct']):
            series[fields.Date.to_date(day)] = (orders, worked, required,
                                                active)

        platforms = []
        for platform, orders, worked, required, accounts in Daily._read_group(
                domain, ['platform_id'],
                ['orders_delivered:sum', 'worked_hours:sum',
                 'required_hours:sum', 'account_id:count_distinct']):
            platforms.append({
                'id': platform.id, 'name': platform.name,
                'color': platform.color or 0,
                'orders': orders, 'couriers': accounts,
                'hours_rate': _pct(worked, required),
                'share': _pct(orders, agg['orders_delivered']),
            })
        platforms.sort(key=lambda p: -p['orders'])
        names = {p['id']: p['name'] for p in platforms}
        for card in couriers:
            card['platforms'] = ', '.join(
                names.get(pid, '') for pid in card.pop('platform_ids'))

        return {
            'totals': totals,
            'couriers': couriers,
            'platforms': platforms,
            'series': [{
                'date': fields.Date.to_string(day),
                'orders': orders,
                'hours_rate': _pct(worked, required),
                'couriers': active,
            } for day, (orders, worked, required, active)
                in sorted(series.items())],
            'bands': [{
                'name': band.name, 'color': band.color,
                'min_score': band.min_score,
                'count': sum(1 for c in scored if c['band'] == band.name),
            } for band in bands.sorted('min_score', reverse=True)],
        }

    def _delivery(self, start, end, platform_id, light=False):
        """جودة التوصيل في المدى: المجاميع، ولكل حساب مندوبٍ سطرٌ - المربوط
        بموظفٍ وغير المربوط - مرتبةً بالأضعف في الوقت أولاً."""
        Daily = self.env['courier.kpi.daily']
        domain = [('date', '>=', start), ('date', '<=', end),
                  ('company_id', 'in', self.env.companies.ids),
                  ('orders_pushed', '>', 0)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        sums = ['%s:sum' % f for f in DELIVERY_FIELDS]
        [total] = Daily._read_group(
            domain, [], sums + ['account_id:count_distinct'])
        totals = self._delivery_numbers(
            dict(zip(DELIVERY_FIELDS, total[:len(DELIVERY_FIELDS)])))
        totals['couriers'] = total[-1]
        if light:
            return {'totals': totals}
        rows = []
        for row in Daily._read_group(domain, ['account_id'], sums,
                                     limit=MAX_COURIERS):
            account = row[0]
            numbers = self._delivery_numbers(
                dict(zip(DELIVERY_FIELDS, row[1:])))
            rows.append(dict(
                numbers,
                account_id=account.id,
                employee_id=account.employee_id.id or False,
                name=account.employee_id.display_name or account.full_name
                or account.name or account.external_ref,
                platform=account.platform_id.name,
            ))
        rows.sort(key=lambda r: (r['ontime_rate'] is None,
                                 r['ontime_rate'] or 0, -r['pushed']))
        Indicator = self.env['courier.kpi.indicator']
        ontime = Indicator.search([('metric', '=', 'ontime_rate')], limit=1)
        target = ontime and Indicator._targets(
            start, platform_id, '', ontime)[ontime.id]
        return {'totals': totals, 'rows': rows,
                'has_data': bool(totals['pushed']),
                'ontime_target': target or 95.0}

    @staticmethod
    def _delivery_numbers(agg):
        """النسب كما تحسبها المنصة: الوقت على المسند، والباقي على المسلَّم."""
        get = lambda key: agg.get(key) or 0
        pushed, delivered = get('orders_pushed'), get('orders_delivered')
        return {
            'pushed': pushed,
            'delivered': delivered,
            'late_orders': get('late_orders'),
            'major_delay_orders': get('major_delay_orders'),
            'premarked_orders': get('premarked_orders'),
            'negative_feedback_orders': get('negative_feedback_orders'),
            'positive_feedback_orders': get('positive_feedback_orders'),
            'complaint_orders': get('complaint_orders'),
            'ontime_rate': _pct(pushed - get('late_orders'), pushed),
            'fast30_rate': _pct(get('orders_30min'), delivered),
            'major_delay_rate': _pct(get('major_delay_orders'), pushed),
            'negative_rate': _pct(get('negative_feedback_orders'), delivered),
            # بلا مددٍ من المنصة لا متوسط - لا «0 دقيقة».
            'avg_delivery_minutes': _per(get('delivery_minutes'), delivered)
            if get('delivery_minutes') else None,
        }

    def _sync_state(self):
        """آخر بيانات وصلت، وهل ينتظر طلبُ تحديث - لرأس اللوحة."""
        platforms = self.env['courier.kpi.platform'].sudo().search(
            [('company_id', 'in', self.env.companies.ids)])
        seen = [p.last_sync_at for p in platforms if p.last_sync_at]
        last = max(seen) if seen else False
        return {
            'last': fields.Datetime.context_timestamp(self, last).strftime(
                '%Y-%m-%d %H:%M') if last else False,
            'pending': any(p.sync_requested_at for p in platforms),
            'has_agent': any(p.token_hint for p in platforms),
        }

    def _attendance_day(self, day, platform_id):
        """حضور يومٍ واحد - آخر يوم في المدى: من دخل ومتى، ومن تأخر، ومن غاب.

        سؤال المشرف كل صباح، فلا يُترك لقائمةٍ تُفتح وتُرشَّح.
        """
        Daily = self.env['courier.kpi.daily']
        domain = [('date', '=', day),
                  ('company_id', 'in', self.env.companies.ids),
                  '|', ('required_days', '>', 0), ('present_days', '>', 0)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        today = fields.Date.context_today(self)
        rows = []
        for line in Daily.search(domain, limit=500):
            if line.late_count:
                status = 'late'
            elif line.present_days:
                status = 'present'
            else:
                status = 'absent'
            missing_out = bool(line.check_in and not line.check_out
                               and day < today)
            local = lambda moment: fields.Datetime.context_timestamp(
                self, moment).strftime('%H:%M') if moment else ''
            rows.append({
                'id': line.id,
                'employee_id': line.employee_id.id or False,
                'name': line.employee_id.display_name
                or line.account_id.name or line.account_id.external_ref,
                'platform': line.platform_id.name,
                'shift': line.shift or '',
                'check_in': local(line.check_in),
                'check_out': local(line.check_out),
                'late_minutes': line.late_minutes,
                'early_minutes': line.early_leave_minutes,
                'worked_hours': line.worked_hours,
                'status': status,
                'status_text': line.attendance_status or '',
                'missing_out': missing_out,
            })
        order = {'late': 0, 'absent': 1, 'present': 2}
        rows.sort(key=lambda r: (order[r['status']], r['check_in'] or '99',
                                 r['name'] or ''))
        return {
            'date': fields.Date.to_string(day),
            'rows': rows,
            'scheduled': len(rows),
            'present': sum(1 for r in rows if r['status'] != 'absent'),
            'late': sum(1 for r in rows if r['status'] == 'late'),
            'absent': sum(1 for r in rows if r['status'] == 'absent'),
            'missing_out': sum(1 for r in rows if r['missing_out']),
        }

    @staticmethod
    def _days(start, end):
        day = start
        while day <= end:
            yield day
            day += timedelta(days=1)
