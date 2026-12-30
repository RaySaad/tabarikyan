# -*- coding: utf-8 -*-
"""لوحة التاجر: صفحةٌ واحدة وأبوابُ قراءةٍ لها.

**الحارس هنا لا في صلاحيات النموذج**: مستخدمُ البوابة لا يُعطى حقَّ
قراءة quick.delivery.order أصلاً. لو أُعطيه لقرأ من /web/dataset كلَّ
حقلٍ غير محصور - عمولةَ المندوب وصافيَ ربحنا وصورَ التسليم لغير
طلباته. فالقراءة كلها بـsudo، مقصورةً على client_id التاجر في النطاق
نفسه، وبقائمة حقولٍ مسمّاة لا بالسجلّ كلّه.
"""
import io
import json
import logging
from datetime import date, datetime, time, timedelta

import pytz

from odoo import fields, http
from odoo.http import request, Response
from odoo.addons.portal.controllers.web import Home
from odoo.addons.web.controllers.utils import is_user_internal
from odoo.addons.quick_delivery.controllers.main import (
    API_SECURITY_HEADERS, _transport_headers)

_logger = logging.getLogger(__name__)

FALLBACK_TZ = 'Asia/Riyadh'
PAGE_SIZE = 50
EXPORT_LIMIT = 50000
MAX_SPAN_DAYS = 366
OPEN_STATES = ('searching_driver', 'driver_assigned', 'arrived_at_store',
               'picked_up')
STATE_FILTERS = {
    'active': [('state', 'in', OPEN_STATES)],
    # عملاءُ لم يردّوا والمندوبُ يعاود الاتصال بهم - لتاجرٍ ضبط لهم مهلة.
    'awaiting': [('state', 'in', OPEN_STATES),
                 ('qd_awaiting_customer', '=', True)],
    'delivered': [('state', '=', 'delivered')],
    'failed': [('state', '=', 'failed')],
    'cancelled': [('state', '=', 'cancelled')],
}
LIST_FIELDS = ['name', 'merchant_order_id', 'create_date', 'store_name',
               'customer_name', 'customer_phone', 'state', 'driver_id',
               'payment_method', 'cod_amount', 'delivery_fee',
               'delivered_at', 'sla_deadline', 'is_sandbox',
               'qd_awaiting_customer', 'qd_followup_day', 'qd_followup_days',
               'qd_contact_attempt_count']

# عناوين ملف Excel باللغتين: الملف يُفتح خارج الصفحة فلا يمرّ بمترجمها.
EXPORT_COLUMNS = [
    ('name', 'رقم التتبع', 'Tracking number'),
    ('merchant_order_id', 'رقم طلبك', 'Your order no.'),
    ('create_date', 'وقت الإنشاء', 'Created'),
    ('store_name', 'الفرع', 'Branch'),
    ('customer_name', 'العميل', 'Customer'),
    ('customer_phone', 'الجوال', 'Mobile'),
    ('state', 'الحالة', 'Status'),
    ('driver', 'المندوب', 'Driver'),
    ('payment_method', 'الدفع', 'Payment'),
    ('cod_amount', 'مبلغ التحصيل', 'COD amount'),
    ('delivery_fee', 'رسم التوصيل', 'Delivery fee'),
    ('delivered_at', 'وقت التسليم', 'Delivered at'),
    ('minutes', 'مدة التوصيل (دقيقة)', 'Delivery time (min)'),
]
STATE_LABELS = {
    'searching_driver': ('جاري البحث عن مندوب', 'Looking for a driver'),
    'driver_assigned': ('تم تعيين مندوب', 'Driver assigned'),
    'arrived_at_store': ('المندوب في الفرع', 'Driver at the branch'),
    'picked_up': ('في الطريق إلى العميل', 'On the way'),
    'delivered': ('تم التسليم', 'Delivered'),
    'failed': ('فشل التوصيل', 'Delivery failed'),
    'cancelled': ('ملغي', 'Cancelled'),
}
AWAITING_LABEL = ('بانتظار رد العميل (اليوم %(day)s من %(days)s)',
                  'Waiting for the customer (day %(day)s of %(days)s)')
PAYMENT_LABELS = {'COD': ('الدفع عند الاستلام', 'Cash on delivery'),
                  'PREPAID': ('مدفوع مسبقاً', 'Prepaid')}


class MerchantHome(Home):
    """التاجر يدخل إلى لوحته مباشرةً لا إلى /my."""

    def _login_redirect(self, uid, redirect=None):
        # موديول الموقع يجعل /my وجهةَ الدخول الافتراضية، وقد يسبقنا إليها
        # بحسب ترتيب التحميل: /my إذن «لا وجهة» ما لم يطلبها الزائر بنفسه.
        asked = request.params.get('redirect')
        if (not asked and redirect in (None, '', '/my')
                and not is_user_internal(uid)):
            user = request.env['res.users'].sudo().browse(uid)
            if request.env['res.partner'].sudo()._qd_portal_merchant(user):
                redirect = '/merchant'
        return super()._login_redirect(uid, redirect=redirect)


class MerchantDashboard(http.Controller):

    # ------------------------------------------------------------------
    # الهوية والفترة
    # ------------------------------------------------------------------
    def _qd_merchant(self):
        """التاجر صاحب الجلسة - أو من يعاينه مديرُ التوصيل.

        المعاينة للمدير وحده: يرى ما يراه التاجر قبل أن يدعوه، ولا
        يُنشئ له مستخدماً ليجرّب.
        """
        user = request.env.user
        Partner = request.env['res.partner'].sudo()
        merchant_id = request.params.get('merchant_id')
        if (merchant_id and str(merchant_id).isdigit()
                and user._is_internal()
                and user.has_group('quick_delivery.group_qd_manager')):
            merchant = Partner.browse(int(merchant_id)).exists()
            if merchant.is_qcommerce_client:
                return merchant
        return Partner._qd_portal_merchant(user)

    def _qd_tz(self):
        try:
            return pytz.timezone(request.env.user.tz or FALLBACK_TZ)
        except pytz.UnknownTimeZoneError:
            return pytz.timezone(FALLBACK_TZ)

    def _qd_utc(self, day, tz):
        local = tz.localize(datetime.combine(day, time.min))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    def _qd_range(self, params):
        """(بداية، نهاية) بـUTC ساذج، ومعهما اليومان المحليّان للعرض.

        الأيام بمنطقة التاجر: "اليوم" في الرياض يبدأ قبل منتصف ليل UTC
        بثلاث ساعات، ولو قُطع بـUTC لظهرت طلبات الفجر في الأمس.
        """
        tz = self._qd_tz()
        today = datetime.now(tz).date()
        period = params.get('period') or 'today'
        start, end = today, today
        if period == 'yesterday':
            start = end = today - timedelta(days=1)
        elif period == '7d':
            start = today - timedelta(days=6)
        elif period == 'month':
            start = today.replace(day=1)
        elif period == 'custom':
            try:
                start = date.fromisoformat(params.get('date_from') or '')
                end = date.fromisoformat(params.get('date_to') or '')
            except ValueError:
                start, end = today, today
            if end < start:
                start, end = end, start
            if (end - start).days >= MAX_SPAN_DAYS:
                start = end - timedelta(days=MAX_SPAN_DAYS - 1)
        return (self._qd_utc(start, tz),
                self._qd_utc(end + timedelta(days=1), tz), start, end)

    def _qd_domain(self, merchant, params, with_filters=True):
        start, end, _a, _b = self._qd_range(params)
        domain = [('client_id', '=', merchant.id),
                  ('create_date', '>=', start), ('create_date', '<', end)]
        if not with_filters:
            return domain
        domain += STATE_FILTERS.get(params.get('state') or '', [])
        branch = (params.get('branch') or '').strip()
        if branch:
            domain.append(('store_name', '=', branch))
        query = (params.get('q') or '').strip()[:80]
        if query:
            domain += ['|', '|', '|', ('name', 'ilike', query),
                       ('merchant_order_id', 'ilike', query),
                       ('customer_name', 'ilike', query),
                       ('customer_phone', 'ilike', query)]
        return domain

    # ------------------------------------------------------------------
    # الردود
    # ------------------------------------------------------------------
    def _qd_json(self, data, status=200):
        return Response(json.dumps(data, ensure_ascii=False, default=str),
                        status=status,
                        content_type='application/json;charset=utf-8',
                        headers=API_SECURITY_HEADERS + _transport_headers())

    def _qd_denied(self):
        return self._qd_json({'error': 'not_a_merchant'}, 403)

    def _qd_iso(self, value):
        """وقتٌ بـUTC صريح: المتصفّح يعرضه بمنطقة صاحبه."""
        return (value.isoformat() + 'Z') if value else None

    # ------------------------------------------------------------------
    # الصفحة
    # ------------------------------------------------------------------
    @http.route(['/merchant', '/merchant/'], type='http', auth='user',
                website=False, readonly=True)
    def merchant_page(self, **kwargs):
        merchant = self._qd_merchant()
        if not merchant:
            return request.render(
                'quick_delivery_merchant_portal.merchant_denied', {},
                status=403)
        user = request.env.user
        preview = merchant != request.env['res.partner'].sudo()\
            ._qd_portal_merchant(user)
        response = request.render(
            'quick_delivery_merchant_portal.merchant_dashboard', {
                'merchant': merchant,
                'preview_id': merchant.id if preview else 0,
                'ui_lang': 'ar' if (user.lang or '').startswith('ar') else 'en',
                'user_name': user.name,
            })
        response.headers.update({
            'Cache-Control': 'no-store, max-age=0',
            'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "frame-ancestors 'none'",
            'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff',
        })
        response.headers.update(dict(_transport_headers()))
        return response

    # ------------------------------------------------------------------
    # الأرقام
    # ------------------------------------------------------------------
    @http.route('/merchant/api/summary', type='http', auth='user',
                methods=['GET'], readonly=True)
    def merchant_summary(self, **params):
        merchant = self._qd_merchant()
        if not merchant:
            return self._qd_denied()
        Order = request.env['quick.delivery.order'].sudo()
        start, end, day_from, day_to = self._qd_range(params)
        domain = self._qd_domain(merchant, params, with_filters=False)
        counts = {state: count for state, count in Order._read_group(
            domain, groupby=['state'], aggregates=['__count'])}

        Order.flush_model()
        # استعلامٌ واحد للمتوسّط والالتزام والمبالغ: لا يُقرأ كلُّ طلبٍ
        # في الشهر إلى بايثون ليُجمع. والمبالغ بلا الطلبات التجريبية:
        # تلك لا تحمل مالاً حقيقياً.
        request.env.cr.execute("""
            SELECT
              avg(EXTRACT(EPOCH FROM delivered_at - create_date))
                  FILTER (WHERE state = 'delivered'
                          AND delivered_at IS NOT NULL),
              count(*) FILTER (WHERE state = 'delivered'
                               AND sla_deadline IS NOT NULL
                               AND delivered_at <= sla_deadline),
              count(*) FILTER (WHERE state = 'delivered'
                               AND sla_deadline IS NOT NULL
                               AND delivered_at IS NOT NULL),
              coalesce(sum(cod_amount) FILTER (
                  WHERE state = 'delivered' AND payment_method = 'COD'
                  AND NOT coalesce(is_sandbox, false)), 0),
              coalesce(sum(cod_amount) FILTER (
                  WHERE state = 'delivered' AND payment_method = 'COD'
                  AND is_cod_settled AND NOT coalesce(is_sandbox, false)), 0),
              coalesce(sum(delivery_fee) FILTER (
                  WHERE state = 'delivered'
                  AND NOT coalesce(is_sandbox, false)), 0)
            FROM quick_delivery_order
            WHERE client_id = %s AND create_date >= %s AND create_date < %s
        """, (merchant.id, start, end))
        avg_seconds, on_time, timed, cod_collected, cod_received, fees = \
            request.env.cr.fetchone()

        active_now = Order.search_count([('client_id', '=', merchant.id),
                                         ('state', 'in', OPEN_STATES)])
        # المنتظرُ ردَّ عميله ليس متأخراً: مهلتُه أيامٌ لا دقائق.
        late_now = Order.search_count([
            ('client_id', '=', merchant.id), ('state', 'in', OPEN_STATES),
            ('qd_awaiting_customer', '=', False),
            ('sla_deadline', '<', fields.Datetime.now())])
        awaiting_now = Order.search_count([
            ('client_id', '=', merchant.id), ('state', 'in', OPEN_STATES),
            ('qd_awaiting_customer', '=', True)])
        branches = sorted(filter(None, (name for (name,) in Order._read_group(
            [('client_id', '=', merchant.id)], groupby=['store_name']))))
        return self._qd_json({
            'merchant': merchant.name,
            'date_from': day_from.isoformat(),
            'date_to': day_to.isoformat(),
            'total': sum(counts.values()),
            'counts': {state: counts.get(state, 0) for state in
                       OPEN_STATES + ('delivered', 'failed', 'cancelled')},
            'in_progress': sum(counts.get(state, 0) for state in OPEN_STATES),
            'active_now': active_now,
            'late_now': late_now,
            'awaiting_now': awaiting_now,
            'avg_minutes': round(avg_seconds / 60.0, 1) if avg_seconds else None,
            'on_time_rate': round(100.0 * on_time / timed, 1) if timed else None,
            'cod_collected': round(cod_collected, 2),
            'cod_received': round(cod_received, 2),
            'cod_with_drivers': round(cod_collected - cod_received, 2),
            'fees': round(fees, 2),
            'branches': branches,
        })

    # ------------------------------------------------------------------
    # الطلبات
    # ------------------------------------------------------------------
    def _qd_row(self, rec):
        minutes = None
        if rec['delivered_at'] and rec['create_date']:
            minutes = round((rec['delivered_at'] - rec['create_date'])
                            .total_seconds() / 60.0)
        awaiting = bool(rec['qd_awaiting_customer']
                        and rec['state'] in OPEN_STATES)
        late = bool(rec['sla_deadline'] and (
            (rec['delivered_at'] and rec['delivered_at'] > rec['sla_deadline'])
            or (rec['state'] in OPEN_STATES and not awaiting
                and rec['sla_deadline'] < fields.Datetime.now())))
        return {
            'id': rec['id'],
            'tracking_number': rec['name'],
            'order_id': rec['merchant_order_id'],
            'created': self._qd_iso(rec['create_date']),
            'branch': rec['store_name'] or '',
            'customer': rec['customer_name'] or '',
            'phone': rec['customer_phone'] or '',
            'state': rec['state'],
            'driver': rec['driver_id'][1] if rec['driver_id'] else '',
            'payment': rec['payment_method'],
            'cod': rec['cod_amount'] if rec['payment_method'] == 'COD' else 0.0,
            'fee': rec['delivery_fee'] or 0.0,
            'delivered': self._qd_iso(rec['delivered_at']),
            'minutes': minutes,
            'late': late,
            'sandbox': bool(rec['is_sandbox']),
            'awaiting': awaiting,
            'followup_day': rec['qd_followup_day'] if awaiting else 0,
            'followup_days': rec['qd_followup_days'] if awaiting else 0,
            'attempts': rec['qd_contact_attempt_count'],
        }

    @http.route('/merchant/api/orders', type='http', auth='user',
                methods=['GET'], readonly=True)
    def merchant_orders(self, **params):
        merchant = self._qd_merchant()
        if not merchant:
            return self._qd_denied()
        Order = request.env['quick.delivery.order'].sudo()
        domain = self._qd_domain(merchant, params)
        try:
            page = max(1, int(params.get('page') or 1))
        except ValueError:
            page = 1
        total = Order.search_count(domain)
        records = Order.search_read(domain, LIST_FIELDS,
                                    offset=(page - 1) * PAGE_SIZE,
                                    limit=PAGE_SIZE,
                                    order='create_date desc, id desc')
        return self._qd_json({
            'total': total,
            'page': page,
            'pages': max(1, -(-total // PAGE_SIZE)),
            'orders': [self._qd_row(rec) for rec in records],
        })

    def _qd_own_order(self, merchant, order_id):
        return request.env['quick.delivery.order'].sudo().search(
            [('id', '=', order_id), ('client_id', '=', merchant.id)], limit=1)

    @http.route('/merchant/api/order/<int:order_id>', type='http',
                auth='user', methods=['GET'], readonly=True)
    def merchant_order(self, order_id, **params):
        merchant = self._qd_merchant()
        if not merchant:
            return self._qd_denied()
        order = self._qd_own_order(merchant, order_id)
        if not order:
            # "ليس لك" و"غير موجود" جوابٌ واحد: لا يُستدلّ بالفرق على
            # أرقام طلبات غيره.
            return self._qd_json({'error': 'not_found'}, 404)
        events = [{'state': event.state, 'at': self._qd_iso(event.at)}
                  for event in order.qd_event_ids]
        if not events:
            # طلبٌ أقدم من السجلّ: ما حفظه الطلب نفسه من أوقات.
            events = [{'state': 'searching_driver',
                       'at': self._qd_iso(order.create_date)}]
            if order.assigned_at:
                events.append({'state': 'driver_assigned',
                               'at': self._qd_iso(order.assigned_at)})
            if order.delivered_at:
                events.append({'state': 'delivered',
                               'at': self._qd_iso(order.delivered_at)})
            elif order.state in ('failed', 'cancelled'):
                events.append({'state': order.state,
                               'at': self._qd_iso(order.write_date)})
        row = self._qd_row(order.read(LIST_FIELDS)[0])
        row.update({
            'events': events,
            'address_notes': order.address_notes or '',
            'customer_city': order.customer_city or '',
            'bags': order.bags_count,
            'sla_minutes': order.sla_minutes,
            'deadline': self._qd_iso(order.sla_deadline),
            'driver_phone': (order.driver_id.phone or '')
                            if order.state in OPEN_STATES else '',
            'tracking_url': order.tracking_url or '',
            'pod_method': order.pod_method or '',
            'has_photo': bool(order.pod_photo),
            'failure_reason': order.failure_reason or '',
            'failure_notes': order.failure_notes or '',
            'cod_settled': bool(order.is_cod_settled),
            # محاولاتُ الاتصال التي لم يُردّ عليها: تُعرض في المراحل
            # بأوقاتها، فيرى التاجر أن المندوب حاول ومتى.
            'contact_attempts': [{'at': self._qd_iso(attempt.at),
                                  'day': attempt.day_no}
                                 for attempt in order.qd_contact_attempt_ids],
            'followup_last_day': (order._qd_followup_until_text()
                                  if row['awaiting'] else ''),
        })
        return self._qd_json(row)

    @http.route('/merchant/order/<int:order_id>/photo', type='http',
                auth='user', methods=['GET'], readonly=True)
    def merchant_order_photo(self, order_id, **params):
        merchant = self._qd_merchant()
        order = self._qd_own_order(merchant, order_id) if merchant else None
        if not order or not order.pod_photo:
            raise request.not_found()
        stream = request.env['ir.binary']._get_stream_from(order, 'pod_photo')
        response = stream.get_response(as_attachment=False)
        response.headers.update(dict(API_SECURITY_HEADERS))
        return response

    # ------------------------------------------------------------------
    # التصدير
    # ------------------------------------------------------------------
    @http.route('/merchant/export.xlsx', type='http', auth='user',
                methods=['GET'], readonly=True)
    def merchant_export(self, **params):
        merchant = self._qd_merchant()
        if not merchant:
            return self._qd_denied()
        import xlsxwriter
        arabic = (params.get('lang') or 'ar') == 'ar'
        pick = 1 if arabic else 2
        Order = request.env['quick.delivery.order'].sudo()
        records = Order.search_read(self._qd_domain(merchant, params),
                                    LIST_FIELDS, limit=EXPORT_LIMIT,
                                    order='create_date desc, id desc')
        tz = self._qd_tz()

        def local(value):
            if not value:
                return ''
            return pytz.utc.localize(value).astimezone(tz)\
                .strftime('%Y-%m-%d %H:%M')

        buffer = io.BytesIO()
        book = xlsxwriter.Workbook(buffer, {'in_memory': True})
        sheet = book.add_worksheet('Orders')
        if arabic:
            sheet.right_to_left()
        head = book.add_format({'bold': True, 'bg_color': '#0f172a',
                                'font_color': '#ffffff', 'border': 1})
        money = book.add_format({'num_format': '#,##0.00'})
        for col, column in enumerate(EXPORT_COLUMNS):
            sheet.write(0, col, column[pick], head)
            sheet.set_column(col, col, 18)
        for line, rec in enumerate(records, start=1):
            row = self._qd_row(rec)
            values = {
                'name': row['tracking_number'],
                'merchant_order_id': row['order_id'],
                'create_date': local(rec['create_date']),
                'store_name': row['branch'],
                'customer_name': row['customer'],
                'customer_phone': row['phone'],
                'state': (AWAITING_LABEL[pick - 1] % {
                    'day': row['followup_day'], 'days': row['followup_days']}
                    if row['awaiting'] else STATE_LABELS.get(
                        row['state'], (row['state'],) * 2)[pick - 1]),
                'driver': row['driver'],
                'payment_method': PAYMENT_LABELS.get(
                    row['payment'], (row['payment'],) * 2)[pick - 1],
                'cod_amount': row['cod'],
                'delivery_fee': row['fee'],
                'delivered_at': local(rec['delivered_at']),
                'minutes': row['minutes'] if row['minutes'] is not None
                           else '',
            }
            for col, column in enumerate(EXPORT_COLUMNS):
                value = values[column[0]]
                if column[0] in ('cod_amount', 'delivery_fee'):
                    sheet.write_number(line, col, value or 0.0, money)
                else:
                    # نصٌّ صريح: رقم الجوال 05… يُحفظ بصفره، ولا يُقرأ
                    # نصٌّ يبدأ بـ= صيغةً في جدول التاجر.
                    sheet.write_string(line, col, str(value))
        book.close()
        _a, _b, day_from, day_to = self._qd_range(params)
        filename = 'orders-%s-%s.xlsx' % (day_from.isoformat(),
                                          day_to.isoformat())
        return request.make_response(buffer.getvalue(), headers=[
            ('Content-Type', 'application/vnd.openxmlformats-officedocument'
                             '.spreadsheetml.sheet'),
            ('Content-Disposition', 'attachment; filename="%s"' % filename),
        ] + API_SECURITY_HEADERS + _transport_headers())
