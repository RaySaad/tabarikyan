# -*- coding: utf-8 -*-
import base64
import logging
import re
import math
import secrets
from datetime import timedelta

import pytz
from passlib.context import CryptContext

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# نطاق البحث الافتراضي عن مندوب (كم). يُقرأ من إعدادات النظام
# (quick_delivery.dispatch_radius_km) ليُعدَّل بلا تعديل كود.
DEFAULT_DISPATCH_RADIUS_KM = 6.0
# مهلة قبول المندوب للطلب. انقضاؤها يسحب الطلب منه ويعيده إلى البحث.
DEFAULT_ACCEPT_TIMEOUT_SECONDS = 60
# بعد ثلاثة مندوبين يتوقّف التدوير ويُرفع الطلب إلى غرفة العمليات -
# بدل أن يدور بين الجميع حتى ينتهي وقته صامتاً.
MAX_DISPATCH_ATTEMPTS = 3
# نطاق قبول "وصلت": مواقف السوبرماركتات واسعة، فالفرع أوسع من العميل.
DEFAULT_GEOFENCE_STORE_M = 300
DEFAULT_GEOFENCE_CUSTOMER_M = 200
# قراءةٌ أسوأ من هذا لا يُحتجّ بها: "±٥٠٠ متر" لا تُثبت قرباً ولا بعداً،
# فتُعامل معاملة غياب الموقع - يُسمح ويُسجَّل، ولا يُمنع رجلٌ عند الباب
# لأن جواله رديء.
DEFAULT_GEOFENCE_ACCURACY_M = 200
# قراءةٌ عمرها أكثر من دقيقتين ليست "الآن": قد تكون من آخر شارع مرّ به.
MAX_FIX_AGE_SECONDS = 120
# مهلتان متتاليتان بلا استجابة: جواله مات أو انتهت ورديته، وإبقاؤه
# "متاحاً" يجعله يبتلع الطلبات ويُسقطها.
MAX_MISSED_BEFORE_OFFLINE = 2

# حدّ محاولات رمز التسليم على الطلب الواحد. بعده لا يُغلق إلا بصورة.
MAX_OTP_ATTEMPTS = 5

# بصمة مفاتيح الـAPI. دورات مخفّضة عمداً: المفتاح عشوائي بإنتروبيا
# عالية (32 بايت) فلا يُهاجَم بالقاموس، وهذه الدالة تُنفَّذ في **كل**
# طلب يصل من التاجر - التكلفة الكاملة تُضيف عشرات الأجزاء من الثانية
# إلى كل طلب بلا فائدة أمنية. وهو نفس ما تفعله أودو لمفاتيح واجهتها.
API_KEY_CRYPT = CryptContext(['pbkdf2_sha512'], pbkdf2_sha512__rounds=6000)
API_KEY_INDEX_SIZE = 10
API_KEY_MIN_LENGTH = 24

# المنطقة الزمنية التي تُحسب عليها "أيام" العمل (عهدة اليوم، أرباح اليوم).
# الافتراضي الرياض: الخطأ هنا خطأ مالي، لا تجميلي - يوم الرياض يبدأ
# 21:00 UTC من اليوم السابق، فحساب "اليوم" بـ UTC ينقل أول ثلاث ساعات
# من كل يوم سعودي إلى اليوم الذي قبله.
FALLBACK_TZ = 'Asia/Riyadh'


def _day_start_utc(env, reference=None):
    """بداية "اليوم" المحلي معبَّراً عنها بـ UTC ساذج (كما تُخزّن أودو).

    الترتيب: منطقة المستخدم، ثم منطقة السياق، ثم الرياض. لا نقرأ تقويم
    عمل الشركة: resource_calendar_id ليس في res.company الأساسي (يأتي
    من موديول resource)، فقراءته تُسقط الحساب على تثبيت بلا ذلك
    الموديول - والموديول هنا لا يعتمد عليه.
    """
    tz_name = env.user.tz or env.context.get('tz') or FALLBACK_TZ
    try:
        tz = pytz.timezone(tz_name)
    except pytz.UnknownTimeZoneError:          # pragma: no cover - إعداد خاطئ
        _logger.warning('منطقة زمنية غير معروفة %s - نرجع إلى %s',
                        tz_name, FALLBACK_TZ)
        tz = pytz.timezone(FALLBACK_TZ)
    now_utc = pytz.utc.localize(reference or fields.Datetime.now())
    local_midnight = now_utc.astimezone(tz).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return local_midnight.astimezone(pytz.utc).replace(tzinfo=None)


def _month_start_utc(env, reference=None):
    """بداية الشهر المحلي - بنفس منطقة اليوم، لا بـUTC."""
    day_start = _day_start_utc(env, reference)
    tz_name = env.user.tz or env.context.get('tz') or FALLBACK_TZ
    try:
        tz = pytz.timezone(tz_name)
    except pytz.UnknownTimeZoneError:          # pragma: no cover
        tz = pytz.timezone(FALLBACK_TZ)
    local = pytz.utc.localize(day_start).astimezone(tz).replace(day=1)
    return local.astimezone(pytz.utc).replace(tzinfo=None)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # مفهرس: res.partner جدولٌ كبير في قاعدةٍ حقيقية (كل جهة اتصال
    # وكل عنوان تسليم)، وعملاء التوصيل بضعة صفوف فيه. وبلا فهرس
    # يُمسح الجدول كلّه في كل شاشة تجّار وكل تحقّق مفتاح.
    is_qcommerce_client = fields.Boolean(
        string='Delivery client', index=True)
    # مفاتيح الـAPI وسرّ الـWebhook ورابطه: محصورة بمجموعة المدير على
    # مستوى *الحقل* نفسه، لا بإخفائها في العرض وحده. إخفاء العرض يبقي
    # الحقل مقروءاً ومكتوباً عبر RPC أو الاستيراد أو التعديل الجماعي -
    # ورابط الـWebhook المكتوب من أي مستخدم داخلي يحوّل بيانات كل
    # الطلبات (اسم العميل وجواله وموقعه) إلى أي سيرفر يختاره.
    # المفتاح يُخزَّن مُعمّى لا نصّاً: نسخة من قاعدة البيانات أو من
    # نسخة احتياطية كانت تعطي مفاتيح العثيم وبندة جاهزةً لإرسال طلبات
    # باسمهم. والبحث بالبادئة ثم تحقّق البصمة - كما تفعل أودو
    # لمفاتيح واجهتها (res.users.apikeys).
    api_key = fields.Char(
        string='API Key', compute='_compute_api_key',
        inverse='_inverse_api_key', groups='quick_delivery.group_qd_manager',
        help='Always shown empty: what we store is its hash, not its text. '
             'Tap "Generate a new key" and copy it then - it will not be '
             'shown again.')
    api_key_index = fields.Char(
        string='Key prefix', copy=False, index=True,
        groups='quick_delivery.group_qd_manager')
    api_key_hash = fields.Char(
        string='Key hash', copy=False,
        groups='quick_delivery.group_qd_manager')
    has_api_key = fields.Boolean(
        string='Has an API key', compute='_compute_has_api_key',
        compute_sudo=True, search='_search_has_api_key')
    webhook_url = fields.Char(
        string='Webhook URL', groups='quick_delivery.group_qd_manager')
    webhook_secret = fields.Char(
        string='Webhook Secret', groups='quick_delivery.group_qd_manager')
    delivery_fee_per_order = fields.Float(
        string='Delivery fee per order (SAR)', default=12.0,
        groups='quick_delivery.group_qd_manager')
    qd_sms_customer = fields.Boolean(
        string='Send the pickup code to the customer', default=True,
        help='An SMS carrying the code and the tracking link, sent when a '
             'driver is assigned. Turn it off for anyone who passes the code '
             'on themselves - every message costs.')

    # بيئة تجريبية لشريك تكامل: مفتاحٌ بلا عزل يُسند أول شحنة تجريبية
    # إلى أقرب مندوب **حقيقي**، فيصله إشعار ويتحرّك إلى عنوان وهمي.
    # هذا العلَم يفصل العالمين في الإسناد والأرقام معاً.
    qd_is_sandbox = fields.Boolean(
        string='Sandbox client', index=True,
        help='Orders from this customer are seen by no real driver, and enter '
             'neither the ops room nor the figures of the day. They are '
             'assigned to a sandbox driver and the simulator walks them '
             'through the states so the partner can test their integration.')

    # أرقام الشهر لكل سوبرماركت: مع عميل واحد كانت القائمة تكفي، ومع
    # العثيم وبندة وغيرهما لا تكفي - تحتاج "كم طلباً وكم رسماً لكلٍّ".
    qd_month_orders = fields.Integer(
        string='Orders this month', compute='_compute_qd_month_figures',
        compute_sudo=True)
    qd_month_fees = fields.Float(
        string='Fees this month (SAR)', compute='_compute_qd_month_figures',
        compute_sudo=True,
        help='The total of the fees fixed on the delivered orders of the '
             'month - at the fee in force at the time of each order, not the '
             'current one.')
    # الأرقام الحيّة لكل سوبرماركت: الكروت تعرضها، فتُقرأ حالة كل
    # شركة من نظرة واحدة بدل فتح قائمة وفلترتها.
    qd_dedicated_driver_ids = fields.Many2many(
        'quick.delivery.driver', 'qd_driver_client_rel', 'client_id',
        'driver_id', string='Dedicated drivers',
        help='Those dedicated to this company alone. Empty = every driver '
             'serves it.')
    qd_active_orders = fields.Integer(
        string='Orders in progress', compute='_compute_qd_live_figures',
        compute_sudo=True)
    qd_late_orders = fields.Integer(
        string='Late now', compute='_compute_qd_live_figures',
        compute_sudo=True)
    qd_today_delivered = fields.Integer(
        string='Delivered today', compute='_compute_qd_live_figures',
        compute_sudo=True)
    qd_is_configured = fields.Boolean(
        string='Integration complete', compute='_compute_qd_is_configured',
        search='_search_qd_is_configured', compute_sudo=True,
        help='Has an API key and a callback URL - that is, can send orders '
             'and receive status changes.')

    def _compute_api_key(self):
        """لا يُقرأ أبداً: المخزَّن بصمةٌ لا نصّ."""
        for rec in self:
            rec.api_key = ''

    def _inverse_api_key(self):
        for rec in self:
            value = (rec.api_key or '').strip()
            if not value:
                continue
            if len(value) < API_KEY_MIN_LENGTH:
                raise ValidationError(_('The API key is too short (%(len)d '
                                        'characters). The minimum is %(min)d '
                                        '- or tap "Generate a new key".'
                ) % {'len': len(value), 'min': API_KEY_MIN_LENGTH})
            rec.sudo().write({
                'api_key_index': self._qd_api_key_index(value),
                'api_key_hash': self._qd_api_key_hash(value),
            })

    @api.depends('api_key_hash')
    def _compute_has_api_key(self):
        for rec in self:
            rec.has_api_key = bool(rec.sudo().api_key_hash)

    def _search_has_api_key(self, operator, value):
        if operator not in ('in', 'not in'):
            raise NotImplementedError(operator)
        wanted = True in value
        if operator == 'not in':
            wanted = not wanted
        return [('api_key_hash', '!=' if wanted else '=', False)]

    @api.model
    def _qd_api_key_index(self, key):
        return (key or '').strip()[:API_KEY_INDEX_SIZE]

    @api.model
    def _qd_api_key_hash(self, key):
        return API_KEY_CRYPT.hash((key or '').strip())

    @api.model
    def _qd_client_from_api_key(self, key):
        """التاجر من مفتاحه - بالبادئة ثم تحقّق البصمة.

        البحث بالبادئة يُضيّق المرشّحين إلى واحد عملياً، فلا نتحقّق من
        بصمة كل عميل في كل طلب.
        """
        key = (key or '').strip()
        if len(key) < API_KEY_MIN_LENGTH:
            return self.browse()
        candidates = self.sudo().search([
            ('api_key_index', '=', key[:API_KEY_INDEX_SIZE]),
            # الوسيطُ يحمل مفتاحاً ولا يكون تاجراً: فلو قُصر
            # البحثُ على التجّار لرُدَّ مفتاحُه بـ401 وهو صحيح.
            '|', ('is_qcommerce_client', '=', True),
            ('qd_is_broker', '=', True),
        ])
        for client in candidates:
            stored = client.api_key_hash
            if stored and API_KEY_CRYPT.verify(key, stored):
                return client
        return self.browse()

    def action_qd_generate_api_key(self):
        """مفتاح جديد يُعرض مرة واحدة - والقديم يبطل فوراً."""
        self.ensure_one()
        new_key = secrets.token_urlsafe(32)
        self.api_key = new_key
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('New API key for %s') % self.name,
                'message': _('%(key)s\n\nCopy it now and hand it to the '
                             'merchant: it will not be shown again, and what '
                             'we store is its hash, not its text. The old key '
                             'is void - their system will be rejected until '
                             'you give them the new one.'
                ) % {'key': new_key},
                'sticky': True,
                'type': 'warning',
            },
        }

    @api.depends('api_key_hash', 'webhook_url')
    def _compute_qd_is_configured(self):
        # على البصمة لا على المفتاح: المفتاح صار حقلاً محسوباً يُقرأ
        # فارغاً دائماً، فالاعتماد عليه كان يجعل كل تاجر "ربطه ناقص".
        for rec in self:
            data = rec.sudo()
            rec.qd_is_configured = bool(data.api_key_hash
                                        and data.webhook_url)

    def _search_qd_is_configured(self, operator, value):
        """محسوب غير مخزَّن لا يُبحث فيه بلا هذه الدالة - والفلتر
        المطلوب هو "من ربطه ناقص" قبل أن يُرسل أول طلب."""
        if operator not in ('in', 'not in'):
            raise NotImplementedError(operator)
        wanted = True in value
        if operator == 'not in':
            wanted = not wanted
        ready = ['&', ('api_key_hash', '!=', False),
                 ('webhook_url', '!=', False)]
        if wanted:
            return ready
        return ['!'] + ready

    def _compute_qd_live_figures(self):
        """ثلاثة استعلامات مُجمَّعة للقائمة كلها، لا ثلاثة لكل كرت."""
        Order = self.env['quick.delivery.order'].sudo()
        now = fields.Datetime.now()
        day_start = _day_start_utc(self.env)

        def by_client(domain):
            return {client.id: count for client, count in Order._read_group(
                domain + [('client_id', 'in', self.ids)],
                groupby=['client_id'], aggregates=['__count'])}

        active = by_client([('state', 'in', Order.OPEN_STATES)])
        # المنتظرُ ردَّ عميله ليس متأخراً: مهلتُه أيامٌ لا دقائق.
        late = by_client([('state', 'in', Order.OPEN_STATES),
                          ('qd_awaiting_customer', '=', False),
                          ('sla_deadline', '<', now)])
        done = by_client([('state', '=', 'delivered'),
                          ('delivered_at', '>=', day_start)])
        for rec in self:
            rec.qd_active_orders = active.get(rec.id, 0)
            rec.qd_late_orders = late.get(rec.id, 0)
            rec.qd_today_delivered = done.get(rec.id, 0)

    def action_qd_view_live_orders(self):
        self.ensure_one()
        Order = self.env['quick.delivery.order']
        return {
            'type': 'ir.actions.act_window',
            'name': 'الطلبات الجارية - %s' % self.name,
            'res_model': 'quick.delivery.order',
            'view_mode': 'list,form',
            'domain': [('client_id', '=', self.id),
                       ('state', 'in', list(Order.OPEN_STATES))],
        }

    def _compute_qd_month_figures(self):
        """استعلامان مُجمَّعان للقائمة كلها، لا استعلام لكل سطر."""
        Order = self.env['quick.delivery.order'].sudo()
        month_start = _month_start_utc(self.env)
        domain = [('client_id', 'in', self.ids), ('state', '=', 'delivered'),
                  ('delivered_at', '>=', month_start)]
        groups = Order._read_group(
            domain, groupby=['client_id'],
            aggregates=['__count', 'delivery_fee:sum'])
        by_client = {client.id: (count, fees)
                     for client, count, fees in groups}
        for rec in self:
            count, fees = by_client.get(rec.id, (0, 0.0))
            rec.qd_month_orders = count
            rec.qd_month_fees = fees

    def action_qd_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'طلبات %s' % self.name,
            'res_model': 'quick.delivery.order',
            'view_mode': 'list,form',
            'domain': [('client_id', '=', self.id)],
            'context': {'search_default_group_state': 1},
        }


class QuickDeliveryOrder(models.Model):
    _name = 'quick.delivery.order'
    # لا '30 دقيقة' في الوصف: صارت صنفَ خدمةٍ من أصناف، ومنها
    # ما يُسلَّم في اليوم التالي. ووصفٌ يُعِد بما لا يُلزم يُقرأ
    # على أنه عقد.
    _description = 'Delivery shipment'
    _order = 'sla_deadline asc, id desc'

    # الحالات التي يكون الطلب فيها "حياً" - أي يشغل مندوباً.
    OPEN_STATES = ('searching_driver', 'driver_assigned',
                   'arrived_at_store', 'picked_up')
    # آلة الحالات: انتقال غير مذكور هنا مرفوض. النسخة السابقة كانت تكتب
    # أي نص يرسله التطبيق مباشرةً في state - فيقفز المندوب من "تم
    # التعيين" إلى "تم التسليم" بلا استلام، أو يعيد طلباً مسلَّماً إلى
    # الطريق.
    ALLOWED_TRANSITIONS = {
        'searching_driver': ('driver_assigned', 'cancelled'),
        'driver_assigned': ('arrived_at_store', 'picked_up', 'failed',
                            'cancelled', 'searching_driver'),
        'arrived_at_store': ('picked_up', 'failed', 'cancelled'),
        # و'جاري البحث': الطرف يرجع إلى المستودع آخر اليوم
        # ولم يُسلَّم - وإغلاقه إخفاقاً يرمي على المندوب وعلى
        # الشحنة خطيئةً ليست لهما.
        'picked_up': ('delivered', 'failed', 'searching_driver'),
        'delivered': (),
        'failed': (),
        'cancelled': (),
    }

    name = fields.Char(string='Tracking number', required=True, copy=False,
                       readonly=True, default='New', index=True)
    client_id = fields.Many2one('res.partner', string='Company / Merchant',
                                required=True, index=True, ondelete='restrict')
    merchant_order_id = fields.Char(string='Merchant order number', required=True,
                                    index=True)

    # يُثبَّت من العميل لحظة الإنشاء ولا يتبعه بعدها: لو كان related
    # لانقلب تاريخٌ كامل من الطلبات الحقيقية تجريبياً بضغطة صندوق،
    # ولخرجت أرقام أشهرٍ مضت من التقارير بأثر رجعي.
    is_sandbox = fields.Boolean(
        string='Sandbox order', readonly=True, copy=False, index=True,
        help='Created from a sandbox customer - it reaches no real driver.')
    sandbox_step_at = fields.Datetime(
        string='Last simulation step', readonly=True, copy=False)

    # Store Pickup
    store_code = fields.Char(string='Branch code')
    store_name = fields.Char(string='Branch name', required=True)
    # default=0.0 لا تحسيناً: العمود NOT NULL (required)، وأودو يُرسل
    # NULL لا صفراً حين لا تُعطى قيمة - فطلبُ العهدة بلا فرع كان يُكسر
    # على قيد قاعدة البيانات قبل أن يصل قيد بايثون. والحارس الحقيقي
    # للطلبات العادية هو _check_coordinates، وهو يرفض الصفر.
    store_lat = fields.Float(string='Branch Lat', digits=(10, 7),
                             required=True, default=0.0)
    store_lng = fields.Float(string='Branch Lng', digits=(10, 7),
                             required=True, default=0.0)
    # المدينة إلى جانب الإحداثيات لا بدلاً منها: الإسناد يعمل بنصف قطر
    # حول نقطة الاستلام فلا يحتاجها، لكن الشريك يوجّه شحناته بقائمة
    # مدن مخدومة - فبلا كود مدينة لا تُطابق تغطيتنا بتغطيته. والكود
    # مُكبَّر دائماً: 'riyadh' و'Riyadh' و'RIYADH' مدينة واحدة.
    # من أين تُستلم البضاعة. "المستودع" ليس قيمةً هنا عمداً: مستودعك
    # فرعٌ بإحداثيات ثابتة، يُرسَل كأي فرع آخر بلا سطر شيفرة واحد.
    # الذي يحتاج شيفرةً هو ما لا فرع له أصلاً - البضاعة مع المندوب.
    origin_type = fields.Selection([
        ('merchant', 'From the branch or warehouse'),
        ('driver_stock', 'From driver custody'),
    ], string='Goods origin', default='merchant', required=True, index=True,
        help='"From driver custody" is for SIM cards and whatever they carry '
             'with them: no pickup, no arrival at a branch, and only their '
             'distance from the customer is measured.')
    store_city = fields.Char(string='Branch city')
    store_city_code = fields.Char(string='Branch city code', index=True)

    # Customer Delivery
    customer_name = fields.Char(string='Customer name', required=True)
    customer_phone = fields.Char(string='Customer mobile', required=True)
    customer_lat = fields.Float(string='Customer Lat', digits=(10, 7),
                                required=True)
    customer_lng = fields.Float(string='Customer Lng', digits=(10, 7),
                                required=True)
    customer_city = fields.Char(string='Customer city')
    customer_city_code = fields.Char(string='Customer city code', index=True)
    address_notes = fields.Text(string='Address notes')

    # Financials & Bags
    bags_count = fields.Integer(string='Bags', default=1)
    payment_method = fields.Selection([
        ('PREPAID', 'Prepaid'),
        ('COD', 'Cash on delivery')
    ], default='PREPAID', string='Payment method', required=True)
    cod_amount = fields.Float(string='Amount to collect (SAR)', default=0.0)
    # الرسم والعمولة يُثبَّتان على الطلب لا يُقرآن من الإعداد الحالي:
    # رفعُ رسم العثيم من 12 إلى 15 كان يُعيد كتابة كل تقرير سابق
    # بأثر رجعي، فيصير حساب الشهر الماضي رقماً لم يُتَّفق عليه.
    delivery_fee = fields.Float(
        string='Computed delivery fee (SAR)', readonly=True, copy=False,
        help='The store fee as it stood when the order was created.')
    driver_commission = fields.Float(
        string='Computed driver commission (SAR)', readonly=True, copy=False,
        help='The driver commission as it stood when the order was assigned '
             'to them.')
    net_revenue = fields.Float(
        string='Net (SAR)', compute='_compute_net_revenue', store=True,
        help='The delivery fee less the driver commission.')
    is_cod_settled = fields.Boolean(string='Custody settled', default=False)
    cod_settled_at = fields.Datetime(string='Custody settlement date')

    # Proof of Delivery (OTP & Photo)
    # الرمز محصور بمجموعة المدير: المندوب يُدخله ولا يقرأه (المقارنة في
    # الخادم بـsudo)، وغرفة العمليات لا تحتاجه - ومن يقرأه يستطيع إغلاق
    # أي طلب بلا تسليم.
    # رابط التتبع للعميل النهائي: رمز عشوائي طويل هو الحارس الوحيد.
    # لا رقم تسلسلي: QCK-2026-000047 يُخمَّن، فيقرأ أي أحد رمز تسليم
    # أي طلب ويستلم بدل صاحبه.
    tracking_token = fields.Char(
        string='Tracking link token', copy=False, index=True, readonly=True)
    tracking_url = fields.Char(
        string='Customer tracking link', compute='_compute_tracking_url',
        help='Given to the end customer: they see their order status, their '
             'driver and the delivery code.')
    delivery_otp = fields.Char(string='Verification code (OTP)', copy=False,
                               groups='quick_delivery.group_qd_manager')
    # عدد محاولات الرمز: ستة أرقام تُخمَّن بالتكرار، ولم يكن ثمة حدٌّ
    # ولا أثرٌ لمن يحاول. المندوب قد يُغلق طلباً بلا تسليم.
    otp_attempts = fields.Integer(string='Wrong code attempts',
                                  readonly=True, copy=False)
    pod_photo = fields.Binary(string='Proof of delivery photo', attachment=True)
    pod_method = fields.Selection([
        ('otp', 'Code from the customer'),
        ('photo', 'Photo at the door'),
    ], string='Proof of delivery method', readonly=True, copy=False,
        help='Recorded automatically on closing - a delivery with a photo '
             'alone is weaker than one with the code, so it must be sortable '
             'and reviewable.')

    # Failure / Cancellation Reason
    failure_reason = fields.Selection([
        ('customer_no_answer', 'Customer does not answer'),
        ('wrong_address', 'Address or location is wrong'),
        ('customer_refused', 'Customer refused the order'),
        ('store_delayed', 'The store was late preparing the order'),
        ('cancelled_by_merchant', 'Cancelled by the merchant')
    ], string='Reason for failure / cancellation')
    failure_notes = fields.Char(string='Failure notes')

    # SLA 30-Min Timer
    sla_minutes = fields.Integer(string='Target delivery time (min)',
                                 default=30)
    # مفهرسان: كلاهما يُبحث بهما على مدى زمني لا بمفتاح. فلتر
    # "تجاوزت الوقت" وعدّاد تأخّر غرفة العمليات يمسحان الجدول على
    # sla_deadline، و"أرباح اليوم" تُحسب لكل مندوب في كل استطلاع
    # على delivered_at.
    sla_deadline = fields.Datetime(string='Delivery deadline',
                                   compute='_compute_deadline', store=True,
                                   index=True)
    delivered_at = fields.Datetime(string='Actual delivery time', index=True)

    # Dispatch & State
    # المندوب كيان مستقل لا مستخدم أودو: لا رخصة مدفوعة لكل مندوب، ولا
    # دخول إلى /web من جوال يُسلَّم لغيره غداً. ondelete='restrict'
    # لأن حذف المندوب يمسح تاريخ من أوصل ماذا - الأرشفة هي الطريق.
    # لماذا لم يُسنَد: كان الطلب يجلس في "جاري البحث" بلا سبب مكتوب،
    # فيُخمَّن: أبعيد؟ أمشغول؟ أمنصرف؟ وكلٌّ منها يستدعي قراراً مختلفاً
    # (نطاق أوسع، أو مندوب إضافي، أو تنبيههم ليفتحوا التطبيق).
    dispatch_note = fields.Char(string='Reason no driver was assigned', readonly=True,
                                copy=False)
    # مندوبُ المنصّات لا يظهر في الاختيار: لا يرى طلبات الشركة على
    # جواله، فإسنادُه بيدٍ يُعلّق الطلب على من لا يعلم به.
    driver_id = fields.Many2one('quick.delivery.driver',
                                string='Assigned driver', index=True,
                                ondelete='restrict',
                                domain=['|', '|',
                                        ('work_instant', '=', True),
                                        ('work_parcels', '=', True),
                                        ('work_sims', '=', True)])
    # قياس زمن الوصول: متى أُسند، ومتى علم به جوال المندوب فعلاً.
    # بلا هذين الرقمين يبقى السؤال "هل الإشعار يصل؟" رأياً يتبادله
    # الناس - ومعهما يصير جدولاً يُقرأ قبل شراء تطبيقٍ أصلي.
    assigned_at = fields.Datetime(string='Assigned at', readonly=True,
                                  copy=False)
    driver_seen_at = fields.Datetime(string='Seen by the driver', readonly=True,
                                     copy=False)
    # مسافة المندوب عن هدفه لحظة ضغط الزر - تُكتب دائماً حتى حين
    # يُسمح بالتجاوز: "سُلّم من بُعد ٣٫٢ كم" رقمٌ يُفرز ويُجمَّع عليه،
    # فمن يفعلها مرتين يظهر في تقرير لا في شكوى.
    store_arrival_distance = fields.Integer(
        string='Distance from the branch (m)', readonly=True, copy=False)
    delivery_distance = fields.Integer(
        string='Distance from the customer (m)', readonly=True, copy=False)
    location_trusted = fields.Boolean(
        string='Position trusted', default=True, readonly=True, copy=False,
        help='Turned off if a step was closed without a valid position - so '
             'it shows up in the ops room instead of passing in silence.')
    accepted_at = fields.Datetime(string='Driver accepted at', readonly=True,
                                  copy=False)
    assign_attempts = fields.Integer(string='Times assigned', readonly=True,
                                     copy=False)
    needs_attention = fields.Boolean(
        string='Needs the dispatch room', readonly=True, copy=False, index=True,
        help='The order went round the maximum number of drivers with no '
             'acceptance.')
    decline_ids = fields.One2many('quick.delivery.decline', 'order_id',
                                  string='Declined by')
    decline_count = fields.Integer(string='Times declined',
                                   compute='_compute_decline_count')
    notify_seconds = fields.Integer(
        string='Seconds until the driver saw it', compute='_compute_notify_seconds',
        store=True, readonly=True,
        help='The gap between the assignment and the first time the order '
             'appeared on their phone.')
    state = fields.Selection([
        ('searching_driver', 'Looking for a driver'),
        ('driver_assigned', 'Driver assigned'),
        ('arrived_at_store', 'Driver at the branch'),
        ('picked_up', 'Picked up - on the way'),
        ('delivered', 'Delivery completed'),
        ('failed', 'Delivery failed'),
        ('cancelled', 'Cancelled')
    ], default='searching_driver', string='Status', required=True, index=True)

    # قيد قاعدة بيانات، لا فحصٌ في الكود: فحص التكرار في الـAPI بحثٌ ثم
    # إنشاء، ونداءان متزامنان بنفس رقم الطلب يمرّان كلاهما من الفحص
    # فيُنشأ طلبان لنفس الطلب (ومندوبان، ورسمان).
    _merchant_order_uniq = models.Constraint(
        'unique(client_id, merchant_order_id)',
        'This order number is already registered for the same store.',
    )

    # ------------------------------------------------------------------
    # قيود البيانات
    # ------------------------------------------------------------------
    @api.constrains('store_lat', 'store_lng', 'customer_lat', 'customer_lng')
    def _check_coordinates(self):
        """إحداثيات (0,0) تعني "لم تُرسل" - وكانت تُقبل صامتةً فيصير الفرع
        في خليج غينيا، ويفشل كل إسناد إلى الأبد بلا رسالة خطأ واحدة."""
        for rec in self:
            targets = [(rec.customer_lat, rec.customer_lng, 'Customer')]
            # البضاعة مع المندوب: لا فرع يُقصد، فلا إحداثيات تُطلب.
            # واشتراطها كان يجبر على تلفيق نقطةٍ لا معنى لها، ثم تُقاس
            # عليها مسافة "وصلت للفرع" فتُرفض من كل مكان.
            if rec.origin_type != 'driver_stock':
                targets.insert(0, (rec.store_lat, rec.store_lng, 'Branch'))
            for lat, lng, label in targets:
                if not lat or not lng:
                    raise ValidationError(
                        _('Coordinates for %s are missing - a driver cannot '
                          'be assigned without a location.'
                    ) % label)
                if not -90.0 <= lat <= 90.0 or not -180.0 <= lng <= 180.0:
                    raise ValidationError(
                        _('Coordinates for %(what)s are out of valid range '
                          '(lat=%(lat)s, lng=%(lng)s).'
                    ) % {'what': label, 'lat': lat, 'lng': lng})

    @api.constrains('payment_method', 'cod_amount')
    def _check_cod_amount(self):
        for rec in self:
            if rec.payment_method == 'COD' and rec.cod_amount <= 0:
                raise ValidationError(_('A cash-on-delivery order with a zero '
                                        'collection amount - the amount is '
                                        'required, otherwise the driver '
                                        'custody goes out short.'))
            if rec.payment_method == 'PREPAID' and rec.cod_amount:
                raise ValidationError(_('A prepaid order with a collection '
                                        'amount of %s - nothing is collected '
                                        'on it.'
                ) % rec.cod_amount)

    @api.constrains('sla_minutes')
    def _check_sla_minutes(self):
        for rec in self:
            if rec.sla_minutes <= 0:
                raise ValidationError(_('The target delivery time must be '
                                        'greater than zero.'))

    @api.depends('tracking_token')
    def _compute_tracking_url(self):
        base = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '')
        for rec in self:
            token = rec.sudo().tracking_token
            rec.tracking_url = '%s/track/%s' % (base, token) if token else ''

    @api.depends('delivery_fee', 'driver_commission')
    def _compute_net_revenue(self):
        for rec in self:
            rec.net_revenue = rec.delivery_fee - rec.driver_commission

    @api.depends('create_date', 'sla_minutes')
    def _compute_deadline(self):
        for rec in self:
            base_time = rec.create_date or fields.Datetime.now()
            rec.sla_deadline = base_time + timedelta(minutes=rec.sla_minutes)

    # ------------------------------------------------------------------
    # الإنشاء والكتابة
    # ------------------------------------------------------------------
    @api.model
    def _qd_city_code(self, value):
        """كود المدينة كما يُخزَّن: مُكبَّراً بلا فراغات حافّة.

        التطبيع عند الدخول لا عند المقارنة: لو تُرك لكل مقارنة لنُسي
        في واحدة، فمرّت شحنةٌ إلى مدينة لا نخدمها.
        """
        return (str(value or '').strip() or False) and             str(value).strip().upper()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for field in ('store_city_code', 'customer_city_code'):
                if vals.get(field):
                    vals[field] = self._qd_city_code(vals[field])
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'quick.delivery.order'
                ) or 'QCK-%s' % fields.Datetime.now().strftime('%Y%m%d%H%M%S%f')
            if vals.get('origin_type') == 'driver_stock'                     and not vals.get('store_name'):
                vals['store_name'] = 'عهدة المندوب'
            # العزل يُقرأ من العميل هنا لا بـrelated - انظر تعليق الحقل.
            if 'is_sandbox' not in vals and vals.get('client_id'):
                vals['is_sandbox'] = self.env['res.partner'].sudo().browse(
                    vals['client_id']).qd_is_sandbox
        records = super().create(vals_list)
        for rec in records:
            if not rec.delivery_fee:
                rec.sudo().delivery_fee = \
                    rec.client_id.sudo().delivery_fee_per_order
            # الرمز يُكتب بـsudo بعد الإنشاء، لا في vals: الحقل محصور
            # بمجموعة المدير، فكتابته في vals تمنع غرفة العمليات من
            # إنشاء طلب يدوياً بخطأ صلاحية.
            if not rec.sudo().delivery_otp:
                rec.sudo().delivery_otp = self._generate_otp()
            if not rec.sudo().tracking_token:
                rec.sudo().tracking_token = secrets.token_urlsafe(24)
            # ترتيب مقصود: إبلاغ الإنشاء أولاً ثم الإسناد - فيصل التاجر
            # حدثان مرتَّبان (أُنشئ، ثم أُسند) بدل إبلاغين متطابقين.
            rec._queue_merchant_webhook()
            # المندوب التجريبي يُجهَّز عند الفرع **قبل** الإسناد: لو
            # تُرك للمحاكي لفشل الإسناد الأول بـ"لا مندوب في النطاق"
            # وكُتبت ملاحظةٌ لا معنى لها في سجل الشريك.
            if rec.is_sandbox:
                rec._qd_sandbox_prepare_driver()
            rec.auto_assign_nearest_driver()
            if rec.is_sandbox:
                rec._qd_sandbox_schedule_next()
            # طلبٌ أُنشئ ومندوبُه معه (استيراد، أو إسناد يدوي مع
            # الإنشاء) لا يمرّ بـwrite، فكان يصل بلا وقت إسناد: المهلة
            # لا تسحبه أبداً ولا إشعار يصل مندوبه. الختم هنا يسدّ ذلك.
            if rec.driver_id and rec.state == 'driver_assigned'                     and not rec.assigned_at:
                rec._stamp_assignment()
                rec._queue_driver_push()
            rec._notify_dashboard()
        return records

    def write(self, vals):
        new_state = vals.get('state')
        if new_state:
            self._check_transition(new_state)
        # المندوبون السابقون يُلتقطون قبل الكتابة (بعدها فقدنا من كانوا)
        # لكنهم يُحرَّرون *بعدها*: التحرير يسأل "هل عليه طلب حيّ؟"،
        # وقبل الكتابة يكون هذا الطلب نفسه ما زال له - فيبقى "في مهمة"
        # رغم سحب الطلب منه.
        previous_drivers = (self.driver_id if 'driver_id' in vals
                            else self.env['quick.delivery.driver'])

        res = super().write(vals)

        if 'driver_id' in vals:
            # العمولة تُثبَّت لحظة الإسناد، وتُصفَّر إن سُحب المندوب.
            for rec in self:
                rec.sudo().driver_commission = (
                    rec.driver_id.sudo().commission_per_order
                    if rec.driver_id else 0.0)
        if previous_drivers:
            (previous_drivers - self.driver_id).sudo()._qd_refresh_status()
        if new_state and new_state not in self.OPEN_STATES:
            self._release_driver()
        if 'state' in vals or 'driver_id' in vals:
            self._queue_merchant_webhook()
            self._notify_dashboard()
        # الرمز يُرسل عند الإسناد لا عند الإنشاء: قبله لا مندوب يُذكر
        # اسمه، وطلبٌ بلا مندوب ليس عند العميل منه خبر بعد.
        if new_state == 'driver_assigned' or (
                'driver_id' in vals and vals.get('driver_id')):
            assigned = self.filtered(
                lambda rec: rec.state == 'driver_assigned')
            assigned._queue_customer_sms()
            # ختم الإسناد قبل الإشعار: الرقم الذي نقيس به زمن الوصول
            # يجب أن يسبق الدفع لا أن يتبعه.
            assigned._stamp_assignment()
            assigned._queue_driver_push()
        return res

    @api.depends('assigned_at', 'driver_seen_at')
    def _compute_notify_seconds(self):
        for rec in self:
            if rec.assigned_at and rec.driver_seen_at:
                delta = rec.driver_seen_at - rec.assigned_at
                rec.notify_seconds = max(0, int(delta.total_seconds()))
            else:
                rec.notify_seconds = 0

    @api.depends('decline_ids')
    def _compute_decline_count(self):
        for rec in self:
            rec.decline_count = len(rec.decline_ids)

    @api.model
    def _accept_timeout_seconds(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'quick_delivery.accept_timeout_seconds')
        try:
            seconds = int(value) if value else DEFAULT_ACCEPT_TIMEOUT_SECONDS
        except (TypeError, ValueError):
            _logger.warning('مهلة القبول غير صالحة: %r', value)
            return DEFAULT_ACCEPT_TIMEOUT_SECONDS
        # صفر = تعطيل المهلة عمداً، لمن يريد السلوك القديم.
        return max(0, seconds)

    def _accept_seconds_left(self):
        """ما تبقّى للمندوب ليقبل - يعرضه تطبيقه عدّاداً."""
        self.ensure_one()
        timeout = self._accept_timeout_seconds()
        if not timeout or self.accepted_at or not self.assigned_at:
            return 0
        spent = (fields.Datetime.now() - self.assigned_at).total_seconds()
        return max(0, int(timeout - spent))

    def _mark_seen_by_driver(self):
        """أول ظهور للطلب على جوال المندوب - يُكتب مرة واحدة.

        الكتابة من المسار العام تحتاج sudo، والشرط يمنع إعادة ضبط
        الرقم مع كل نداء استطلاع كل ثماني ثوان.
        """
        fresh = self.sudo().filtered(
            lambda rec: rec.assigned_at and not rec.driver_seen_at)
        if fresh:
            fresh.write({'driver_seen_at': fields.Datetime.now()})

    @api.model
    def _day_start_utc_for_env(self):
        """بداية اليوم المحلي - يستعملها الداش بورد لحساب أرقام "اليوم"."""
        return _day_start_utc(self.env)

    @api.model
    def _generate_otp(self):
        """secrets لا random: random مُولِّد شبه عشوائي قابل للتوقع إن
        عُرفت بعض مخرجاته. وستة أرقام لا أربعة."""
        return '%06d' % secrets.randbelow(1000000)

    def _check_transition(self, new_state):
        for rec in self:
            if rec.state == new_state:
                continue
            allowed = self.ALLOWED_TRANSITIONS.get(rec.state, ())
            if new_state not in allowed:
                raise UserError(_('Transition not allowed on order %(order)s: '
                                  'from "%(current)s" to "%(new)s".'
                ) % {
                    'order': rec.name,
                    'current': dict(rec._fields['state'].selection).get(
                        rec.state, rec.state),
                    'new': dict(rec._fields['state'].selection).get(
                        new_state, new_state),
                })

    # ------------------------------------------------------------------
    # دورة حياة المندوب
    # ------------------------------------------------------------------
    def _release_driver(self):
        """يُعاد المندوب إلى "متاح" حين يُغلق الطلب أو يُلغى.

        النسخة السابقة كانت تعيده فقط من مسارَي التطبيق (تسليم/تعذر) -
        فإلغاء التاجر أو إلغاء غرفة العمليات يُبقي المندوب "في مهمة"
        للأبد، فلا يُسنَد له شيء ولا يظهر متاحاً لأحد.
        """
        self.driver_id.sudo()._qd_refresh_status()

    def _notify_dashboard(self):
        self.env['bus.bus']._sendone('quick_delivery_channel', 'order_updated',
                                     {'refresh': True})

    # ------------------------------------------------------------------
    # الإسناد التلقائي
    # ------------------------------------------------------------------
    @api.model
    def _dispatch_radius_km(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'quick_delivery.dispatch_radius_km')
        try:
            return float(value) if value else DEFAULT_DISPATCH_RADIUS_KM
        except (TypeError, ValueError):
            _logger.warning('قيمة غير صالحة لنطاق الإسناد: %r', value)
            return DEFAULT_DISPATCH_RADIUS_KM

    @api.model
    def cron_retry_auto_assign(self):
        unassigned = self.search([('state', '=', 'searching_driver')],
                                 order='sla_deadline asc', limit=200)
        for order in unassigned:
            order.auto_assign_nearest_driver()

    def auto_assign_nearest_driver(self, max_radius_km=None):
        radius = max_radius_km or self._dispatch_radius_km()
        for rec in self:
            if rec.state != 'searching_driver':
                continue
            # طلب أُنشئ بمندوب محدَّد مسبقاً (استيراد، أو إسناد يدوي مع
            # الإنشاء) لا يُنتزع منه: الإسناد التلقائي كان يستبدله بأقرب
            # متاح، فيصير الإسناد اليدوي بلا أثر.
            if rec.driver_id:
                continue
            # طلبٌ دار على الحدّ الأقصى يتوقّف هنا: الدوران بلا نهاية
            # يُخفي المشكلة حتى ينتهي وقت الطلب صامتاً.
            if rec.needs_attention:
                continue
            # المؤرشف مستبعد تلقائياً من search: مندوبٌ أُوقف لا
            # يُسنَد له شيء دون أن نكتب شرطاً لذلك.
            Driver = self.env['quick.delivery.driver'].sudo()
            # من تخلّى عن هذا الطلب لا يُرشَّح له ثانيةً - وإلا أعاده
            # الترتيب إليه بعد ثوانٍ لأنه الأقرب، فيدور في محلّه.
            refused = self.env['quick.delivery.decline'].sudo().search(
                [('order_id', '=', rec.id)]).driver_id
            # المخصَّص لشركة أخرى يُستبعد هنا لا بعد الترتيب: وإلا رُشّح
            # أقربُ مندوب ثم رُفض، فظهر الطلب بلا مندوب وأقربُهم واقف.
            candidates = Driver.search(rec._qd_driver_domain(refused))
            if not candidates:
                rec._qd_explain_no_driver(Driver, radius, refused=refused)
                continue
            origin_lat, origin_lng = rec._qd_dispatch_origin()
            ranked = sorted(
                ((self._haversine(origin_lat, origin_lng,
                                  drv.current_lat, drv.current_lng), drv)
                 for drv in candidates),
                key=lambda pair: pair[0],
            )
            assigned = False
            for distance, driver in ranked:
                if distance > radius:
                    # أبعد من النطاق: والبقية أبعد (القائمة مرتّبة).
                    break
                # قفل صفّ المندوب قبل إسناده: نداءان متزامنان من الـAPI
                # (طلبان في نفس اللحظة) كانا يرشّحان نفس أقرب مندوب
                # ويسندانه لكليهما - كلٌّ في معاملته لا يرى الأخرى.
                if not driver._qd_lock_if_free():
                    continue
                rec.write({'driver_id': driver.id,
                           'state': 'driver_assigned',
                           'dispatch_note': False,
                           'assign_attempts': rec.assign_attempts + 1})
                driver.sudo().write({'driver_status': 'busy'})
                assigned = True
                break
            if not assigned:
                # لا for/else هنا: الـbreak عند تجاوز النطاق كان
                # يتخطّاه، فلا يُكتب أكثر الأسباب وقوعاً.
                rec._qd_explain_no_driver(Driver, radius, ranked,
                                          refused=refused)

    # ------------------------------------------------------------------
    # حارس المسافة
    # ------------------------------------------------------------------
    # "وصلت إلى الفرع" و"تم التسليم" كانا يُقبلان من أي مكان: نداء
    # تغيير الحالة لم يكن يحمل موقعاً أصلاً، والخادم يعرف آخر نبضة
    # استطلاع ولا يقارنها بشيء. فيُغلق الطلب من البيت ولا أثر لذلك.
    #
    # والمنع ليس مطلقاً عمداً: مندوبٌ تعطّل موقعه يقف عند الباب والعميل
    # أمامه، ومنعُه يجعله يتصل بغرفة العمليات في كل طلب. فيُمنع عند
    # البُعد **المؤكَّد** وحده - قراءةٌ جيدة ومسافة أكبر من السماح -
    # ويُسمح بما سواه مع تسجيله علامةً ظاهرة لا باباً خلفياً صامتاً.
    _GEOFENCED_STATES = {
        'arrived_at_store': 'store',
        'picked_up': 'store',
        'delivered': 'customer',
        # "تعذّر التسليم" غير مقيَّد: قد يكتشف أن العنوان خاطئ وهو على
        # بُعد كيلومترين، ومنعُه من الإبلاغ يجعله يصمت.
    }

    def _qd_dispatch_origin(self):
        """النقطة التي تُقاس منها قربُ المندوب.

        الفرع في الطلب المعتاد - فالمندوب يذهب إليه أولاً. أما وقد
        كانت البضاعة معه فلا فرع: إحداثياته أصفار، فكان كل مندوب على
        بُعد خمسة آلاف كيلومتر من خليج غينيا، ولا يُسنَد الطلب أبداً.
        والقرب الذي يعني شيئاً هنا هو القرب من **العميل**.
        """
        self.ensure_one()
        if self.origin_type == 'driver_stock':
            return self.customer_lat, self.customer_lng
        return self.store_lat, self.store_lng

    def _qd_driver_domain(self, refused):
        """المرشّحون للإسناد - نقطة تمديد واحدة.

        استُخرج ليُضاف إليه شرطٌ واحد في حالات أخرى (عهدة الشرائح
        مثلاً) بدل نسخ النطاق كلّه ونسيان بندٍ منه عند أول تعديل.
        """
        self.ensure_one()
        return [
            ('driver_status', '=', 'online'),
            # العزل في الاتجاهين: الحقيقي لا يرى التجريبي، والتجريبي
            # لا يُسنَد إليه طلب عميل حقيقي.
            ('is_sandbox', '=', self.is_sandbox),
            ('current_lat', '!=', 0.0),
            ('current_lng', '!=', 0.0),
            ('id', 'not in', refused.ids),
            '|', ('client_ids', '=', False),
            ('client_ids', 'in', self.client_id.id),
        ]

    @api.model
    def _geofence_param(self, key, default):
        raw = self.env['ir.config_parameter'].sudo().get_param(
            'quick_delivery.geofence_%s' % key)
        try:
            value = int(raw) if raw else default
        except (TypeError, ValueError):
            _logger.warning('نطاق %s غير صالح: %r', key, raw)
            return default
        return max(0, value)

    def _qd_distance_to(self, target, lat, lng):
        """المسافة بالأمتار إلى الفرع أو العميل."""
        self.ensure_one()
        if target == 'store':
            dest = (self.store_lat, self.store_lng)
        else:
            dest = (self.customer_lat, self.customer_lng)
        if not dest[0] or not dest[1]:
            return None
        return int(round(self._haversine(lat, lng, dest[0], dest[1]) * 1000))

    def _qd_sim_skips_store(self, new_state):
        """خطوتا الفرع لا تُقاسان حين لا فرع."""
        return (self.origin_type == 'driver_stock'
                and self._GEOFENCED_STATES.get(new_state) == 'store')

    def _qd_check_location(self, new_state, lat=None, lng=None,
                           accuracy=None, fix_age=None):
        """يمنع إغلاق خطوة من بعيد، ويُسجّل المسافة في كل حال.

        يُرجع المسافة بالأمتار، أو None إن تعذّر التحقّق.
        """
        self.ensure_one()
        target = self._GEOFENCED_STATES.get(new_state)
        if not target or self._qd_sim_skips_store(new_state):
            return None

        # غياب الموقع، أو قراءة سيئة، أو قراءة قديمة: لا يُحتجّ بها في
        # الاتجاهين - لا تُثبت قرباً فتُقبل، ولا بُعداً فتُمنع.
        reason = ''
        if lat is None or lng is None:
            reason = _('No location')
        elif accuracy is not None and accuracy > self._geofence_param(
                'accuracy_m', DEFAULT_GEOFENCE_ACCURACY_M):
            reason = _('Location accuracy +/-%d m') % int(accuracy)
        elif fix_age is not None and fix_age > MAX_FIX_AGE_SECONDS:
            reason = _('Reading %d seconds old') % int(fix_age)
        if reason:
            self.sudo().location_trusted = False
            _logger.info('الطلب %s: %s ← %s بلا تحقّق من المسافة (%s).',
                         self.name, self.driver_id.name, new_state, reason)
            return None

        distance = self._qd_distance_to(target, lat, lng)
        if distance is None:
            return None

        limit = self._geofence_param(
            '%s_m' % target,
            DEFAULT_GEOFENCE_STORE_M if target == 'store'
            else DEFAULT_GEOFENCE_CUSTOMER_M)
        # الدقّة تُضاف إلى السماح: من يقف عند الباب وجهازه يقول
        # "±١٨٠ متر" ليس بعيداً، وردُّه خطأ في النظام لا في الرجل.
        tolerance = limit + int(accuracy or 0)
        if distance > tolerance:
            where = (_('the branch') if target == 'store'
                     else _('the customer\'s location'))
            _logger.warning(
                'الطلب %s: مُنع %s من %s - يبعد %d م عن %s (السماح %d م).',
                self.name, self.driver_id.name, new_state, distance,
                where, tolerance)
            raise UserError(_('You are %(distance)s away from %(where)s.\nGet '
                              'closer and try again. If the location on the '
                              'map is wrong, tap "Delivery failed / problem" '
                              'and tell the ops room.'
            ) % {'distance': self._qd_human_distance(distance),
                 'where': where})
        return distance

    @api.model
    def _qd_human_distance(self, metres):
        if metres >= 1000:
            return _('%.1f km') % (metres / 1000.0)
        return _('%d m') % metres

    def _qd_record_distance(self, new_state, distance):
        if distance is None:
            return
        if new_state == 'arrived_at_store':
            self.sudo().store_arrival_distance = distance
        elif new_state == 'delivered':
            self.sudo().delivery_distance = distance

    # ------------------------------------------------------------------
    # القبول والتخلّي
    # ------------------------------------------------------------------
    def _qd_accept(self, driver):
        """المندوب يؤكّد أنه أخذ الطلب - فيتوقّف عدّاد السحب."""
        self.ensure_one()
        if self.driver_id != driver:
            raise UserError(_('This order is not yours.'))
        if self.state != 'driver_assigned':
            raise UserError(_('An order in this state cannot be accepted.'))
        if self.accepted_at:
            return self
        self.sudo().write({'accepted_at': fields.Datetime.now()})
        # البضاعة في حقيبته منذ الصباح: "تم الاستلام" واقعٌ لا خطوة
        # يُطلب منه أداؤها، وتركُها تُبقي في تطبيقه زرّاً بلا معنى
        # ("وصلت للفرع") ويجعل كل طلب شريحةٍ خطوتين زائدتين.
        if self.origin_type == 'driver_stock'                 and self.state == 'driver_assigned':
            self.write({'state': 'picked_up'})
        # القبول يمحو سجلّ التأخّر: من يستجيب اليوم لا يُحاسَب بأمس.
        driver.sudo().write({'missed_assignments': 0})
        _logger.info('قبل المندوب %s الطلب %s بعد %d ثانية.',
                     driver.name, self.name,
                     (fields.Datetime.now() - self.assigned_at).total_seconds()
                     if self.assigned_at else 0)
        return self

    def _qd_release(self, kind, reason='', by_driver=None):
        """يسحب الطلب من مندوبه ويعيده إلى البحث.

        الرفض الصريح أصدق من الصمت: يُحرّر الطلب فوراً بدل انتظار
        المهلة. وفي الحالتين يُسجَّل من تخلّى عنه حتى لا يُرشَّح له
        ثانيةً.
        """
        self.ensure_one()
        driver = by_driver or self.driver_id
        if not driver or self.state != 'driver_assigned':
            return False
        waited = 0
        if self.assigned_at:
            waited = int((fields.Datetime.now()
                          - self.assigned_at).total_seconds())
        self.env['quick.delivery.decline']._record(
            self, driver, kind, reason, waited)

        values = {
            'driver_id': False,
            'state': 'searching_driver',
            'accepted_at': False,
            'assigned_at': False,
            'driver_seen_at': False,
        }
        # بلغ الحدّ: يتوقّف التدوير ويُرفع إلى غرفة العمليات مُعلَّماً.
        if self.assign_attempts >= MAX_DISPATCH_ATTEMPTS:
            values['needs_attention'] = True
            values['dispatch_note'] = _(
                'Offered to %(count)d drivers with no acceptance - needs '
                'manual assignment.') % {'count': self.assign_attempts}
        self.sudo().write(values)
        driver.sudo()._qd_refresh_status()
        _logger.warning('سُحب الطلب %s من %s (%s) بعد %d ثانية.',
                        self.name, driver.name, kind, waited)
        return True

    def _qd_decline(self, driver, reason=''):
        self.ensure_one()
        if self.driver_id != driver:
            raise UserError(_('This order is not yours.'))
        if self.state != 'driver_assigned':
            raise UserError(_('An order already under way cannot be declined '
                              '- call the ops room.'))
        return self._qd_release('declined', reason, by_driver=driver)

    @api.model
    def cron_reclaim_stalled_assignments(self):
        """يسحب الطلبات من مندوبين لم يقبلوها خلال المهلة.

        بلا هذا، طلبٌ أُسنِد لمندوبٍ نائم يبقى عنده إلى الأبد: مجدول
        إعادة البحث يلتقط "جاري البحث" وحده، وهذا الطلب ليس فيها.
        """
        timeout = self._accept_timeout_seconds()
        if not timeout:
            return
        cutoff = fields.Datetime.now() - timedelta(seconds=timeout)
        stalled = self.search([
            ('state', '=', 'driver_assigned'),
            # الطلب التجريبي ساعتُه عند المحاكي: لو سحبته المهلة لدار
            # على المندوبين التجريبيين ثم رُفعت له "يحتاج غرفة
            # العمليات"، فيرى الشريك عطلاً ليس عطلاً.
            ('is_sandbox', '=', False),
            ('accepted_at', '=', False),
            ('assigned_at', '!=', False),
            ('assigned_at', '<=', cutoff),
        ], limit=100)
        for order in stalled:
            driver = order.driver_id
            lapsed = _('Did not accept within %d seconds') % timeout
            if not order._qd_release('timeout', lapsed):
                continue
            missed = driver.sudo().missed_assignments + 1
            values = {'missed_assignments': missed}
            if missed >= MAX_MISSED_BEFORE_OFFLINE:
                # على الأرجح جواله مات أو انتهت ورديته. إبقاؤه "متاحاً"
                # يجعله يبتلع الطلبات ويُسقطها واحداً بعد آخر.
                values['driver_status'] = 'offline'
                _logger.warning(
                    'أُخرج المندوب %s من الخدمة: %d مهلة متتالية بلا '
                    'استجابة.', driver.name, missed)
            driver.sudo().write(values)
        if stalled:
            # الالتقاط فوراً لا بعد دقيقة: الطلب خسر دقيقةً بالفعل.
            stalled.filtered(
                lambda rec: rec.state == 'searching_driver'
            ).auto_assign_nearest_driver()

    def _qd_explain_no_driver(self, Driver, radius, ranked=None,
                              refused=None):
        """يكتب على الطلب لماذا لم يجد مندوباً.

        السؤال "لماذا لم يُسنَد" يجب أن يجيبه النظام لا أن يبحث عنه
        المستخدم، ولكلّ سبب قرارٌ مختلف.
        """
        self.ensure_one()
        # من تخلّى عنه مستبعَد، فقد يكون الباقي صفراً لهذا السبب وحده -
        # وقراره مختلف تماماً عن "لا مندوب قريب".
        if refused and not ranked:
            note = _('Dropped by %(names)s and no other driver is '
                     'available.') % {
                'names': '، '.join(refused.mapped('name'))}
            if self.dispatch_note != note:
                self.sudo().dispatch_note = note
            return
        # مندوبون متاحون لكنهم مخصَّصون لشركات أخرى: سببٌ مختلف
        # تماماً، وقراره مختلف (ارفع التخصيص أو عيّن مندوباً للشركة).
        dedicated_elsewhere = Driver.search_count([
            ('driver_status', '=', 'online'),
            ('client_ids', '!=', False),
            ('client_ids', 'not in', self.client_id.id),
        ])
        if not ranked and dedicated_elsewhere:
            note = _('The available drivers are dedicated to other '
                     'companies - dedicate a driver to %s or lift the '
                     'dedication.') % self.client_id.name
            if self.dispatch_note != note:
                self.sudo().dispatch_note = note
            return
        if ranked:
            nearest = ranked[0][0]
            note = _('The nearest available driver is %(km).1f km away - the '
                     'radius is %(radius).1f km. Widen the radius or move a '
                     'driver closer.') % {
                'km': nearest, 'radius': radius}
        elif Driver.search_count([('driver_status', '=', 'busy')]):
            note = _('Every available driver is on another order - you need '
                     'an extra driver.')
        elif Driver.search_count([('driver_status', '=', 'online')]):
            note = _('Drivers are available but their locations are unknown - '
                     'they have not opened the app, or not allowed location.')
        else:
            note = _('No driver is available now - everyone is offline.')
        if self.dispatch_note != note:
            self.sudo().dispatch_note = note

    @staticmethod
    def _haversine(lat1, lon1, lat2, lon2):
        R = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = (math.sin(dlat / 2) ** 2
             + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
             * math.sin(dlon / 2) ** 2)
        return R * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

    # ------------------------------------------------------------------
    # إثبات التسليم
    # ------------------------------------------------------------------
    def verify_otp(self, otp_code):
        """المقارنة في الخادم بـsudo: الحقل محصور بالمدير، والمندوب
        يُدخل الرمز ولا يقرأه."""
        self.ensure_one()
        expected = (self.sudo().delivery_otp or '').strip()
        return bool(expected) and secrets.compare_digest(
            str(otp_code or '').strip(), expected)

    @api.model
    def normalize_photo_payload(self, photo_base64):
        """يقبل data-URI أو base64 خاماً، ويرفض ما ليس صورة.

        النسخة السابقة كانت تقبل أي نص base64 - فيُغلق الطلب "تم التسليم"
        بصورة سوداء أو ببكسل واحد، وهي الطريقة الوحيدة للإغلاق بلا رمز.
        """
        raw = (photo_base64 or '').strip()
        if not raw:
            return False
        if raw.startswith('data:'):
            raw = raw.split(',', 1)[-1]
        try:
            decoded = base64.b64decode(raw, validate=True)
        except Exception:
            raise UserError(_('The proof-of-delivery photo is invalid (base64 '
                              'encoding).'))
        if len(decoded) < 4096:
            raise UserError(_('The proof-of-delivery photo is too small (%d '
                              'bytes) - please photograph the order at the '
                              'door.') % len(decoded))
        # JPEG: FF D8 FF | PNG: 89 50 4E 47 | WEBP: RIFF....WEBP
        if not (decoded.startswith(b'\xff\xd8\xff')
                or decoded.startswith(b'\x89PNG')
                or (decoded[:4] == b'RIFF' and decoded[8:12] == b'WEBP')):
            raise UserError(_('The proof-of-delivery file is not an image '
                              '(JPEG/PNG/WEBP).'))
        return raw

    def action_mark_delivered(self, otp_code=None, photo_base64=None):
        """النقطة الوحيدة لإغلاق الطلب تسليماً - من التطبيق أو من أودو."""
        self.ensure_one()
        vals = {'state': 'delivered', 'delivered_at': fields.Datetime.now()}
        if otp_code:
            if self.otp_attempts >= MAX_OTP_ATTEMPTS:
                raise UserError(_('You have passed the code attempt limit '
                                  '(%d) on this order. Close it with a '
                                  'proof-of-delivery photo, or check with the '
                                  'ops room.'
                ) % MAX_OTP_ATTEMPTS)
            if not self.verify_otp(otp_code):
                # المحاولات تُعدّ وتُسجَّل: الحدّ وحده بلا أثر لا يكشف
                # من يحاول التخمين.
                self.sudo().otp_attempts += 1
                _logger.warning(
                    'رمز خاطئ على الطلب %s (المحاولة %d) من المندوب %s',
                    self.name, self.otp_attempts,
                    self.driver_id.name or '-')
                raise UserError(_('The verification code is wrong. Attempts '
                                  'left: %d.'
                ) % max(0, MAX_OTP_ATTEMPTS - self.otp_attempts))
            vals['pod_method'] = 'otp'
            vals['otp_attempts'] = 0
        else:
            photo = self.normalize_photo_payload(photo_base64)
            if not photo:
                raise UserError(_('Please enter the verification code from '
                                  'the customer, or photograph the order at '
                                  'the door - an order does not close without '
                                  'proof.'))
            vals['pod_photo'] = photo
            vals['pod_method'] = 'photo'
        self.write(vals)
        return True

    def action_mark_failed(self, failure_reason=None, failure_notes=None):
        self.ensure_one()
        valid = dict(self._fields['failure_reason'].selection)
        if failure_reason not in valid:
            raise UserError(_('Unknown delivery failure reason: %s')
                            % failure_reason)
        self.write({'state': 'failed',
                    'failure_reason': failure_reason,
                    'failure_notes': failure_notes or ''})
        return True

    # ------------------------------------------------------------------
    # إبلاغ التاجر
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # صفحة تتبع العميل
    # ------------------------------------------------------------------
    STATE_STEPS = ('searching_driver', 'driver_assigned', 'arrived_at_store',
                   'picked_up', 'delivered')

    def _public_tracking_data(self):
        """ما يراه العميل النهائي - ولا شيء غيره.

        لا اسمه ولا عنوانه ولا جواله: يعرفها أصلاً، وإظهارها تُسرَّب
        لمن يقع الرابط بيده. ولا رقم طلب التاجر ولا رسومنا.
        """
        self.ensure_one()
        remaining = 0
        if self.sla_deadline and self.state in self.OPEN_STATES:
            remaining = max(0, int((self.sla_deadline
                                    - fields.Datetime.now()).total_seconds()))
        step = (self.STATE_STEPS.index(self.state)
                if self.state in self.STATE_STEPS else -1)
        return {
            'tracking_number': self.name,
            'state': self.state,
            'state_label': dict(self._fields['state'].selection).get(
                self.state, self.state),
            'step': step,
            'steps_total': len(self.STATE_STEPS),
            'is_open': self.state in self.OPEN_STATES,
            'is_delivered': self.state == 'delivered',
            'remaining_seconds': remaining,
            'store_name': self.store_name,
            'merchant_name': self.client_id.name,
            'bags_count': self.bags_count,
            'cod_amount': self.cod_amount if self.payment_method == 'COD'
                          else 0.0,
            'driver_name': self.driver_id.name or '',
            'driver_phone': self.driver_id.phone or '',
            # الرمز يُعرض ما دام الطلب حياً. بعد التسليم لا معنى له،
            # وإبقاؤه يجعل الرابط المحفوظ في جوال العميل سرّاً بلا سبب.
            'delivery_otp': (self.sudo().delivery_otp
                             if self.state in self.OPEN_STATES else ''),
            'failure_reason': dict(
                self._fields['failure_reason'].selection).get(
                    self.failure_reason, '') if self.failure_reason else '',
        }

    # ------------------------------------------------------------------
    # رسالة العميل
    # ------------------------------------------------------------------
    def _qd_sms_body(self, template):
        """نص الرسالة من قالب المزوّد."""
        self.ensure_one()
        return (template or '')\
            .replace('{otp}', self.sudo().delivery_otp or '')\
            .replace('{driver}', self.driver_id.name or '')\
            .replace('{merchant}', self.client_id.name or '')\
            .replace('{order}', self.name or '')\
            .replace('{tracking_url}', self.tracking_url or '')\
            .replace('{cod_amount}', '%.2f' % (self.cod_amount or 0.0))

    def _queue_customer_sms(self):
        """يُسجَّل في صندوق صادر ويُرسل بعد تثبيت المعاملة.

        الرمز كان يُسلَّم للتاجر ليُوصله، والسلسلة تنقطع عند أول تاجر
        لا يفعل - فيقف المندوب عند الباب بلا سبيل للإغلاق. هنا نُرسله
        نحن.
        """
        channel = self.env['quick.delivery.channel'].sudo().search(
            [], order='sequence, id', limit=1)
        if not channel:
            return
        Message = self.env['quick.delivery.message'].sudo()
        for rec in self:
            if not rec.client_id.sudo().qd_sms_customer:
                continue
            # الطلب التجريبي لا تُرسل رسالته: الرقم وهمي، وقد يكون
            # رقم إنسانٍ حقيقي لا علاقة له بنا.
            if rec.is_sandbox:
                continue
            if not rec.customer_phone or not rec.driver_id:
                continue
            # قيد التفرّد يحمي من التكرار، لكن الفحص هنا يتجنّب
            # استثناءً في كل إعادة إسناد.
            if Message.search_count([('order_id', '=', rec.id),
                                     ('kind', '=', 'otp')]):
                continue
            Message.create({
                'order_id': rec.id,
                'phone': rec.customer_phone,
                'body': rec._qd_sms_body(channel.message_template),
                'kind': 'otp',
            })

    def _stamp_assignment(self):
        for rec in self:
            rec.sudo().write({'assigned_at': fields.Datetime.now(),
                              'driver_seen_at': False})

    def _queue_driver_push(self):
        """إشعار المندوب والتطبيق مغلق.

        بلا تفاصيل عمداً - نفس قاعدة إشعار التطبيق: لا اسم عميل ولا
        عنوان ولا مبلغ على شاشة مقفلة في جهاز قد يُسلَّم لمندوب آخر
        غداً. الفرع وحده يكفي ليعرف إلى أين يتحرّك.
        """
        Push = self.env['quick.delivery.push'].sudo()
        for rec in self:
            if not rec.driver_id:
                continue
            if Push.search_count([('order_id', '=', rec.id),
                                  ('driver_id', '=', rec.driver_id.id),
                                  ('kind', '=', 'new_order')]):
                continue
            Push._enqueue(
                rec.driver_id,
                title=_('New delivery order'),
                body=_('%(store)s - open the app for details') % {
                    'store': rec.store_name or rec.client_id.name or ''},
                url='/driver',
                order=rec,
            )

    def _merchant_webhook_payload(self):
        self.ensure_one()
        return {
            'tracking_number': self.name,
            'order_id': self.merchant_order_id,
            'status': self.state,
            # رمز الـOTP *لا* يُرسل هنا: يُسلَّم مرة واحدة في رد إنشاء
            # الطلب ليعرضه التاجر لعميله. إعادة إرساله في كل تغيير حالة
            # تنشره بلا داعٍ في سجلات التاجر وشبكته.
            # الرابط يُرسل في كل إبلاغ ليضعه التاجر في رسالته لعميله.
            # الرمز نفسه لا يُرسل: من فتح الرابط رآه، ومن لم يفتحه لا
            # داعي لنشره في سجلات التاجر وشبكته.
            'tracking_url': self.tracking_url or None,
            'failure_reason': self.failure_reason or None,
            'failure_notes': self.failure_notes or None,
            'pod_method': self.pod_method or None,
            'driver': {
                'name': self.driver_id.name or None,
                'phone': self.driver_id.phone or None,
                'lat': self.driver_id.current_lat or None,
                'lng': self.driver_id.current_lng or None,
            } if self.driver_id else None,
            'timestamp': fields.Datetime.now().isoformat(),
        }

    def _queue_merchant_webhook(self):
        """يُسجَّل في صندوق صادر داخل نفس المعاملة، ويُرسل بعد تثبيتها.

        النسخة السابقة كانت تنفّذ requests.post داخل write() - أي قبل
        تثبيت المعاملة: لو ارتدّت بعدها، يكون التاجر أُبلغ بتسليم لم
        يحدث. وكان الفشل يُهمل بصمت (except: pass) بلا سجل ولا إعادة
        محاولة، فانقطاع ثلاث دقائق في سيرفر التاجر = طلبات لا يعرف بها
        أبداً.
        """
        Outbox = self.env['quick.delivery.webhook'].sudo()
        for rec in self:
            payload = rec._merchant_webhook_payload()
            for target in rec._qd_webhook_targets():
                Outbox.create({
                    'order_id': rec.id,
                    'target_id': target.id,
                    'payload': payload,
                })

    def _qd_webhook_targets(self):
        """من يُبلَّغ بتغيّر هذه الشحنة: التاجر، والوسيط الذي
        أوصلها.

        **والقاعدة: من له رابطٌ يُبلَّغ** - لا مفتاحَ اختيارٍ ثالث.
        فوضعُ الرابط هو طلبُ الإبلاغ بعينه، وزرٌّ إلى جانبه يُطفأ
        والرابطُ موضوع يجعل الإعداد يُناقض نفسه - ويُسأل بعد شهر
        "لماذا لا يصلني شيء" والجوابُ في زرٍّ لا يُنظر إليه.

        والوسيطُ يحتاجه حقيقةً: هو من يتتبّع لعميله، وبلا إبلاغٍ
        لا يعرف أن الطرد سُلّم. والتاجرُ قد يتابع بنظامه أيضاً -
        فمن أراد ألّا يصله شيء أفرغ رابطه.
        """
        self.ensure_one()
        targets = self.env['res.partner'].browse()
        for partner in (self.client_id, self.broker_id):
            holder = partner.sudo()
            if holder and holder.webhook_url and holder not in targets:
                targets |= holder
        return targets
