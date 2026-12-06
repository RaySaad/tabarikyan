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
