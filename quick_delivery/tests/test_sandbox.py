# -*- coding: utf-8 -*-
"""البيئة التجريبية لشركاء التكامل، ونداء الإلغاء.

سأل شريكٌ قبل أن يبدأ الاختبار: "هل بيئتكم صندوق رمل آمن، أم أنها
تُرسل إلى مندوبين حقيقيين؟" - وكان الجواب الصادق: **ليست آمنة**. إذ
كان ترشيح المندوبين يقبل كل من لا تخصيص له، أي كلّهم تقريباً. فأول
شحنة تجريبية تُسنَد إلى أقرب مندوبٍ حقيقي متصل، ويصله إشعارٌ على
جواله، ويتحرّك إلى عنوانٍ لا وجود له.

وهذه الاختبارات تحرس الفصل في **الاتجاهين**: التجريبي لا يبلغ
الحقيقي، والحقيقي لا يُسنَد إلى تجريبي. وحراسةُ اتجاهٍ واحد تمرّ
بموديول يعزل كل شيء على أنه نجاح.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged

from .test_quick_delivery import QuickDeliveryCommon

CANCEL_URL = '/api/v1/qcommerce/orders/%s/cancel'
API_URL = '/api/v1/qcommerce/orders'


@tagged('post_install', '-at_install')
class TestSandboxIsolation(QuickDeliveryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_client = cls.env['res.partner'].create({
            'name': 'شريك تكامل (تجريبي)',
            'is_qcommerce_client': True,
            'qd_is_sandbox': True,
            'api_key': 'SBXKEY-1-0123456789abcdefghij',
        })

    def _sandbox_order(self, ref='SBX-1', **extra):
        vals = {
            'client_id': self.partner_client.id,
            'merchant_order_id': ref,
            'store_name': 'فرع وهمي',
            'store_lat': 24.7100, 'store_lng': 46.6700,
            'customer_name': 'عميل وهمي', 'customer_phone': '0550000000',
            'customer_lat': 24.7200, 'customer_lng': 46.6800,
        }
        vals.update(extra)
        return self.Order.create(vals)

    # --------------------------------------------------------- العزل
    def test_a_sandbox_order_never_reaches_a_real_driver(self):
        """هذا هو السبب الذي وُجد من أجله كل ما في هذا الملف."""
        order = self._sandbox_order('SBX-REAL')
        self.assertTrue(order.is_sandbox)
        self.assertNotEqual(order.driver_id, self.driver,
                            'شحنة تجريبية أُسندت إلى مندوب حقيقي')
        self.assertTrue(order.driver_id,
                        'لم يُسنَد لها مندوب تجريبي - فلا شيء يُختبر')
        self.assertTrue(order.driver_id.is_sandbox)

    def test_a_real_order_never_reaches_a_sandbox_driver(self):
        """الاتجاه الآخر: مندوبٌ وهمي يلتقط طلب العثيم فيضيع الطلب."""
        self._sandbox_order('SBX-SEED')          # يُنشئ مندوباً تجريبياً
        sandbox_drivers = self.Driver.search([('is_sandbox', '=', True)])
        self.assertTrue(sandbox_drivers, 'لم يُنشأ مندوب تجريبي أصلاً')
        sandbox_drivers.write({'driver_status': 'online',
                               'current_lat': 24.7100,
                               'current_lng': 46.6700})
        real = self._order(merchant_order_id='REAL-1')
        self.assertEqual(real.driver_id, self.driver)
        self.assertFalse(real.is_sandbox)

    def test_the_sandbox_driver_is_not_a_person(self):
        """لا رمز دخول له: من يملك رقمه لا يدخل التطبيق باسمه."""
        order = self._sandbox_order('SBX-PERSON')
        driver = order.driver_id
        self.assertFalse(driver.sudo().pin_hash)
        self.assertEqual(driver.client_ids, self.partner_client,
                         'غير مربوط بعميله - حزام الأمان الثاني مفقود')

    def test_the_flag_is_frozen_at_creation(self):
        """لو تبع العميلَ لانقلب تاريخٌ كامل من الطلبات الحقيقية
        تجريبياً بضغطة صندوق، وخرجت أرقام أشهرٍ مضت من التقارير."""
        order = self._sandbox_order('SBX-FROZEN')
        self.partner_client.qd_is_sandbox = False
        order.invalidate_recordset()
        self.assertTrue(order.is_sandbox)

    def test_a_real_order_is_not_marked_sandbox(self):
        self.assertFalse(self._order(merchant_order_id='REAL-2').is_sandbox)

    # ---------------------------------------------------- لا تلوّث
    def test_sandbox_is_out_of_the_general_figures(self):
        """"سُلّم اليوم ٤٠" ومنها اثنتا عشرة وهمية رقمٌ لا يُوثق به."""
        Home = self.env['quick.delivery.home']
        before = Home.get_home()['kpis']['active']
        self._sandbox_order('SBX-KPI')
        self.assertEqual(Home.get_home()['kpis']['active'], before,
                         'شحنة تجريبية دخلت أرقام غرفة العمليات')

    def test_a_sandbox_driver_is_not_counted_as_capacity(self):
        Home = self.env['quick.delivery.home']
        self._sandbox_order('SBX-CAP')
        drivers = self.Driver.search([('is_sandbox', '=', True)])
        drivers.write({'driver_status': 'online'})
        kpis = Home.get_home()['kpis']
        self.assertEqual(
            kpis['online_drivers'] + kpis['busy_drivers'],
            self.Driver.search_count([('is_sandbox', '=', False),
                                      ('driver_status', '!=', 'offline')]))

    def test_no_message_is_sent_for_a_sandbox_order(self):
        """الرقم وهمي - وقد يكون رقم إنسانٍ حقيقي لا علاقة له بنا."""
        Channel = self.env['quick.delivery.channel']
        Channel.search([]).unlink()
        Channel.create({
            'name': 'رسالة نصية', 'kind': 'taqnyat', 'sequence': 1,
            'endpoint_url': 'http://sms.invalid/send',
            'api_key': 'SMS-KEY-0123456789abcdefghij',
            'sender_name': 'TEST',
            'message_template': '{otp}',
        })
        order = self._sandbox_order('SBX-SMS')
        self.assertEqual(self.env['quick.delivery.message'].search_count(
            [('order_id', '=', order.id)]), 0)

    def test_the_reclaim_cron_leaves_sandbox_alone(self):
        """لو سحبته المهلة لدار على المندوبين التجريبيين ثم رُفعت له
        "يحتاج غرفة العمليات"، فيرى الشريك عطلاً ليس عطلاً."""
        order = self._sandbox_order('SBX-TMO')
        driver = order.driver_id
        order.sudo().write({
            'assigned_at': fields.Datetime.now() - timedelta(hours=1)})
        self.Order.cron_reclaim_stalled_assignments()
        order.invalidate_recordset()
        self.assertEqual(order.driver_id, driver, 'سُحبت الشحنة التجريبية')
        self.assertFalse(order.needs_attention)

    # ------------------------------------------------------- المحاكي
    def test_the_simulator_walks_the_order_to_delivered(self):
        order = self._sandbox_order('SBX-WALK')
        seen = [order.state]
        for _unused in range(6):
            if order.state == 'delivered':
                break
            order._qd_sandbox_advance()
            order.invalidate_recordset()
            seen.append(order.state)
        self.assertEqual(order.state, 'delivered', 'عَلِق عند %s' % seen)
        self.assertIn('arrived_at_store', seen, 'قفز فوق الوصول للفرع')
        self.assertIn('picked_up', seen, 'قفز فوق الاستلام')

    def test_the_simulator_closes_with_the_real_proof_path(self):
        """لو أغلق بتجاوز الرمز لاختبر الشريك مساراً لا يوجد."""
        order = self._sandbox_order('SBX-POD')
        for _unused in range(6):
            if order.state == 'delivered':
                break
            order._qd_sandbox_advance()
            order.invalidate_recordset()
        self.assertEqual(order.pod_method, 'otp')
        self.assertTrue(order.delivered_at)

    def test_the_simulator_accepts_before_it_arrives(self):
        """القبول خطوةٌ مستقلة: الشريك يرى إبلاغين لا واحداً."""
        order = self._sandbox_order('SBX-ACC')
        self.assertFalse(order.accepted_at)
        order._qd_sandbox_advance()
        order.invalidate_recordset()
        self.assertTrue(order.accepted_at)
        self.assertEqual(order.state, 'driver_assigned')

    def test_the_cron_picks_up_a_fresh_order(self):
        order = self._sandbox_order('SBX-CRON')
        order.sudo().write({'sandbox_step_at': False})
        self.Order.cron_qd_simulate_sandbox()
        order.invalidate_recordset()
        self.assertTrue(order.sandbox_step_at, 'لم يلتقطه المجدول')

    def test_the_cron_ignores_real_orders(self):
        real = self._order(merchant_order_id='REAL-CRON')
        state = real.state
        self.Order.cron_qd_simulate_sandbox()
        real.invalidate_recordset()
        self.assertEqual(real.state, state)
        self.assertFalse(real.sandbox_step_at)

    def test_the_simulator_can_be_switched_off(self):
        """شريكٌ يريد أن يقود الحالات بنفسه."""
        self.env['ir.config_parameter'].sudo().set_param(
            'quick_delivery.sandbox_auto_advance', 'False')
        order = self._sandbox_order('SBX-OFF')
        order.sudo().write({'sandbox_step_at': False})
        self.Order.cron_qd_simulate_sandbox()
        order.invalidate_recordset()
        self.assertFalse(order.sandbox_step_at)

    def test_a_broken_step_setting_falls_back(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'quick_delivery.sandbox_step_seconds', 'بسرعة')
        self.assertGreaterEqual(self.Order._qd_sandbox_step_seconds(), 5)


@tagged('post_install', '-at_install')
class TestCancelEndpoint(HttpCase):
    """الإلغاء عبر HTTP: التاجر يُلغي عنده، وبلا هذا النداء لا سبيل
    لإخبارنا - فيذهب المندوب إلى فرعٍ لطلبٍ أُلغي قبل نصف ساعة."""

    KEY = 'CNLKEY-1-0123456789abcdefghij'
    OTHER_KEY = 'OTHKEY-1-0123456789abcdefghij'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = cls.env['res.partner'].create({
            'name': 'تاجر الإلغاء', 'is_qcommerce_client': True,
            'api_key': cls.KEY,
        })
        cls.other = cls.env['res.partner'].create({
            'name': 'تاجر آخر', 'is_qcommerce_client': True,
            'api_key': cls.OTHER_KEY,
        })
        # مندوب متاح عند الفرع: بدونه يبقى الطلب "جاري البحث" فلا
        # يُختبر الإلغاء بعد الإسناد - وهو أهم ما في النداء.
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب الإلغاء', 'phone': '0553330001',
            'driver_status': 'online',
            'current_lat': 24.71, 'current_lng': 46.67,
        })
        cls.env.cr.flush()

    def _order(self, ref, client=None):
        return self.env['quick.delivery.order'].sudo().create({
            'client_id': (client or self.client).id,
            'merchant_order_id': ref,
            'store_name': 'فرع', 'store_lat': 24.71, 'store_lng': 46.67,
            'customer_name': 'عميل', 'customer_phone': '0550000000',
            'customer_lat': 24.72, 'customer_lng': 46.68,
        })

    def _cancel(self, ref, key=None, body=None):
        return self.url_open(
            CANCEL_URL % ref,
            data=json.dumps(body or {}).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'X-API-Key': key or self.KEY})

    def test_an_open_order_is_cancelled(self):
        order = self._order('CNL-1')
        self.env.cr.flush()
        response = self._cancel('CNL-1')
        self.assertEqual(response.status_code, 200, response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, 'cancelled')
        self.assertEqual(order.failure_reason, 'cancelled_by_merchant')

    def test_the_reason_is_kept(self):
        self._order('CNL-REASON')
        self.env.cr.flush()
        self._cancel('CNL-REASON', body={'reason': 'العميل غيّر رأيه'})
        order = self.env['quick.delivery.order'].sudo().search(
            [('merchant_order_id', '=', 'CNL-REASON')])
        self.assertEqual(order.failure_notes, 'العميل غيّر رأيه')

    def test_the_driver_is_released(self):
        """وإلا بقي "في مهمة" فلا تصله طلبات، لطلبٍ أُلغي."""
        order = self._order('CNL-DRV')
        self.env.cr.flush()
        self.assertEqual(order.driver_id, self.driver)
        self._cancel('CNL-DRV')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.driver_status, 'online')

    def test_cancelling_twice_is_success_not_error(self):
        """إعادة المحاولة بعد انقطاع شبكة لا ينبغي أن توقف نظام الشريك."""
        self._order('CNL-TWICE')
        self.env.cr.flush()
        self.assertEqual(self._cancel('CNL-TWICE').status_code, 200)
        self.assertEqual(self._cancel('CNL-TWICE').status_code, 200)

    def test_a_picked_up_order_is_refused(self):
        """البضاعة مع المندوب: الإلغاء هنا يحتاج إرجاعاً لا شطباً."""
        order = self._order('CNL-PICKED')
        self.assertEqual(order.state, 'driver_assigned')
        order.write({'state': 'arrived_at_store'})
        order.write({'state': 'picked_up'})
        self.env.cr.flush()
        response = self._cancel('CNL-PICKED')
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json().get('code'), 'already_picked_up')

    def test_a_delivered_order_is_refused(self):
        order = self._order('CNL-DONE')
        order.write({'state': 'arrived_at_store'})
        order.write({'state': 'picked_up'})
        order.action_mark_delivered(otp_code=order.sudo().delivery_otp)
        self.env.cr.flush()
        response = self._cancel('CNL-DONE')
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json().get('code'), 'already_closed')

    def test_an_unknown_reference_is_404(self):
        response = self._cancel('NO-SUCH-ORDER')
        self.assertEqual(response.status_code, 404, response.text)

    def test_a_merchant_cannot_cancel_another_merchants_order(self):
        """بلا حصر البحث بعميل المفتاح يُلغي تاجرٌ طلب تاجرٍ آخر
        بتخمين رقم."""
        self._order('CNL-MINE')
        self.env.cr.flush()
        response = self._cancel('CNL-MINE', key=self.OTHER_KEY)
        self.assertEqual(response.status_code, 404, response.text)

    def test_the_tracking_number_works_too(self):
        order = self._order('CNL-TRACK')
        self.env.cr.flush()
        response = self._cancel(order.name)
        self.assertEqual(response.status_code, 200, response.text)

    def test_a_bad_key_is_rejected(self):
        self._order('CNL-KEY')
        self.env.cr.flush()
        response = self._cancel('CNL-KEY', key='WRONG-0123456789abcdefghij')
        self.assertEqual(response.status_code, 401, response.text)
