# -*- coding: utf-8 -*-
"""الفروع والمستودعات: من أين تُستلم البضاعة.

الحساب والفرع ليسا شيئاً واحداً، وخلطُهما هو أصل البعثرة:

- **الحساب** (res.partner) مفتاحٌ وعقدٌ وفاتورةٌ وعنوانُ إبلاغ.
- **الفرع** نقطةٌ على الأرض لها إحداثيات وطريقةُ تنفيذ.

لسلسلةٍ كالعثيم هما وجهان لشيء: حسابٌ واحد وفروعُه كلها سوبرماركت
تُسنَد فوراً. أما **الوسيط** - أوتو وأمثاله - فليس متجراً أصلاً: لا
بضاعةَ له ولا فرع، وحسابُه الواحد يحمل طرودَ عشرات المتاجر، منها
استلامٌ من فرعٍ ومنها خطُّ سيرٍ من مستودع. فعَلَمُ "طريقة التنفيذ"
على بطاقة الحساب يَسِم الجميع بسِمةٍ واحدة، وهي كاذبةٌ لنصفهم.

وقبل الوسيط كان العيب قائماً: لا جدولَ للفروع، فالمُتَّصِل يرسل اسم
الفرع وإحداثياته **مع كل طردٍ على حِدة**. فرقمٌ واحدٌ مخطوءٌ في خط
العرض يرسل مندوباً إلى مدينةٍ أخرى، ولا شيءَ يمنعه. وعشرون طرداً من
فرعٍ واحد تحمل عشرين نسخةً من إحداثياته، فإن انتقل الفرع لم يَعلم
أحد أيَّها الصحيح.

فهذا الجدول موضعُ الحقيقة الواحد: إحداثيةٌ تُكتب مرةً، وطريقةُ تنفيذٍ
حيث تخصّ - عند نقطة الاستلام لا عند الفاتورة.

ومستودعُنا نحن ليس حالةً ثالثة: هو فرعٌ إحداثياتُه عنوانُنا وطريقةُ
تنفيذه "مستودع". لا سطرَ شيفرةٍ له.

**والتدرّج مقصود**: حسابٌ لا فروعَ له يعمل اليوم كما عمل أمس -
الإحداثيات من الحمولة، وطريقة التنفيذ من بطاقته. فلا ينكسر تاجرٌ
قائم لأجل جدولٍ لم يُملأ له بعد.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class StoreError(ValidationError):
    """رفضُ فرعٍ على الباب، يحمل رمزاً.

    كرمز صنف الخدمة: نظام الشريك يُفرّق بين "لم تُرسل كود الفرع"
    و"كودٌ لا نعرفه"، وكلٌّ إصلاحٌ مختلف عنده - الأول في حمولته
    والثاني في جدولنا. والنصُّ للبشر، والرمز لبرنامجه.
    """

    def __init__(self, message, code):
        super().__init__(message)
        self.qd_code = code


class QuickDeliveryStore(models.Model):
    _name = 'quick.delivery.store'
    _description = 'فرع أو مستودع تاجر'
    _order = 'client_id, name'

    name = fields.Char(string='اسم الفرع', required=True, index=True)
    # كودُ التاجر لا كودُنا: هو ما يُرسله نظامه في كل طلب، فلا يُولَّد
    # عندنا ولا يُعاد ترقيمه. ويُطابَق مُكبَّراً دائماً - 'nkh' و'NKH'
    # فرعٌ واحد، وقد يُرسله نظامه بحالةٍ غير التي سجّلناها بها.
    code = fields.Char(
        string='كود الفرع عند التاجر', required=True, index=True,
        help='ما يُرسله نظام التاجر في store_code. يُحفظ مُكبَّراً '
             'ويُطابَق مُكبَّراً، فحالةُ الحرف لا تصنع فرعاً ثانياً.')
    client_id = fields.Many2one(
        'res.partner', string='الحساب / التاجر', required=True,
        index=True, ondelete='cascade',
        domain="[('is_qcommerce_client', '=', True)]")

    fulfilment = fields.Selection([
        ('dispatch', 'إسناد فوري من الفرع'),
        ('warehouse', 'من المستودع بحمولة'),
    ], string='طريقة التنفيذ', default='dispatch', required=True, index=True,
        help='صفةُ نقطة الاستلام لا صفةُ الحساب: حسابٌ واحد قد يجمع '
             'فروعاً تُسنَد فوراً ومستودعاتٍ تنتظر حمولة.')

    # المحور الثالث: مَن يُحمِّل. وهو صفةُ المستودع لا صفةُ المندوب
    # ولا صفةُ التاجر - فمندوبٌ واحد قد يمرّ صباحاً على مستودعنا
    # فيُسلَّم حمولته، ويمرّ بعد الظهر على مستودع تاجرٍ فيأخذ بنفسه.
    #
    # الفرق عملياتيٌّ حقيقي:
    #   مستودعُنا     - أمينُ المستودع يمسح على اسم المندوب فيُسنَد.
    #   مستودع التاجر - لا أمينَ لنا هناك. المندوب يأخذ ما وجده، ولا
    #                   أحدَ يعلم أيَّ طرفٍ خرج معه إلا من مسحه هو.
    #
    # ولأجل الثاني وُجد "المندوب يمسح ويأخذ": مسحتُه هي الإسناد
    # والإعلام في فعلٍ واحد. ولولاه لبقي الطرف "جاري البحث" في يد
    # رجلٍ يحمله - وهذا أسوأ من ألّا نعرف: نعرف خطأً.
    # وثلاث قيمٍ لا قيمتان، لأن الواقع ثلاثة: قد نحمل بيانَ الشحنة
    # وقد لا نحمله. ومستودعٌ لا نحمل بيانَ شحناته لا يُمكن أن
    # يُحمِّله أمينُنا - فلا تركيبَ مستحيلاً في حقلٍ واحد.
    load_mode = fields.Selection([
        ('by_ops', 'المستودع يمسح على اسم المندوب'),
        ('by_driver', 'المندوب يمسح ويأخذ بنفسه'),
        ('by_driver_blind', 'المندوب يأخذ بالعدد - بلا معلومات شحنة'),
    ], string='مَن يُحمِّل', default='by_ops', required=True, index=True,
        help='يخصّ مستودعاتِ الحمولة وحدها. "المندوب يمسح ويأخذ" '
             'لمستودعٍ ليس لنا فيه أمين والشحنات مُسجَّلة عندنا. '
             '"بالعدد" لمستودعٍ لا نحمل عن شحناته شيئاً: المندوب يمسح '
             'الرموز، ولا نعرف إلا ما أخذ وما سلّم وما أرجع.')
    max_claim = fields.Integer(
        string='حدُّ ما يأخذه بنفسه', default=0,
        help='أقصى ما يمسحه مندوبٌ واحد في حمولةٍ من هذا المستودع. '
             'صفرٌ = بلا حدّ. والحدُّ ليس تضييقاً: الخدمةُ الذاتية بلا '
             'سقفٍ تجعل أوّلَ الواصلين يأخذ الرفَّ كلّه.')

    lat = fields.Float(string='Lat', digits=(10, 7), required=True)
    lng = fields.Float(string='Lng', digits=(10, 7), required=True)
    city = fields.Char(string='المدينة')
    city_code = fields.Char(string='كود المدينة', index=True)

    active = fields.Boolean(string='نشط', default=True)
    note = fields.Text(string='ملاحظات')
    order_count = fields.Integer(string='عدد الطلبات',
                                 compute='_compute_order_count')

    _code_per_client = models.Constraint(
        'unique(client_id, code)',
        'لكل حساب كودُ فرعٍ واحد: هذا الكود مُستعمل عند هذا التاجر.')

    @api.depends('client_id')
    def _compute_order_count(self):
        counts = dict(self.env['quick.delivery.order']._read_group(
            [('store_id', 'in', self.ids)],
            groupby=['store_id'], aggregates=['__count']))
        for rec in self:
            rec.order_count = counts.get(rec, 0)

    @api.depends('name', 'code')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '[%s] %s' % (rec.code or '—', rec.name or '')

    @api.constrains('lat', 'lng')
    def _check_coordinates(self):
        """صفرٌ يعني "لم تُكتب"، ويضع الفرع في خليج غينيا.

        والقيدُ هنا لا عند الطلب فحسب: فرعٌ مخطوءُ الإحداثية يُفسد كل
        طردٍ يأتي منه بعدَه، فيُرفض مرةً واحدةً وهو يُسجَّل بعينٍ
        ترى، لا مئةَ مرةٍ على الباب.
        """
        for rec in self:
            if not rec.lat or not rec.lng:
                raise ValidationError(_(
                    'فرع "%s": الإحداثيات ناقصة. الصفر ليس موقعاً.')
                    % rec.name)
            if not -90.0 <= rec.lat <= 90.0:
                raise ValidationError(_(
                    'فرع "%(name)s": خط العرض %(lat)s خارج المدى '
                    '(-90 إلى 90).') % {'name': rec.name, 'lat': rec.lat})
            if not -180.0 <= rec.lng <= 180.0:
                raise ValidationError(_(
                    'فرع "%(name)s": خط الطول %(lng)s خارج المدى '
                    '(-180 إلى 180).') % {'name': rec.name, 'lng': rec.lng})

    @api.constrains('fulfilment', 'load_mode')
    def _check_load_mode(self):
        """الأخذُ بالمسحة لا معنى له في فرعٍ يُسنَد فوراً.

        فطرفُ الفرع يُسنَد لأقرب مندوب في ثوانٍ، فلا يبقى شيءٌ
        يُمسح. ولو قُبل الإعداد لظنّ الموظّف أنه فتح باباً، وما
        فتح - والإعدادُ الكاذب أسوأ من غيابه.
        """
        for rec in self:
            if rec.fulfilment != 'warehouse' and rec.load_mode != 'by_ops':
                raise ValidationError(_(
                    'فرع "%s": الأخذُ بمسحة المندوب للمستودعات وحدها. '
                    'طردُ الفرع يُسنَد تلقائياً لأقرب مندوب، فلا يُمسح '
                    'ليُؤخَذ.') % rec.name)

    @api.constrains('max_claim')
    def _check_max_claim(self):
        for rec in self:
            if rec.max_claim < 0:
                raise ValidationError(_(
                    'فرع "%s": الحدّ لا يكون سالباً - صفرٌ يعني بلا '
                    'حدّ.') % rec.name)

    @api.model
    def _qd_normalise(self, code):
        """التكبير هو المطابقة.

        والبديل - '=ilike' - كان يفتح ثقباً صامتاً: ILIKE يقرأ '_'
        و'%' محرفَي بدل، فكودٌ مثل 'RYD_01' يُطابق 'RYDX01'. فيُحفظ
        مُكبَّراً ويُقارَن بـ'=' تماماً، ويكفي.
        """
        return (code or '').strip().upper()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for field in ('code', 'city_code'):
                if vals.get(field):
                    vals[field] = self._qd_normalise(vals[field])
        return super().create(vals_list)

    def write(self, vals):
        for field in ('code', 'city_code'):
            if vals.get(field):
                vals[field] = self._qd_normalise(vals[field])
        return super().write(vals)

    @api.model
    def _qd_find(self, client, code):
        """فرعُ هذا الحساب بهذا الكود، أو سجلٌّ فارغ.

        والمعطَّل لا يُطابَق: فرعٌ أُغلق يجب أن يُرفض بـ"كود لا
        نعرفه" فيُنبَّه التاجر، لا أن يَمرّ فتصل شحنةٌ إلى بابٍ
        مقفول.
        """
        code = self._qd_normalise(code)
        if not client or not code:
            return self.browse()
        return self.search([('client_id', '=', client.id),
                            ('code', '=', code)], limit=1)


class ResPartnerAccountKind(models.Model):
    _inherit = 'res.partner'

    # الوسيط ليس متجراً: لذلك "نوعُ الحساب" لا "نوعُ المتجر". وقيمتان
    # لا ثلاث: "سوبرماركت" و"مستودع" ليستا نوعَي حساب بل طريقتَي
    # تنفيذ، وموضعُهما الفرع.
    qd_account_kind = fields.Selection([
        ('direct', 'متجر مباشر'),
        ('broker', 'وسيط / مُجمِّع'),
    ], string='نوع الحساب', default='direct', required=True,
        help='الوسيط يُرسل عن متاجرَ غيره، فيلزمه كودُ فرعٍ في كل '
             'طلب: بلا الكود لا نعرف من أين نستلم ولا كيف نُنفّذ.')

    # بقي على الحساب بعد نزول العلَم إلى الفرع، لأنه لا يُستغنى عنه:
    # تاجرٌ لم يُملأ له جدولُ فروعٍ بعد يحتاج جواباً، وهذا هو. وحين
    # يُملأ جدولُه لا يُسأل عنه أحد - فيُخفى من بطاقته.
    qd_fulfilment = fields.Selection([
        ('dispatch', 'إسناد فوري من الفرع'),
        ('warehouse', 'من المستودع بحمولة'),
    ], string='طريقة التنفيذ (بلا فروع)', default='dispatch', required=True,
        help='يُعمل به حين لا فرعَ مسجَّلاً لهذا الحساب. وما إن تُسجَّل '
             'الفروع فطريقةُ كلِّ فرعٍ هي حكمُه، ويُهمَل هذا.')

    qd_store_ids = fields.One2many('quick.delivery.store', 'client_id',
                                   string='الفروع والمستودعات')
    qd_store_count = fields.Integer(string='عدد الفروع',
                                    compute='_compute_qd_store_count')

    @api.depends('qd_store_ids')
    def _compute_qd_store_count(self):
        for rec in self:
            rec.qd_store_count = len(rec.qd_store_ids)

    def action_qd_view_stores(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('فروع %s') % self.name,
            'res_model': 'quick.delivery.store',
            'view_mode': 'list,form',
            'domain': [('client_id', '=', self.id)],
            'context': {'default_client_id': self.id},
        }


class QuickDeliveryOrderStore(models.Model):
    _inherit = 'quick.delivery.order'

    # الرابط إلى الفرع، والحقول النصّية تبقى لقطةً كما كانت: لو صارت
    # related لانتقل موقعُ شحنات الأمس يوم يُصحَّح إحداثيُّ فرع، وخرجت
    # مسافاتٌ ورسومٌ محسوبةٌ على موقعٍ لم تُسلَّم منه.
    store_id = fields.Many2one(
        'quick.delivery.store', string='الفرع المسجَّل', readonly=True,
        index=True, ondelete='restrict', copy=False,
        help='الفرع الذي حُلَّ من store_code وقت الإنشاء. فارغٌ لحسابٍ '
             'لا فروعَ له بعد، ولما كانت بضاعته مع المندوب.')

    is_warehouse = fields.Boolean(
        string='شحنة مستودع', readonly=True, copy=False, index=True,
        help='تُقرأ من الفرع - أو من بطاقة الحساب حين لا فرع - عند '
             'الإنشاء، ولا تتغيّر بعدها: لو كانت حيّةً لانقلب تصنيف '
             'شحنات الأمس يوم يُغيَّر تعاقد التاجر.')

    @api.model_create_multi
    def create(self, vals_list):
        """حلُّ الفرع قبل super - وهذا الموضع هو السبب.

        الإسناد التلقائي يجري **داخل** create الأساسي، فعَلَمُ
        المستودع لو كُتب بعده وصل وقد أُسندت الشحنة لأقرب مندوب وخرجت
        من مسار الحمولة. والطرق الثلاث إلى الإنشاء - الـAPI ورابط
        الاستقبال ومُحوّل العثيم - كلّها تمرّ من هنا، فموضعٌ واحد
        يكفي ولا يُنسى منه طريق.
        """
        Partner = self.env['res.partner'].sudo()
        Store = self.env['quick.delivery.store'].sudo()
        for vals in vals_list:
            if not vals.get('client_id'):
                continue
            client = Partner.browse(vals['client_id'])
            # البضاعة مع المندوب: لا فرعَ يُقصد أصلاً، فلا يُطالَب
            # بكودٍ ولا تُستبدل إحداثياته.
            if vals.get('origin_type') == 'driver_stock':
                vals.setdefault('is_warehouse', False)
                continue
            store = self._qd_resolve_store(client, vals, Store)
            if store:
                vals['store_id'] = store.id
                # الكود المسجَّل لا الوارد: فيصير سجلّ الطلبات قابلاً
                # للتجميع على فرعٍ واحد ولو كتبه نظامه بحالاتٍ مختلفة.
                vals['store_code'] = store.code
                vals['store_name'] = store.name
                vals['store_lat'] = store.lat
                vals['store_lng'] = store.lng
                if store.city:
                    vals['store_city'] = store.city
                if store.city_code:
                    vals['store_city_code'] = store.city_code
                if 'is_warehouse' not in vals:
                    vals['is_warehouse'] = store.fulfilment == 'warehouse'
            else:
                if not vals.get('store_name'):
                    # لا اسمٌ ولا فرعٌ حُلَّ: الحقل مطلوبٌ في النموذج،
                    # فبلا هذا الرفض يصل الشريك خطأَ قاعدة بيانات 500
                    # لا يُفهم منه ما ينقصه.
                    raise StoreError(
                        _('نقطة الاستلام ناقصة: أرسل store_name '
                          'وإحداثياته، أو store_code لفرعٍ مسجَّل.'),
                        'store_required')
                if 'is_warehouse' not in vals:
                    # لا فرع: بطاقةُ الحساب هي التصريح، كما كانت.
                    vals['is_warehouse'] = (
                        client.qd_fulfilment == 'warehouse')
        return super().create(vals_list)

    @api.model
    def _qd_resolve_store(self, client, vals, Store=None):
        """الفرع المقصود، أو سجلٌّ فارغ - أو رفضٌ برمز.

        والتدرّج هو كل الحكمة هنا:

        - حسابٌ **لا فروعَ له**: يعمل كأمس بلا شرط. ولا يُفرَض جدولٌ
          على تاجرٍ قائم ليلةَ النشر.
        - حسابٌ **له فروع** وأرسل كوداً نعرفه: الفرعُ موضعُ الحقيقة،
          وإحداثياتُ حمولته تُهمَل - وهذا غرضُ الجدول.
        - أرسل كوداً **لا نعرفه**: رفض. أهونُ من مندوبٍ يُرسَل إلى
          إحداثيةٍ لم يُراجعها أحد.
        - **لم يُرسل كوداً**: يُرفض من الوسيط وحده. فتاجرُ الفرع
          الواحد لا يُرسله ولا حاجةَ به، والوسيطُ بلا كودٍ طردٌ لا
          نعرف من أين نحمله.
        """
        Store = Store or self.env['quick.delivery.store'].sudo()
        code = (vals.get('store_code') or '').strip()
        if code:
            store = Store._qd_find(client, code)
            if store:
                return store
            if client.qd_store_count:
                raise StoreError(
                    _('كود فرع لا نعرفه لحساب "%(client)s": '
                      '"%(code)s". راجع جدول الفروع أو أضفه.')
                    % {'client': client.name, 'code': code},
                    'unknown_store')
        elif client.qd_account_kind == 'broker':
            raise StoreError(
                _('حساب "%s" وسيط: كود الفرع (store_code) مطلوب في كل '
                  'طلب - بلا كودٍ لا نعرف من أيّ متجرٍ نستلم.')
                % client.name,
                'store_code_required')
        return Store.browse()
