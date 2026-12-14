# -*- coding: utf-8 -*-
import logging
from datetime import timedelta

import requests

from odoo import models, fields, api, _

from .outbound_url import (OutboundUrlError, OutboundUrlUnresolved,
                           check_outbound_url)

_logger = logging.getLogger(__name__)

# تراجع أُسّي: 1، 2، 4، 8... دقائق. سيرفر التاجر المتوقّف لا يُقصف
# بمحاولة كل دقيقة، والطلب لا يُنسى.
MAX_ATTEMPTS = 8
REQUEST_TIMEOUT = 10


class QuickDeliveryWebhook(models.Model):
    """صندوق صادر لإبلاغ التاجر - يُكتب مع المعاملة ويُرسل بعد تثبيتها.

    سبب وجوده: الإرسال المباشر داخل write() كان يقع *قبل* تثبيت
    المعاملة (فيُبلَّغ التاجر بتسليم ترتدّ معاملته بعده)، وكان فشله
    يُهمل بصمت بلا سجل ولا إعادة محاولة. هنا السجل أثرٌ دائم: ماذا
    أُرسل، ومتى، وكم محاولة، وآخر خطأ.
    """
    _name = 'quick.delivery.webhook'
    _description = 'Merchant webhook outbox'
    _order = 'id desc'

    order_id = fields.Many2one('quick.delivery.order', string='Order',
                               required=True, ondelete='cascade', index=True)
    client_id = fields.Many2one(related='order_id.client_id', store=True,
                                string='Merchant', index=True)
    # الوجهةُ على السطر لا على الطلب: الطلبُ الواصل عبر وسيطٍ له
    # وجهتان - التاجرُ يتابع بنظامه، والوسيطُ يتتبّع لعميله. وصفٌّ
    # واحد بوجهتين يعني أن فشلَ إحداهما يُعيد الإرسال إلى الأخرى،
    # فتصل الرسالة مرتين لمن وصلته.
    target_id = fields.Many2one(
        'res.partner', string='Webhook target', index=True,
        ondelete='cascade',
        help='Who this row is sent to. Empty on older rows - and their target '
             'is read from the merchant as it was.')
    payload = fields.Json(string='Payload sent', required=True)
    state = fields.Selection([
        ('pending', 'Queued to send'),
        ('sent', 'Notified'),
        ('failed', 'Failed permanently'),
    ], default='pending', required=True, index=True, string='Status')
    attempts = fields.Integer(string='Attempts', default=0)
    next_attempt_at = fields.Datetime(string='Next attempt',
                                      default=fields.Datetime.now, index=True)
    last_error = fields.Char(string='Last error')
    sent_at = fields.Datetime(string='Sent at')
    response_code = fields.Integer(string='Merchant response code')

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # محاولة فورية *بعد* تثبيت المعاملة: زمن وصول منخفض بلا الكذب
        # على التاجر. ولو انطفأ الخادم قبل التثبيت، لم يُرسل شيء - وهو
        # المطلوب، لأن تغيير الحالة نفسه لم يُثبَّت.
        self.env.cr.postcommit.add(
            lambda ids=records.ids: self._post_commit_flush(ids))
        return records

    @api.model
    def _post_commit_flush(self, ids):
        """تُنفَّذ بعد الـcommit - بمعاملة جديدة ومعالجة أخطاء كاملة.

        خطأ هنا لا يجوز أن يُسقط طلب HTTP الأصلي (الطلب نُفِّذ وثُبِّت
        بالفعل)، فالتقاط كل شيء مقصود.
        """
        try:
            self.browse(ids).sudo()._deliver()
        except Exception:
            _logger.exception('فشل إرسال إبلاغ التاجر بعد التثبيت (ids=%s) - '
                              'سيعيد المجدول المحاولة', ids)

    @api.model
    def cron_flush_pending(self):
        pending = self.search([
            ('state', '=', 'pending'),
            ('next_attempt_at', '<=', fields.Datetime.now()),
            # حدٌّ منخفض مقصود: كل سجل نداء HTTP بمهلة 10ث، فدفعة كبيرة
            # تُبقي المجدول عالقاً وتؤخّر الإبلاغات الجديدة.
        ], order='next_attempt_at asc', limit=50)
        pending._deliver()

    def _deliver(self):
        for record in self:
            if record.state != 'pending':
                continue
            # الوجهةُ من السطر، وتُقرأ من التاجر في الأسطر التي
            # كُتبت قبل أن يصير للإبلاغ وجهتان.
            target = (record.target_id or record.order_id.client_id).sudo()
            url = target.webhook_url
            if not url:
                record.write({'state': 'failed',
                              'last_error': 'لا يوجد Webhook URL لـ%s'
                                            % (target.name or '؟')})
                continue
            attempts = record.attempts + 1
            try:
                # رابطٌ يشير إلى داخل الشبكة يجعل الخادم أداةً للوصول
                # إلى ما لا يصله التاجر - وأخطره عنوان بيانات السحابة.
                check_outbound_url(self.env, url, 'رابط إبلاغ التاجر')
            except OutboundUrlUnresolved as error:
                # تعذّر الحلُّ عارض: تُعاد المحاولة بالتراجع الأُسّي
                # كأي عطلِ شبكة. وختمُه "فاشلاً نهائياً" كان يُضيّع
                # إبلاغَ كل تاجرٍ في دقيقة انقطاعِ DNS واحدة.
                record._qd_retry_later(attempts, str(error)[:250])
                continue
            except OutboundUrlError as error:
                record.write({'state': 'failed', 'attempts': attempts,
                              'last_error': str(error)[:250]})
                _logger.error('رابط إبلاغ مرفوض لـ%s: %s',
                              target.name, error)
                continue
            try:
                response = requests.post(
                    url,
                    json=record.payload,
                    headers={'X-Webhook-Secret': target.webhook_secret or '',
                             'X-Delivery-Id': str(record.id)},
                    timeout=REQUEST_TIMEOUT,
                    # الحارسُ فحص هذا الرابط وحدَه. و`requests` تتبع
                    # إعادةَ التوجيه افتراضياً، فخادمُ التاجر يردّ 302
                    # إلى 169.254.169.254 ويقرأ خادمُنا بيانات اعتماد
                    # المثيل السحابي نيابةً عنه - والحارسُ لا يُستدعى
                    # ثانية. ولا مواصفةَ Webhook تُعيد التوجيه أصلاً.
                    allow_redirects=False,
                )
                record.response_code = response.status_code
                # 3xx صار فشلاً صريحاً. `raise_for_status` لا ترى في
                # التوجيه خطأً، فبلا هذا السطر يُختم الإبلاغُ "أُرسل"
                # وهو لم يصل أحداً - وهذا أسوأ من الفشل، لأنه فشلٌ
                # صامت. والرسالةُ تقول للتاجر ما يُصلحه.
                if 300 <= response.status_code < 400:
                    raise RuntimeError(
                        'رابطُ الإبلاغ يُعيد التوجيه (HTTP %d إلى %s) - '
                        'لا نتبع التوجيه. ضع الرابطَ النهائيّ مباشرة.'
                        % (response.status_code,
                           response.headers.get('Location', '؟')))
                response.raise_for_status()
            except Exception as error:
                record._qd_retry_later(attempts, str(error)[:250])
                continue
            record.write({'state': 'sent', 'attempts': attempts,
                          'sent_at': fields.Datetime.now(), 'last_error': False})

    def _qd_retry_later(self, attempts, message):
        """فشلٌ عارض: تراجعٌ أُسّي، ونهائيٌّ بعد استنفاد المحاولات."""
        self.ensure_one()
        exhausted = attempts >= MAX_ATTEMPTS
        self.write({
            'attempts': attempts,
            'last_error': message,
            'state': 'failed' if exhausted else 'pending',
            'next_attempt_at': fields.Datetime.now() + timedelta(
                minutes=2 ** min(attempts, 6)),
        })
        log = _logger.error if exhausted else _logger.warning
        log('إبلاغ التاجر %s للطلب %s: المحاولة %d فشلت (%s)',
            self.id, self.order_id.name, attempts, message)

    def action_retry(self):
        """إعادة محاولة يدوية من غرفة العمليات لما فشل نهائياً."""
        self.write({'state': 'pending', 'attempts': 0,
                    'next_attempt_at': fields.Datetime.now()})
        self.sudo()._deliver()
        return True
