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
        'issued': load.issued_count,
        'delivered': load.delivered_count,
        'returned': load.returned_count,
        'open': load.missing_count,
    }


class QuickDeliveryDriverKind(models.Model):
    _inherit = 'quick.delivery.driver'

    driver_kind = fields.Selection([
        ('instant', 'توصيل فوري'),
        ('warehouse', 'مستودع - خط سير'),
    ], string='نوع المندوب', default='instant', required=True, index=True,
        help='مندوب المستودع لا يدخل الإسناد التلقائي: يأخذ حمولته '
             'صباحاً ولا تُقطع عليه بطلب سوبرماركت بين طرفين.')

    load_ids = fields.One2many('quick.delivery.load', 'driver_id',
                               string='الحمولات')


class QuickDeliveryOrderWarehouse(models.Model):
    _inherit = 'quick.delivery.order'

    # is_warehouse نفسه يُعلَن في store.py مع طريقة التنفيذ التي
    # تُشتقّ منها: مَن يقرر أمرُه أحقُّ بتعريفه ممّن يستهلكه.
    load_line_ids = fields.One2many('quick.delivery.load.line', 'order_id',
                                    string='سطور الحمولة')

    def auto_assign_nearest_driver(self, max_radius_km=None):
        """شحنة المستودع لا تُسنَد تلقائياً - تنتظر مسحةَ التحميل.

        الاستبعاد هنا لا في كل نداء: الإنشاء والمجدول وإعادة المحاولة
        بعد السحب كلّها تمرّ من هنا، فموضعٌ واحد يكفي ولا يُنسى منه
        طريق.
        """
        return super(QuickDeliveryOrderWarehouse,
                     self.filtered(lambda rec: not rec.is_warehouse)
                     ).auto_assign_nearest_driver(max_radius_km)

    def _qd_driver_domain(self, refused):
        domain = super()._qd_driver_domain(refused)
        # مندوب المستودع خارج أسطول الفوري: حمولتُه تشغله اليوم كلّه.
        return domain + [('driver_kind', '=', 'instant')]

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

    def _qd_claim_distance(self, lat=None, lng=None, accuracy=None,
                           fix_age=None):
        """المسافة إلى المستودع، أو None إن لم تُثبت القراءةُ شيئاً.

        وسياسة القراءة السيئة هي سياسةُ الوحدة نفسها: لا يُحتجّ بها
        في الاتجاهين. ولها هنا سببٌ مادّيّ زائد - **جوفُ المستودع
        هو بعينه الموضع الذي يموت فيه GPS**: سقفٌ معدنيّ وجدرانُ
        خرسانة. فمنعُ الأخذ بلا قراءةٍ جيّدة يُعطّل الحالةَ الأولى
        التي بُني لها الباب، ويُرسل الرجل إلى فناء المستودع يدور
        بجواله.

        فيُؤخذ، ويُوسَم السطرُ "بلا تحقّق" - فيُرى في الحمولة.
        """
        self.ensure_one()
        if lat is None or lng is None:
            return None
        if accuracy is not None and accuracy > self._geofence_param(
                'accuracy_m', DEFAULT_GEOFENCE_ACCURACY_M):
            return None
        if fix_age is not None and fix_age > MAX_FIX_AGE_SECONDS:
            return None
        return self._qd_distance_to('store', lat, lng)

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
        if driver.driver_kind != 'warehouse':
            # مندوبُ الفوري لو أخذ عشرين طرفاً سقط من أسطول الإسناد
            # صامتاً، ولا تعرف غرفةُ العمليات لمَ جفَّت الخريطة.
            raise ScanError(_(
                'حسابك مندوبُ توصيلٍ فوري، لا مندوبَ مستودع. راجع '
                'غرفة العمليات ليُحوَّل نوعُ حسابك.'),
                'not_warehouse_driver')

        store = self.store_id
        load = self.env['quick.delivery.load']._qd_driver_load(driver)
        if store.max_claim:
            taken = self.env['quick.delivery.load.line'].sudo().search_count([
                ('load_id', '=', load.id), ('returned_at', '=', False)])
            if taken >= store.max_claim:
                raise ScanError(_(
                    'حدُّ هذا المستودع %(max)s طرفاً في الحمولة، ومعك '
                    '%(taken)s. أقفِل حمولتك أو راجع المستودع.')
                    % {'max': store.max_claim, 'taken': taken},
                    'claim_limit')

        distance = self._qd_claim_distance(lat, lng, accuracy, fix_age)
        if distance is not None:
            limit = self._geofence_param('store_m',
                                         DEFAULT_GEOFENCE_STORE_M)
            tolerance = limit + int(accuracy or 0)
            if distance > tolerance:
                # بلا هذا الحارس يفتح المندوبُ جواله من بيته فيأخذ
                # الأقربَ إليه وأعلى التحصيل، ويترك البعيدَ لمن
                # يصل المستودع فعلاً.
                _logger.warning(
                    'أخذٌ مرفوض: %s للطرف %s - يبعد %d م عن المستودع '
                    '(السماح %d م).', driver.name, self.name, distance,
                    tolerance)
                raise ScanError(_(
                    'أنت على بُعد %(km).1f كم من المستودع. الأخذ يكون '
                    'عنده لا من بعيد.') % {'km': distance / 1000.0},
                    'too_far')

        line = load.action_scan_out(code or self.name, order=self)
        line.sudo().write({
            'claimed_by_driver': True,
            'claim_distance_m': distance if distance is not None else 0,
            'claim_unverified': distance is None,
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
            'message': _('أخذتَ %(name)s - صارت في عهدتك. معك '
                         '%(count)s في حمولة اليوم.')
            % {'name': self.name, 'count': load.issued_count},
        }


class QuickDeliveryLoad(models.Model):
    _name = 'quick.delivery.load'
    _description = 'حمولة مندوب مستودع'
    _order = 'date desc, id desc'

    name = fields.Char(string='رقم الحمولة', required=True, copy=False,
                       readonly=True, default='New', index=True)
    driver_id = fields.Many2one(
        'quick.delivery.driver', string='المندوب', required=True,
        index=True, ondelete='restrict',
        domain=[('driver_kind', '=', 'warehouse')])
    date = fields.Date(string='التاريخ', required=True,
                       default=fields.Date.context_today, index=True)
    state = fields.Selection([
        ('draft', 'تحميل'),
        ('out', 'مع المندوب'),
        ('done', 'مُقفَلة'),
    ], string='الحالة', default='draft', required=True, index=True)
    line_ids = fields.One2many('quick.delivery.load.line', 'load_id',
                               string='الطرود')
    # حمولةٌ فتحها المندوب بمسحته، لا أمينُ مستودع. وتُفتح على "مع
    # المندوب" مباشرةً لا على "تحميل": فـ"تحميل ← تأكيد" تمثّل لحظةَ
    # التسليم عند الكاونتر، ولا كاونترَ هنا - كلُّ مسحةٍ هي تسليمُ
    # طرفٍ بعينه. ولو طُلب التأكيد لبقي زرٌّ يُنسى، فتبقى الحمولة
    # في "تحميل" أبداً ولا تُقفَل ولا تُجرَد.
    self_claimed = fields.Boolean(
        string='أخذها المندوب بنفسه', readonly=True, copy=False, index=True,
        help='فُتحت بمسحة المندوب في مستودعٍ ليس لنا فيه أمين.')
    unverified_count = fields.Integer(
        string='أُخذ بلا تحقّق موقع', compute='_compute_counts', store=True,
        help='طرودٌ مسحها المندوب ولم يُثبت جهازُه قربَه من المستودع '
             '(جوفُ المستودع يقتل الـGPS). ليست تهمة - لكنها ما '
             'يُراجَع إن اختلّ الجرد.')
    note = fields.Text(string='ملاحظات')
    closed_at = fields.Datetime(string='وقت الإقفال', readonly=True,
                                copy=False)

    # مخزَّنة لا محسوبةً في الطيران: "أرني الحمولات التي فيها ناقص"
    # بحثٌ لا عرض، والمحسوب غير المخزَّن لا يُبحث فيه. وسطر النتيجة
    # مخزَّن أيضاً، فإعادة الحساب تتسلسل من تسليم الطرف إلى عدّاد
    # الحمولة بلا نداءٍ يدوي.
    issued_count = fields.Integer(string='خرج معه', compute='_compute_counts',
                                  store=True)
    delivered_count = fields.Integer(string='سُلّم',
                                     compute='_compute_counts', store=True)
    returned_count = fields.Integer(string='رجع', compute='_compute_counts',
                                    store=True)
    missing_count = fields.Integer(string='غير محسوب',
                                   compute='_compute_counts', store=True,
                                   index=True)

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
            raise UserError(_('لم يُقرأ رمز - أعد المسح.'))
        Order = self.env['quick.delivery.order'].sudo()
        # limit=2 ليُرى التكرار لا ليُخفى: رقمُ التاجر فريدٌ عند
        # حسابه وحده، فحسابان قد يُرسلان "1001" كلاهما. وlimit=1
        # كانت تختار أحدَهما بترتيب السجل - فيُحمَّل على المندوب طرفُ
        # تاجرٍ آخر وهو يحمل طرف هذا، ولا يظهر الخطأ إلا عند بابٍ
        # بعيد.
        matches = Order.search(Order._qd_code_domain(upper), limit=2)
        if len(matches) > 1:
            raise UserError(_(
                'الرمز %s يُطابق أكثر من شحنة - رقمُ التاجر مُكرَّر '
                'بين حسابين. امسح رقمنا أو حدّد الشحنة بيدك.') % upper)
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
            'note': _('فُتحت بمسحة المندوب - أخذ بنفسه من المستودع.'),
        })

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
                raise UserError(_(
                    'الحمولة %s مُقفَلة - لا يُضاف إليها.') % self.name)
            raise UserError(_('الحمولة %s ليست في التحميل.') % self.name)
        if order is None:
            order, upper = self._qd_find_parcel(code)
        else:
            upper = (code or '').strip().upper()
        if not order:
            raise UserError(_('رمز غير معروف: %s') % upper)
        if not order.is_warehouse:
            raise UserError(_(
                'الشحنة %s شحنةُ توصيل فوري لا شحنةَ مستودع - تُسنَد '
                'لأقرب مندوب ولا تُحمَّل.') % order.name)
        if order.state in ('delivered', 'failed', 'cancelled'):
            label = dict(order._fields['state'].selection).get(order.state)
            raise UserError(_('الشحنة %(name)s مُغلقة (%(state)s).')
                            % {'name': order.name, 'state': label})
        open_line = self.env['quick.delivery.load.line'].sudo().search([
            ('order_id', '=', order.id),
            ('returned_at', '=', False),
            ('load_id.state', '!=', 'done'),
        ], limit=1)
        if open_line:
            if open_line.load_id == self:
                raise UserError(_('الشحنة %s ممسوحة في هذه الحمولة.')
                                % order.name)
            raise UserError(_(
                'الشحنة %(name)s في حمولة %(load)s مع %(driver)s.')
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
            raise UserError(_('الحمولة %s ليست مع المندوب.') % self.name)
        order, upper = self._qd_find_parcel(code)
        line = self.line_ids.filtered(
            lambda rec: rec.order_id == order) if order else False
        if not line:
            raise UserError(_(
                'الرمز %s ليس في هذه الحمولة - تحقّق من الحمولة أو '
                'المندوب.') % upper)
        line = line[0]
        if line.returned_at:
            raise UserError(_('الشحنة %s مُرجعة بالفعل.') % order.name)
        if order.state == 'delivered':
            raise UserError(_(
                'الشحنة %s مُسلَّمة - لا تُرجع. إن كانت في يدك فالتسليم '
                'مُسجَّل خطأً، راجع غرفة العمليات.') % order.name)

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
                raise UserError(_(
                    'الحمولة %s أخذها المندوب بنفسه - هي معه أصلاً، '
                    'ولا تُسلَّم مرةً ثانية. تُجرَد وتُقفَل آخر اليوم.')
                    % rec.name)
            if rec.state != 'draft':
                raise UserError(_('الحمولة %s ليست في التحميل.') % rec.name)
            if not rec.line_ids:
                raise UserError(_('لا طرود في الحمولة %s.') % rec.name)
            rec.state = 'out'
        return True

    def action_close(self):
        """الإقفال يرفض حمولةً لا تتوازن.

        وهذا هو الحارس كلّه: لو أُقفلت بفرقٍ لصار الجرد طقساً - يُمسح
        ما تيسّر ويُقفل، ولا يُسأل أحدٌ عن شيء.
        """
        for rec in self:
            if rec.state != 'out':
                raise UserError(_('الحمولة %s ليست مع المندوب.') % rec.name)
            if rec.missing_count:
                raise UserError(_(
                    'لا تُقفل حمولة %(name)s: خرج %(out)s، سُلّم '
                    '%(done)s، رجع %(back)s - و%(miss)s غير محسوب. '
                    'امسح الباقي أو سجّل ما جرى له.')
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
            title = _('مسح طرود الحمولة')
        elif self.state == 'draft':
            title = _('مسح طرود')
        else:
            title = _('جرد الراجع')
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
    _description = 'طرف في حمولة'
    _order = 'id'

    load_id = fields.Many2one('quick.delivery.load', string='الحمولة',
                              required=True, index=True, ondelete='cascade')
    order_id = fields.Many2one('quick.delivery.order', string='الشحنة',
                               required=True, index=True,
                               ondelete='restrict')
    driver_id = fields.Many2one(related='load_id.driver_id', store=True,
                                string='المندوب', index=True)
    scan_code = fields.Char(string='الرمز الممسوح', readonly=True)
    claimed_by_driver = fields.Boolean(
        string='أخذه المندوب بنفسه', readonly=True, copy=False, index=True)
    claim_distance_m = fields.Integer(
        string='بُعده عن المستودع (م)', readonly=True, copy=False,
        help='مسافةُ المندوب عن المستودع لحظةَ المسح. صفرٌ حين لم '
             'يُتحقَّق منها.')
    claim_unverified = fields.Boolean(
        string='بلا تحقّق موقع', readonly=True, copy=False,
        help='مُسح بلا قراءة موقعٍ يُحتجّ بها. مُتوقَّعٌ داخل '
             'المستودعات المعدنية، ويُراجَع إن اختلّ الجرد.')
    scanned_at = fields.Datetime(string='وقت التحميل', readonly=True,
                                 default=fields.Datetime.now)
    returned_at = fields.Datetime(string='وقت الإرجاع', readonly=True,
                                  copy=False)
    customer_name = fields.Char(related='order_id.customer_name',
                                string='العميل')
    order_state = fields.Selection(related='order_id.state',
                                   string='حالة الشحنة')
    result = fields.Selection([
        ('open', 'ما زال معه'),
        ('delivered', 'سُلّم'),
        ('returned', 'رجع'),
    ], string='المآل', compute='_compute_result', store=True, index=True)

    # الطرف لا يُمسح مرتين في حمولةٍ واحدة: المسح السريع يُكرّر
    # بالخطأ، ولولا القيد لانتفخ "خرج معه" وظهر فرقٌ ليس فرقاً.
    _order_once = models.Constraint(
        'unique(load_id, order_id)',
        'الشحنة ممسوحة في هذه الحمولة بالفعل.')

    @api.depends('returned_at', 'order_id.state')
    def _compute_result(self):
        for rec in self:
            if rec.returned_at:
                rec.result = 'returned'
            elif rec.order_id.state == 'delivered':
                rec.result = 'delivered'
            else:
                rec.result = 'open'

    @api.constrains('order_id')
    def _check_order_is_warehouse(self):
        for rec in self:
            if not rec.order_id.is_warehouse:
                raise ValidationError(
                    _('الشحنة %s ليست شحنة مستودع.') % rec.order_id.name)
