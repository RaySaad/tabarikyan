# -*- coding: utf-8 -*-
"""أرقام لوحة المؤشرات لأي مدى تاريخ - من السطر اليومي مباشرةً.

اللوحة لا تقرأ البطاقات المحفوظة: من يختار «آخر 7 أيام» يريد أرقامها
الآن لا أرقام آخر حسابٍ شهري. والدرجة تُحسب بدالة البطاقة نفسها
(_score)، فلا يختلف رقمٌ في اللوحة عن رقمه في البطاقة لنفس المدى.

وكلُّ رقمٍ رئيسي يُقارن بالفترة السابقة المساوية له طولاً: «149 طلباً»
وحدها لا تقول أهو تحسّنٌ أم تراجع. والمندوب كذلك: سهمُه يقول أهو
صاعدٌ عن فترته السابقة أم نازل، لا موقعه اليوم وحده.

والتارقت اليومي هو هدف مؤشر «الطلبات لكل يوم حضور» الساري لمنصة
المندوب ومدينته - الرقم الذي يغيّره مدير التشغيل في «أهداف المؤشرات» -
لا رقمٌ مكتوبٌ في اللوحة.
"""
from collections import defaultdict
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
                   'complaint_orders', 'orders_30min', 'orders_20min',
                   'delivery_minutes', 'pickup_minutes', 'transit_minutes')

# سطر ورديةٍ بدأها المندوب ولم تنتهِ بعد.
RUNNING = [('shift_ended', '=', False), ('check_in', '!=', False)]

# الإنجازات في ملف المندوب: (المفتاح، المستوى للّون).
BADGES = ('target', 'streak', 'top', 'ontime', 'fast', 'clean', 'punctual',
          'attendance')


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

    # ------------------------------------------------------------ المدخل
    @api.model
    def get_data(self, date_from, date_to, platform_id=False, store=False):
        self = self._local()
        start, end = self._range(date_from, date_to)
        platform_id = int(platform_id) if platform_id else False
        store = store or False
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        indicators, bands = Indicator.search([]), Band.search([])

        current = self._period(start, end, platform_id, store, indicators,
                               bands)
        length = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=length - 1)
        previous = self._period(prev_start, prev_end, platform_id, store,
                                indicators, bands, light=True)
        self._trend(current['couriers'], previous['couriers'])

        account_domain = [('company_id', 'in', self.env.companies.ids)]
        if platform_id:
            account_domain.append(('platform_id', '=', platform_id))
        if store:
            account_domain.append(('store', '=', store))
        Account = self.env['courier.kpi.account']
        totals = dict(current['totals'],
                      review_count=Account.search_count(
                          account_domain + [('link_state', '=', 'review')]),
                      unlinked_count=Account.search_count(
                          account_domain + [('link_state', '=', 'unlinked')]))
        return {
            'date_from': fields.Date.to_string(start),
            'date_to': fields.Date.to_string(end),
            'previous_from': fields.Date.to_string(prev_start),
            'previous_to': fields.Date.to_string(prev_end),
            'totals': totals,
            'previous': previous['totals'],
            'series': current['series'],
            'platforms': current['platforms'],
            'stores': current['stores'],
            'couriers': current['couriers'],
            'top': current['couriers'][:10],
            'trending': self._trending(current['couriers']),
            'bands': current['bands'],
            'has_attendance': bool(totals['required_hours']
                                   or totals['present_days']),
            'attendance': self._attendance_day(end, platform_id, store),
            'delivery': dict(
                self._delivery(start, end, platform_id, store),
                previous=self._delivery(prev_start, prev_end, platform_id,
                                        store, light=True)['totals']),
            'agent_alerts': self.env['courier.kpi.platform']._agent_alerts(),
            'sync': self._sync_state(),
            'platform_options': [
                {'id': p.id, 'name': p.name}
                for p in self.env['courier.kpi.platform'].search([])],
            'store_options': self._store_options(platform_id),
        }

    def _local(self):
        """مستخدمٌ بلا منطقةٍ زمنية يرى الأوقات واليوم بتوقيت الرياض لا UTC:
        وإلا صار «اليوم» عنده أمسَ حتى الثالثة فجراً."""
        tz = self.env.context.get('tz') or self.env.user.tz or 'Asia/Riyadh'
        return self.with_context(tz=tz)

    @staticmethod
    def _range(date_from, date_to):
        start = fields.Date.to_date(date_from)
        end = fields.Date.to_date(date_to)
        if not start or not end or end < start:
            raise UserError(_('Choose a valid date range.'))
        if (end - start).days > MAX_DAYS:
            raise UserError(_('Choose a range of at most %s days.', MAX_DAYS))
        return start, end

    def _domain(self, start, end, platform_id, store):
        domain = [('date', '>=', start), ('date', '<=', end),
                  ('company_id', 'in', self.env.companies.ids)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        if store:
            domain.append(('account_id.store', '=', store))
        return domain

    def _store_options(self, platform_id):
        domain = [('company_id', 'in', self.env.companies.ids),
                  ('store', '!=', False)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        return sorted(store for (store,) in self.env[
            'courier.kpi.account']._read_group(domain, ['store']) if store)

    # ------------------------------------------------------------ المدى
    def _period(self, start, end, platform_id, store, indicators, bands,
                light=False):
        """أرقام مدى واحد. light: المجاميع وسطرُ كل مندوب، للمقارنة بالفترة
        السابقة - بلا رسومٍ ولا تفصيل."""
        Daily = self.env['courier.kpi.daily']
        Indicator = self.env['courier.kpi.indicator']
        Band = self.env['courier.kpi.band']
        domain = self._domain(start, end, platform_id, store)
        sums = ['%s:sum' % f for f in SUM_FIELDS]
        per_day_kpi = indicators.filtered(
            lambda i: i.metric == 'orders_per_day')[:1]

        [total] = Daily._read_group(
            domain, [], sums + ['employee_id:count_distinct',
                                'account_id:count_distinct'])
        agg = dict(zip(SUM_FIELDS, total[:len(SUM_FIELDS)]))
        [unlinked] = Daily._read_group(
            domain + [('employee_id', '=', False)], [],
            ['kpi_orders:sum', 'account_id:count_distinct'])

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
            per_day = _per(card['kpi_orders'], days)
            target = per_day_kpi and targets[scope].get(per_day_kpi.id)
            expected = target * days if target and days else 0
            couriers.append({
                'employee_id': employee.id,
                'name': employee.display_name,
                'platform_ids': [p for p in row[-1] if p],
                'store': (account.store or '') if account else '',
                'score': None if score is None else round(score, 1),
                'band': band.name or '',
                'band_color': band.color or 0,
                'orders': card['kpi_orders'],
                'days': days,
                'orders_per_day': per_day,
                'target': target or None,
                'target_gap': round(card['kpi_orders'] - expected)
                if expected else None,
                'attainment': _pct(card['kpi_orders'], expected),
                'hit': bool(expected
                            and card['kpi_orders'] >= expected),
                'hours_rate': _pct(card['worked_hours'],
                                   card['required_hours']),
                'ontime_rate': _pct(card['orders_pushed']
                                    - card['late_orders'],
                                    card['orders_pushed']),
                'fast30_rate': None,
                'major_delay_orders': card['major_delay_orders'],
                'negative_feedback_orders': card['negative_feedback_orders'],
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
        with_target = [c for c in couriers if c['target_gap'] is not None]
        expected = sum(c['target'] * c['days'] for c in with_target)
        days = agg['present_days'] or agg['active_days']
        target_values = [c['target'] for c in with_target]
        totals = {
            'couriers': total[-2],
            'accounts': total[-1],
            'orders': agg['kpi_orders'],
            'present_days': agg['present_days'],
            'active_days': agg['active_days'],
            'required_hours': agg['required_hours'],
            'orders_per_day': _per(agg['kpi_orders'], days),
            'hours_rate': _pct(agg['worked_hours'], agg['required_hours']),
            'presence_rate': _pct(agg['present_days'], agg['required_days']),
            'late_count': agg['late_count'],
            'missed_punches': agg['missed_punches'],
            'avg_score': round(sum(c['score'] for c in scored)
                               / len(scored), 1) if scored else None,
            'unlinked_orders': unlinked[0],
            'unlinked_accounts_with_data': unlinked[1],
            # التارقت الأكثر بين المناديب: الغالب منصةٌ ومدينةٌ واحدة.
            'daily_target': max(set(target_values), key=target_values.count)
            if target_values else None,
            'target_couriers': len(with_target),
            'target_hit': sum(1 for c in with_target if c['hit']),
            'attainment': _pct(sum(c['orders'] for c in with_target),
                               expected),
            'team_gap': sum(c['target_gap'] for c in with_target)
            if with_target else None,
        }
        if light:
            return {'totals': totals, 'couriers': couriers}

        # الأيام التي بلغ فيها كلُّ مندوبٍ تارقته اليومي.
        goal = {c['employee_id']: c['target'] for c in couriers if c['target']}
        hit_days = defaultdict(int)
        for employee, _day, orders in Daily._read_group(
                domain + [('employee_id', 'in', list(goal))],
                ['employee_id', 'date:day'], ['kpi_orders:sum']):
            if orders >= goal[employee.id]:
                hit_days[employee.id] += 1
        for card in couriers:
            card['days_hit'] = hit_days[card['employee_id']] \
                if card['target'] else None

        # «خلال 30 دقيقة» على مسلَّم أيام التوصيل وحدها، كلوحة التوصيل:
        # يومُ حضورٍ بلا مؤشراتٍ لا يدخل في المقام.
        fast = {employee.id: _pct(fast30, delivered)
                for employee, delivered, fast30 in Daily._read_group(
                    domain + [('employee_id', '!=', False),
                              ('orders_pushed', '>', 0)],
                    ['employee_id'],
                    ['orders_delivered:sum', 'orders_30min:sum'])}
        for card in couriers:
            card['fast30_rate'] = fast.get(card['employee_id'])

        # وردياتٌ بدأت ولم تنتهِ: رقمها جزئيٌّ حتى تنتهي.
        running = {employee.id for (employee,) in Daily._read_group(
            domain + [('employee_id', '!=', False)] + RUNNING,
            ['employee_id'])}
        for card in couriers:
            card['running'] = card['employee_id'] in running
        totals['running'] = len(running)

        series = {day: (0, 0.0, 0.0, 0) for day in self._days(start, end)}
        for day, orders, worked, required, active in Daily._read_group(
                domain, ['date:day'],
                ['kpi_orders:sum', 'worked_hours:sum',
                 'required_hours:sum', 'employee_id:count_distinct']):
            series[fields.Date.to_date(day)] = (orders, worked, required,
                                                active)

        platforms = []
        for platform, orders, worked, required, accounts in Daily._read_group(
                domain, ['platform_id'],
                ['kpi_orders:sum', 'worked_hours:sum',
                 'required_hours:sum', 'account_id:count_distinct']):
            platforms.append({
                'id': platform.id, 'name': platform.name,
                'color': platform.color or 0,
                'orders': orders, 'couriers': accounts,
                'hours_rate': _pct(worked, required),
                'share': _pct(orders, agg['kpi_orders']),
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
            'stores': self._stores(domain, agg['kpi_orders']),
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

    def _stores(self, domain, all_orders):
        """لكل متجرٍ (فرع المنصة الذي يعمل منه المندوب) طلباته ومناديبه
        ونسبة الوقت. حسابٌ بلا متجرٍ يُجمع في «بلا متجر»."""
        Daily = self.env['courier.kpi.daily']
        rows = defaultdict(lambda: defaultdict(float))
        accounts = defaultdict(set)
        for account, orders, present, active, pushed, late in \
                Daily._read_group(domain, ['account_id'], [
                    'kpi_orders:sum', 'present_days:sum',
                    'active_days:sum', 'orders_pushed:sum',
                    'late_orders:sum']):
            store = account.store or ''
            row = rows[store]
            row['orders'] += orders
            row['days'] += present or active
            row['pushed'] += pushed
            row['late'] += late
            accounts[store].add(account.id)
        if not any(rows):
            return []
        result = [{
            'name': store,
            'orders': int(row['orders']),
            'couriers': len(accounts[store]),
            'orders_per_day': _per(row['orders'], row['days']),
            'ontime_rate': _pct(row['pushed'] - row['late'], row['pushed']),
            'share': _pct(row['orders'], all_orders),
        } for store, row in rows.items()]
        return sorted(result, key=lambda s: -s['orders'])

    @staticmethod
    def _trend(couriers, before):
        """سهم كل مندوب: طلباته في اليوم ومركزه، مقارنةً بالفترة السابقة."""
        previous = {c['employee_id']: c for c in before}
        for card in couriers:
            old = previous.get(card['employee_id'])
            now_day = card['orders_per_day']
            old_day = old and old['orders_per_day']
            card['prev_orders_per_day'] = old_day
            card['trend'] = round(now_day - old_day, 1) \
                if now_day is not None and old_day is not None else None
            card['rank_change'] = old['rank'] - card['rank'] \
                if old and old['rank'] and card['rank'] else None

    @staticmethod
    def _trending(couriers):
        """الأكثر صعوداً: أكبر زيادةٍ في الطلبات اليومية عن الفترة السابقة."""
        rising = [c for c in couriers if (c['trend'] or 0) > 0]
        rising.sort(key=lambda c: (-c['trend'], -(c['orders_per_day'] or 0)))
        return rising[:10]

    # ------------------------------------------------------------ التوصيل
    def _delivery(self, start, end, platform_id, store=False, light=False):
        """جودة التوصيل في المدى: المجاميع، ولكل حساب مندوبٍ سطرٌ - المربوط
        بموظفٍ وغير المربوط - مرتبةً بالأضعف في الوقت أولاً."""
        Daily = self.env['courier.kpi.daily']
        domain = self._domain(start, end, platform_id, store) + [
            ('orders_pushed', '>', 0)]
        sums = ['%s:sum' % f for f in DELIVERY_FIELDS]
        [total] = Daily._read_group(
            domain, [], sums + ['account_id:count_distinct'])
        totals = self._delivery_numbers(
            dict(zip(DELIVERY_FIELDS, total[:len(DELIVERY_FIELDS)])))
        totals['couriers'] = total[-1]
        if light:
            return {'totals': totals}
        # طلبات الوردية بجانب مسلَّم اليوم التقويمي: فلتر اليوم يعني يوم
        # بداية الوردية في اللوحة كلها، ولوحة المنصة تعدّ باليوم التقويمي.
        base = self._domain(start, end, platform_id, store)
        counted = {account.id: orders for account, orders in Daily._read_group(
            base, ['account_id'], ['kpi_orders:sum'])}
        running = {account.id for (account,) in Daily._read_group(
            base + RUNNING, ['account_id'])}
        totals['orders'] = sum(counted.values())
        rows = []
        for row in Daily._read_group(domain, ['account_id'], sums,
                                     limit=MAX_COURIERS):
            account = row[0]
            numbers = self._delivery_numbers(
                dict(zip(DELIVERY_FIELDS, row[1:])))
            rows.append(dict(
                numbers,
                orders=counted.get(account.id, 0),
                running=account.id in running,
                account_id=account.id,
                employee_id=account.employee_id.id or False,
                name=account.employee_id.display_name or account.full_name
                or account.name or account.external_ref,
                platform=account.platform_id.name,
                store=account.store or '',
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
        # بلا مددٍ من المنصة لا متوسط - لا «0 دقيقة».
        minutes = lambda key: _per(get(key), delivered) if get(key) else None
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
            'completion_rate': _pct(delivered, pushed),
            'fast30_rate': _pct(get('orders_30min'), delivered),
            'fast20_rate': _pct(get('orders_20min'), delivered),
            'major_delay_rate': _pct(get('major_delay_orders'), pushed),
            'negative_rate': _pct(get('negative_feedback_orders'), delivered),
            'avg_delivery_minutes': minutes('delivery_minutes'),
            'avg_pickup_minutes': minutes('pickup_minutes'),
            'avg_transit_minutes': minutes('transit_minutes'),
        }

    # ------------------------------------------------------------ ملف المندوب
    @api.model
    def get_courier(self, employee_id, date_from, date_to, platform_id=False,
                    store=False):
        """ملف المندوب في المدى: مركزه ودرجته، وكل مؤشرٍ بهدفه، وأيامه يوماً
        بيوم، وإنجازاته. الأرقام من الدوال نفسها التي تبني اللوحة."""
        self = self._local()
        start, end = self._range(date_from, date_to)
        platform_id = int(platform_id) if platform_id else False
        store = store or False
        employee = self.env['hr.employee'].browse(int(employee_id)).exists()
        if not employee:
            raise UserError(_('This courier no longer exists.'))
        Daily = self.env['courier.kpi.daily']
        Indicator = self.env['courier.kpi.indicator']
        indicators = Indicator.search([])
        bands = self.env['courier.kpi.band'].search([])
        period = self._period(start, end, platform_id, store, indicators,
                              bands)
        card = next((c for c in period['couriers']
                     if c['employee_id'] == employee.id), None)
        if not card:
            raise UserError(_('This courier has no data in this period.'))

        domain = self._domain(start, end, platform_id, store) + [
            ('employee_id', '=', employee.id)]
        sums = ['%s:sum' % f for f in SUM_FIELDS]
        [total] = Daily._read_group(domain, [], sums)
        agg = dict(zip(SUM_FIELDS, total))
        account = Daily._main_accounts(domain).get(employee.id)
        targets = Indicator._targets(
            start, account.platform_id.id if account else platform_id,
            norm_city(account.city if account else ''), indicators)
        _score, lines = Indicator._score(agg, indicators, targets)
        # التوصيل من أيامه وحدها، كلوحة التوصيل.
        [shipped] = Daily._read_group(
            domain + [('orders_pushed', '>', 0)], [],
            ['%s:sum' % f for f in DELIVERY_FIELDS])
        delivery = self._delivery_numbers(dict(zip(DELIVERY_FIELDS, shipped)))

        days = {}
        for line in Daily.search(domain, order='date, id'):
            day = days.setdefault(line.date, {
                'date': fields.Date.to_string(line.date), 'store': set(),
                'orders': 0, 'delivered': 0, 'pushed': 0, 'late_orders': 0,
                'major': 0, 'ended': True, 'running': False,
                'fast30': 0, 'delivery_minutes': 0.0, 'worked_hours': 0.0,
                'effective_hours': 0.0, 'late_minutes': 0.0, 'present': 0.0,
                'required': 0.0, 'absent': 0.0, 'check_in': False,
                'check_out': False, 'shift': '', 'status': ''})
            day['store'].add(line.account_id.store or '')
            day['orders'] += line.kpi_orders
            day['delivered'] += line.orders_delivered
            day['ended'] = day['ended'] and line.shift_ended
            day['running'] = day['running'] or bool(
                line.check_in and not line.shift_ended)
            day['pushed'] += line.orders_pushed
            day['late_orders'] += line.late_orders
            day['major'] += line.major_delay_orders
            day['fast30'] += line.orders_30min
            day['delivery_minutes'] += line.delivery_minutes
            day['worked_hours'] += line.worked_hours
            day['effective_hours'] += line.effective_hours
            day['late_minutes'] += line.late_minutes
            day['present'] += line.present_days
            day['required'] += line.required_days
            day['absent'] += line.absent_days
            if line.check_in and (not day['check_in']
                                  or line.check_in < day['check_in']):
                day['check_in'] = line.check_in
            if line.check_out and (not day['check_out']
                                   or line.check_out > day['check_out']):
                day['check_out'] = line.check_out
            day['shift'] = day['shift'] or line.shift or ''
            day['status'] = day['status'] or line.attendance_status or ''
        local = lambda moment: fields.Datetime.context_timestamp(
            self, moment).strftime('%H:%M') if moment else ''
        history = []
        for day in days.values():
            if day['absent']:
                state = 'absent'
            elif day['late_minutes']:
                state = 'late'
            elif day['present']:
                state = 'present'
            elif day['required'] and not day['ended']:
                state = 'upcoming'
            else:
                state = ''
            history.append(dict(
                day,
                store=', '.join(sorted(s for s in day['store'] if s)),
                check_in=local(day['check_in']),
                check_out=local(day['check_out']),
                ontime_rate=_pct(day['pushed'] - day['late_orders'],
                                 day['pushed']),
                avg_minutes=_per(day['delivery_minutes'], day['delivered'])
                if day['delivery_minutes'] else None,
                hit=bool(card['target'] and day['orders'] >= card['target']),
                attendance=state,
            ))
        active = [d for d in history if d['orders']]
        best = max(active, key=lambda d: d['orders']) if active else None
        attended = agg['present_days']
        late_days = sum(1 for d in history if d['late_minutes'])
        hours = agg['effective_hours'] or agg['worked_hours']
        ranked = sum(1 for c in period['couriers'] if c['rank'])

        profile = dict(
            card,
            employee_id=employee.id,
            job=employee.job_title or '',
            city=(account.city or '') if account else '',
            identification=employee.identification_id or '',
            ranked=ranked,
            active_days=len(active),
            best_day=best and best['orders'],
            best_day_date=best and best['date'],
            orders_per_hour=_per(agg['kpi_orders'], hours),
            delivery=delivery,
            attendance={
                'required_days': agg['required_days'],
                'present_days': attended,
                'absent_days': agg['absent_days'],
                'late_days': late_days,
                'late_minutes': agg['late_minutes'],
                'avg_late_minutes': _per(agg['late_minutes'], late_days),
                'worked_hours': agg['worked_hours'],
                'effective_hours': agg['effective_hours'],
                'avg_worked_hours': _per(agg['worked_hours'], attended),
                'avg_effective_hours': _per(agg['effective_hours'], attended),
                'presence_rate': _pct(attended, agg['required_days']),
                'missed_punches': agg['missed_punches'],
            },
            lines=[{
                'name': ind.name,
                'metric': ind.metric,
                'value': None if value is None else round(value, 1),
                'target': target,
                'achievement': None if ach is None else round(ach, 1),
                'weight': weight,
                'contribution': None if contribution is None
                else round(contribution, 1),
            } for ind, value, ach, weight, contribution, target in lines],
            history=list(reversed(history)),
        )
        profile['badges'] = self._badges(profile)
        profile['badges_unlocked'] = sum(
            1 for b in profile['badges'] if b['unlocked'])
        return profile

    @staticmethod
    def _badges(p):
        """ثمانية إنجازات، لكلٍّ تقدُّمُه نحو شرطه - لا «مقفل» بلا سبب."""
        q, att = p['delivery'], p['attendance']
        target_days = p['active_days'] if p['target'] else 0

        def progress(value, goal):
            if value is None or not goal:
                return 0
            return max(0, min(100, round(value / goal * 100)))

        checks = {
            'target': (p['hit'], progress(p['orders_per_day'], p['target'])),
            'streak': (target_days >= 5 and p['days_hit'] is not None
                       and p['days_hit'] >= 0.8 * target_days,
                       progress(p['days_hit'], 0.8 * target_days)
                       if target_days else 0),
            'top': (bool(p['rank']) and p['rank'] <= 3,
                    100 if p['rank'] and p['rank'] <= 3 else progress(
                        3, p['rank']) if p['rank'] else 0),
            'ontime': (q['ontime_rate'] is not None
                       and q['ontime_rate'] >= 98,
                       progress(q['ontime_rate'], 98)),
            'fast': (q['fast30_rate'] is not None and q['fast30_rate'] >= 95,
                     progress(q['fast30_rate'], 95)),
            'clean': (bool(q['pushed']) and not q['negative_feedback_orders']
                      and not q['premarked_orders']
                      and not q['major_delay_orders'],
                      100 if q['pushed'] and not (
                          q['negative_feedback_orders']
                          or q['premarked_orders']
                          or q['major_delay_orders']) else 0),
            'punctual': (att['present_days'] >= 5 and not att['late_days'],
                         progress(att['present_days'], 5)
                         if not att['late_days'] else 0),
            'attendance': (bool(att['required_days'])
                           and not att['absent_days']
                           and att['present_days'] >= att['required_days'],
                           progress(att['present_days'],
                                    att['required_days'])),
        }
        tiers = {'target': 'gold', 'streak': 'gold', 'top': 'gold',
                 'ontime': 'silver', 'fast': 'silver', 'clean': 'silver',
                 'punctual': 'bronze', 'attendance': 'bronze'}
        return [{
            'key': key,
            'unlocked': bool(checks[key][0]),
            'progress': 100 if checks[key][0] else checks[key][1],
            'tier': tiers[key],
        } for key in BADGES]

    # ------------------------------------------------------------ الحالة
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

    def _attendance_day(self, day, platform_id, store=False):
        """حضور يومٍ واحد - آخر يوم في المدى: من دخل ومتى، ومن تأخر، ومن غاب.

        سؤال المشرف كل صباح، فلا يُترك لقائمةٍ تُفتح وتُرشَّح.
        """
        Daily = self.env['courier.kpi.daily']
        now = fields.Datetime.now()
        # الثالثة فجراً: ورديات اليوم كلها لم تبدأ، ومن يعمل الآن في وردية
        # الأمس الليلية (16:00-04:00). فاليوم الجاري يضمّ ورديات الأمس التي
        # لم تنتهِ - وإلا بدت اللوحة فارغةً والمناديب في الشارع.
        dates = [('date', '=', day)]
        if day == fields.Date.context_today(self):
            dates = ['|', ('date', '=', day),
                     '&', ('date', '=', day - timedelta(days=1)),
                     ('shift_end', '>', now)]
        domain = dates + [('company_id', 'in', self.env.companies.ids),
                          '|', ('required_days', '>', 0),
                          ('present_days', '>', 0)]
        if platform_id:
            domain.append(('platform_id', '=', platform_id))
        if store:
            domain.append(('account_id.store', '=', store))
        rows = []
        for line in Daily.search(domain, limit=500):
            # من لم يبصم ووردتيه لم تنتهِ ليس غائباً بعد: لم تبدأ، أو بدأت
            # ولم يدخل - يُنتظر حتى نهايتها.
            if line.late_count:
                status = 'late'
            elif line.present_days:
                status = 'present'
            elif not line.shift_ended:
                status = 'upcoming' if line.shift_start \
                    and now < line.shift_start else 'waiting'
            else:
                status = 'absent'
            missing_out = bool(line.check_in and not line.check_out
                               and line.shift_ended)
            local = lambda moment: fields.Datetime.context_timestamp(
                self, moment).strftime('%H:%M') if moment else ''
            rows.append({
                'id': line.id,
                'employee_id': line.employee_id.id or False,
                'name': line.employee_id.display_name
                or line.account_id.name or line.account_id.external_ref,
                'platform': line.platform_id.name,
                'store': line.account_id.store or '',
                'shift': line.shift or '',
                'check_in': local(line.check_in),
                'check_out': local(line.check_out),
                'shift_window': '%s–%s' % (local(line.shift_start),
                                           local(line.shift_end))
                if line.shift_start else '',
                # وردية الأمس التي ما زالت جارية.
                'carried': line.date != day,
                'late_minutes': line.late_minutes,
                'early_minutes': line.early_leave_minutes,
                'worked_hours': line.worked_hours,
                'effective_hours': line.effective_hours,
                'status': status,
                'status_text': line.attendance_status or '',
                'missing_out': missing_out,
            })
        order = {'late': 0, 'absent': 1, 'waiting': 2, 'present': 3,
                 'upcoming': 4}
        rows.sort(key=lambda r: (order[r['status']], r['check_in'] or '99',
                                 r['name'] or ''))
        count = lambda *states: sum(1 for r in rows if r['status'] in states)
        return {
            'date': fields.Date.to_string(day),
            'rows': rows,
            'scheduled': len(rows),
            'present': count('present', 'late'),
            'late': count('late'),
            'absent': count('absent'),
            'waiting': count('waiting'),
            'upcoming': count('upcoming'),
            'carried': sum(1 for r in rows if r['carried']),
            'missing_out': sum(1 for r in rows if r['missing_out']),
        }

    @staticmethod
    def _days(start, end):
        day = start
        while day <= end:
            yield day
            day += timedelta(days=1)
