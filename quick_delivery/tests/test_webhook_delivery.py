# -*- coding: utf-8 -*-
"""إرسالُ إبلاغ التاجر فعلاً - لا وضعُه في الصفّ فحسب.

كان الصفُّ مُغطّى بالاختبارات ولم يكن **الإرسالُ** كذلك: يُكتب
السطر ويُفحص، ولا يُنفَّذ `_deliver` قطّ. فلمّا صار للإبلاغ وجهتان
بقي سطران يقرآن متغيّراً لم يعد موجوداً - `NameError` في كل إرسال.

ولم يسقط اختبارٌ واحد، لأن أحداً لم يصل إلى ذلك السطر. واكتُشف
صدفةً حين قُرئ الكود لوصف الإبلاغ لشريكٍ في بريد.

**وصمتُه كان سيكون تامّاً**: الفشلُ يُلتقط في `except Exception`
فيُسجَّل في `last_error` ويُعاد ثماني مرات، ثم يُطفأ السطرُ "فشل
نهائياً". فالتاجر لا يُبلَّغ، ولا شيء يصرخ - إلا شاشةٌ لا تُفتح
إلا عند الشكوى.
"""
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged

from .test_quick_delivery import QuickDeliveryCommon


class _Response:
    status_code = 200

    def raise_for_status(self):
        return None


@tagged('post_install', '-at_install')
class TestWebhookDelivery(QuickDeliveryCommon):

    def _queued(self, order):
        return self.env['quick.delivery.webhook'].sudo().search(
            [('order_id', '=', order.id)], order='id desc')

    def test_the_delivery_actually_runs(self):
        """الاختبارُ يُنفّذ _deliver لا يكتفي بوجود السطر: وهذا بعينه
        ما لم يكن مُغطّى."""
        self.client.write({'webhook_url': 'http://merchant.invalid/hook',
                           'webhook_secret': 'S3CRET'})
        order = self._order(merchant_order_id='HOOK-1')
        rows = self._queued(order)
        self.assertTrue(rows, 'لم يُكتب سطرُ إبلاغ')
        rows.write({'state': 'pending'})
        with patch('odoo.addons.quick_delivery.models.webhook_outbox'
                   '.requests.post', return_value=_Response()) as sent:
            rows._deliver()
        self.assertTrue(sent.called, 'لم يُرسل شيء')
        self.assertEqual(rows[0].state, 'sent')

    def test_the_secret_sent_is_the_targets_own(self):
        """الوجهةُ صارت على السطر، والسرُّ يجب أن يتبعها: سرُّ التاجر
        لا يُرسل إلى الوسيط، وسرُّ الوسيط لا يُرسل إلى التاجر - وإلا
        رفض كلٌّ منهما الإبلاغ."""
        broker = self.env['res.partner'].create({
            'name': 'وسيط الإبلاغ', 'qd_is_broker': True,
            'webhook_url': 'http://broker.invalid/hook',
            'webhook_secret': 'BROKER-SECRET'})
        self.client.write({'webhook_url': 'http://merchant.invalid/hook',
                           'webhook_secret': 'MERCHANT-SECRET'})
        order = self._order(merchant_order_id='HOOK-2',
                            broker_id=broker.id)
        rows = self._queued(order)
        self.assertEqual(len(rows.mapped('target_id')), 2,
                         'الوجهتان لم تُكتبا')
        rows.write({'state': 'pending'})
        with patch('odoo.addons.quick_delivery.models.webhook_outbox'
                   '.requests.post', return_value=_Response()) as sent:
            rows._deliver()
        pairs = {call.kwargs['url'] if 'url' in call.kwargs
                 else call.args[0]: call.kwargs['headers']['X-Webhook-Secret']
                 for call in sent.call_args_list}
        self.assertEqual(pairs.get('http://broker.invalid/hook'),
                         'BROKER-SECRET')
        self.assertEqual(pairs.get('http://merchant.invalid/hook'),
                         'MERCHANT-SECRET')

    def test_a_target_without_a_url_fails_with_its_name(self):
        """والسببُ يُسمّي مَن لا رابطَ له: "لا يوجد رابط" وحدها تترك
        غرفة العمليات تبحث في وجهتين."""
        self.client.write({'webhook_url': 'http://merchant.invalid/hook'})
        order = self._order(merchant_order_id='HOOK-3')
        rows = self._queued(order)
        self.client.write({'webhook_url': False})
        rows.write({'state': 'pending'})
        rows._deliver()
        self.assertEqual(rows[0].state, 'failed')
        self.assertIn(self.client.name, rows[0].last_error)


class _Redirect:
    """خادمُ تاجرٍ يردّ بإعادة توجيه - بابُ SSRF الذي كان مفتوحاً."""
    status_code = 302
    headers = {'Location': 'http://169.254.169.254/latest/meta-data/'}

    def raise_for_status(self):
        # هذا بعينه موضعُ الخطر: `raise_for_status` لا ترى في 3xx خطأً،
        # فبلا حارسٍ صريح يُختم الإبلاغُ "أُرسل" وهو لم يصل أحداً.
        return None


@tagged('post_install', '-at_install')
class TestOutboundRedirects(QuickDeliveryCommon):
    """`requests` تتبع إعادةَ التوجيه افتراضياً.

    والحارسُ يفحص الرابطَ الأول وحدَه، فخادمُ التاجر يردّ 302 إلى
    169.254.169.254 - عنوانِ بيانات المثيل السحابي - ويقرأه خادمُنا
    نيابةً عنه. وأوسعُ أبوابِ هذا الصنف نقطةُ الدفع، إذ يكتبها
    **المندوب** من متصفحه لا مديرٌ موثوق.
    """

    def _queued(self, order):
        return self.env['quick.delivery.webhook'].sudo().search(
            [('order_id', '=', order.id)], order='id desc')

    def test_the_webhook_does_not_follow_a_redirect(self):
        self.client.write({'webhook_url': 'http://merchant.invalid/hook'})
        order = self._order(merchant_order_id='REDIR-1')
        rows = self._queued(order)
        rows.write({'state': 'pending', 'attempts': 0})

        with patch('odoo.addons.quick_delivery.models.webhook_outbox'
                   '.requests.post', return_value=_Redirect()) as sent:
            rows._deliver()

        self.assertFalse(sent.call_args.kwargs.get('allow_redirects', True),
                         'التوجيهُ ما زال مُتَّبعاً')
        self.assertNotEqual(rows[0].state, 'sent',
                            'التوجيهُ حُسب نجاحاً - وهو فشلٌ صامت')
        self.assertIn('التوجيه', rows[0].last_error or '')

    def test_an_unresolvable_host_is_retried_not_abandoned(self):
        """الرفضُ النهائيُّ لما لا يُحلّ كان سيُضيّع إبلاغَ كلِّ تاجرٍ
        في دقيقةِ انقطاعِ DNS واحدة. "ممنوع" حكمٌ نهائيّ، و"لم أستطع
        الفحصَ الآن" عارضٌ تُعاد المحاولة بعده."""
        self.client.write({'webhook_url': 'http://merchant.invalid/hook'})
        order = self._order(merchant_order_id='DNS-1')
        rows = self._queued(order)
        rows.write({'state': 'pending', 'attempts': 0})

        with patch('odoo.addons.quick_delivery.models.outbound_url'
                   '.socket.getaddrinfo', side_effect=OSError('no DNS')):
            rows._deliver()

        self.assertEqual(rows[0].state, 'pending', 'لم تُعد المحاولة')
        self.assertTrue(rows[0].next_attempt_at > fields.Datetime.now())

    def test_a_private_target_is_refused_for_good(self):
        """وهذا بخلافه: حكمٌ نهائيّ لا تُعاد المحاولة بعده."""
        self.client.write({'webhook_url': 'http://10.0.0.5/hook'})
        order = self._order(merchant_order_id='PRIV-1')
        rows = self._queued(order)
        rows.write({'state': 'pending', 'attempts': 0})
        rows._deliver()
        self.assertEqual(rows[0].state, 'failed')
