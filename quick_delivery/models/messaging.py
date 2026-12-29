# -*- coding: utf-8 -*-
"""إيصال رمز الاستلام إلى جوال العميل - واتساب أولاً ثم رسالة نصية.

**لماذا نُرسله نحن لا التاجر:** الرمز كان يُسلَّم للعثيم مرة واحدة في
رد الـAPI، ثم نعتمد عليهم أن يُوصلوه. وهذه السلسلة تنقطع عند أول تاجر
لا يُنفّذها، فيقف المندوب عند الباب بلا سبيل لإغلاق الطلب إلا الصورة.

**لماذا قناتان:** واتساب يُقرأ أسرع والرابط فيه قابل للضغط، لكن عميلاً
بلا واتساب أو حاجباً لرقمك موجود دائماً، وميتا تردّ بالرفض أحياناً.
فالقنوات مرتّبة، وتُجرَّب واحدة بعد أخرى حتى تنجح واحدة.

**ولماذا لا نستدعي دوال موديول واتساب في أودو:** نقرأ منه بيانات
الاعتماد (فتبقى في مكان واحد تديره من شاشاته) ونُرسل بأنفسنا إلى
واجهة ميتا الموثّقة. استدعاء دالة داخلية يعني أن ترقية أودو التي
تُعيد تسميتها تكسر إرسال الرموز - في مسار الطلبات، لا في شاشة جانبية.
"""
import json
import logging
import re
from datetime import timedelta

import requests

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

from .outbound_url import OutboundUrlError, check_outbound_url

_logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
REQUEST_TIMEOUT = 15
DEFAULT_GRAPH_VERSION = 'v21.0'

# قوالب جاهزة لمزوّدي الرسائل السعوديين. **تحقّق من وثيقة مزوّدك
# الحالية**: الواجهات تتغيّر، وهذه نقطة بداية لا ضمان. والنوع "عام"
# يعمل مع أي مزوّد بضبط الحقول وحدها.
SMS_PRESETS = {
    'taqnyat': {
        'endpoint_url': 'https://api.taqnyat.sa/v1/messages',
        'headers_json': '{"Authorization": "Bearer {api_key}",'
                        ' "Content-Type": "application/json"}',
        'body_template': '{"recipients": ["{phone}"], "body": "{message}",'
                         ' "sender": "{sender}"}',
    },
    'msegat': {
        'endpoint_url': 'https://www.msegat.com/gw/sendsms.php',
        'headers_json': '{"Content-Type": "application/json"}',
        'body_template': '{"userName": "{sender}", "apiKey": "{api_key}",'
                         ' "numbers": "{phone}", "userSender": "{sender}",'
                         ' "msg": "{message}"}',
    },
    'unifonic': {
        'endpoint_url': 'https://el.cloud.unifonic.com/rest/SMS/messages',
        'headers_json': '{"Content-Type": "application/json"}',
        'body_template': '{"AppSid": "{api_key}", "Recipient": "{phone}",'
                         ' "Body": "{message}", "SenderID": "{sender}"}',
    },
}

DEFAULT_SMS_TEMPLATE = (
    'طلبك من {merchant} في الطريق مع {driver}.\n'
    'رمز الاستلام: {otp}\n'
    'تتبّع: {tracking_url}'
)


# العميل لم يردّ: نصٌّ يُرسل مرةً في اليوم ما دامت المهلة قائمة. والمتغيّران
# الخاصّان به: {driver_phone} و{until} (آخر يومٍ في المهلة).
DEFAULT_NO_ANSWER_TEMPLATE = (
    'حاول مندوب التوصيل {driver} الاتصال بك لتسليم طلبك من {merchant} '
    'ولم يتمكّن من الوصول إليك.\n'
    'للتنسيق اتصل به: {driver_phone}\n'
    'سنعاود الاتصال بك، وإن تعذّر حتى {until} يُلغى الطلب.\n'
    'تتبّع: {tracking_url}'
)


def normalize_phone(phone):
    """إلى الصيغة الدولية بلا +: 9665XXXXXXXX.

    المزوّدون وميتا يرفضون 05XXXXXXXX أو يُرسلونها إلى بلد آخر. والعميل
    يُسجّل رقمه كما يحفظه، فالتطبيع هنا لا عنده.
    """
    digits = re.sub(r'\D', '', phone or '')
    if not digits:
        return ''
    if digits.startswith('00'):
        digits = digits[2:]
    if digits.startswith('0'):
        digits = '966' + digits[1:]
    elif len(digits) == 9 and digits.startswith('5'):
        digits = '966' + digits
    return digits


class QuickDeliveryChannel(models.Model):
    _name = 'quick.delivery.channel'
    _description = 'Customer messaging channel'
    _order = 'sequence, id'

    name = fields.Char(string='Name', required=True)
    active = fields.Boolean(string='Active', default=True)
    sequence = fields.Integer(
        string='Attempt order', default=10,
        help='The channels are tried in order until one succeeds. Put '
             'WhatsApp first and SMS after it.')
    kind = fields.Selection([
        ('whatsapp', 'WhatsApp (Meta Cloud API)'),
        ('taqnyat', 'SMS - Taqnyat'),
        ('msegat', 'SMS - Msegat'),
        ('unifonic', 'SMS - Unifonic'),
        ('generic', 'SMS - another provider'),
    ], string='Type', required=True, default='whatsapp')
    is_whatsapp = fields.Boolean(compute='_compute_is_whatsapp')

    # ------------------------------------------------------- واتساب
    wa_account_id = fields.Integer(
        string='WhatsApp account in Odoo',
        help='The id of the "WhatsApp Business Account" record in Odoo. The '
             'access token and the phone number id are read from it, so the '
             'credentials stay in one place.')
    wa_account_label = fields.Char(string='Account',
                                   compute='_compute_wa_account_label')
    wa_phone_uid = fields.Char(
        string='Message id (manual override)',
        groups='quick_delivery.group_qd_manager',
        help='Used when the WhatsApp module is not installed - or for '
             'testing.')
    wa_token = fields.Char(
        string='Arrival code (manual override)', copy=False,
        groups='quick_delivery.group_qd_manager')
    wa_template_name = fields.Char(
        string='Approved template name',
        help='The template name exactly as Meta approved it. A message '
             'outside the twenty-four hour window is sent only with an '
             'approved template.')
    wa_language = fields.Char(string='Template language', default='ar')
    graph_version = fields.Char(
        string='Meta API version', default=DEFAULT_GRAPH_VERSION,
        help='Interface versions are withdrawn after a while - change it here '
             'without touching code.')

    # -------------------------------------------------- رسالة نصية
    endpoint_url = fields.Char(string='Provider URL')
    api_key = fields.Char(string='Provider key', copy=False,
                          groups='quick_delivery.group_qd_manager')
    sender_name = fields.Char(
        string='Sender name',
        help='The sender name approved by the Communications Authority '
             'through your provider. Sending under an unapproved name is '
             'refused by the network, not by the code.')
    headers_json = fields.Text(
        string='Headers (JSON)',
        default='{"Content-Type": "application/json"}',
        help='{api_key} and {sender} are substituted in it.')
    body_template = fields.Text(
        string='Body template',
        help='{phone}, {message}, {sender} and {api_key} are substituted in '
             'it.')

    message_template = fields.Text(
        string='Message text', default=DEFAULT_SMS_TEMPLATE, required=True,
        help='For SMS: the full text. For WhatsApp: the order of the '
             'variables in the approved template, one line per variable. The '
             'variables: {otp} {driver} {merchant} {order} {tracking_url} '
             '{cod_amount}')
    no_answer_template = fields.Text(
        string='Customer not answering - message',
        default=DEFAULT_NO_ANSWER_TEMPLATE,
        help='Sent once a day while the driver keeps calling a customer who '
             'does not answer. Empty = not sent on this channel. Adds '
             '{driver_phone} and {until} (the last calling day) to the '
             'variables of the code message.')
    wa_no_answer_template_name = fields.Char(
        string='Approved template name - customer not answering',
        help='A second template approved by Meta for this message. Empty = '
             'this message is not sent by WhatsApp and falls to the next '
             'channel.')
    test_number = fields.Char(string='Test number')

    @api.depends('kind')
    def _compute_is_whatsapp(self):
        for rec in self:
            rec.is_whatsapp = rec.kind == 'whatsapp'

    def _compute_wa_account_label(self):
        Account = self._qd_wa_account_model()
        for rec in self:
            label = ''
            if Account and rec.wa_account_id:
                account = Account.browse(rec.wa_account_id).exists()
                if account:
                    label = '%s (%s)' % (account.name or '',
                                         account.phone_number or '')
            rec.wa_account_label = label or _('Unspecified')

    @api.onchange('kind')
    def _onchange_kind(self):
        preset = SMS_PRESETS.get(self.kind)
        if preset:
            self.endpoint_url = preset['endpoint_url']
            self.headers_json = preset['headers_json']
            self.body_template = preset['body_template']

    @api.constrains('headers_json')
    def _check_headers(self):
        for rec in self:
            if rec.kind == 'whatsapp' or not rec.headers_json:
                continue
            try:
                parsed = json.loads(rec.headers_json
                                    .replace('{api_key}', 'x')
                                    .replace('{sender}', 'x'))
            except Exception:
                raise ValidationError(_('The headers are not valid JSON.'))
            if not isinstance(parsed, dict):
                raise ValidationError(_('The headers must be a JSON object.'))

    # ------------------------------------------------------------------
    # بيانات اعتماد واتساب
    # ------------------------------------------------------------------
    @api.model
    def _qd_wa_account_model(self):
        """موديول واتساب من أودو Enterprise قد لا يكون مثبّتاً.

        لا نُعلن عليه اعتماداً: الموديول يجب أن يبقى قابلاً للتثبيت على
        النسخة المجتمعية، والقناة النصية تكفي وحدها.
        """
        if 'whatsapp.account' not in self.env:
            return None
        return self.env['whatsapp.account'].sudo()

    def _qd_wa_credentials(self):
        """(معرّف الرقم، رمز الوصول) - من أودو أو من التجاوز اليدوي."""
        self.ensure_one()
        data = self.sudo()
        Account = self._qd_wa_account_model()
        if Account and data.wa_account_id:
            account = Account.browse(data.wa_account_id).exists()
            if account:
                return account.phone_uid, account.token
        return data.wa_phone_uid, data.wa_token

    # ------------------------------------------------------------------
    # الإرسال
    # ------------------------------------------------------------------
    def _qd_send(self, phone, message, kind='otp'):
        """يُرجع (نجح، رمز الاستجابة، تفصيل)."""
        self.ensure_one()
        number = normalize_phone(phone)
        if not number:
            return False, 0, _('Invalid mobile number: %s') % phone
        if self.kind == 'whatsapp':
            return self._qd_send_whatsapp(number, message, kind=kind)
        return self._qd_send_sms(number, message)

    def _qd_send_whatsapp(self, number, message, kind='otp'):
        phone_uid, token = self._qd_wa_credentials()
        if not phone_uid or not token:
            return False, 0, _('The WhatsApp account is not configured (phone '
                               'number id or access token missing).')
        # لكل رسالةٍ قالبُها المعتمد: قالبُ الرمز لا يحمل نصَّ "لم
        # نصل إليك"، وميتا ترفض ما خالف القالب.
        template = (self.wa_no_answer_template_name if kind == 'no_answer'
                    else self.wa_template_name)
        if not template:
            return False, 0, _('No approved template name.')

        # كل سطر في النص متغيّرٌ في القالب، بترتيبه: {{1}} ثم {{2}}...
        # لأن القالب المعتمَد نصّه ثابت عند ميتا ولا نملك إلا ملء فراغاته.
        parameters = [{'type': 'text', 'text': line}
                      for line in (message or '').split('\n') if line.strip()]
        payload = {
            'messaging_product': 'whatsapp',
            'recipient_type': 'individual',
            'to': number,
            'type': 'template',
            'template': {
                'name': template,
                'language': {'code': self.wa_language or 'ar'},
                'components': [{'type': 'body',
                                'parameters': parameters}],
            },
        }
        url = 'https://graph.facebook.com/%s/%s/messages' % (
            self.graph_version or DEFAULT_GRAPH_VERSION, phone_uid)
        try:
            check_outbound_url(self.env, url, 'رابط واتساب')
        except OutboundUrlError as error:
            return False, 0, str(error)[:250]
        try:
            response = requests.post(
                url, json=payload,
                headers={'Authorization': 'Bearer %s' % token,
                         'Content-Type': 'application/json'},
                timeout=REQUEST_TIMEOUT,
                # لا نتبع إعادةَ التوجيه: الحارسُ يفحص الرابط الأول
                # وحدَه، فوجهةُ 302 تصل الشبكةَ الداخلية بلا فحص.
                allow_redirects=False)
        except Exception as error:
            return False, 0, str(error)[:250]
        ok = 200 <= response.status_code < 300
        return ok, response.status_code, '' if ok else (response.text or '')[:250]

    def _qd_send_sms(self, number, message):
        data = self.sudo()
        if not self.endpoint_url or not data.api_key:
            return False, 0, _('The messaging provider is not configured.')
        # النص يمرّ عبر json.dumps ثم تُنزع علاماته: سطر جديد أو علامة
        # اقتباس في رسالة عربية كان يُفسد الـJSON المُرسل.
        safe = json.dumps(message, ensure_ascii=False)[1:-1]
        body = ((self.body_template or '{}')
                .replace('{phone}', number)
                .replace('{message}', safe)
                .replace('{sender}', self.sender_name or '')
                .replace('{api_key}', data.api_key or ''))
        raw_headers = ((self.headers_json or '{}')
                       .replace('{api_key}', data.api_key or '')
                       .replace('{sender}', self.sender_name or ''))
        try:
            headers = json.loads(raw_headers)
        except Exception:
            headers = {'Content-Type': 'application/json'}
        try:
            check_outbound_url(self.env, self.endpoint_url,
                               'رابط مزوّد الرسائل')
        except OutboundUrlError as error:
            return False, 0, str(error)[:250]
        try:
            response = requests.post(self.endpoint_url,
                                     data=body.encode('utf-8'),
                                     headers=headers,
                                     timeout=REQUEST_TIMEOUT,
                                     # كسابقتها: الوجهةُ المفحوصة هي
                                     # الأولى لا التي يُحوَّل إليها.
                                     allow_redirects=False)
        except Exception as error:
            return False, 0, str(error)[:250]
        # رمز 2xx لا يعني دائماً أن الرسالة أُرسلت: بعض المزوّدين يردّ
        # 200 وفي جسمه خطأ. نحفظ الرد ليُقرأ عند الشك.
        ok = 200 <= response.status_code < 300
        return ok, response.status_code, '' if ok else (response.text or '')[:250]

    def action_send_test(self):
        self.ensure_one()
        if not self.test_number:
            raise UserError(_('Enter a number to test with first.'))
        ok, code, error = self._qd_send(
            self.test_number, _('Test\nDelivery system\n123456\nno link'))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Test result'),
                'message': (_('Sent. Response code %s.') % code if ok
                            else _('Failed (%(code)s): %(error)s')
                                 % {'code': code, 'error': error}),
                'sticky': True,
                'type': 'success' if ok else 'danger',
            },
        }


class QuickDeliveryMessage(models.Model):
    """صندوق صادر لرسائل العملاء - يُكتب مع المعاملة ويُرسل بعد تثبيتها.

    رسالةٌ برمز طلبٍ ارتدّت معاملته تُربك العميل ولا يمكن سحبها.
    """
    _name = 'quick.delivery.message'
    _description = 'Customer message outbox'
    _order = 'id desc'

    order_id = fields.Many2one('quick.delivery.order', string='Order',
                               required=True, ondelete='cascade', index=True)
    client_id = fields.Many2one(related='order_id.client_id', store=True,
                                string='Merchant', index=True)
    phone = fields.Char(string='Mobile', required=True)
    body = fields.Text(string='Text', required=True)
    kind = fields.Selection([
        ('otp', 'Receipt code'),
        ('no_answer', 'Customer not answering'),
    ], string='Type', default='otp', required=True, index=True)
    # رقمُ اليوم في رسالة "لم يردّ": رسالةٌ واحدة لكل يوم، ورمزُ
    # الاستلام صفرٌ دائماً فيبقى واحداً للطلب كما كان.
    sequence_no = fields.Integer(string='Day', default=0, required=True)
    channel_id = fields.Many2one('quick.delivery.channel',
                                 string='Channel that succeeded', readonly=True)
    state = fields.Selection([
        ('pending', 'Queued to send'),
        ('sent', 'Sent'),
        ('failed', 'Failed permanently'),
    ], default='pending', required=True, index=True, string='Status')
    attempts = fields.Integer(string='Attempts', default=0)
    next_attempt_at = fields.Datetime(string='Next attempt',
                                      default=fields.Datetime.now, index=True)
    last_error = fields.Text(string='Last error')
    response_code = fields.Integer(string='Response code')
    sent_at = fields.Datetime(string='Sent at')

    _one_per_kind = models.Constraint(
        'unique(order_id, kind, sequence_no)',
        'A message of this type has already been sent for this order.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env.cr.postcommit.add(
            lambda ids=records.ids: self._post_commit_flush(ids))
        return records

    @api.model
    def _post_commit_flush(self, ids):
        try:
            self.browse(ids).sudo()._deliver()
        except Exception:
            _logger.exception('فشل إرسال رسائل العملاء بعد التثبيت '
                              '(ids=%s) - سيعيد المجدول المحاولة', ids)

    @api.model
    def cron_flush_pending(self):
        pending = self.search([
            ('state', '=', 'pending'),
            ('next_attempt_at', '<=', fields.Datetime.now()),
        ], order='next_attempt_at asc', limit=50)
        pending._deliver()

    def _deliver(self):
        channels = self.env['quick.delivery.channel'].sudo().search([])
        for record in self:
            if record.state != 'pending':
                continue
            if not channels:
                record.write({'state': 'failed',
                              'last_error': 'لا قناة إبلاغ مضبوطة'})
                continue
            attempts = record.attempts + 1
            errors = []
            for channel in channels:
                ok, code, error = channel._qd_send(record.phone, record.body,
                                                   kind=record.kind)
                if ok:
                    record.write({'state': 'sent', 'attempts': attempts,
                                  'channel_id': channel.id,
                                  'response_code': code,
                                  'sent_at': fields.Datetime.now(),
                                  'last_error': False})
                    _logger.info('رسالة الطلب %s أُرسلت عبر %s.',
                                 record.order_id.name, channel.name)
                    break
                # التراجع إلى القناة التالية: عميل بلا واتساب أو حاجب
                # لرقمنا موجود دائماً، والطلب لا ينتظر.
                errors.append('%s: %s' % (channel.name, error or code))
            else:
                exhausted = attempts >= MAX_ATTEMPTS
                record.write({
                    'attempts': attempts,
                    'last_error': ' | '.join(errors)[:900],
                    'state': 'failed' if exhausted else 'pending',
                    'next_attempt_at': fields.Datetime.now() + timedelta(
                        minutes=2 ** min(attempts, 5)),
                })
                log = _logger.error if exhausted else _logger.warning
                log('رسالة الطلب %s: المحاولة %d فشلت على كل القنوات (%s)',
                    record.order_id.name, attempts, ' | '.join(errors)[:200])

    def action_retry(self):
        self.write({'state': 'pending', 'attempts': 0,
                    'next_attempt_at': fields.Datetime.now()})
        self.sudo()._deliver()
        return True
