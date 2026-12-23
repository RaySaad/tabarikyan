# -*- coding: utf-8 -*-
"""رابح (nozomtech): نظامٌ تجمع فيه الشركة بيانات جاهز وكيتا وهنقرستيشن.

أودو يسجّل الدخول بنفسه باسم المستخدم وكلمة المرور، ويأخذ رمز دخولٍ يصلح
للخوادم الثلاثة: جاهز على عنوان الموقع نفسه، وكيتا على api-<الموقع>،
وهنقرستيشن على api-<الموقع>-hunger. خادم كيتا يريد الرمز مسجَّلاً عنده
(register_login) كما يفعل الموقع بعد الدخول. إن انتهى الرمز (ردٌّ 401)
سجّل الدخول من جديد مرةً واحدة وأعاد الطلب - لا يحتاج أحداً.

ملاحظة: يبدو أن رابح يُبقي جلسةً واحدة للمستخدم، فدخول أودو يُخرج الموقع
المفتوح بالحساب نفسه والعكس. الأفضل مستخدمٌ خاصٌّ لأودو.

ما يُسحب (عُرف من صفحات رابح، 2026-12-23):
- جاهز: «بيانات السائقين» (الإقامة كاملة والجوال)، و«المستهدف» ليومٍ
  واحد: طلبات كل سائقٍ في ذلك اليوم.
- كيتا: «بيانات المناديب» (الإقامة والجوال والمدينة والحالة)، و«الطلبات»
  طلباً طلباً: تُجمع هنا لكل مندوبٍ في يومه - المسلَّم والملغى والمتأخر
  ومدد التوصيل.
- هنقرستيشن: «بيانات السائقين» (الجوال والمدينة، بلا إقامة)، و«أداء
  المندوبين» ليومٍ واحد: المكتمل والملغى والساعات المخططة والفعلية.

الصفوف تُكتب بأسماء المفاتيح الموحّدة (adapters)، فتدخل من دفعات الاستيراد
نفسها التي يدخل منها الوكيل والملف: الربط بالموظف والإعادة والسجل كما هي.
"""
import datetime as dt
import logging
from urllib.parse import urlsplit

import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .adapters import RIYADH

_logger = logging.getLogger(__name__)

TIMEOUT = 60
MAX_PAGES = 60
MAX_BACKFILL_DAYS = 62
PLATFORMS = {
    # المفتاح: (رمز المنصة، اسمها، صيغة البيانات، اللون)
    'jahez': ('jahez', 'Jahez', 'rabeh_jahez', 1),
    'keeta': ('keeta_rabeh', 'Keeta', 'rabeh_keeta', 3),
    'hunger': ('hungerstation', 'HungerStation', 'rabeh_hunger', 2),
}


class RabehError(UserError):
    pass


def api_urls(site):
    """عنوان الموقع ← (جاهز، كيتا، هنقرستيشن). tabarikyan.nozomtech.com ←
    api-tabarikyan.nozomtech.com وapi-tabarikyan-hunger.nozomtech.com."""
    site = (site or '').strip().rstrip('/')
    if not site:
        return '', '', ''
    if '://' not in site:
        site = 'https://' + site
    parts = urlsplit(site)
    host = parts.hostname or ''
    head, _dot, tail = host.partition('.')
    base = '%s://%s' % (parts.scheme or 'https', host)
    if not tail:
        return base, base, base
    return (base,
            '%s://api-%s.%s' % (parts.scheme or 'https', head, tail),
            '%s://api-%s-hunger.%s' % (parts.scheme or 'https', head, tail))


def _rows(payload):
    """قائمة الصفوف أينما وضعها الخادم: data أو data.records أو results."""
    if not isinstance(payload, dict):
        return []
    data = payload.get('data')
    if isinstance(data, dict):
        data = data.get('records') or data.get('results') or []
    if data is None:
        data = payload.get('results')
    return data if isinstance(data, list) else []


def _pages(payload):
    data = payload.get('data') if isinstance(payload, dict) else None
    pag = (data.get('pagination') if isinstance(data, dict) else None) \
        or (payload.get('pagination') if isinstance(payload, dict) else None) \
        or {}
    return int(pag.get('total_pages') or pag.get('totalPages') or 1)


def _number(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- الصفوف
def jahez_staff(row):
    return {
        'courierid': row.get('Id'),
        'name': row.get('DriverName'),
        'identitymasked': row.get('residencyNumber'),
        'mobilemasked': row.get('PhoneNumber'),
        # «نشط» / «غير نشط»
        'status': 'left' if 'غير' in str(row.get('active') or '')
        else 'active',
    }


def jahez_daily(row):
    return {
        'courierid': row.get('Id'),
        'ridername': row.get('DriverName'),
        'ordersdelivered': int(_number(row.get('NoOrder'))),
    }


def keeta_staff(entry):
    row = entry.get('couriers_data') if isinstance(
        entry.get('couriers_data'), dict) else entry
    return {
        'courierid': row.get('courier_id'),
        'name': row.get('full_name'),
        'identitymasked': row.get('iqama_number'),
        'mobilemasked': row.get('mobile'),
        'city': row.get('city_name'),
        # «فى الخدمة» / «مستقيل»
        'status': 'left' if 'مستقيل' in str(row.get('job_status_name') or '')
        else 'active',
    }


def keeta_daily(orders):
    """طلبات يومٍ ← سطرٌ لكل مندوب: المسند كلُّه، والمسلَّم «وصل»، والملغى،
    والمتأخر (overtime)، والمسلَّم خلال 30 و20 دقيقة، ومتوسط مدة التوصيل."""
    per = {}
    for order in orders:
        ref = order.get('courierID')
        if not ref:
            continue
        line = per.setdefault(ref, {
            'name': order.get('courierName'), 'pushed': 0, 'delivered': 0,
            'cancelled': 0, 'late': 0, 'in30': 0, 'in20': 0, 'minutes': 0.0})
        line['pushed'] += 1
        status = str(order.get('status') or '')
        if 'ملغ' in status:
            line['cancelled'] += 1
            continue
        if 'وصل' not in status:
            continue
        line['delivered'] += 1
        minutes = _number(order.get('deliveryTime'))
        line['minutes'] += minutes
        line['late'] += 1 if _number(order.get('overtime')) > 0 else 0
        line['in30'] += 1 if minutes and minutes <= 30 else 0
        line['in20'] += 1 if minutes and minutes <= 20 else 0
    rows = []
    for ref, line in per.items():
        delivered = line['delivered']
        rows.append({
            'courierid': ref,
            'ridername': line['name'],
            'orderspushed': line['pushed'],
            'ordersdelivered': delivered,
            'orderscancelled': line['cancelled'],
            'lateorders': line['late'],
            'orders30min': line['in30'],
            'fast20mindeliveryorderratio':
                line['in20'] / delivered if delivered else 0,
            'avgdeliverydurationperorder':
                line['minutes'] / delivered if delivered else 0,
        })
    return rows


def hunger_staff(row):
    city = row.get('city')
    if isinstance(city, dict):
        city = city.get('name') or city.get('city_name')
    return {
        'courierid': row.get('employee_id'),
        'name': row.get('name'),
        'mobilemasked': row.get('phone_number'),
        'city': city,
    }


def hunger_daily(row, ongoing=False):
    """ongoing: يومٌ لم ينتهِ - من لم يعمل فيه بعدُ لم تبدأ ورديته، فلا
    يُعدّ مجدولاً غائباً حتى ينتهي اليوم (ويُعاد سحبه غداً)."""
    planned = _number(row.get('planned_working_hours'))
    worked = _number(row.get('actual_working_hours'))
    if ongoing and not worked:
        planned = 0.0
    return {
        'courierid': row.get('rider_id'),
        'ridername': row.get('rider_name'),
        'ordersdelivered': int(_number(row.get('completed_deliveries'))),
        'orderscancelled': int(_number(row.get('cancelled_deliveries'))),
        'requiredhours': planned,
        'workedhours': worked,
        'requireddays': 1 if planned else 0,
        'presentdays': 1 if worked else 0,
    }


class CourierKpiRabeh(models.Model):
    _name = 'courier.kpi.rabeh'
    _description = 'Rabeh Connection'

    name = fields.Char(default='Rabeh', required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company,
        help='Couriers and daily data from Rabeh are filed under it.')
    url = fields.Char(
        string='Rabeh Address', required=True,
        default='https://tabarikyan.nozomtech.com',
        help='The address you open Rabeh at. Keeta and HungerStation are read '
             'from its api- servers.')
    jahez_url = fields.Char(compute='_compute_urls', string='Jahez Server')
    keeta_url = fields.Char(compute='_compute_urls', string='Keeta Server')
    hunger_url = fields.Char(compute='_compute_urls',
                             string='HungerStation Server')
    username = fields.Char(string='Username',
                           groups='courier_kpi.group_kpi_manager')
    password = fields.Char(string='Password',
                           groups='courier_kpi.group_kpi_manager')
    token = fields.Char(copy=False, groups='base.group_system')
    days_back = fields.Integer(
        string='Days to Refresh', default=2,
        help='Each run reads today and this many days before it: numbers of '
             'a day keep changing on the platforms for a while.')
    jahez_platform_id = fields.Many2one(
        'courier.kpi.platform', string='Jahez Platform', ondelete='set null')
    keeta_platform_id = fields.Many2one(
        'courier.kpi.platform', string='Keeta Platform', ondelete='set null')
    hunger_platform_id = fields.Many2one(
        'courier.kpi.platform', string='HungerStation Platform',
        ondelete='set null')
    state = fields.Selection(
        [('new', 'Not Run Yet'), ('ok', 'Working'),
         ('login', 'Login Refused'), ('error', 'Error')],
        string='Status', default='new', readonly=True, copy=False)
    message = fields.Text(string='Last Result', readonly=True, copy=False)
    last_run_at = fields.Datetime(string='Last Run', readonly=True,
                                  copy=False)
    backfill_from = fields.Date(string='Pull From')
    backfill_to = fields.Date(string='Pull To')

    @api.depends('url')
    def _compute_urls(self):
        for rec in self:
            rec.jahez_url, rec.keeta_url, rec.hunger_url = api_urls(rec.url)

    # ------------------------------------------------------------ الاتصال
    def _login(self):
        self.ensure_one()
        me = self.sudo()
        if not me.username or not me.password:
            raise RabehError(_('Enter the Rabeh username and password.'))
        try:
            reply = requests.post(
                self.jahez_url + '/api/login', timeout=TIMEOUT,
                json={'username': me.username, 'password': me.password})
        except requests.RequestException as exc:
            raise RabehError(_('Rabeh did not answer: %s', exc)) from exc
        if reply.status_code in (400, 401, 403, 404):
            me.write({'token': False, 'state': 'login'})
            raise RabehError(_('Rabeh refused the username or password.'))
        if reply.status_code >= 400:
            raise RabehError(_('Rabeh answered %s to the login.',
                               reply.status_code))
        try:
            token = (reply.json() or {}).get('access_token')
        except ValueError:
            token = None
        if not token:
            raise RabehError(_('Rabeh logged in but sent no access token.'))
        me.token = token
        self._register_keeta(token)
        return token

    def _register_keeta(self, token):
        """كما يفعل موقع رابح بعد الدخول: خادم كيتا لا يقبل الرمز حتى يُسجَّل
        عنده (register_login)، وإلا ردّ بـ401. يُسجَّل إن كانت للشركة كيتا
        في «company_access»، أو إن لم يُعرف ذلك."""
        if not self.keeta_platform_id:
            return
        headers = {'Authorization': 'Bearer ' + token}
        access = {}
        try:
            reply = requests.get(self.jahez_url + '/api/company_access',
                                 headers=headers, timeout=TIMEOUT)
            if reply.status_code < 400:
                access = (reply.json() or {}).get('access_map') or {}
        except (requests.RequestException, ValueError, AttributeError):
            access = {}
        if access and not access.get('keeta'):
            return
        try:
            reply = requests.get(self.keeta_url + '/api/register_login',
                                 headers=headers, timeout=TIMEOUT)
            if reply.status_code >= 400:
                _logger.warning('Rabeh: Keeta register_login answered %s',
                                reply.status_code)
        except requests.RequestException as exc:
            _logger.warning('Rabeh: Keeta register_login failed: %s', exc)

    def _get(self, base, path, params=None):
        """طلبٌ برمز الدخول، وتسجيل دخولٍ جديد مرةً واحدة إن انتهى الرمز."""
        self.ensure_one()
        me = self.sudo()
        for attempt in (1, 2):
            token = me.token or self._login()
            try:
                reply = requests.get(
                    base + path, params=params or {}, timeout=TIMEOUT,
                    headers={'Authorization': 'Bearer ' + token})
            except requests.RequestException as exc:
                raise RabehError(_('Rabeh did not answer: %s', exc)) from exc
            if reply.status_code == 401 and attempt == 1:
                me.token = False
                continue
            if reply.status_code == 401 and base == self.keeta_url:
                raise RabehError(_(
                    'Keeta refused this Rabeh user even after a new login: '
                    'check that the user opens Keeta on the Rabeh site.'))
            if reply.status_code >= 400:
                raise RabehError(_('Rabeh answered %(code)s on %(path)s.',
                                   code=reply.status_code, path=path))
            try:
                return reply.json()
            except ValueError as exc:
                raise RabehError(_('Rabeh sent an unreadable answer on %s.',
                                   path)) from exc
        raise RabehError(_('Rabeh refused the access token.'))

    def _all(self, base, path, params=None, size=500):
        rows = []
        for number in range(1, MAX_PAGES + 1):
            payload = self._get(base, path, dict(params or {},
                                                 page_number=number,
                                                 page_size=size))
            batch = _rows(payload)
            rows.extend(batch)
            if not batch or number >= _pages(payload):
                break
        return rows

    # ------------------------------------------------------------ السحب
    def _fetch_staff(self, key):
        if key == 'jahez':
            return [jahez_staff(r) for r in self._all(
                self.jahez_url, '/api/report/Driver Data', {'lang': 'ar'})]
        if key == 'keeta':
            return [keeta_staff(r) for r in self._all(
                self.keeta_url, '/api/couriers_data', {'lang': 'ar'})]
        # هنقرستيشن تحدّ الصفحة بمئة.
        return [hunger_staff(r) for r in self._all(
            self.hunger_url, '/api/drivers_details', {'lang': 'ar'},
            size=100)]

    def _fetch_daily(self, key, day):
        iso = day.isoformat()
        if key == 'jahez':
            return [jahez_daily(r) for r in self._all(
                self.jahez_url, '/api/report/target',
                {'date_from': iso, 'date_to': iso, 'target_type': 'order'})]
        if key == 'keeta':
            return keeta_daily(self._all(
                self.keeta_url, '/api/orders_data',
                {'date_from': iso, 'date_to': iso, 'lang': 'ar'}))
        ongoing = day >= dt.datetime.now(RIYADH).date()
        return [hunger_daily(r, ongoing) for r in self._all(
            self.hunger_url, '/api/drivers_performance',
            {'date_from': iso, 'date_to': iso, 'lang': 'ar'})]

    def _platforms(self):
        return [(key, platform) for key, platform in (
            ('jahez', self.jahez_platform_id),
            ('keeta', self.keeta_platform_id),
            ('hunger', self.hunger_platform_id)) if platform]

    def _run(self, days):
        """المناديب ثم أيامهم، منصةً منصة. تعثُّر منصةٍ لا يوقف غيرها."""
        self.ensure_one()
        Batch = self.env['courier.kpi.batch'].with_company(self.company_id)
        lines, failed = [], False
        for key, platform in self._platforms():
            try:
                staff = self._fetch_staff(key)
                Batch._receive(platform, 'staff', staff, 'api',
                               company=self.company_id)
                counts = []
                for day in days:
                    rows = self._fetch_daily(key, day)
                    Batch._receive(platform, 'daily', rows, 'api', day=day,
                                   company=self.company_id)
                    counts.append('%s: %d' % (day.isoformat(), len(rows)))
                lines.append(_('%(platform)s: %(staff)s couriers; %(days)s',
                               platform=platform.name, staff=len(staff),
                               days=', '.join(counts)))
                # المهمة المجدولة تحفظ كل منصةٍ وحدها: تعثُّر ما بعدها لا
                # يُضيّع ما سُحب. والزر يبقى معاملةً واحدة.
                if not self.env.context.get('kpi_no_commit'):
                    self.env.cr.commit()
            except RabehError as exc:
                failed = True
                lines.append('%s: %s' % (platform.name, exc.args[0]))
                if self.sudo().state == 'login':
                    break
        state = self.sudo().state if failed and self.sudo().state == 'login' \
            else ('error' if failed else 'ok')
        self.sudo().write({'state': state, 'message': '\n'.join(lines),
                           'last_run_at': fields.Datetime.now()})
        return not failed

    def _days(self, start=None, end=None):
        today = dt.datetime.now(RIYADH).date()
        if not start:
            start = today - dt.timedelta(days=max(0, self.days_back))
            end = today
        return [start + dt.timedelta(days=n)
                for n in range((end - start).days + 1)]

    # ------------------------------------------------------------ الأزرار
    def action_test(self):
        self.ensure_one()
        self.sudo().token = False
        self._login()
        self.sudo().write({'state': 'ok',
                           'message': _('Logged in to Rabeh.')})
        return self._notify(_('Logged in to Rabeh.'), 'success')

    def action_sync(self):
        self.ensure_one()
        ok = self.with_context(kpi_no_commit=True)._run(self._days())
        return self._notify(self.message, 'success' if ok else 'warning')

    def action_backfill(self):
        self.ensure_one()
        if not self.backfill_from or not self.backfill_to \
                or self.backfill_to < self.backfill_from:
            raise UserError(_('Choose the first and last day to pull.'))
        if (self.backfill_to - self.backfill_from).days + 1 \
                > MAX_BACKFILL_DAYS:
            raise UserError(_('Pull at most %s days at once.',
                              MAX_BACKFILL_DAYS))
        ok = self.with_context(kpi_no_commit=True)._run(
            self._days(self.backfill_from, self.backfill_to))
        return self._notify(self.message, 'success' if ok else 'warning')

    def _notify(self, message, kind):
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'message': message, 'type': kind,
                           'sticky': kind != 'success',
                           'next': {'type': 'ir.actions.client',
                                    'tag': 'soft_reload'}}}

    @api.model
    def _cron_sync(self):
        for rec in self.sudo().search([]):
            if not rec.username or not rec.password:
                continue
            try:
                rec._run(rec._days())
            except Exception as exc:  # منصةٌ معطوبة لا توقف المهمة
                _logger.exception('Rabeh sync failed')
                self.env.cr.rollback()
                rec.write({'state': 'error', 'message': str(exc),
                           'last_run_at': fields.Datetime.now()})
                self.env.cr.commit()

    # ------------------------------------------------------------ الإعداد
    @api.model
    def _ensure_setup(self):
        """المنصات الثلاث واتصال رابح لكل شركةٍ عندها منصة، بلا تكرار."""
        Platform = self.env['courier.kpi.platform'].sudo().with_context(
            active_test=False, kpi_no_recompute=True)
        keemart = self.env.ref('courier_kpi.platform_keeta',
                               raise_if_not_found=False)
        company = (keemart and keemart.company_id) or self.env.company
        # منصة البوابة اسمها الأصلي «Keeta» وهي كيمارت: كيتا منصةٌ أخرى في
        # رابح، فلا يحمل الاثنان اسماً واحداً. اسمٌ غيّره المستخدم يبقى.
        if keemart and keemart.with_context(lang='en_US').name == 'Keeta':
            keemart.sudo().with_context(lang='en_US').name = 'Keemart'
        found = {}
        for key, (code, name, adapter, color) in PLATFORMS.items():
            platform = Platform.search([('code', '=', code)], limit=1)
            if not platform:
                platform = Platform.create({
                    'name': name, 'code': code, 'adapter': adapter,
                    'color': color, 'orders_basis': 'day',
                    'company_id': company.id, 'sequence': 20})
            found[key] = platform
        rabeh = self.sudo().with_context(active_test=False).search(
            [('company_id', '=', company.id)], limit=1)
        if not rabeh:
            rabeh = self.sudo().create({'company_id': company.id})
        rabeh.write({
            'jahez_platform_id': rabeh.jahez_platform_id.id
            or found['jahez'].id,
            'keeta_platform_id': rabeh.keeta_platform_id.id
            or found['keeta'].id,
            'hunger_platform_id': rabeh.hunger_platform_id.id
            or found['hunger'].id,
        })
        return rabeh
