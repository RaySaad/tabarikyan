# -*- coding: utf-8 -*-
""""العميل لا يرد" محاولةٌ تُسجَّل - لا إخفاقٌ يُغلق - عند تاجرٍ يُمهِل.

كان الاختيار يُغلق الطلب "تعذّر التسليم" لحظتَها. ولتاجر الشرائح هذا
خسارة: عميلٌ مشغولٌ ساعةً يخسر شريحته، والتاجر يعيد الطلب من أوّله.
فصار لكل تاجرٍ مهلةٌ بالأيام (صفرٌ = السلوك القديم كما هو):

* أول "لا يرد" يفتح المهلة: تنتهي بنهاية اليوم الأخير **بتوقيت
  الرياض** - أول محاولة الأحد ومهلة ثلاثة أيام = تُغلق ليلة الثلاثاء.
* الطلب يبقى مع مندوبه في قائمة "بانتظار رد العميل"، **ولا يشغله**:
  رجلٌ يُحسب مشغولاً ثلاثة أيام بطلبٍ واحد يخرج من الأسطول.
* كل محاولةٍ تُسجَّل بوقتها وموقعه، ويُبلَّغ العميل برسالةٍ في اليوم.
* كل صباحٍ يُذكَّر المندوب بمن لم يتّصل به اليوم.
* اليومُ الذي يمضي بلا محاولة لا يُغلق الطلب على العميل: يُرفع إلى
  المشرف. فالإغلاق التلقائي لا يكون إلا بعد محاولةٍ في كل يوم.

والحالةُ نفسها لا تتغيّر ("استلم - في الطريق"): حالةٌ جديدة تكسر
ربط الوسطاء والتجّار الذين يقرؤون قائمة الحالات المعروفة.
"""
import logging
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .delivery_order import FALLBACK_TZ

_logger = logging.getLogger(__name__)

# حدٌّ أعلى للمهلة: أسبوعٌ يكفي أيَّ عميلٍ يريد شحنته، وما فوقه
# بضاعةٌ تبقى في عهدة المندوب بلا نهاية.
MAX_FOLLOWUP_DAYS = 7
# ساعةُ التذكير صباحاً بتوقيت الرياض - قبلها لا يُوقظ أحد.
REMINDER_HOUR = 9
# اليومُ هنا يومُ الرياض، لا منطقةُ المستخدم: المجدول يعمل باسم
# مستخدم النظام، ومنطقته قد تكون أيَّ شيء - فتنتقل نهاية المهلة
# ساعاتٍ بحسب من شغّلها.
FOLLOWUP_TZ = FALLBACK_TZ
NO_ANSWER = 'customer_no_answer'


def _tz():
    return pytz.timezone(FOLLOWUP_TZ)


def local_date(value):
    """تاريخ الرياض لوقتٍ مخزَّن (UTC ساذج)."""
    return pytz.utc.localize(value).astimezone(_tz()).date()


def local_midnight_utc(day):
    """منتصف ليل يومٍ بتوقيت الرياض، معبَّراً عنه بـUTC ساذج."""
    start = _tz().localize(datetime.combine(day, time.min))
    return start.astimezone(pytz.utc).replace(tzinfo=None)


class ResPartnerFollowup(models.Model):
    _inherit = 'res.partner'

    qd_no_answer_days = fields.Integer(
        string='Days to keep calling an unreachable customer', default=0,
        groups='quick_delivery.group_qd_manager',
        help='0 = "The customer does not answer" closes the order as failed '
             'at once. 3 = the order stays with its driver, who calls again '
             'every day; at the end of the third day (Riyadh time) with no '
             'answer it closes as failed by itself. A day the driver skips '
             'goes to the supervisor instead.')

    @api.constrains('qd_no_answer_days')
    def _check_qd_no_answer_days(self):
        for rec in self:
            days = rec.sudo().qd_no_answer_days
            if days < 0 or days > MAX_FOLLOWUP_DAYS:
                raise ValidationError(_('The days to keep calling the customer '
                                        'run from 0 to %d.')
                                      % MAX_FOLLOWUP_DAYS)


class QuickDeliveryContactAttempt(models.Model):
    """محاولة اتصالٍ لم يُردَّ عليها - أثرٌ لا يُعدَّل."""
    _name = 'quick.delivery.contact.attempt'
    _description = 'Customer contact attempt'
    _order = 'id asc'

    order_id = fields.Many2one('quick.delivery.order', string='Order',
                               required=True, ondelete='cascade', index=True)
    driver_id = fields.Many2one('quick.delivery.driver', string='Driver',
                                ondelete='set null', index=True)
    at = fields.Datetime(string='Time', required=True,
                         default=fields.Datetime.now)
    day_no = fields.Integer(string='Day', required=True, default=1)
    lat = fields.Float(string='Lat', digits=(10, 7))
    lng = fields.Float(string='Lng', digits=(10, 7))
    note = fields.Char(string='Note')


class QuickDeliveryOrderFollowup(models.Model):
    _inherit = 'quick.delivery.order'

    qd_awaiting_customer = fields.Boolean(
        string='Awaiting the customer', readonly=True, copy=False,
        index=True,
        help='The customer did not answer: the order stays with its driver, '
             'who calls again each day. It does not keep the driver busy.')
    qd_followup_days = fields.Integer(
        string='Days to keep calling', readonly=True, copy=False,
        help='Fixed from the merchant card at the first attempt.')
    qd_followup_until = fields.Datetime(
        string='Calling ends at', readonly=True, copy=False, index=True)
    qd_followup_missed = fields.Boolean(
        string='A calling day was skipped', readonly=True, copy=False,
        index=True,
        help='A day passed with no attempt by the driver - the order is not '
             'closed by itself until the supervisor decides.')
    qd_followup_ack_day = fields.Integer(
        string='Skipped days accepted up to', readonly=True, copy=False)
    qd_followup_reminded_on = fields.Date(
        string='Driver reminded on', readonly=True, copy=False)
    qd_contact_attempt_ids = fields.One2many(
        'quick.delivery.contact.attempt', 'order_id',
        string='Contact attempts', readonly=True)
    qd_contact_attempt_count = fields.Integer(
        string='Number of contact attempts', compute='_compute_qd_followup_info')
    qd_followup_day = fields.Integer(
        string='Calling day', compute='_compute_qd_followup_info')
    qd_followup_label = fields.Char(
        string='Follow-up', compute='_compute_qd_followup_info')

    # ------------------------------------------------------------------
    @api.depends('qd_awaiting_customer', 'qd_followup_days',
                 'qd_followup_until', 'qd_contact_attempt_ids')
    def _compute_qd_followup_info(self):
        today = local_date(fields.Datetime.now())
        for rec in self:
            attempts = rec.qd_contact_attempt_ids
            rec.qd_contact_attempt_count = len(attempts)
            rec.qd_followup_day = rec._qd_followup_day_of(today) \
                if attempts else 0
            if rec.qd_awaiting_customer:
                rec.qd_followup_label = _(
                    'Awaiting the customer - day %(day)s of %(days)s, '
                    '%(count)s attempts') % {
                    'day': rec.qd_followup_day,
                    'days': rec.qd_followup_days,
                    'count': len(attempts)}
            else:
                rec.qd_followup_label = ''

    def _qd_followup_start(self):
        self.ensure_one()
        first = self.qd_contact_attempt_ids[:1]
        return local_date(first.at) if first else None

    def _qd_followup_day_of(self, day):
        """رقم اليوم في المهلة (١ أولها) - محصوراً بين ١ وعدد أيامها."""
        self.ensure_one()
        start = self._qd_followup_start()
        if not start:
            return 1
        number = (day - start).days + 1
        return max(1, min(number, self.qd_followup_days or number))

    def _qd_followup_applies(self, now=None):
        """هل يُمهَل هذا الطلب بدل أن يُغلق؟

        لا قبل الاستلام: البضاعة ما زالت في الفرع، وحجزُها ثلاثة أيام
        باسم مندوبٍ لم يأخذها لا معنى له. ولا بعد انقضاء المهلة.

        ولا لطرد المستودع: له طريقُه - يرجع آخر اليوم لحمولة الغد - وحمولةٌ
        فيها طردٌ ينتظر أياماً لا تتوازن فلا تُقفل.
        """
        self.ensure_one()
        if self.state != 'picked_up' or self.is_sandbox or self.is_warehouse:
            return False
        if self.qd_followup_until:
            return (now or fields.Datetime.now()) < self.qd_followup_until
        return self.client_id.sudo().qd_no_answer_days > 0

    # ------------------------------------------------------------------
    # المندوب
    # ------------------------------------------------------------------
    def _qd_log_no_answer(self, driver, lat=None, lng=None, note=None):
        """محاولةٌ تُسجَّل والطلبُ ينتقل إلى قائمة الانتظار."""
        self.ensure_one()
        if self.driver_id != driver:
            raise UserError(_('This order is not yours.'))
        now = fields.Datetime.now()
        today = local_date(now)
        order = self.sudo()
        values = {'qd_awaiting_customer': True}
        if not order.qd_followup_until:
            days = order.client_id.qd_no_answer_days
            values.update({
                'qd_followup_days': days,
                'qd_followup_until': local_midnight_utc(
                    today + timedelta(days=days)),
                'qd_followup_missed': False,
                'qd_followup_ack_day': 0,
            })
        order.write(values)
        day_no = order._qd_followup_day_of(today) \
            if order.qd_contact_attempt_ids else 1
        first_today = not order.qd_contact_attempt_ids.filtered(
            lambda rec: rec.day_no == day_no)
        self.env['quick.delivery.contact.attempt'].sudo().create({
            'order_id': order.id,
            'driver_id': driver.id,
            'at': now,
            'day_no': day_no,
            'lat': lat or 0.0,
            'lng': lng or 0.0,
            'note': (note or '').strip()[:250] or False,
        })
        if first_today:
            order._qd_queue_no_answer_message(day_no)
        driver.sudo()._qd_refresh_status()
        order._notify_dashboard()
        _logger.info('الطلب %s: العميل لا يرد - محاولة %d (اليوم %d من %d) '
                     'من %s.', order.name, len(order.qd_contact_attempt_ids),
                     day_no, order.qd_followup_days, driver.name)
        return order._qd_followup_payload()

    def _qd_resume_followup(self, driver):
        """العميل ردّ: يعود الطلب طلبَه الحالي ليُكمل التسليم."""
        self.ensure_one()
        if self.driver_id != driver:
            raise UserError(_('This order is not yours.'))
        if not self.qd_awaiting_customer or self.state != 'picked_up':
            raise UserError(_('This order is not waiting for the customer.'))
        self.sudo().write({'qd_awaiting_customer': False})
        driver.sudo()._qd_refresh_status()
        self._notify_dashboard()
        return True

    def _qd_followup_payload(self):
        """سطرٌ في قائمة "بانتظار رد العميل" على جوال المندوب."""
        self.ensure_one()
        today = local_date(fields.Datetime.now())
        day = self._qd_followup_day_of(today)
        attempts = self.qd_contact_attempt_ids
        last = attempts[-1:]
        return {
            'id': self.id,
            'tracking_number': self.name,
            'merchant_order_id': self.merchant_order_id,
            'client_name': self.client_id.name or '',
            'customer_name': self.customer_name,
            'customer_phone': self.customer_phone,
            'district': self.customer_district or '',
            'day': day,
            'days': self.qd_followup_days,
            'attempts': len(attempts),
            'tried_today': bool(attempts.filtered(
                lambda rec: rec.day_no == day)),
            'last_attempt_at': last.at.isoformat() + 'Z' if last else None,
            'until': (self.qd_followup_until.isoformat() + 'Z'
                      if self.qd_followup_until else None),
        }

    def _public_tracking_data(self):
        """صفحة العميل: لا عدّادَ دقائق يتأخّر عليه، بل دعوةٌ ليتّصل."""
        data = super()._public_tracking_data()
        waiting = bool(self.qd_awaiting_customer and self.state == 'picked_up')
        data['awaiting_customer'] = waiting
        if waiting:
            data['remaining_seconds'] = 0
        return data

    # ------------------------------------------------------------------
    # رسالة العميل
    # ------------------------------------------------------------------
    def _qd_followup_until_text(self):
        if not self.qd_followup_until:
            return ''
        last_day = local_date(self.qd_followup_until) - timedelta(days=1)
        return last_day.strftime('%d/%m/%Y')

    def _qd_queue_no_answer_message(self, day_no):
        """رسالةٌ واحدة في اليوم - لا مع كل ضغطة."""
        self.ensure_one()
        if self.is_sandbox or not self.customer_phone:
            return
        channel = self.env['quick.delivery.channel'].sudo().search(
            [('no_answer_template', '!=', False)],
            order='sequence, id', limit=1)
        if not channel:
            return
        Message = self.env['quick.delivery.message'].sudo()
        if Message.search_count([('order_id', '=', self.id),
                                 ('kind', '=', 'no_answer'),
                                 ('sequence_no', '=', day_no)]):
            return
        body = self._qd_sms_body(channel.no_answer_template)\
            .replace('{driver_phone}', self.driver_id.phone or '')\
            .replace('{until}', self._qd_followup_until_text())
        Message.create({
            'order_id': self.id,
            'phone': self.customer_phone,
            'body': body,
            'kind': 'no_answer',
            'sequence_no': day_no,
        })

    # ------------------------------------------------------------------
    # الكتابة
    # ------------------------------------------------------------------
    def write(self, vals):
        # خروجُ الطلب من "في الطريق" (سُلّم، تعذّر، رجع للمستودع) يُنهي
        # الانتظار: علامةٌ باقية على طلبٍ مُغلق تُبقيه في قائمة المندوب.
        if vals.get('state') and vals['state'] != 'picked_up' \
                and 'qd_awaiting_customer' not in vals:
            vals = dict(vals, qd_awaiting_customer=False)
        return super().write(vals)

    # ------------------------------------------------------------------
    # المشرف
    # ------------------------------------------------------------------
    def _qd_followup_notes(self):
        self.ensure_one()
        stamps = ', '.join(
            pytz.utc.localize(rec.at).astimezone(_tz()).strftime('%d/%m %H:%M')
            for rec in self.qd_contact_attempt_ids)
        return _('No answer over %(days)s days - %(count)s attempts: '
                 '%(stamps)s') % {
            'days': self.qd_followup_days,
            'count': len(self.qd_contact_attempt_ids),
            'stamps': stamps}

    def action_qd_followup_fail(self):
        """إغلاقٌ بيد المشرف - قبل المهلة أو بعد يومٍ فائت."""
        for rec in self:
            if rec.state != 'picked_up' or not rec.qd_followup_until:
                raise UserError(_('Order %s is not in a customer follow-up.')
                                % rec.name)
            rec.action_mark_failed(failure_reason=NO_ANSWER,
                                   failure_notes=rec._qd_followup_notes())
        return True

    def action_qd_followup_accept_gap(self):
        """المشرف قبِل اليومَ الفائت: تمضي المهلة كما هي، وتُغلق في
        نهايتها إن لم يردّ العميل."""
        today = local_date(fields.Datetime.now())
        for rec in self:
            start = rec._qd_followup_start()
            elapsed = (today - start).days if start else 0
            rec.sudo().write({
                'qd_followup_missed': False,
                'qd_followup_ack_day': min(elapsed, rec.qd_followup_days),
            })
        return True

    # ------------------------------------------------------------------
    # المجدول
    # ------------------------------------------------------------------
    def _qd_followup_missing_days(self, today):
        """أيامٌ انقضت كاملةً بلا محاولة - بعد ما قبِله المشرف."""
        self.ensure_one()
        start = self._qd_followup_start()
        if not start:
            return []
        elapsed = min((today - start).days, self.qd_followup_days)
        tried = set(self.qd_contact_attempt_ids.mapped('day_no'))
        return [day for day in range(self.qd_followup_ack_day + 1,
                                     elapsed + 1) if day not in tried]

    @api.model
    def cron_customer_followup(self, now=None):
        """كل نصف ساعة: يُغلق ما انقضت مهلته، ويرفع اليوم الفائت،
        ويُذكّر المندوب صباحاً."""
        now = now or fields.Datetime.now()
        today = local_date(now)
        local_hour = pytz.utc.localize(now).astimezone(_tz()).hour
        orders = self.sudo().search([('qd_awaiting_customer', '=', True),
                                     ('state', '=', 'picked_up')])
        remind = defaultdict(lambda: self.sudo().browse())
        for order in orders:
            missing = order._qd_followup_missing_days(today)
            if order.qd_followup_until and now >= order.qd_followup_until:
                if missing:
                    if not order.qd_followup_missed:
                        order._qd_followup_flag(missing)
                    continue
                order.action_mark_failed(
                    failure_reason=NO_ANSWER,
                    failure_notes=order._qd_followup_notes())
                _logger.info('الطلب %s: أُغلق - لم يرد العميل خلال %d أيام.',
                             order.name, order.qd_followup_days)
                continue
            if missing and not order.qd_followup_missed:
                order._qd_followup_flag(missing)
            day = order._qd_followup_day_of(today)
            tried_today = order.qd_contact_attempt_ids.filtered(
                lambda rec, day=day: rec.day_no == day)
            if (local_hour >= REMINDER_HOUR and not tried_today
                    and order.driver_id
                    and order.qd_followup_reminded_on != today):
                remind[order.driver_id] |= order
        Push = self.env['quick.delivery.push'].sudo()
        for driver, batch in remind.items():
            Push._enqueue(
                driver,
                title=_('Customers waiting for your call'),
                body=_('%d orders are waiting for the customer to answer - '
                       'call them today.') % len(batch),
                url='/driver', kind='followup')
            batch.write({'qd_followup_reminded_on': today})
        if orders:
            self._notify_dashboard()

    def _qd_followup_flag(self, missing):
        self.ensure_one()
        self.write({'qd_followup_missed': True})
        _logger.warning('الطلب %s: يومٌ بلا محاولة اتصال (%s) - رُفع إلى '
                        'المشرف.', self.name, missing)


class QuickDeliveryDriverFollowup(models.Model):
    _inherit = 'quick.delivery.driver'

    def _qd_followup_orders(self):
        self.ensure_one()
        return self.env['quick.delivery.order'].sudo().search([
            ('driver_id', '=', self.id),
            ('qd_awaiting_customer', '=', True),
            ('state', '=', 'picked_up'),
        ], order='qd_followup_until asc, id asc')
