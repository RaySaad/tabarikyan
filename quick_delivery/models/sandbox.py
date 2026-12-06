# -*- coding: utf-8 -*-
"""بيئة اختبار لشركاء التكامل: عزلٌ أولاً، ثم محاكاة.

شريك مثل OTO يسأل قبل أن يبدأ: "هل بيئة الاختبار آمنة، أم أنها تُرسل
الطلبات إلى مندوبين حقيقيين؟" - والجواب قبل هذا الملف كان: **ليست
آمنة**. فترشيح المندوبين كان يقبل كل من لا تخصيص له، أي كل مندوب
تقريباً. فأول شحنة تجريبية تُسنَد إلى أقرب مندوب حقيقي متصل، ويصله
إشعار على جواله، ويتحرّك إلى عنوان لا وجود له.

والعزل وحده لا يكفي: طلبٌ معزول بلا مندوب يجلس في "جاري البحث" إلى
الأبد، فلا يرى الشريك شيئاً من سلسلة الحالات التي جاء يختبرها. فلزم
أن يسير أحدٌ بالطلب - وهذا المحاكي.

وهو يسلك **الطرق نفسها** لا طرقاً موازية: الإسناد بـauto_assign،
والقبول بـ_qd_accept، والتسليم بـaction_mark_delivered مع الرمز
الصحيح. فما يختبره الشريك هو السلوك الحقيقي، لا تمثيلٌ له.
"""
import logging
from datetime import timedelta

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)

# زمن الخطوة الواحدة. ثلاثون ثانية تُنهي الطلب في دقيقتين: سريعٌ بما
# يكفي لئلا ينتظر الشريك، وبطيءٌ بما يكفي ليرى كل حالة تصله إبلاغاً
# منفصلاً بدل أن تنهال الستّة دفعةً واحدة.
SANDBOX_STEP_SECONDS = 30
# أقل من هذا تصير الحالات دفعةً واحدة فتفقد المحاكاة معناها.
MIN_SANDBOX_STEP_SECONDS = 5
# مندوبون تجريبيون لكل عميل: عشرُ شحناتٍ متوازية لا ينبغي أن تنتظر
# صفّاً خلف مندوبٍ واحد، وفي الوقت نفسه لا نُغرق القاعدة بمندوبٍ لكل
# طلب تجريبي.
MAX_SANDBOX_DRIVERS = 5
# بادئة لا تشبه جوالاً سعودياً (05x): فلا تتصادم مع رقم مندوب حقيقي
# ولا يظنّها أحدٌ رقماً يُتّصل به.
SANDBOX_PHONE_PREFIX = '07'

PARAM_STEP = 'quick_delivery.sandbox_step_seconds'
PARAM_ENABLED = 'quick_delivery.sandbox_auto_advance'


class QuickDeliveryOrderSandbox(models.Model):
    _inherit = 'quick.delivery.order'

    # ------------------------------------------------------------------
    # الإعدادات
    # ------------------------------------------------------------------
    @api.model
    def _qd_sandbox_step_seconds(self):
        raw = self.env['ir.config_parameter'].sudo().get_param(PARAM_STEP)
        try:
            value = int(raw) if raw else SANDBOX_STEP_SECONDS
        except (TypeError, ValueError):
            _logger.warning('قيمة غير صالحة لخطوة المحاكاة: %r', raw)
            value = SANDBOX_STEP_SECONDS
        return max(MIN_SANDBOX_STEP_SECONDS, value)

    @api.model
    def _qd_sandbox_auto_advance(self):
        """مفتاح إطفاء: شريكٌ يريد أن يقود الحالات بنفسه يُطفئه."""
        raw = self.env['ir.config_parameter'].sudo().get_param(
            PARAM_ENABLED, 'True')
        return str(raw).strip().lower() not in ('0', 'false', 'no', 'off')

    # ------------------------------------------------------------------
    # المندوب التجريبي
    # ------------------------------------------------------------------
    def _qd_sandbox_driver(self):
        """مندوب تجريبي متاح لهذا العميل - يُنشأ عند الحاجة.

        مربوطٌ بالعميل عبر client_ids: حزامٌ ثانٍ فوق علَم is_sandbox،
        فلو سقط أحدهما يوماً بقي الآخر يمنع التسرّب.
        """
        self.ensure_one()
        Driver = self.env['quick.delivery.driver'].sudo()
        client = self.client_id
        pool = Driver.with_context(active_test=False).search(
            [('is_sandbox', '=', True), ('client_ids', 'in', client.id)],
            order='id')
        free = pool.filtered(lambda drv: drv.driver_status != 'busy')
        if free:
            return free[0]
        if len(pool) >= MAX_SANDBOX_DRIVERS:
            # كلّهم مشغولون: الطلب ينتظر دوره - وهو سلوكٌ حقيقي أيضاً،
            # خيرٌ من مندوبٍ جديد لكل شحنة حتى تمتلئ القاعدة.
            return pool[0]
        return Driver.create({
            'name': _('Sandbox driver %(index)d - %(client)s') % {
                'index': len(pool) + 1, 'client': client.name or ''},
            'phone': '%s%07d' % (SANDBOX_PHONE_PREFIX,
                                 client.id * 100 + len(pool)),
            'is_sandbox': True,
            'client_ids': [(6, 0, [client.id])],
            'driver_status': 'offline',
            'notes': _('Created by the simulator to test the integration. Not '
                       'a person: no PIN, and no mobile that rings.'),
        })

    def _qd_sandbox_prepare_driver(self):
        """يضعه عند الفرع ويجعله متاحاً - قبل الإسناد لا بعده."""
        self.ensure_one()
        driver = self._qd_sandbox_driver()
        if driver.driver_status == 'busy':
            return driver
        # نقطة الانطلاق لا إحداثيات الفرع: طلب العهدة بلا فرع، فوضعُ
        # المندوب التجريبي عند (0,0) يُبقيه خارج النطاق إلى الأبد.
        origin_lat, origin_lng = self._qd_dispatch_origin()
        driver.write({
            'current_lat': origin_lat,
            'current_lng': origin_lng,
            'last_ping': fields.Datetime.now(),
            'driver_status': 'online',
        })
        return driver

    # ------------------------------------------------------------------
    # المحاكي
    # ------------------------------------------------------------------
    def _qd_sandbox_advance(self):
        """خطوة واحدة في سلسلة الحالات - بالطرق الحقيقية لا بمحاذاتها."""
        self.ensure_one()
        state = self.state
        if state == 'searching_driver':
            self._qd_sandbox_prepare_driver()
            self.auto_assign_nearest_driver()
        elif state == 'driver_assigned':
            # القبول خطوةٌ مستقلة عن الوصول: الشريك يرى "أُسند" ثم
            # "قَبِل" إبلاغين، كما سيراهما في الإنتاج.
            if not self.accepted_at:
                self._qd_accept(self.driver_id)
            else:
                self.write({'state': 'arrived_at_store'})
        elif state == 'arrived_at_store':
            self.write({'state': 'picked_up'})
        elif state == 'picked_up':
            # بالرمز الصحيح لا بتجاوزه: هكذا يُختبر مسار الإثبات نفسه،
            # ويصل الشريك pod_method = otp كما في الطلب الحقيقي.
            self.action_mark_delivered(otp_code=self.sudo().delivery_otp)
        self.sudo().write({'sandbox_step_at': fields.Datetime.now()})
        self._qd_sandbox_schedule_next()
        return True

    @api.model
    def _qd_sandbox_schedule_next(self, delay=None):
        """يحجز تشغيلاً للمجدول بعد الخطوة بدل انتظار الدورة التالية.

        أقصر دورة في أودو دقيقة كاملة، فبلا هذا الحجز تصير كل شحنة
        تجريبية خمس دقائق - انتظارٌ طويل لمن يجلس يجرّب ربطه ويرقب
        الإبلاغات تصل.
        """
        cron = self.env.ref('quick_delivery.ir_cron_simulate_sandbox',
                            raise_if_not_found=False)
        if not cron:
            return False
        cron.sudo()._trigger(at=fields.Datetime.now() + timedelta(
            seconds=delay or self._qd_sandbox_step_seconds()))
        return True

    @api.model
    def cron_qd_simulate_sandbox(self):
        if not self._qd_sandbox_auto_advance():
            return
        cutoff = fields.Datetime.now() - timedelta(
            seconds=self._qd_sandbox_step_seconds())
        orders = self.sudo().search([
            ('is_sandbox', '=', True),
            ('state', 'in', list(self.OPEN_STATES)),
            '|', ('sandbox_step_at', '=', False),
                 ('sandbox_step_at', '<=', cutoff),
        ], order='id', limit=200)
        for order in orders:
            # نقطة حفظ لكل طلب: شحنةٌ تجريبية بمعطياتٍ غريبة تُخرج
            # استثناءً، فلا تُسقط معها بقية الدفعة.
            try:
                with self.env.cr.savepoint():
                    order._qd_sandbox_advance()
            except Exception:
                _logger.exception('تعثّرت محاكاة الطلب التجريبي %s',
                                  order.name)
        return True
