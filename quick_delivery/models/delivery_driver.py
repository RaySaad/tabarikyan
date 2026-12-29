# -*- coding: utf-8 -*-
"""المندوب ككيان منفصل - لا مستخدم أودو داخلي.

الفرق ليس تنظيمياً:

* **الرخصة**: Odoo.sh يحاسب على كل مستخدم داخلي. عشرون مندوباً كانوا
  عشرين رخصة لمن يحتاج شاشة واحدة.
* **الأمن**: المستخدم الداخلي يدخل /web ويرى ما تسمح به مجموعته - وجوال
  المندوب يُسلَّم لغيره غداً. الكيان المنفصل لا يملك دخولاً لأودو
  إطلاقاً: رمز جلسة ينتهي، ومسارات API محدودة.
* **الدخول**: رمز بـ43 حرفاً لا يُكتب على جوال. هنا: جوال + رمز سري
  (PIN) مُعمّى، والخادم يُصدر رمز جلسة.
"""
import hashlib
import logging
import re
import secrets
from datetime import timedelta

from passlib.context import CryptContext

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# الـPIN سرٌّ منخفض الإنتروبيا (أربعة إلى ستة أرقام)، فيُعمّى بعدد
# دورات كامل - لا بالعدد المخفّض الذي تستعمله أودو لمفاتيح الـAPI
# العشوائية. والقفل بعد المحاولات الخاطئة هو الحماية الحقيقية.
PIN_CRYPT_CONTEXT = CryptContext(['pbkdf2_sha512'])

PIN_RE = re.compile(r'^\d{4,6}$')

# أرقام سرية مرفوضة: القفل يحمي من تخمين مندوبٍ بعينه، لكنه لا يحمي
# من تجريب "1234" على كل المندوبين - ولا يُحتسب فشلٌ على من لم يُجرَّب
# رقمه بعد. فالمنع عند الاختيار هو الحارس.
WEAK_PINS = {
    '0000', '1111', '2222', '3333', '4444', '5555', '6666', '7777',
    '8888', '9999', '1234', '4321', '1212', '2580', '0123',
    '000000', '111111', '123456', '654321', '121212', '112233',
    '123123', '999999', '555555',
}

# عمر جلسة التطبيق: وردية كاملة وزيادة، ثم إعادة دخول.
SESSION_HOURS = 16


def _token_digest(token):
    """بصمةُ رمز الجلسة - وهي وحدها ما يُحفظ.

    الرمزُ نفسه يعيش في جوال المندوب فقط. فنسخةٌ مسرّبة من قاعدة
    البيانات أو نسخةٌ احتياطية في يدٍ غريبة لا تفتح جلسةَ أحد: البصمةُ
    لا تُعكس، والرمزُ عشوائيٌّ بـ256 بتاً فلا يُخمَّن.
    """
    return hashlib.sha256((token or '').encode('utf-8')).hexdigest()
MAX_PIN_ATTEMPTS = 5
LOCK_MINUTES = 15


class QuickDeliveryDriver(models.Model):
    _name = 'quick.delivery.driver'
    _description = 'Delivery driver'
    _order = 'name'

    name = fields.Char(string='Driver name', required=True, index=True)
    active = fields.Boolean(string='Active', default=True)
    # لغةُ تطبيقه. وأساطيل السعودية أكثرُ مندوبيها غيرُ ناطقين
    # بالعربية: شاشةٌ عربيةٌ فقط تجعل الرجل يحفظ مواضعَ الأزرار
    # ويضغط بالعادة لا بالقراءة - ويضغط الخطأ حين تتغيّر الشاشة.
    #
    # وهي افتراضٌ لا قيد: المندوب يُبدّلها بزرٍّ في التطبيق، ويبقى
    # اختيارُه على جهازه. فمن سُجّل بلغةٍ خطأ يُصلحها بنفسه ولا
    # ينتظر غرفة العمليات.
    app_lang = fields.Selection([
        ('ar', 'Arabic'),
        ('en', 'English'),
    ], string='App language', default='ar', required=True,
        help='The language their screen opens in the first time. They switch '
             'it themselves from a button at the top of the app.')
    phone = fields.Char(
        string='Driver mobile', required=True,
        help='The login number for the app. Any format is accepted (05x or '
             '+9665x or 009665x) - the comparison is on the last nine digits.')
    # مفتاح الدخول: آخر تسع خانات من الأرقام وحدها. المندوب يكتب رقمه
    # كما يحفظه - 0551234567 أو +966551234567 - فلا يُحرم من الدخول
    # لاختلاف صيغة لا معنى له.
    login_key = fields.Char(
        string='Sign-in key', compute='_compute_login_key',
        store=True, index=True, copy=False)
    # تخصيص المندوب لشركة: فارغ = يخدم الجميع، ومحدَّد = لا يصله طلب
    # غيرها. العثيم قد يشترط مندوبين مخصَّصين له، وبندة لا.
    client_ids = fields.Many2many(
        'res.partner', 'qd_driver_client_rel', 'driver_id', 'client_id',
        string='Serves these companies',
        domain=[('is_qcommerce_client', '=', True)],
        help='Leave it empty to serve every company. Naming a company keeps '
             'the orders of other companies away from them in automatic '
             'dispatch.')
    serves_all_clients = fields.Boolean(
        string='Serves everyone', compute='_compute_serves_all_clients',
        search='_search_serves_all_clients')
    vehicle_plate = fields.Char(string='Vehicle plate')
    notes = fields.Text(string='Notes')
    # مندوب تجريبي: لا يصله طلب عميل حقيقي أبداً، ولا يُسنَد الطلب
    # التجريبي إلى غيره. وهو ليس شخصاً: لا رمز دخول له ولا جوال يرنّ.
    is_sandbox = fields.Boolean(
        string='Sandbox driver', index=True, copy=False,
        help='Created by the simulator to test integrations with partners. It '
             'does not appear in the ops room and no real order reaches it.')

    # ------------------------------------------------------------------
    # بيانات الدخول
    # ------------------------------------------------------------------
    pin = fields.Char(
        string='PIN', compute='_compute_pin',
        inverse='_inverse_pin', groups='quick_delivery.group_qd_manager',
        help='Four to six digits. Stored hashed - it cannot be read back '
             'after it is written, not even from the database. If the driver '
             'forgets it, another is generated.')
    pin_hash = fields.Char(
        string='PIN hash', copy=False,
        groups='quick_delivery.group_qd_manager')
    has_pin = fields.Boolean(
        string='Has a PIN', compute='_compute_has_pin',
        search='_search_has_pin', compute_sudo=True,
        help='A driver with no PIN cannot sign in to the app.')
    session_token_hash = fields.Char(
        string='Session token digest', copy=False, index=True,
        groups='quick_delivery.group_qd_manager',
        help='SHA-256 of the session token. The token itself lives only on '
             "the driver's phone.")
    session_expiry = fields.Datetime(
        string='Session expiry', copy=False,
        groups='quick_delivery.group_qd_manager')
    session_device = fields.Char(
        string='Device', copy=False, readonly=True,
        groups='quick_delivery.group_qd_manager')
    login_fail_count = fields.Integer(
        string='Failed sign-in attempts', copy=False, readonly=True)
    login_locked_until = fields.Datetime(
        string='Locked until', copy=False, readonly=True)

    # ------------------------------------------------------------------
    # الحالة والموقع
    # ------------------------------------------------------------------
    driver_status = fields.Selection([
        ('offline', 'Offline'),
        ('online', 'Available for orders'),
        ('busy', 'On a delivery'),
    ], default='offline', string='Driver status', required=True, index=True)
    current_lat = fields.Float(string='Current latitude', digits=(10, 7))
    current_lng = fields.Float(string='Current longitude', digits=(10, 7))
    last_ping = fields.Datetime(string='Last position update')

    # ------------------------------------------------------------------
    # المحفظة والعهدة
    # ------------------------------------------------------------------
    # مهلات متتالية بلا قبول. يُصفَّر عند أول قبول - من يستجيب اليوم
    # لا يُحاسَب بأمس.
    missed_assignments = fields.Integer(
        string='Timeouts without a response', readonly=True, copy=False)
    commission_per_order = fields.Float(
        string='Driver commission per order (SAR)', default=8.0,
        groups='quick_delivery.group_qd_manager')
    cod_custody_balance = fields.Float(
        string='Cash custody (COD)', compute='_compute_driver_wallet',
        compute_sudo=True)
    today_delivered_count = fields.Integer(
        string='Orders completed today', compute='_compute_driver_wallet',
        compute_sudo=True)
    today_earnings = fields.Float(
        string='Earnings today (SAR)', compute='_compute_driver_wallet',
        compute_sudo=True)

    order_ids = fields.One2many('quick.delivery.order', 'driver_id',
                                string='Orders')

    _login_key_uniq = models.Constraint(
        'unique(login_key)',
        'This mobile number belongs to another driver - the login '
        'number must be unique.',
    )
    _session_token_uniq = models.Constraint(
        'unique(session_token_hash)',
        'This session token is already in use by another driver.',
    )

    # ------------------------------------------------------------------
    # الحقول المحسوبة والقيود
    # ------------------------------------------------------------------
    @api.model
    def _phone_key(self, phone):
        digits = re.sub(r'\D', '', phone or '')
        return digits[-9:] if len(digits) >= 9 else digits

    @api.depends('client_ids')
    def _compute_serves_all_clients(self):
        for rec in self:
            rec.serves_all_clients = not rec.client_ids

    def _search_serves_all_clients(self, operator, value):
        if operator not in ('in', 'not in'):
            raise NotImplementedError(operator)
        wanted = True in value
        if operator == 'not in':
            wanted = not wanted
        return [('client_ids', '=' if wanted else '!=', False)]

    def _qd_serves(self, client):
        """هل يخدم هذا المندوب هذه الشركة؟"""
        self.ensure_one()
        return not self.client_ids or client in self.client_ids

    @api.depends('phone')
    def _compute_login_key(self):
        for rec in self:
            rec.login_key = self._phone_key(rec.phone)

    @api.constrains('current_lat', 'current_lng')
    def _check_position(self):
        """جوالٌ معطوب أو نداء مُلفَّق كان يضع المندوب خارج الكرة
        الأرضية، فيُفسد الخريطة وحساب المسافات."""
        for rec in self:
            if not -90.0 <= rec.current_lat <= 90.0:
                raise ValidationError(_('Latitude out of range: %s')
                                      % rec.current_lat)
            if not -180.0 <= rec.current_lng <= 180.0:
                raise ValidationError(_('Longitude out of range: %s')
                                      % rec.current_lng)

    @api.constrains('phone')
    def _check_phone(self):
        for rec in self:
            if len(self._phone_key(rec.phone)) < 9:
                # النصُّ الفارغ يُرفع من السطر: مُصدِّرُ gettext يراه
                # لاصقاً بـ`_()` فيحسبه msgid فارغاً ويُحذّر في كل
                # تصدير - وتحذيرٌ يتكرّر بلا سبب يُعلّم تجاهلَ غيره.
                phone = rec.phone or ''
                raise ValidationError(
                    _('Driver mobile "%s" is too short - it needs '
                      'at least nine digits to be a valid login '
                      'number.') % phone)

    def _compute_pin(self):
        """لا يُقرأ أبداً: المخزَّن بصمةٌ لا نصّ."""
        for rec in self:
            rec.pin = ''

    def _inverse_pin(self):
        for rec in self:
            value = (rec.pin or '').strip()
            if not value:
                continue
            if not PIN_RE.match(value):
                raise ValidationError(_('The login PIN must be four to six '
                                        'digits only.'))
            if value in WEAK_PINS or len(set(value)) == 1:
                raise ValidationError(_('The login PIN "%s" is one of the '
                                        'predictable numbers. Choose another '
                                        '- or tap "Generate PIN".') % value)
            rec.sudo().write({
                'pin_hash': PIN_CRYPT_CONTEXT.hash(value),
                # رمز جديد يُنهي الجلسات القائمة: من يُغيَّر رمزه يُخرج
                # من كل جهاز، وإلا بقي الجهاز المفقود داخلاً.
                'session_token_hash': False,
                'session_expiry': False,
                'login_fail_count': 0,
                'login_locked_until': False,
            })

    @api.depends('pin_hash')
    def _compute_has_pin(self):
        for rec in self:
            rec.has_pin = bool(rec.sudo().pin_hash)

    def _search_has_pin(self, operator, value):
        """حقل محسوب غير مخزَّن لا يُبحث فيه بلا هذه الدالة - وغرفة
        العمليات تحتاج "من لم يُسلَّم رمزه بعد" قبل بداية الوردية."""
        if operator not in ('in', 'not in'):
            raise NotImplementedError(operator)
        wanted = True in value
        if operator == 'not in':
            wanted = not wanted
        return [('pin_hash', '!=', False)] if wanted             else [('pin_hash', '=', False)]

    def _compute_driver_wallet(self):
        """استعلامان مُجمَّعان للمجموعة كلها، لا استعلاماك لكل مندوب.

        الداش بورد يقرأ هذه الحقول لكل مندوب في كل تحديث.
        """
        Order = self.env['quick.delivery.order'].sudo()
        day_start = Order._day_start_utc_for_env()

        cod_groups = Order._read_group(
            [('driver_id', 'in', self.ids), ('state', '=', 'delivered'),
             ('payment_method', '=', 'COD'), ('is_cod_settled', '=', False)],
            groupby=['driver_id'], aggregates=['cod_amount:sum'])
        cod_by_driver = {driver.id: total for driver, total in cod_groups}

        # الأرباح من العمولة المثبَّتة على كل طلب، لا من العمولة
        # الحالية مضروبة في العدد: تعديل العمولة كان يُغيّر أرباح أيام
        # مضت - ومنها أيام صُرفت بالفعل.
        today_groups = Order._read_group(
            [('driver_id', 'in', self.ids), ('state', '=', 'delivered'),
             ('delivered_at', '>=', day_start)],
            groupby=['driver_id'],
            aggregates=['__count', 'driver_commission:sum'])
        today_by_driver = {driver.id: (count, earned)
                           for driver, count, earned in today_groups}

        for rec in self:
            rec.cod_custody_balance = cod_by_driver.get(rec.id, 0.0)
            delivered_today, earned_today = today_by_driver.get(
                rec.id, (0, 0.0))
            rec.today_delivered_count = delivered_today
            rec.today_earnings = earned_today

    # ------------------------------------------------------------------
    # الدخول والجلسة
    # ------------------------------------------------------------------
    @api.model
    def _qd_login_lock_minutes(self, phone):
        """كم دقيقة باقية على قفل هذا الرقم؟ صفر إن لم يكن مقفولاً."""
        driver = self.sudo().search(
            [('login_key', '=', self._phone_key(phone))], limit=1)
        if not driver or not driver.login_locked_until:
            return 0
        seconds = (driver.login_locked_until
                   - fields.Datetime.now()).total_seconds()
        return int(seconds // 60) + 1 if seconds > 0 else 0

    @api.model
    def _qd_authenticate(self, phone, pin):
        """المندوب إن صحّ الجوال والرمز، أو مجموعة فارغة.

        رسالة واحدة لجوال خاطئ ولرمز خاطئ: التمييز بينهما يُفشي من هو
        مندوب ومن ليس. والفشل يُحتسب ويُقفل - ستة أرقام تُخمَّن في
        دقائق بلا قفل.
        """
        pin = (pin or '').strip()
        driver = self.sudo().search(
            [('login_key', '=', self._phone_key(phone))], limit=1)
        if not driver or not pin:
            return self.browse()
        if driver.login_locked_until \
                and driver.login_locked_until > fields.Datetime.now():
            return self.browse()
        stored = driver.pin_hash
        if not stored or not PIN_CRYPT_CONTEXT.verify(pin, stored):
            driver._qd_register_failed_login()
            return self.browse()
        return driver

    def _qd_register_failed_login(self):
        self.ensure_one()
        count = self.login_fail_count + 1
        vals = {'login_fail_count': count}
        if count >= MAX_PIN_ATTEMPTS:
            vals.update({
                'login_locked_until': (fields.Datetime.now()
                                       + timedelta(minutes=LOCK_MINUTES)),
                'login_fail_count': 0,
            })
            _logger.warning(
                'قفل دخول تطبيق المندوب %s (id=%s) بعد %d محاولة خاطئة',
                self.name, self.id, MAX_PIN_ATTEMPTS)
        self.sudo().write(vals)

    def _qd_open_session(self, device=None):
        self.ensure_one()
        token = secrets.token_urlsafe(32)
        self.sudo().write({
            'session_token_hash': _token_digest(token),
            'session_expiry': (fields.Datetime.now()
                               + timedelta(hours=SESSION_HOURS)),
            'session_device': (device or '')[:120],
            'login_fail_count': 0,
            'login_locked_until': False,
        })
        _logger.info('دخول تطبيق المندوب %s (id=%s)', self.name, self.id)
        return token

    def _qd_close_session(self):
        self.sudo().write({'session_token_hash': False,
                           'session_expiry': False})

    @api.model
    def _qd_driver_from_session(self, token):
        """المندوب من رمز الجلسة - مع رفض الفارغ والمنتهي.

        search الافتراضي يستبعد المؤرشف: مندوبٌ أُوقف تنتهي جلسته فوراً.
        """
        token = (token or '').strip()
        if not token:
            return self.browse()
        driver = self.sudo().search(
            [('session_token_hash', '=', _token_digest(token))], limit=1)
        if not driver:
            return self.browse()
        if not driver.session_expiry \
                or driver.session_expiry <= fields.Datetime.now():
            return self.browse()
        return driver

    # ------------------------------------------------------------------
    # دورة حياة المندوب
    # ------------------------------------------------------------------
    def _qd_has_open_order(self):
        """هل على المندوب طلب حيّ الآن؟

        طلبٌ ينتظر ردّ عميله لا يُحسب: يبقى معه أياماً، ولو شغله
        لخرج من الأسطول طوالها.
        """
        self.ensure_one()
        Order = self.env['quick.delivery.order'].sudo()
        return bool(Order.search_count([
            ('driver_id', '=', self.id),
            ('state', 'in', Order.OPEN_STATES),
            ('qd_awaiting_customer', '=', False),
        ]))

    def _qd_refresh_status(self):
        """يُعيد حالة المندوب إلى واقعها بعد إغلاق طلب أو سحبه منه.

        لا نكتب 'online' على عمياء: المندوب قد يكون أنهى وردية فصار
        offline، وقد يكون عليه طلب آخر فيبقى busy.
        """
        for rec in self:
            if rec.driver_status == 'offline':
                continue
            target = 'busy' if rec._qd_has_open_order() else 'online'
            if rec.driver_status != target:
                rec.sudo().write({'driver_status': target})

    def _qd_lock_if_free(self):
        """يقفل صفّ المندوب ويؤكد أنه ما زال متاحاً وبلا طلب حيّ.

        بلا هذا القفل، نداءان متزامنان من الـAPI يرشّحان نفس أقرب مندوب
        ويسندانه لكليهما: كلٌّ في معاملته لا يرى كتابة الأخرى حتى
        تُثبَّت. NOWAIT لا SKIP LOCKED: إن كان مقفولاً من معاملة أخرى
        فهي على وشك إسناده، فننتقل للذي بعده بدل الانتظار.
        """
        self.ensure_one()
        # نقطة حفظ إلزامية: خطأ قفل في بوستجرس يُفسد المعاملة كلها، فلا
        # يكفي التقاط الاستثناء في بايثون - لا بد من التراجع إلى نقطة.
        try:
            with self.env.cr.savepoint():
                self.env.cr.execute(
                    'SELECT id FROM quick_delivery_driver '
                    'WHERE id = %s FOR UPDATE NOWAIT', (self.id,))
        except Exception:
            # قفل فاشل = مندوب تحت الإسناد في معاملة أخرى.
            return False
        self.invalidate_recordset(['driver_status'])
        if self.sudo().driver_status != 'online':
            return False
        return not self._qd_has_open_order()

    # ------------------------------------------------------------------
    # أزرار الواجهة
    # ------------------------------------------------------------------
    def action_generate_pin(self):
        """رمز عشوائي يُعرض مرة واحدة - المخزَّن بصمته لا نصّه."""
        self.ensure_one()
        new_pin = '%06d' % secrets.randbelow(1000000)
        self.pin = new_pin
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Login PIN for driver %s') % self.name,
                'message': _('PIN: %(pin)s — login mobile: %(phone)s. Write '
                             'it down now and hand it to the driver: it will '
                             'not be shown again, and what we store is its '
                             'hash, not its text. Their open sessions have '
                             'been ended.'
                ) % {'pin': new_pin, 'phone': self.phone or ''},
                'sticky': True,
                'type': 'warning',
            },
        }

    def action_revoke_sessions(self):
        """إخراج المندوب من كل جهاز - لجوال مفقود أو مندوب أُوقف."""
        self._qd_close_session()
        return True

    def action_settle_driver_cod(self):
        Order = self.env['quick.delivery.order'].sudo()
        for rec in self:
            unsettled = Order.search([
                ('driver_id', '=', rec.id),
                ('state', '=', 'delivered'),
                ('payment_method', '=', 'COD'),
                ('is_cod_settled', '=', False),
            ])
            if not unsettled:
                raise UserError(_('There is no unsettled cash custody on %s.')
                                % rec.name)
            settled_total = sum(unsettled.mapped('cod_amount'))
            unsettled.write({'is_cod_settled': True,
                             'cod_settled_at': fields.Datetime.now()})
            # أثرٌ مكتوب للتسوية: رقم نقدي يُسوّى بلا سجل لا يمكن مراجعته.
            _logger.info('تسوية عهدة COD للمندوب %s (id=%s): %.2f على %d طلب',
                         rec.name, rec.id, settled_total, len(unsettled))
