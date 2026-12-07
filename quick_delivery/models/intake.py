# -*- coding: utf-8 -*-
"""الوارد الخام من أنظمة التجّار + مُحوّل الصيغ.

لماذا يُحفظ النداء كما وصل:

* **المواصفة تأتي منهم.** العثيم وبندة لا يتبنّون صيغتنا، ولا تصل
  وثيقتهم دائماً - وإن وصلت فهي قديمة أو ناقصة غالباً. النداء الحقيقي
  لا يكذب: نلتقطه، ونكتب المُحوّل من الواقع لا من الورق.
* **يوم الربط** حين يقولون "أرسلنا" ويقال "لم يصلنا"، يُحسم الأمر في
  دقيقة: وصل أم لا، ومتى، وبأي ترويسة، وبأي جسم.
* **لا يضيع طلب.** ما التُقط قبل كتابة المُحوّل يُعاد تحويله بأثر
  رجعي بزر واحد.
"""
import json
import logging
import secrets

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# أقصى حجم جسم نحفظه. أكبر منه يُرفض برمز 413 بدل أن يملأ القاعدة.
MAX_BODY_BYTES = 256 * 1024
# سقف ما يُلتقط لكل تاجر وهو في وضع الالتقاط: حارس ضد نداء مجنون
# يملأ القرص، لا ضد الاستعمال الطبيعي.
CAPTURE_LIMIT = 500
# ترويسات تُخزَّن مقنَّعة: نريد أن نعرف *أي* ترويسة استعملوها وشكلها،
# لا أن نحتفظ بسرّهم نصّاً في سجل يقرأه غير واحد.
SECRET_HEADERS = ('authorization', 'x-api-key', 'apikey', 'x-signature',
                  'signature', 'x-auth-token', 'token', 'cookie')


def _mask(value):
    value = value or ''
    if len(value) <= 6:
        return '***'
    return '%s…%s (%d حرفاً)' % (value[:4], value[-2:], len(value))


class ResPartner(models.Model):
    _inherit = 'res.partner'

    qd_intake_code = fields.Char(
        string='Intake endpoint code', copy=False, index=True, readonly=True,
        help='The random part of the intake URL of this merchant. The URL is '
             'itself a secret, so it must not be guessable.')
    qd_intake_url = fields.Char(
        string='Intake URL', compute='_compute_qd_intake_url',
        help='Give this URL to the merchant system so it can push orders to '
             'it.')
    qd_capture_mode = fields.Boolean(
        string='Capture mode (during integration)', default=True,
        help='On: any call that arrives is stored as it arrived and answered '
             'with 202 even if its format is unknown - so nothing is lost '
             'while the integration is being built. Off: the path is strict, '
             'and a wrong format returns 400 at once. Turn it off once the '
             'integration is done: accepting an order we do not understand in '
             'production means an order that will reach nobody while the '
             'merchant believes it was accepted.')
    qd_payload_format = fields.Selection(
        selection='_qd_payload_format_selection',
        string='Payload format', default='native', required=True,
        help='The order format this merchant sends. Each merchant has its own '
             'mapper, so adding a third does not touch the other two.')
    qd_inbox_count = fields.Integer(
        string='Incoming calls', compute='_compute_qd_inbox_count')
    qd_inbox_pending = fields.Integer(
        string='Inbox rows with no order', compute='_compute_qd_inbox_count')

    @api.model
    def _qd_payload_format_selection(self):
        """نقطة التوسعة: كل تاجر جديد يُضيف سطراً هنا ودالة تحويل.

        لا نخترع صيغاً لم نرها: الصيغة الأصلية وحدها الآن، والبقية
        تُضاف من نداء حقيقي ملتقَط.

        والتسميتان في `_()` **خلافاً لسائر التعدادات**: التعدادُ
        الديناميّ لا يُصدّره أودو إلى القالب - فلا سجلَّ
        `ir.model.fields.selection` لقائمةٍ تُحسب في كل نداء. فلو
        كُتبتا بلا `_()` بقيتا على لغةٍ واحدة أبداً، ولا طريقَ
        للترجمة بعدُ. و`_()` يُدخلهما القالبَ كمصطلحَي كود، والدالّةُ
        تُنفَّذ مع كل طلب فتتبع لغةَ قارئها.
        """
        return [
            ('native', _('Our own format')),
            ('othaim', _('Othaim (ORDER.READY_FOR_PICKUP)')),
        ]

    @api.depends('qd_intake_code')
    def _compute_qd_intake_url(self):
        base = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '')
        for rec in self:
            code = rec.sudo().qd_intake_code
            rec.qd_intake_url = ('%s/api/v1/intake/%s' % (base, code)
                                 if code else '')

    # المسارُ الذي يُنادى بالمفتاح. يُعرض ولا يُحفظ: يتبع
    # web.base.url، فلو خُزّن لبقي يُشير إلى عنوان التجربة بعد
    # النقل إلى الإنتاج - ويُسلَّم للشريك خطأً.
    qd_api_url = fields.Char(string='API endpoint',
                             compute='_compute_qd_api_url')

    def _compute_qd_api_url(self):
        base = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '')
        for rec in self:
            rec.qd_api_url = '%s/api/v1/qcommerce/orders' % base if base else ''

    def _compute_qd_inbox_count(self):
        Inbox = self.env['quick.delivery.inbox'].sudo()
        counts = {client.id: count for client, count in Inbox._read_group(
            [('client_id', 'in', self.ids)],
            groupby=['client_id'], aggregates=['__count'])}
        pending = {client.id: count for client, count in Inbox._read_group(
            [('client_id', 'in', self.ids),
             ('state', 'not in', ['mapped', 'ignored'])],
            groupby=['client_id'], aggregates=['__count'])}
        for rec in self:
            rec.qd_inbox_count = counts.get(rec.id, 0)
            rec.qd_inbox_pending = pending.get(rec.id, 0)

    _qd_intake_code_uniq = models.Constraint(
        'unique(qd_intake_code)',
        'This intake path code is already in use by another merchant.',
    )

    def action_qd_generate_intake_code(self):
        """رمز مقروء الأول عشوائي الآخر: يُعطى للتاجر ولا يُخمَّن."""
        for rec in self:
            slug = ''.join(ch for ch in (rec.ref or rec.name or 'merchant')
                           if ch.isalnum() and ch.isascii()).lower()[:12]
            rec.sudo().qd_intake_code = '%s-%s' % (
                slug or 'merchant', secrets.token_urlsafe(9))
        return True

    def action_qd_view_inbox(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'الوارد من %s' % self.name,
            'res_model': 'quick.delivery.inbox',
            'view_mode': 'list,form',
            'domain': [('client_id', '=', self.id)],
        }


class QuickDeliveryInbox(models.Model):
    _name = 'quick.delivery.inbox'
    _description = 'Raw inbox from the merchant system'
    _order = 'id desc'

    client_id = fields.Many2one('res.partner', string='Merchant',
                                index=True, ondelete='cascade')
    endpoint_code = fields.Char(string='Endpoint code', readonly=True)
    received_at = fields.Datetime(string='Arrived at', readonly=True,
                                  default=fields.Datetime.now)
    remote_addr = fields.Char(string='From address', readonly=True)
    headers = fields.Json(string='Headers', readonly=True)
    raw_body = fields.Text(string='Body as received', readonly=True)
    state = fields.Selection([
        ('received', 'Received - awaiting mapping'),
        ('mapped', 'Processed'),
        # حدثٌ لا يخصّ الطلبات ليس عطلاً: التجّار يدفعون أحداثهم كلها
        # على مسار واحد، وحشرها في "تعذّر" يُغرق الشاشة بأحمر كاذب
        # فيضيع العطل الحقيقي بينه.
        ('ignored', 'Ignored - an event not for us'),
        ('failed', 'Mapping failed'),
    ], string='Status', default='received', required=True, index=True)
    error = fields.Text(string='Failure reason', readonly=True)
    result_note = fields.Char(string='What happened', readonly=True)
    attempts = fields.Integer(string='Mapping attempts', readonly=True,
                              default=0)
    order_id = fields.Many2one('quick.delivery.order', string='Resulting order',
                               readonly=True, ondelete='set null')

    # ------------------------------------------------------------------
    # الالتقاط
    # ------------------------------------------------------------------
    @api.model
    def _qd_capture(self, client, code, raw_body, headers, remote_addr):
        """يحفظ النداء كما وصل - ولو كانت صيغته مجهولة تماماً."""
        if self.sudo().search_count([('client_id', '=', client.id)]) \
                >= CAPTURE_LIMIT:
            # لا نملأ القاعدة بلا حدّ: السقف للالتقاط أثناء الربط،
            # وبعده يُطفأ الوضع أصلاً.
            _logger.warning(
                'سقف الالتقاط (%d) بلغه التاجر %s - النداء لم يُحفظ.',
                CAPTURE_LIMIT, client.name)
            return self.browse()
        return self.sudo().create({
            'client_id': client.id,
            'endpoint_code': code,
            'raw_body': raw_body,
            'headers': headers,
            'remote_addr': remote_addr,
        })

    @api.model
    def _qd_safe_headers(self, headers):
        """الترويسات مع تقنيع الأسرار: نريد *أي* ترويسة وشكلها، لا سرّها."""
        pairs = headers.items() if isinstance(headers, dict) else (headers or ())
        safe = {}
        for key, value in pairs:
            value = str(value)
            safe[key] = (_mask(value) if key.lower() in SECRET_HEADERS
                         else value[:200])
        return safe

    # ------------------------------------------------------------------
    # التحويل
    # ------------------------------------------------------------------
    def _qd_owner_of_capture(self, data):
        """(التاجر، الوسيط) لهذا السطر - لا حاملُ المفتاح وحده.

        السطرُ الملتقَط من وسيطٍ منسوبٌ إلى الوسيط نفسه، لأن التاجرَ
        **لم يكن معروفاً لحظة الالتقاط** - وذلك سببُ حفظه أصلاً. فلو
        أُعيد تحويلُه على `client_id` كما هو، أُنشئ الطردُ باسم
        الوسيط ومحاسَباً عليه وبلا قناةٍ مختومة؛ والوسيطُ وكيلٌ لا
        يُحاسَب. وقد وقع هذا فعلاً في طلبٍ نُسب إلى وسيطٍ لا يملكه.

        ومحصورٌ بـ`endpoint_code == 'broker'`: هو وحدَه ما يكتبه
        `_qd_capture_broker_call`. أما رابطُ الاستقبال الخاصّ بتاجرٍ
        فصاحبُه معلومٌ من الرابط ولا يُعاد نسبُه - ولو كان ذلك
        التاجرُ وسيطاً لغيره أيضاً.
        """
        self.ensure_one()
        Partner = self.env['res.partner'].sudo()
        holder = self.client_id.sudo()
        if self.endpoint_code != 'broker' or not holder.qd_is_broker:
            return holder, Partner.browse()
        ref = Partner._qd_merchant_ref_in(data)
        if not ref:
            raise ValidationError(
                _('Broker "%s" sent no merchant_ref: the owner of the parcel '
                  'is unknown, and it is not created for the broker.')
                % holder.name)
        merchant = Partner._qd_merchant_of_broker(holder, ref)
        if not merchant:
            raise ValidationError(
                _('No merchant of broker "%(broker)s" carries the reference '
                  '"%(ref)s". Register it on the merchant card, then replay.')
                % {'broker': holder.name, 'ref': ref})
        return merchant, holder

    def _qd_try_map(self):
        """ينفّذ الوارد. يُرجع الطلب المتأثّر أو مجموعة فارغة."""
        self.ensure_one()
        Order = self.env['quick.delivery.order'].sudo()
        self.sudo().attempts += 1
        try:
            data = json.loads(self.raw_body or '')
            if not isinstance(data, dict):
                raise ValidationError(_('The request body is not a JSON '
                                        'object.'))
            client, broker = self._qd_owner_of_capture(data)
            instruction = self._qd_map_payload(client, data)
            if broker and instruction.get('action') == 'create':
                # القناةُ تُختم كما تُختم من الباب: وبلا هذا لا يصل
                # الوسيطَ إبلاغُ حالة - وهو من يتتبّع لعميله.
                instruction['vals']['broker_id'] = broker.id
            order, note, _created = self._qd_apply(client, instruction)
        except (UserError, ValidationError) as error:
            message = error.args[0] if error.args else _('Invalid data')
            self.sudo().write({'state': 'failed', 'error': message,
                               'result_note': False})
            return Order.browse()
        except Exception as error:                 # noqa: BLE001
            _logger.exception('تعذّر تحويل الوارد %s', self.id)
            self.sudo().write({'state': 'failed',
                               'error': '%s: %s' % (type(error).__name__,
                                                    error),
                               'result_note': False})
            return Order.browse()

        self.sudo().write({
            'state': 'mapped' if instruction['action'] != 'ignore'
                     else 'ignored',
            'error': False,
            'result_note': note,
            'order_id': order.id if order else False,
        })
        return order

    @api.model
    def _qd_apply(self, client, instruction):
        """ينفّذ تعليمة المُحوّل: إنشاء طلب، أو إلغاء، أو إهمال.

        الفصل بين "فهم الصيغة" و"تنفيذ الأثر" مقصود: مُحوّل كل تاجر
        يترجم لغته وحدها، والتنفيذ واحد للجميع.
        """
        Order = self.env['quick.delivery.order'].sudo()
        action = instruction['action']

        if action == 'ignore':
            return (Order.browse(),
                    instruction.get('note') or _('Event ignored'), False)

        reference = instruction['merchant_order_id']
        existing = Order.search([
            ('client_id', '=', client.id),
            ('merchant_order_id', '=', reference),
        ], limit=1)

        if action == 'create':
            # آمنٌ للتكرار: إعادة إرسال التاجر عند انقطاع، أو ضغط
            # "إعادة المعالجة" مرتين، لا يُنشئان طلبين.
            if existing:
                return existing, _('Order %s already exists - no second order '
                                   'was created.') % existing.name, False
            order = Order.create(instruction['vals'])
            return order, _('Order %s created.') % order.name, True

        if action == 'cancel':
            if not existing:
                raise ValidationError(
                    _('Cancellation for an order we do not have: '
                      '%s') % reference)
            if existing.state not in Order.OPEN_STATES:
                return (existing,
                        _('Order %(order)s is already closed (%(state)s) - '
                          'it was not cancelled.')
                        % {'order': existing.name,
                           'state': existing.state}, False)
            existing.write({
                'state': 'cancelled',
                'failure_reason': 'cancelled_by_merchant',
                'failure_notes': instruction.get('note') or '',
            })
            return (existing,
                    _('Order %s cancelled at the merchant\'s '
                      'request.') % existing.name, False)

        raise ValidationError(_('Unknown action from the mapper: %s') % action)

    def action_replay(self):
        """إعادة تحويل ما التُقط - بعد كتابة مُحوّل التاجر."""
        mapped = 0
        for rec in self:
            if rec.state in ('mapped', 'ignored'):
                continue
            rec._qd_try_map()
            if rec.state in ('mapped', 'ignored'):
                mapped += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Reprocess'),
                'message': _('Processed %(ok)d of %(total)d calls.')
                           % {'ok': mapped, 'total': len(self)},
                'type': 'success' if mapped else 'warning',
            },
        }

    # ------------------------------------------------------------------
    # المُحوّلات
    # ------------------------------------------------------------------
    @api.model
    def _qd_map_payload(self, client, data):
        """يوزّع على مُحوّل التاجر حسب صيغته المعلنة.

        هذه هي النقطة الوحيدة التي تُضاف فيها صيغة تاجر جديد: دالة
        _qd_map_<format> وسطر في _qd_payload_format_selection. لا
        الإسناد ولا تطبيق المندوب ولا المحفظة تتأثر بشيء من ذلك.
        """
        fmt = client.qd_payload_format or 'native'
        handler = getattr(self, '_qd_map_%s' % fmt, None)
        if handler is None:
            raise ValidationError(
                _('No mapper for format "%(format)s" - add a '
                  '_qd_map_%(format)s method.') % {'format': fmt})
        instruction = handler(client, data)
        if instruction.get('action') == 'create':
            instruction['vals']['client_id'] = client.id
        return instruction

    @api.model
    def _qd_map_native(self, client, data):
        """صيغتنا الأصلية - نفس ما يقبله /api/v1/qcommerce/orders."""
        return {'action': 'create',
                'merchant_order_id': str(
                    (data.get('order_id') or '')).strip(),
                'vals': self._qd_native_vals(client, data)}

    @api.model
    def _qd_native_vals(self, client, data):
        store = data.get('store') or {}
        cust = data.get('customer') or {}
        pay = data.get('payment') or {}

        # اسم الفرع مطلوبٌ لمن لا كودَ له وحده: من أرسل store_code
        # لفرعٍ مسجَّل يكفُله الجدول، ويُصحّحه create.
        required = [('order_id', data),
                    ('customer.name', cust), ('customer.phone', cust)]
        if not (store.get('store_code') or '').strip():
            required.insert(1, ('store.store_name', store))
        missing = [name for name, source in required
                   if not source.get(name.split('.')[-1])]
        if missing:
            raise ValidationError(_('Required fields missing: %s')
                                  % ', '.join(missing))

        method = str(pay.get('method') or 'PREPAID').upper()
        if method not in ('PREPAID', 'COD'):
            raise ValidationError(_('Unknown payment method: %s') % method)
        try:
            sla_minutes = int(data.get('sla_minutes') or 30)
        except (TypeError, ValueError):
            raise ValidationError(_('sla_minutes is not a number'))

        # الحارس نفسه للوارد الداخلي: الباب ليس الـAPI وحده - من يُرسل
        # إلى رابط الاستقبال يُرسل الحمولة نفسها.
        Order = self.env['quick.delivery.order']
        service = Order._qd_service_vals(
            client, data.get('service_level') or data.get('serviceLevel'),
            sla_minutes)

        return {
            'merchant_order_id': str(data['order_id']).strip(),
            'sla_minutes': sla_minutes,
            **service,
            'store_code': (store.get('store_code') or '').strip(),
            'store_name': store.get('store_name') or '',
            'store_lat': self._qd_coordinate(
                store.get('lat'), 'store.lat',
                optional=bool((store.get('store_code') or '').strip())),
            'store_lng': self._qd_coordinate(
                store.get('lng'), 'store.lng',
                optional=bool((store.get('store_code') or '').strip())),
            'customer_name': cust['name'],
            'customer_phone': cust['phone'],
            'customer_lat': self._qd_coordinate(cust.get('lat'),
                                                'customer.lat'),
            'customer_lng': self._qd_coordinate(cust.get('lng'),
                                                'customer.lng'),
            'address_notes': cust.get('address_notes', ''),
            **Order._qd_address_vals(cust, 'intake'),
            **Order._qd_address_vals(cust.get('address'), 'intake'),
            'bags_count': int(data.get('bags_count') or 1),
            'payment_method': method,
            'cod_amount': (float(pay.get('cod_amount') or 0.0)
                           if method == 'COD' else 0.0),
        }

    # ------------------------------------------------------------------
    # مُحوّل العثيم
    # ------------------------------------------------------------------
    # كُتب من نداء حقيقي ملتقَط، لا من وثيقة. ولا حقل واحد يطابق
    # صيغتنا: مظروف payload يلفّ كل شيء، والمفاتيح camelCase،
    # والإحداثيات متداخلة تحت geo، وأسماء طرق الدفع ألفاظهم.
    OTHAIM_PAYMENTS = {
        'CASH_ON_DELIVERY': 'COD',
        'COD': 'COD',
        'PREPAID_ONLINE': 'PREPAID',
        'PREPAID': 'PREPAID',
        'CARD_ON_DELIVERY': 'COD',
    }

    @api.model
    def _qd_map_othaim(self, client, data):
        event = str(data.get('eventType') or '').strip().upper()
        body = data.get('payload') or {}
        reference = str(body.get('orderNumber') or '').strip()

        # الإلغاء من التاجر يُنفَّذ لا يُهمَل: مندوب يقود إلى طلب
        # أُلغي قبل ربع ساعة خسارةٌ حقيقية.
        if event in ('ORDER.CANCELLED_BY_MERCHANT', 'ORDER.CANCELLED'):
            if not reference:
                raise ValidationError(
                    _('A cancellation event with no orderNumber - we do not '
                      'know which order to cancel.'))
            return {
                'action': 'cancel',
                'merchant_order_id': reference,
                'note': str(body.get('cancellationReason') or '')[:120],
            }

        if event not in ('ORDER.READY_FOR_PICKUP', 'ORDER.CREATED'):
            # ليس عطلاً: يدفعون أحداثهم كلها على مسار واحد.
            # البديلُ في `_()` هو أيضاً: يُحشى في رسالةٍ مُترجَمة،
            # فلو بقي خارجَه ظهر على لغةٍ واحدة وسطَ جملةٍ بأخرى.
            kind = event or _('(no type)')
            return {'action': 'ignore',
                    'note': _('An event unrelated to order creation: %s')
                            % kind}

        if not reference:
            raise ValidationError(_('Othaim did not send '
                                    'payload.orderNumber.'))

        branch = body.get('branch') or {}
        customer = body.get('customer') or {}
        address = customer.get('address') or {}
        fulfillment = body.get('fulfillment') or {}
        payment = body.get('payment') or {}

        store_name = (branch.get('nameAr') or branch.get('nameEn')
                      or branch.get('code'))
        if not store_name:
            raise ValidationError(_('Othaim did not send the branch name '
                                    '(payload.branch.nameAr).'))
        customer_name = (customer.get('fullName') or '').strip()
        customer_phone = str(customer.get('mobileNumber') or '').strip()
        if not customer_name or not customer_phone:
            raise ValidationError(
                _('Othaim did not send the customer name or mobile '
                  '(payload.customer.fullName / mobileNumber).'))

        method = self.OTHAIM_PAYMENTS.get(
            str(payment.get('paymentType') or '').strip().upper())
        if not method:
            raise ValidationError(_('Unknown payment method from Othaim: %s')
                                  % payment.get('paymentType'))
        amount = float((payment.get('amountDue') or {}).get('value') or 0.0)

        try:
            sla = int(fulfillment.get('promisedMinutes') or 30)
        except (TypeError, ValueError):
            raise ValidationError(_('promisedMinutes is not a number: %r')
                                  % fulfillment.get('promisedMinutes'))

        # العثيم لا يُرسل صنفاً، فالصنف الافتراضي على بطاقته هو التصريح
        # - وسقف مدته يحرس promisedMinutes.
        service = self.env['quick.delivery.order']._qd_service_vals(
            client, None, sla)

        return {
            'action': 'create',
            'merchant_order_id': reference,
            'vals': {
                'merchant_order_id': reference,
                'sla_minutes': sla,
                **service,
                'store_code': branch.get('code'),
                'store_name': store_name,
                'store_lat': self._qd_geo(branch.get('geo'), 'latitude',
                                          _('the branch location')),
                'store_lng': self._qd_geo(branch.get('geo'), 'longitude',
                                          _('the branch location')),
                'customer_name': customer_name,
                'customer_phone': customer_phone,
                'customer_lat': self._qd_geo(address.get('geo'), 'latitude',
                                             _("the customer's location")),
                'customer_lng': self._qd_geo(address.get('geo'), 'longitude',
                                             _("the customer's location")),
                'address_notes': self._qd_othaim_address(address),
                **self.env['quick.delivery.order']._qd_address_vals(
                    address, 'othaim'),
                'bags_count': int(fulfillment.get('toteCount') or 1),
                'payment_method': method,
                'cod_amount': amount if method == 'COD' else 0.0,
            },
        }

    @api.model
    def _qd_geo(self, geo, key, label):
        """إحداثية من كتلة geo متداخلة، برسالة تُسمّي المصدر.

        الرسالة تقول "العثيم لم يرسل..." لا "قيمة مفقودة": فرقٌ بين
        أن تطالب التاجر ببيان، وأن تبحث في كودك عن عطل ليس فيه.
        """
        if not isinstance(geo, dict) or geo.get(key) in (None, ''):
            raise ValidationError(
                _('Othaim did not send %(label)s (geo.%(key)s) - a driver '
                  'cannot be assigned without a location.')
                % {'label': label, 'key': key})
        return self._qd_coordinate(geo.get(key), '%s.%s' % (label, key))

    @api.model
    def _qd_othaim_address(self, address):
        """العنوان عندهم أجزاء، وعندنا سطر يقرأه المندوب على جواله."""
        parts = [address.get('district'), address.get('street')]
        if address.get('buildingNo'):
            # **لا تُعكس ولا تُترجَم**: هذه ليست تسميةَ واجهة بل جزءٌ من
            # عنوانٍ يُركَّب ويُحفظ على الطلب، ويُقرأ على جوّال المندوب
            # وفي صفحة تتبُّع العميل. وأجزاؤه الأخرى عربيةٌ من التاجر،
            # والفاصلُ `، ` عربيّ. فلو مرّت على `_()` لتبعت لغةَ مَن
            # نفّذ النداء - وهو نداءُ API بلا لغة، أي الإنجليزية - فصار
            # العنوانُ المحفوظ "النرجس، شارع الأمير سلطان، Building
            # 2314"، ولا رجعةَ فيه: النصُّ مخزونٌ لا مُترجَمٌ عند العرض.
            parts.append('مبنى %s' % address['buildingNo'])
        parts.append(address.get('additionalDirections'))
        return '، '.join(part for part in parts if part)

    @api.model
    def _qd_coordinate(self, value, label, optional=False):
        """و optional لمن كَفَلها جدولُ الفروع - انظر _qd_store_vals."""
        if optional and value in (None, '', 0, 0.0, '0'):
            return 0.0
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValidationError(_('The value of %(field)s is not a number: '
                                    '%(value)r')
                                  % {'field': label, 'value': value})
        if not number:
            raise ValidationError(
                _('The value of %s is missing - no assignment without a '
                  'location') % label)
        return number
