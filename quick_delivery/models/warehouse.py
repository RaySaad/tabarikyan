# -*- coding: utf-8 -*-
"""حمولة المستودع: ما خرج مع الرجل صباحاً، وما رجع مساءً.

التوصيل الفوري مبنيٌّ على مندوبٍ يحمل طلباً واحداً: يُسنَد، فيصير
busy، فيخرج من الأسطول حتى يُغلقه. وشحنات المستودع عملٌ آخر تماماً:
رجلٌ يأخذ عشرين طرفاً في الصباح ويدور بها، ويُحاسَب عليها في المساء.

ولأن مندوب المستودع غير مندوب الفوري، سقط أثقل تعقيد: **لا خوارزمية
إسناد هنا**. لا بحث عن أقرب مندوب، ولا مهلة قبول، ولا سحبٌ بعد
تأخّر. المستودع يُحمِّل، والمسحة هي القرار.

والغرض ليس "كم شحنة وصلت" - ذاك معروفٌ من سجلّ التسليم. الغرض
**الفرق**:

    خرج معه 20 - سُلّم 17 - رجع 2 = واحدٌ غير محسوب.

ذاك الواحد هو كل شيء: لا سُلّم ولا رجع. وقاعدتُه هنا أن **حمولةً لا
تتوازن لا تُقفَل**، فيُسأل عنه وهو واقف آخر اليوم، لا بعد أسبوعٍ حين
يتصل عميل.

والراجع لا يُغلق إخفاقاً: يعود إلى المستودع لحمولة الغد، ويُبلَّغ
التاجر أنها لم تُسلَّم اليوم - فيعرف، ولا تُحسب على المندوب ولا على
الشحنة خطيئةً ليست لهما.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .custody import ScanError
from .delivery_order import (DEFAULT_GEOFENCE_ACCURACY_M,
                             DEFAULT_GEOFENCE_STORE_M, MAX_FIX_AGE_SECONDS)

_logger = logging.getLogger(__name__)


def _load_payload(load):
    """الحمولة كما يراها المندوب على جواله."""
    if not load:
        return {}
    return {
        'name': load.name,
        'state': load.state,
        'self_claimed': load.self_claimed,
        'blind': load.blind,
        'store': load.store_id.display_name or '',
        'issued': load.issued_count,
        'delivered': load.delivered_count,
        'returned': load.returned_count,
        'open': load.missing_count,
    }


def _blind_line_payload(line):
    """سطرُ عدٍّ على جواله: رمزٌ وإقرار - ولا شيءَ غيرهما نعرفه."""
    return {
        'id': line.id,
        'code': line.parcel_code or '',
        'outcome': line.outcome,
        'changed': line.outcome_changed,
    }


# أنواعُ العمل وما يُسمّى به المندوبُ في القوائم إن انفرد بواحد.
WORK_FIELDS = ('work_instant', 'work_parcels', 'work_sims', 'work_platforms')
KIND_OF_WORK = {
    'work_instant': 'instant',
    'work_parcels': 'warehouse',
    'work_sims': 'sims',
    'work_platforms': 'platform',
}
# ما يعمل به للشركة نفسها: ما سواه (المنصّات) لا يصله منّا طلبٌ ولا عهدة.
COMPANY_WORK = ('work_instant', 'work_parcels', 'work_sims')


class QuickDeliveryDriverKind(models.Model):
    """أنواعُ عمل المندوب - وقد تجتمع.

    كان نوعاً واحداً يُختار: فوري أو مستودع أو منصّات. والواقع أن رجلاً
    واحداً يوصّل طروداً وشرائح معاً، أو يعمل لكيتا ويحمل شرائح، أو يأخذ
    طلبات الفوري وحمولةً معها. فكلُّ نوعٍ مربّعٌ يُعلَّم وحده، والتطبيقُ
    يُظهر له مجموعَ ما عُلِّم.
    """
    _inherit = 'quick.delivery.driver'

    work_instant = fields.Boolean(
        string='Instant delivery', default=True,
        help='Enters automatic dispatch for store orders while on shift.')
    work_parcels = fields.Boolean(
        string='Parcels (warehouse route)',
        help='Takes loads from our warehouse or a merchant warehouse and '
             'delivers them on a route.')
    work_sims = fields.Boolean(
        string='SIM cards',
        help='Holds SIM cards in custody and receives SIM delivery orders.')
    work_platforms = fields.Boolean(
        string='Delivery platforms',
        help='Works on Keeta, Jahez or HungerStation: his performance comes '
             'from the KPI app.')

    driver_kind = fields.Selection([
        ('instant', 'Instant delivery'),
        ('warehouse', 'Warehouse - route'),
        ('sims', 'SIM cards'),
        ('platform', 'Delivery-platform courier'),
        ('mixed', 'Mixed'),
    ], string='Driver type', compute='_compute_driver_kind',
        store=True, readonly=False, index=True,
        help='A summary of the work types ticked below. A driver who does '
             'more than one kind of work is "Mixed".')

    load_ids = fields.One2many('quick.delivery.load', 'driver_id',
                               string='Loads')

    @api.depends(*WORK_FIELDS)
    def _compute_driver_kind(self):
        for rec in self:
            ticked = [name for name in WORK_FIELDS if rec[name]]
            if len(ticked) == 1:
                rec.driver_kind = KIND_OF_WORK[ticked[0]]
            elif ticked:
                rec.driver_kind = 'mixed'
            else:
                rec.driver_kind = False

    @api.model
    def _qd_kind_to_work(self, vals):
        """اختيارُ نوعٍ واحد يُعلّم مربّعه وحده - و"مختلط" لا يمسّ شيئاً.

        يُترجَم في القيم قبل الكتابة لا في دالةٍ عكسية: تعليمُ مربّعٍ يُعيد
        حسابَ النوع نفسه، فيضيع النوعُ المختار في منتصف الطريق.
        """
        chosen = vals.get('driver_kind')
        if chosen in KIND_OF_WORK.values():
            vals = dict(vals)
            vals.pop('driver_kind')
            for name, kind in KIND_OF_WORK.items():
                vals[name] = kind == chosen
        elif 'driver_kind' in vals:
            vals = dict(vals)
            vals.pop('driver_kind')
        return vals

    @api.constrains(*WORK_FIELDS)
    def _check_some_work(self):
        for rec in self:
            if not any(rec[name] for name in WORK_FIELDS):
                raise ValidationError(_(
                    'Tick at least one work type for %s.') % rec.name)

    def _qd_company_work(self):
        """هل يعمل للشركة نفسها (فوري أو طرود أو شرائح)؟"""
        self.ensure_one()
        return any(self[name] for name in COMPANY_WORK)

    def _qd_is_platform(self):
        """مندوبُ منصّاتٍ فقط: أداؤه وطلباته، ولا عملَ للشركة عنده."""
        self.ensure_one()
        return not self._qd_company_work()

    def _qd_work_payload(self):
        self.ensure_one()
        return {
            'instant': self.work_instant,
            'parcels': self.work_parcels,
            'sims': self.work_sims,
            'platforms': self.work_platforms,
        }

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._qd_kind_to_work(vals) for vals in vals_list]
        records = super().create(vals_list)
        # مندوبُ منصّاتٍ فقط يُنشأ بلا وردية: لا إسنادَ عندنا ينتظره.
        idle = records.filtered(
            lambda rec: rec._qd_is_platform() and rec.driver_status != 'offline')
        if idle:
            idle.write({'driver_status': 'offline'})
        return records

    def write(self, vals):
        """رفعُ نوعِ عملٍ عن مندوبٍ وعليه منه شيءٌ - لا يتمّ.

        رجلٌ تُرفع عنه الشرائحُ وفي عهدته شرائح، أو يُترك للمنصّات وعليه
        طلبٌ حيّ أو مالُ تحصيل: يختفي ذلك من شاشته ويبقى معلّقاً على من
        لا يراه. فيُغلق ما عليه أولاً ثم يُغيََّر.
        """
        if not (set(vals) & (set(WORK_FIELDS) | {'driver_kind'})):
            return super().write(vals)
        vals = self._qd_kind_to_work(vals)
        before = {rec.id: (rec.work_sims, rec._qd_company_work())
                  for rec in self}
        result = super().write(vals)
        Sim = self.env['quick.delivery.sim'].sudo()
        for rec in self:
            had_sims, had_company = before[rec.id]
            if had_sims and not rec.work_sims:
                held = Sim.search_count([('driver_id', '=', rec.id),
                                         ('state', '=', 'with_driver')])
                if held:
                    raise UserError(_(
                        '%(name)s still holds %(count)s SIM card(s). Take '
                        'them back before removing SIM cards from his work.')
                        % {'name': rec.name, 'count': held})
            if had_company and not rec._qd_company_work():
                if rec._qd_has_open_order():
                    raise UserError(_(
                        '%s has an open order. Close or reassign it before '
                        'making him a delivery-platform courier.') % rec.name)
                if rec.cod_custody_balance > 0.005:
                    raise UserError(_(
                        '%(name)s still holds %(amount).2f SAR of cash on '
                        'delivery. Settle it before making him a '
                        'delivery-platform courier.')
                        % {'name': rec.name,
                           'amount': rec.cod_custody_balance})
                if rec.driver_status != 'offline':
                    super(QuickDeliveryDriverKind, rec).write(
                        {'driver_status': 'offline'})
        return result


class QuickDeliveryStoreProximity(models.Model):
    """هل المندوب عند هذا المستودع الآن؟

    وموضعُ القاعدة الفرعُ لا الطلب: الأخذُ بالعدد لا طلبَ له أصلاً -
    رمزٌ لم نرَه قبل أن يُمسح. فلو بقيت القاعدةُ على الطلب لاحتاج
    وضعُ العدد قاعدةً ثانية، وقاعدتان للمسافة تنحرف إحداهما عن
    الأخرى ولا يُدرى أيُّهما يحكم.
    """
    _inherit = 'quick.delivery.store'

    def _qd_driver_distance(self, lat=None, lng=None, accuracy=None,
                            fix_age=None):
        """(المسافة بالأمتار، أبلا تحقّق؟).

        وسياسةُ القراءة السيئة هي سياسةُ الوحدة نفسها: لا يُحتجّ بها
        في الاتجاهين - لا تُثبت قرباً فتُقبل، ولا بُعداً فتُمنع. ولها
        هنا سببٌ مادّيّ زائد: **جوفُ المستودع هو بعينه الموضع الذي
        يموت فيه GPS** - سقفٌ معدنيّ وجدرانُ خرسانة. فمنعُ الأخذ بلا
        قراءةٍ جيّدة يُعطّل الحالةَ الأولى التي بُني لها الباب،
        ويُرسل الرجل إلى فناء المستودع يدور بجواله.
        """
        self.ensure_one()
        Order = self.env['quick.delivery.order']
        if lat is None or lng is None:
            return None, True
        if accuracy is not None and accuracy > Order._geofence_param(
                'accuracy_m', DEFAULT_GEOFENCE_ACCURACY_M):
            return None, True
        if fix_age is not None and fix_age > MAX_FIX_AGE_SECONDS:
            return None, True
        metres = int(round(Order._haversine(lat, lng, self.lat, self.lng)
                           * 1000))
        return metres, False

    def _qd_check_driver_is_here(self, lat=None, lng=None, accuracy=None,
                                 fix_age=None, driver=None):
        """يمنع الأخذ من بعيد، ويُرجع المسافة أو None.

        وبلا هذا الحارس يفتح المندوبُ جواله من بيته فيأخذ الأقربَ
        إليه وأعلى التحصيل، ويترك البعيدَ لمن يصل المستودع فعلاً.
        """
        self.ensure_one()
        distance, unverified = self._qd_driver_distance(
            lat, lng, accuracy, fix_age)
        if unverified or distance is None:
            return None
        limit = self.env['quick.delivery.order']._geofence_param(
            'store_m', DEFAULT_GEOFENCE_STORE_M) + int(accuracy or 0)
        if distance > limit:
            _logger.warning(
                'أخذٌ مرفوض: %s من %s - يبعد %d م (السماح %d م).',
                driver.name if driver else '?', self.display_name,
                distance, limit)
            raise ScanError(_('You are %(km).1f km from the warehouse. '
                              'Claiming happens there, not from a '
                              'distance.') % {'km': distance / 1000.0},
                'too_far')
        return distance


class QuickDeliveryOrderWarehouse(models.Model):
    _inherit = 'quick.delivery.order'

    # is_warehouse نفسه يُعلَن في store.py مع طريقة التنفيذ التي
    # تُشتقّ منها: مَن يقرر أمرُه أحقُّ بتعريفه ممّن يستهلكه.
    load_line_ids = fields.One2many('quick.delivery.load.line', 'order_id',
                                    string='Load lines')

    def auto_assign_nearest_driver(self, max_radius_km=None):
        """شحنة المستودع لا تُسنَد تلقائياً - تنتظر مسحةَ التحميل.

        الاستبعاد هنا لا في كل نداء: الإنشاء والمجدول وإعادة المحاولة
        بعد السحب كلّها تمرّ من هنا، فموضعٌ واحد يكفي ولا يُنسى منه
        طريق.
        """
        return super(QuickDeliveryOrderWarehouse,
                     self.filtered(lambda rec: not rec.is_warehouse)
                     ).auto_assign_nearest_driver(max_radius_km)

    @api.constrains('driver_id')
    def _check_driver_not_platform(self):
        """الحارسُ الحقيقي خلف قيد الاختيار: الكتابةُ من كودٍ أو استيراد."""
        for rec in self:
            if rec.driver_id and rec.driver_id._qd_is_platform():
                raise ValidationError(_(
                    '%s is a delivery-platform courier - company orders '
                    'never reach his app. Pick a delivery driver.')
                    % rec.driver_id.name)

    def _qd_driver_domain(self, refused):
        domain = super()._qd_driver_domain(refused)
        # طلبُ شريحةٍ لمن يحمل الشرائح، وطلبُ الفرع لمن يعمل في الفوري.
        # ومندوبُ الطرود وحدها خارج الإسناد: حمولتُه تشغله اليوم كلّه.
        if self.origin_type == 'driver_stock':
            return domain + [('work_sims', '=', True)]
        return domain + [('work_instant', '=', True)]

    # ------------------------------------------ الأخذ بمسحة المندوب
    @api.model
    def _qd_claimable(self, code):
        """الطرفُ الذي يجوز لمندوبٍ أن يأخذه بمسحةٍ من جواله.

        أربعة شروطٍ مجتمعة، وكلٌّ منها يُسقط ثقباً:

        - **شحنةُ مستودع**: طرفُ الفرع يُسنَد لأقرب مندوب في ثوانٍ،
          فأخذُه بمسحةٍ يسبق الخوارزمية ويُفرغ الطابور لأوّل واصل.
        - **بلا مندوب وفي "جاري البحث"**: ما هو مع رجلٍ آخر لا يُؤخذ
          من تحت يده بمسحة. ومن مسح رمزاً مع غيره يُجاب "ليست في
          عهدتك" كما كان.
        - **لها فرعٌ مسجَّل**: المسار القديم - إحداثياتٌ تأتي مع كل
          حمولة بلا جدولِ فروع - لا يحمل جواباً عن "مَن يُحمِّل"، فلا
          يُخترع له جواب. يُراجع غرفةَ العمليات.
        - **وفرعُها "المندوب يمسح ويأخذ"**: مستودعُنا نحن له أمينٌ
          يُوزّع، فلا يُؤخذ منه بمسحةٍ ولو كان الطرف حرّاً - وإلا
          انتقض التوزيع من حيث لا يُرى.
        """
        return self.sudo().search([
            ('is_warehouse', '=', True),
            ('driver_id', '=', False),
            ('state', '=', 'searching_driver'),
            ('store_id.load_mode', '=', 'by_driver'),
        ] + self._qd_code_domain(code), limit=1)

    def _qd_claim(self, driver, code='', lat=None, lng=None,
                  accuracy=None, fix_age=None):
        """يأخذ المندوبُ الطرفَ بنفسه: إسنادٌ واستلامٌ وحمولةٌ بمسحة.

        والناتجُ هو **عينُ ناتج التوزيع من غرفة العمليات**: حمولةٌ
        فيها سطر. وهذا هو القرار كلّه - ولو كُتب هنا driver_id
        مباشرةً بلا حمولة، لكانت الطرودُ التي أخذها بنفسه هي وحدها
        التي لا جردَ لها آخر اليوم. أي أنّ ما لا أراه بعيني يصير ما
        لا يراه النظامُ أيضاً.

        فبابان، وأثرٌ واحد: "خرج معه ٢٠ - سُلّم ١٧ - رجع ٢ = واحدٌ
        غير محسوب" تعمل في الحالتين، و"حمولةٌ لا تتوازن لا تُقفَل"
        تحرسهما جميعاً.
        """
        self.ensure_one()
        if not driver.work_parcels:
            # مندوبُ الفوري لو أخذ عشرين طرفاً سقط من أسطول الإسناد
            # صامتاً، ولا تعرف غرفةُ العمليات لمَ جفَّت الخريطة.
            raise ScanError(_('Your account is an instant-delivery driver, '
                              'not a warehouse driver. Check with the ops '
                              'room to have your account kind changed.'),
                'not_warehouse_driver')

        store = self.store_id
        load = self.env['quick.delivery.load']._qd_driver_load(driver)
        if store.max_claim:
            taken = self.env['quick.delivery.load.line'].sudo().search_count([
                ('load_id', '=', load.id), ('returned_at', '=', False)])
            if taken >= store.max_claim:
                raise ScanError(_('This warehouse allows %(max)s parcels per '
                                  'load, and you hold %(taken)s. Close your '
                                  'load or check with the warehouse.')
                    % {'max': store.max_claim, 'taken': taken},
                    'claim_limit')

        distance, unverified = store._qd_driver_distance(
            lat, lng, accuracy, fix_age)
        store._qd_check_driver_is_here(lat, lng, accuracy, fix_age,
                                       driver=driver)

        line = load.action_scan_out(code or self.name, order=self)
        line.sudo().write({
            'claimed_by_driver': True,
            'claim_distance_m': distance or 0,
            'claim_unverified': unverified,
        })
        _logger.info('أخذٌ بمسحة: %s أخذ %s من %s (حمولة %s).',
                     driver.name, self.name, store.display_name, load.name)
        return line

    def _qd_claim_payload(self, line):
        """ما يراه المندوب بعد الأخذ."""
        self.ensure_one()
        load = line.load_id
        return {
            'kind': 'claim',
            'tracking_number': self.name,
            'took': True,
            'state': self.state,
            'load': _load_payload(load),
            'message': _('You claimed %(name)s - it is now in your custody. '
                         'You hold %(count)s in today\'s load.')
            % {'name': self.name, 'count': load.issued_count},
        }


class QuickDeliveryLoad(models.Model):
    _name = 'quick.delivery.load'
    _description = 'Warehouse driver load'
    _order = 'date desc, id desc'

    name = fields.Char(string='Load number', required=True, copy=False,
                       readonly=True, default='New', index=True)
    driver_id = fields.Many2one(
        'quick.delivery.driver', string='Driver', required=True,
        index=True, ondelete='restrict',
        domain=[('work_parcels', '=', True)])
    date = fields.Date(string='Date', required=True,
                       default=fields.Date.context_today, index=True)
    state = fields.Selection([
        ('draft', 'Loading'),
        ('out', 'With the driver'),
        ('done', 'Closed'),
    ], string='Status', default='draft', required=True, index=True)
    line_ids = fields.One2many('quick.delivery.load.line', 'load_id',
                               string='Parcels')
    # حمولةٌ فتحها المندوب بمسحته، لا أمينُ مستودع. وتُفتح على "مع
    # المندوب" مباشرةً لا على "تحميل": فـ"تحميل ← تأكيد" تمثّل لحظةَ
    # التسليم عند الكاونتر، ولا كاونترَ هنا - كلُّ مسحةٍ هي تسليمُ
    # طرفٍ بعينه. ولو طُلب التأكيد لبقي زرٌّ يُنسى، فتبقى الحمولة
    # في "تحميل" أبداً ولا تُقفَل ولا تُجرَد.
    self_claimed = fields.Boolean(
        string='Taken by the driver', readonly=True, copy=False, index=True,
        help='Opened by a driver scan at a warehouse where we have no keeper '
             'of our own.')
    # حمولةٌ بالعدد: لا شحناتٍ مُسجَّلة عندنا، ورموزٌ لم نرَها قبل
    # أن يمسحها. فلا عميلَ ولا عنوانَ ولا تحصيلَ ولا إبلاغَ تاجر -
    # والسؤالُ الذي تُجيبه واحد: كم أخذ، وكم سلّم، وكم أرجع.
    blind = fields.Boolean(
        string='By count - no shipment data', readonly=True, copy=False,
        index=True)
    store_id = fields.Many2one(
        'quick.delivery.store', string='Warehouse', index=True,
        ondelete='restrict', readonly=True, copy=False,
        help='Where they took it from. By it we know which merchant is '
             'billed, and by its coordinates a scan from far away is refused.')
    client_id = fields.Many2one(
        related='store_id.client_id', string='Merchant', store=True,
        index=True)
    # الضابطُ الوحيد الباقي في وضع العدد: بلا هذا الحقل تكون كلُّ
    # الأرقام من فمٍ واحد - إقرارُ المندوب - والمراقبةُ حينها شكلٌ
    # لا مضمون. فعددُ التاجر يُكتب كما قاله، ويُقارَن.
    merchant_declared_count = fields.Integer(
        string='The merchant says', copy=False,
        help='What the merchant warehouse says it handed to the driver. Zero '
             '= it was not asked. And the difference from "went out with '
             'them" shows up on its own.')
    declared_gap = fields.Integer(
        string='Gap from the merchant count', compute='_compute_declared_gap',
        store=True, index=True,
        help='What the merchant says, less what the driver scanned. Positive '
             '= parcels the merchant handed over that were not scanned.')
    unverified_count = fields.Integer(
        string='Taken without a verified position', compute='_compute_counts', store=True,
        help='Parcels the driver scanned while their device did not establish '
             'that they were near the warehouse (the inside of a warehouse '
             'kills GPS). It is not an accusation - but it is what gets '
             'reviewed if the count does not add up.')
    note = fields.Text(string='Notes')
    closed_at = fields.Datetime(string='Closed at', readonly=True,
                                copy=False)

    # مخزَّنة لا محسوبةً في الطيران: "أرني الحمولات التي فيها ناقص"
    # بحثٌ لا عرض، والمحسوب غير المخزَّن لا يُبحث فيه. وسطر النتيجة
    # مخزَّن أيضاً، فإعادة الحساب تتسلسل من تسليم الطرف إلى عدّاد
    # الحمولة بلا نداءٍ يدوي.
    issued_count = fields.Integer(string='Taken out', compute='_compute_counts',
                                  store=True)
    delivered_count = fields.Integer(string='Delivered',
                                     compute='_compute_counts', store=True)
    returned_count = fields.Integer(string='Returned', compute='_compute_counts',
                                    store=True)
    missing_count = fields.Integer(string='Unaccounted',
                                   compute='_compute_counts', store=True,
                                   index=True)

    @api.depends('merchant_declared_count', 'issued_count')
    def _compute_declared_gap(self):
        for rec in self:
            # صفرٌ يعني "لم يُسأل" لا "قال صفراً": فلو حُسب الفرق
            # لظهرت كلُّ حمولةٍ لم يُسأل عنها كأنّ فيها نقصاً.
            rec.declared_gap = (rec.merchant_declared_count - rec.issued_count
                                if rec.merchant_declared_count else 0)

    @api.depends('line_ids.result', 'line_ids.claim_unverified')
    def _compute_counts(self):
        for rec in self:
            results = rec.line_ids.mapped('result')
            rec.unverified_count = len(
                rec.line_ids.filtered('claim_unverified'))
            rec.issued_count = len(results)
            rec.delivered_count = results.count('delivered')
            rec.returned_count = results.count('returned')
            # المفتوح هو الفرق نفسه: لا سُلّم ولا رجع. والمتعذِّر الذي
            # لم يُمسح راجعاً مفتوحٌ أيضاً - فهو في يده حقيقةً مهما
            # كُتب في التطبيق.
            rec.missing_count = results.count('open')

    @api.constrains('driver_id')
    def _check_driver_is_warehouse(self):
        """الحمولةُ لمندوب مستودعٍ وحده - قيداً لا نطاقَ شاشة.

        وكان النطاقُ على الحقل يُرشد الشاشة ولا يمنع الـAPI ولا
        الاستيراد. ثم صار حالةُ المندوب تُقرأ بلا بحثٍ عن حمولاته
        إن كان "فوري" - فلو أمكن أن تكون له حمولة لاختفت من جواله
        **صامتةً**: لا خطأ، ولا سطرَ سجل، وطرودٌ في يده لا يراها.
        """
        for rec in self:
            if rec.driver_id and not rec.driver_id.work_parcels:
                raise ValidationError(_('"%s" is an instant-delivery driver: '
                                        'a load is for a warehouse driver '
                                        'only. Change their account kind '
                                        'first.') % rec.driver_id.name)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'quick.delivery.load') or 'QDL-%s' % fields.Datetime.now(
                    ).strftime('%Y%m%d%H%M%S')
        return super().create(vals_list)

    # ------------------------------------------------------- المسح
    def _qd_find_parcel(self, code):
        """الطرف برقمه - رقمنا أو رقم التاجر.

        رقم التاجر مقبولٌ عمداً: الملصق الذي على الكرتون يحمل رقمه هو،
        ورفضُه يعني أن يبحث أمين المستودع عن رقمنا في شاشةٍ أخرى لكل
        طرف.
        """
        upper = (code or '').strip().upper()
        if not upper:
            raise UserError(_('No code was read - scan again.'))
        Order = self.env['quick.delivery.order'].sudo()
        # limit=2 ليُرى التكرار لا ليُخفى: رقمُ التاجر فريدٌ عند
        # حسابه وحده، فحسابان قد يُرسلان "1001" كلاهما. وlimit=1
        # كانت تختار أحدَهما بترتيب السجل - فيُحمَّل على المندوب طرفُ
        # تاجرٍ آخر وهو يحمل طرف هذا، ولا يظهر الخطأ إلا عند بابٍ
        # بعيد.
        matches = Order.search(Order._qd_code_domain(upper), limit=2)
        if len(matches) > 1:
            raise UserError(_('Code %s matches more than one parcel - the '
                              'merchant order number is duplicated across two '
                              'accounts. Scan our own number, or pick the '
                              'parcel by hand.') % upper)
        return matches[:1], upper

    @api.model
    def _qd_find_driver_load(self, driver):
        """البحثُ وحده بلا إنشاء.

        منفصلٌ عن _qd_driver_load عمداً: حالةُ المندوب تُقرأ في كل
        استطلاع، فلو أنشأت لفُتحت لكل مندوبٍ حمولةٌ فارغة كل صباح -
        ولصار الجردُ قائمةً من أصفار.
        """
        return self.sudo().search([
            ('driver_id', '=', driver.id),
            ('self_claimed', '=', True),
            # وحمولةُ العدّ لها بحثُها: كلتاهما يفتحها المندوب، ولو
            # خُلطتا لأُضيف طرفٌ مُسجَّل إلى حمولةِ عدٍّ أو العكس.
            ('blind', '=', False),
            ('state', '=', 'out'),
            ('date', '=', fields.Date.context_today(self)),
        ], order='id desc', limit=1)

    @api.model
    def _qd_driver_load(self, driver):
        """حمولةُ اليوم التي يأخذ فيها هذا المندوب بنفسه - تُفتح إن
        لم تكن.

        ومقيَّدةٌ بتاريخ اليوم: لو بقيت حمولةُ أمس مفتوحةً لم تُقفَل،
        فطرودُ اليوم لا تُدسُّ فيها - وإلا صار الفرقُ المتراكم
        فرقاً واحداً لا يُعرف أيُّ يومٍ هو.
        """
        load = self._qd_find_driver_load(driver)
        if load:
            return load
        return self.sudo().create({
            'driver_id': driver.id,
            'date': fields.Date.context_today(self),
            'self_claimed': True,
            'state': 'out',
            'note': _('Opened by a driver scan - self-claimed at the '
                      'warehouse.'),
        })

    # ------------------------------------------------ الحمولة بالعدد
    @api.model
    def _qd_find_blind_load(self, driver):
        """حمولةُ العدد المفتوحة لهذا المندوب - بحثاً بلا إنشاء.

        واحدةٌ في وقتٍ واحد ولو تعدّدت المستودعات: لو فُتحت له اثنتان
        لصار كلُّ مسحةٍ سؤالاً "في أيّهما؟" وهو واقفٌ بكرتونٍ في يده.
        فيُقفل الأولى ثم يفتح الثانية - والجردُ يبقى لكل مستودعٍ
        وحده، وهو ما يُحاسَب به التاجر.
        """
        return self.sudo().search([
            ('driver_id', '=', driver.id),
            ('blind', '=', True),
            ('state', '=', 'out'),
        ], order='id desc', limit=1)

    @api.model
    def _qd_open_blind_load(self, driver, store, lat=None, lng=None,
                            accuracy=None, fix_age=None):
        """يفتح حمولةَ عدٍّ على مستودعٍ بعينه."""
        if not driver.work_parcels:
            raise ScanError(_('Your account is an instant-delivery driver, '
                              'not a warehouse driver. Check with the ops '
                              'room to have your account kind changed.'),
                'not_warehouse_driver')
        if not store or store.load_mode != 'by_driver_blind':
            raise ScanError(_('This warehouse is not claimed by '
                              'count.'), 'not_blind_store')
        open_load = self._qd_find_blind_load(driver)
        if open_load:
            if open_load.store_id == store:
                return open_load
            raise ScanError(_('You have load %(load)s from %(store)s '
                              'still open. Finish what is in it '
                              'first.') % {'load': open_load.name,
                                  'store': open_load.store_id.display_name},
                'load_open')
        store._qd_check_driver_is_here(lat, lng, accuracy, fix_age,
                                       driver=driver)
        load = self.sudo().create({
            'driver_id': driver.id,
            'date': fields.Date.context_today(self),
            'self_claimed': True,
            'blind': True,
            'store_id': store.id,
            'state': 'out',
            'note': _('Opened by a driver scan - claimed by count at %s.')
            % store.display_name,
        })
        _logger.info('حمولة عدٍّ مفتوحة: %s في %s (%s).',
                     driver.name, store.display_name, load.name)
        return load

    def action_take_blind(self, code, lat=None, lng=None, accuracy=None,
                          fix_age=None):
        """يأخذ المندوب طرفاً لا نعرف عنه إلا رمزَه.

        ولا سطرَ بلا رمز: كلُّ طردٍ في مستودعات التجّار ملصقٌ عليه
        باركود، فسطرٌ بلا رمزٍ لا يُحتاج - ويُنفخ به العدد.
        """
        self.ensure_one()
        if not self.blind or self.state != 'out':
            raise ScanError(_('Load %s is not an open count load.')
                            % self.name, 'load_closed')
        upper = (code or '').strip().upper()
        if not upper:
            raise ScanError(_('No code was read - scan again.'), 'empty_code')
        Line = self.env['quick.delivery.load.line'].sudo()
        mine = Line.search([('load_id', '=', self.id),
                            ('parcel_code', '=', upper)], limit=1)
        if mine:
            # المسحُ السريع يُكرّر بالخطأ، ولولا الرفض لانتفخ "خرج
            # معه" وظهر فرقٌ ليس فرقاً.
            raise ScanError(_('Code %s is already scanned in your load.')
                            % upper, 'already_scanned')
        # ونفسُ الرمز في حمولةٍ أخرى مفتوحةٍ من نفس المستودع: كرتونٌ
        # واحد لا يكون مع رجلين. والنطاقُ على المستودع لا على الجدول
        # كلّه - رموزُ تاجرَين قد تتصادم ولا شأن لأحدهما بالآخر.
        elsewhere = Line.search([
            ('parcel_code', '=', upper),
            ('load_id', '!=', self.id),
            ('load_id.blind', '=', True),
            ('load_id.state', '=', 'out'),
            ('load_id.store_id', '=', self.store_id.id),
            ('outcome', '=', 'open'),
        ], limit=1)
        if elsewhere:
            raise ScanError(_('Code %(code)s is with %(driver)s in load '
                              '%(load)s.')
                % {'code': upper,
                   'driver': elsewhere.load_id.driver_id.name,
                   'load': elsewhere.load_id.name},
                'with_another_driver')

        distance, unverified = self.store_id._qd_driver_distance(
            lat, lng, accuracy, fix_age)
        self.store_id._qd_check_driver_is_here(lat, lng, accuracy, fix_age,
                                               driver=self.driver_id)
        return Line.create({
            'load_id': self.id,
            'parcel_code': upper,
            'claimed_by_driver': True,
            'claim_distance_m': distance or 0,
            'claim_unverified': unverified,
        })

    def action_return_blind(self, code, lat=None, lng=None, accuracy=None,
                            fix_age=None):
        """جردُ الراجع بالمسح: الكرتون في يده عند المستودع.

        والإرجاعُ **جردٌ** لا ضغطة، وهذا هو الفرق: زرٌّ على سطرٍ في
        قائمةٍ من عشرين رمزاً متشابه يُضغط على السطر الخطأ - فيُكتب
        "رجع" لطرفٍ سُلّم و"سُلّم" لطرفٍ رجع، ويتوازن الجرد عدداً
        ويكذب تعييناً. ولا يظهر الخطأ إلا حين يتصل عميلٌ يقول "لم
        يصلني"، فيُقال له إن طرفه سُلّم.

        وأثقلُ من ذلك: الضغطة تُمكن **والكرتون ليس في يده أصلاً** -
        فيُقرّ بإرجاع عشرين وهي في صندوق سيارته، ويُقفل اليوم
        متوازناً. أما المسحُ فيلزمه الكرتون.

        ولذلك يُفرض الموقع هنا كما يُفرض في الأخذ: "رجع" تعني **رجع
        فعلاً** لا "أنوي إرجاعه". ومن أراد أن يُسجّله من الطريق
        فالطرف ما زال معه - وهو الصادق.
        """
        self.ensure_one()
        if not self.blind or self.state != 'out':
            raise ScanError(_('Load %s is not an open count load.')
                            % self.name, 'load_closed')
        upper = (code or '').strip().upper()
        if not upper:
            raise ScanError(_('No code was read - scan again.'), 'empty_code')
        Line = self.env['quick.delivery.load.line'].sudo()
        line = Line.search([('load_id', '=', self.id),
                            ('parcel_code', '=', upper)], limit=1)
        if not line:
            # الفرق بين "ليس في حمولتك" و"أُقرّ عنه" هو الفرق بين
            # كرتونٍ أخذه رجلٌ آخر وكرتونٍ مسحه هو قبل قليل.
            raise ScanError(_('Code %s is not in your load - check the code '
                              'or ask the ops room.') % upper, 'not_in_load')
        if line.outcome == 'returned':
            raise ScanError(_('Code %s is already returned.') % upper,
                            'already_returned')

        self.store_id._qd_check_driver_is_here(lat, lng, accuracy, fix_age,
                                               driver=self.driver_id)
        # المُسلَّم الذي يُمسح راجعاً ليس خطأً يُرفض: قد يكون التسليم
        # مُسجَّلاً سهواً والكرتون في يده الآن. فيُقبل ويُوسَم
        # "غُيّر الإقرار"، وغرفة العمليات تراه بفلتر.
        line.action_qd_set_outcome('returned', lat=lat, lng=lng)
        return line

    def _qd_accepts_scan_out(self):
        """أتُقبل مسحةُ تحميلٍ في هذه الحمولة الآن؟"""
        self.ensure_one()
        if self.self_claimed:
            return self.state == 'out'
        return self.state == 'draft'

    def action_scan_out(self, code, order=None):
        """تحميل طرفٍ على المندوب. المسحة هي الإسناد.

        و order يُمرَّر حين يكون الطرف محلولاً سلفاً - كما في أخذ
        المندوب بنفسه. فالبحث ثانيةً بالرمز نفسه قد يُخرج سجلاً
        آخر: رقمُ التاجر فريدٌ عند حسابه لا في الجدول، فالطرفُ الذي
        فحصناه ليس بالضرورة الطرفَ الذي نُحمّله.
        """
        self.ensure_one()
        if not self._qd_accepts_scan_out():
            if self.self_claimed:
                raise UserError(_('Load %s is closed - nothing is added to '
                                  'it.') % self.name)
            raise UserError(_('Load %s is not in loading.') % self.name)
        if order is None:
            order, upper = self._qd_find_parcel(code)
        else:
            upper = (code or '').strip().upper()
        if not order:
            raise UserError(_('Unknown code: %s') % upper)
        if not order.is_warehouse:
            raise UserError(_('Parcel %s is an instant-delivery order, '
                              'not a warehouse parcel - it is assigned '
                              'to the nearest driver and is not '
                              'loaded.') % order.name)
        if order.state in ('delivered', 'failed', 'cancelled'):
            label = dict(order._fields['state'].selection).get(order.state)
            raise UserError(_('Parcel %(name)s is closed (%(state)s).')
                            % {'name': order.name, 'state': label})
        open_line = self.env['quick.delivery.load.line'].sudo().search([
            ('order_id', '=', order.id),
            ('returned_at', '=', False),
            ('load_id.state', '!=', 'done'),
        ], limit=1)
        if open_line:
            if open_line.load_id == self:
                raise UserError(_('Parcel %s is already scanned in this load.')
                                % order.name)
            raise UserError(_('Parcel %(name)s is in load %(load)s with '
                              '%(driver)s.')
                % {'name': order.name, 'load': open_line.load_id.name,
                   'driver': open_line.load_id.driver_id.name})

        line = self.env['quick.delivery.load.line'].sudo().create({
            'load_id': self.id, 'order_id': order.id,
            'scan_code': (code or '')[:64],
        })
        # خطوتان لا واحدة: آلة الحالات لا تقفز من "جاري البحث" إلى
        # "تم الاستلام". والمرور بالإسناد يختم أوقاته ويُبلّغ التاجر
        # حدثين مرتَّبين كما في كل شحنة.
        order.sudo().write({'driver_id': self.driver_id.id,
                            'state': 'driver_assigned'})
        order.sudo().write({'state': 'picked_up'})
        return line

    def action_scan_return(self, code):
        """إرجاع طرفٍ إلى المستودع آخر اليوم."""
        self.ensure_one()
        if self.state != 'out':
            raise UserError(_('Load %s is not with the driver.') % self.name)
        order, upper = self._qd_find_parcel(code)
        line = self.line_ids.filtered(
            lambda rec: rec.order_id == order) if order else False
        if not line:
            raise UserError(_('Code %s is not in this load - check the load '
                              'or the driver.') % upper)
        line = line[0]
        if line.returned_at:
            raise UserError(_('Parcel %s is already returned.') % order.name)
        if order.state == 'delivered':
            raise UserError(_('Parcel %s is delivered - it cannot be '
                              'returned. If it is in your hand then the '
                              'delivery was recorded in error, check with the '
                              'ops room.') % order.name)

        line.sudo().returned_at = fields.Datetime.now()
        # تعود إلى الانتظار لا إلى الإخفاق: لم تُسلَّم اليوم فحسب.
        # والكتابة نفسها تُبلّغ التاجر - الإبلاغ معلّقٌ بتغيّر الحالة.
        if order.state not in ('failed', 'cancelled'):
            order.sudo().write({'state': 'searching_driver',
                                'driver_id': False})
        return line

    # ------------------------------------------------------ الحالات
    def action_confirm(self):
        for rec in self:
            if rec.self_claimed:
                raise UserError(_('Load %s was self-claimed by the driver - '
                                  'it is already with them, and is not handed '
                                  'over a second time. It is counted and '
                                  'closed at the end of the day.')
                    % rec.name)
            if rec.state != 'draft':
                raise UserError(_('Load %s is not in loading.') % rec.name)
            if not rec.line_ids:
                raise UserError(
                    _('There are no parcels in load %s.') % rec.name)
            rec.state = 'out'
        return True

    def action_close(self):
        """الإقفال يرفض حمولةً لا تتوازن.

        وهذا هو الحارس كلّه: لو أُقفلت بفرقٍ لصار الجرد طقساً - يُمسح
        ما تيسّر ويُقفل، ولا يُسأل أحدٌ عن شيء.
        """
        for rec in self:
            if rec.state != 'out':
                raise UserError(
                    _('Load %s is not with the driver.') % rec.name)
            if rec.missing_count:
                raise UserError(_('Load %(name)s does not close: %(out)s went '
                                  'out, %(done)s delivered, %(back)s returned '
                                  '- and %(miss)s unaccounted for. Scan the '
                                  'rest, or record what happened to it.')
                    % {'name': rec.name, 'out': rec.issued_count,
                       'done': rec.delivered_count,
                       'back': rec.returned_count,
                       'miss': rec.missing_count})
            rec.write({'state': 'done',
                       'closed_at': fields.Datetime.now()})
        return True

    def action_open_scan(self):
        """يفتح معالج المسح بالوضع المناسب لحالة الحمولة."""
        self.ensure_one()
        if self.self_claimed:
            # تقبل الاثنين في وقتٍ واحد: ما أخذه بنفسه ولم يمسحه
            # يُضاف، وما رجع يُجرَد.
            title = _('Scan the load parcels')
        elif self.state == 'draft':
            title = _('Scan parcels')
        else:
            title = _('Count the returns')
        return {
            'type': 'ir.actions.act_window',
            'name': title,
            'res_model': 'quick.delivery.load.scan',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_load_id': self.id},
        }


class QuickDeliveryLoadLine(models.Model):
    _name = 'quick.delivery.load.line'
    _description = 'Parcel in a load'
    _order = 'id'

    load_id = fields.Many2one('quick.delivery.load', string='Load',
                              required=True, index=True, ondelete='cascade')
    # غيرُ مطلوب: سطرُ العدّ لا شحنةَ له - رمزٌ لم نرَه قبل أن
    # يُمسح، ولا عميلَ له ولا عنوان.
    order_id = fields.Many2one('quick.delivery.order', string='Shipment',
                               index=True, ondelete='restrict')
    parcel_code = fields.Char(
        string='Parcel code', readonly=True, index=True, copy=False,
        help='What the scanner read in count mode. It is all we know about '
             'this parcel - no customer and no address.')
    blind = fields.Boolean(related='load_id.blind', store=True, index=True,
                           string='By count')
    client_id = fields.Many2one(related='load_id.client_id', store=True,
                                string='Merchant', index=True)
    # مآلٌ يُكتب لا يُشتَق: في وضع العدّ لا حالةَ شحنةٍ تُقرأ، فإقرارُ
    # المندوب هو الخبر كلّه - ويُختم بوقته وموقعه.
    outcome = fields.Selection([
        ('open', 'Still with him'),
        ('delivered', 'Delivered'),
        ('returned', 'Returned to the warehouse'),
    ], string='Driver declaration', default='open', required=True, index=True,
        copy=False)
    outcome_at = fields.Datetime(string='Declared at', readonly=True,
                                 copy=False)
    outcome_lat = fields.Float(string='Declaration Lat', digits=(10, 7),
                               readonly=True, copy=False)
    outcome_lng = fields.Float(string='Declaration Lng', digits=(10, 7),
                               readonly=True, copy=False)
    # الضغطُ الخاطئ يحدث: "سُلّم" مكان "رجع" ويدٌ مشغولة بالكرتون.
    # فالتغييرُ مسموح والحمولةُ مفتوحة - ومُعلَّمٌ. ومنعُه يجعله
    # يتصل بغرفة العمليات، فيُغيَّر بلا أثرٍ أصلاً.
    outcome_changed = fields.Boolean(string='Declaration changed', readonly=True,
                                     copy=False, index=True)
    driver_id = fields.Many2one(related='load_id.driver_id', store=True,
                                string='Driver', index=True)
    scan_code = fields.Char(string='Scanned code', readonly=True)
    claimed_by_driver = fields.Boolean(
        string='Taken by the driver', readonly=True, copy=False, index=True)
    claim_distance_m = fields.Integer(
        string='Distance from the warehouse (m)', readonly=True, copy=False,
        help='The distance of the driver from the warehouse at the moment of '
             'the scan. Zero when it was not verified.')
    claim_unverified = fields.Boolean(
        string='No position check', readonly=True, copy=False,
        help='Scanned with no position reading to rely on. Expected inside '
             'metal warehouses, and reviewed if the count does not add up.')
    scanned_at = fields.Datetime(string='Loaded at', readonly=True,
                                 default=fields.Datetime.now)
    returned_at = fields.Datetime(string='Return time', readonly=True,
                                  copy=False)
    customer_name = fields.Char(related='order_id.customer_name',
                                string='Customer')
    order_state = fields.Selection(related='order_id.state',
                                   string='Shipment status')
    result = fields.Selection([
        ('open', 'Still with him'),
        ('delivered', 'Delivered'),
        ('returned', 'Returned'),
    ], string='Outcome', compute='_compute_result', store=True, index=True)

    # الطرف لا يُمسح مرتين في حمولةٍ واحدة: المسح السريع يُكرّر
    # بالخطأ، ولولا القيد لانتفخ "خرج معه" وظهر فرقٌ ليس فرقاً.
    _order_once = models.Constraint(
        'unique(load_id, order_id)',
        'This parcel is already scanned in this load.')

    @api.depends('returned_at', 'order_id.state', 'outcome', 'blind')
    def _compute_result(self):
        for rec in self:
            if rec.blind:
                # لا حالةَ شحنةٍ تُقرأ: الإقرارُ هو المآل.
                rec.result = rec.outcome
            elif rec.returned_at:
                rec.result = 'returned'
            elif rec.order_id.state == 'delivered':
                rec.result = 'delivered'
            else:
                rec.result = 'open'

    @api.constrains('order_id', 'parcel_code', 'blind')
    def _check_line_has_a_subject(self):
        """سطرٌ بلا شحنةٍ ولا رمز لا يُحاسَب عليه أحد.

        وهو الطريق الذي يُنفخ به العدد: "أخذت عشرين" بلا عشرين
        رمزاً. وكلُّ طردٍ في مستودعات التجّار ملصقٌ عليه باركود،
        فلا حاجةَ إليه أصلاً.
        """
        for rec in self:
            if rec.blind:
                if not rec.parcel_code:
                    raise ValidationError(
                        _('A count line with no code: every parcel is scanned '
                          'by its own code.'))
            elif not rec.order_id:
                raise ValidationError(_('A load line with no parcel.'))
            elif not rec.order_id.is_warehouse:
                raise ValidationError(
                    _('Parcel %s is not a warehouse '
                      'parcel.') % rec.order_id.name)

    _code_once_per_load = models.Constraint(
        'unique(load_id, parcel_code)',
        'This code is already scanned in this load.')

    def action_qd_set_outcome(self, outcome, lat=None, lng=None):
        """إقرارُ المندوب عن طرفٍ بعينه: سُلّم أو رجع.

        وقيمتُه ليست أنه إثبات - لا عميلَ نسأله ولا رمزَ تحقّق. بل
        أنه يُقال **عن كل طرفٍ، في لحظته ومكانه**، لا عدداً يُسرده
        آخر اليوم من ذاكرته. فمن أخذ عشرين وأقرّ بسبعة عشر يُسأل عن
        ثلاثةٍ مُحدَّدة برموزها، لا عن "ثلاثة".
        """
        self.ensure_one()
        if outcome not in ('delivered', 'returned', 'open'):
            raise ScanError(_('Unknown outcome: %s') % outcome,
                            'bad_outcome')
        if not self.blind:
            raise ScanError(_('This is a registered parcel - it is '
                              'closed from the order screen, not from '
                              'the load.'), 'not_blind_line')
        if self.load_id.state != 'out':
            raise ScanError(_('Load %s closed.') % self.load_id.name,
                            'load_closed')
        vals = {'outcome': outcome, 'outcome_at': fields.Datetime.now()}
        if lat is not None and lng is not None:
            vals.update({'outcome_lat': lat, 'outcome_lng': lng})
        if self.outcome != 'open' and self.outcome != outcome:
            vals['outcome_changed'] = True
            _logger.warning(
                'إقرار مُغيَّر: %s للرمز %s في %s - من %s إلى %s.',
                self.load_id.driver_id.name, self.parcel_code,
                self.load_id.name, self.outcome, outcome)
        self.sudo().write(vals)
        return True
