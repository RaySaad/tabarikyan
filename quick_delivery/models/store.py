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
    _description = 'Merchant branch or warehouse'
    _order = 'client_id, name'

    name = fields.Char(string='Branch name', required=True, index=True)
    # كودُ التاجر لا كودُنا: هو ما يُرسله نظامه في كل طلب، فلا يُولَّد
    # عندنا ولا يُعاد ترقيمه. ويُطابَق مُكبَّراً دائماً - 'nkh' و'NKH'
    # فرعٌ واحد، وقد يُرسله نظامه بحالةٍ غير التي سجّلناها بها.
    code = fields.Char(
        string='Branch code at the merchant', required=True, index=True,
        help='What the merchant system sends in store_code. Stored upper-case '
             'and matched upper-case, so letter case does not make a second '
             'branch.')
    client_id = fields.Many2one(
        'res.partner', string='Account / Merchant', required=True,
        index=True, ondelete='cascade',
        domain="[('is_qcommerce_client', '=', True)]")

    fulfilment = fields.Selection([
        ('dispatch', 'Instant dispatch from the branch'),
        ('warehouse', 'From the warehouse as a load'),
    ], string='Fulfilment method', default='dispatch', required=True, index=True,
        help='A property of the pickup point, not of the account: one account '
             'may hold both branches dispatched at once and warehouses that '
             'wait for a load.')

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
        ('by_ops', 'The warehouse scans onto the driver'),
        ('by_driver', 'The driver scans and claims'),
        ('by_driver_blind', 'The driver claims by count - no parcel data'),
    ], string='Who loads', default='by_ops', required=True, index=True,
        help='This concerns load warehouses only. "The driver scans and '
             'claims" is for a warehouse where we have no keeper of our own '
             'and the parcels are registered with us. "By count" is for a '
             'warehouse whose parcels we hold nothing about: the driver scans '
             'the codes, and all we know is what they took, what they '
             'delivered and what they returned.')
    max_claim = fields.Integer(
        string='Self-claim ceiling', default=0,
        help='The most one driver may scan in a load from this warehouse. '
             'Zero = no limit. And the limit is not meanness: self-service '
             'with no ceiling lets the first to arrive take the whole shelf.')

    lat = fields.Float(string='Lat', digits=(10, 7), required=True)
    lng = fields.Float(string='Lng', digits=(10, 7), required=True)
    city = fields.Char(string='City')
    city_code = fields.Char(string='City code', index=True)

    active = fields.Boolean(string='Active', default=True)
    note = fields.Text(string='Notes')
    order_count = fields.Integer(string='Order count',
                                 compute='_compute_order_count')

    _code_per_client = models.Constraint(
        'unique(client_id, code)',
        'One branch code per account: this code is already used by '
        'this merchant.')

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
                raise ValidationError(_('Branch "%s": the coordinates are '
                                        'missing. Zero is not a location.')
                    % rec.name)
            if not -90.0 <= rec.lat <= 90.0:
                raise ValidationError(
                    _('Branch "%(name)s": latitude %(lat)s is out of range '
                      '(-90 to 90).') % {'name': rec.name, 'lat': rec.lat})
            if not -180.0 <= rec.lng <= 180.0:
                raise ValidationError(
                    _('Branch "%(name)s": longitude %(lng)s is out of range '
                      '(-180 to 180).') % {'name': rec.name, 'lng': rec.lng})

    @api.constrains('fulfilment', 'load_mode')
    def _check_load_mode(self):
        """الأخذُ بالمسحة لا معنى له في فرعٍ يُسنَد فوراً.

        فطرفُ الفرع يُسنَد لأقرب مندوب في ثوانٍ، فلا يبقى شيءٌ
        يُمسح. ولو قُبل الإعداد لظنّ الموظّف أنه فتح باباً، وما
        فتح - والإعدادُ الكاذب أسوأ من غيابه.
        """
        for rec in self:
            if rec.fulfilment != 'warehouse' and rec.load_mode != 'by_ops':
                raise ValidationError(_('Branch "%s": self-claim by driver '
                                        'scan is for warehouses only. A '
                                        'branch parcel is assigned '
                                        'automatically to the nearest '
                                        'driver, so it is not scanned to be '
                                        'claimed.') % rec.name)

    @api.constrains('max_claim')
    def _check_max_claim(self):
        for rec in self:
            if rec.max_claim < 0:
                raise ValidationError(
                    _('Branch "%s": the limit cannot be negative - zero means '
                      'no limit.') % rec.name)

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

    # الوساطةُ **صفةٌ لا نوعُ حساب**: والعَلَمان مستقلّان لأن
    # الواقع قد يجمعهما - وسيطٌ يبيع بضاعته أيضاً. وكان حقلٌ واحد
    # يجعلهما متضادَّين، فمَن كان وسيطاً لم يكن تاجراً، فاحتلّ
    # الوسيطُ بطاقةَ تاجرٍ ونُسبت إليه شحناتُ غيره.
    qd_is_broker = fields.Boolean(
        string='Broker', index=True,
        help='Holds a key and sends on behalf of other merchants. It is '
             'neither billed nor credited with a parcel - the parcel belongs '
             'to its own merchant.')

    # القناةُ على بطاقة التاجر: فارغٌ = عقدٌ مباشر بلا وسيطٍ بيننا.
    # وتتغيّر مع الزمن - يُلغى التعاقد مع الوسيط ويُتعامل مباشرةً -
    # ولذلك تُختم على الشحنة لحظةَ إنشائها: فتاريخُك يبقى صادقاً
    # بعد أن يمضي الوسيط.
    qd_broker_id = fields.Many2one(
        'res.partner', string='Sends via a broker', index=True,
        ondelete='restrict', domain="[('qd_is_broker', '=', True)]",
        help='The broker allowed to create the orders of this merchant. Empty '
             '= the merchant sends with their own key directly.')
    qd_broker_ref = fields.Char(
        string='Merchant ref at the broker', index=True,
        help='What the broker sends with every order so its owner is known. '
             'It is matched exactly - no merchant is guessed and no parcel is '
             'attributed to the wrong owner.')

    # بقي على الحساب بعد نزول العلَم إلى الفرع، لأنه لا يُستغنى عنه:
    # تاجرٌ لم يُملأ له جدولُ فروعٍ بعد يحتاج جواباً، وهذا هو. وحين
    # يُملأ جدولُه لا يُسأل عنه أحد - فيُخفى من بطاقته.
    qd_fulfilment = fields.Selection([
        ('dispatch', 'Instant dispatch from the branch'),
        ('warehouse', 'From the warehouse as a load'),
    ], string='Fulfilment method (no branches)', default='dispatch', required=True,
        help='Used while no branch is registered for this account. Once '
             'branches are registered, the method of each branch rules, and '
             'this is ignored.')

    # تجّارُ هذا الوسيط: الوجهُ المقابل لـqd_broker_id. وبه تُقرأ
    # بطاقةُ الوسيط جواباً عن السؤال الذي يُسأل عنه فعلاً - "عن مَن
    # يُرسل هذا، وبأيّ معرّف؟" - بدل أن يُفتَّش عنه في بطاقات
    # التجّار واحدةً واحدة.
    qd_brokered_client_ids = fields.One2many(
        'res.partner', 'qd_broker_id', string='Sends for these',
        domain=[('is_qcommerce_client', '=', True)])
    qd_brokered_count = fields.Integer(
        string='Merchant count', compute='_compute_qd_brokered_count')

    qd_store_ids = fields.One2many('quick.delivery.store', 'client_id',
                                   string='Branches and Warehouses')
    qd_store_count = fields.Integer(string='Branch count',
                                    compute='_compute_qd_store_count')

    @api.depends('qd_store_ids')
    def _compute_qd_store_count(self):
        for rec in self:
            rec.qd_store_count = len(rec.qd_store_ids)

    @api.depends('qd_brokered_client_ids')
    def _compute_qd_brokered_count(self):
        for rec in self:
            rec.qd_brokered_count = len(rec.qd_brokered_client_ids)

    @api.constrains('qd_broker_id', 'qd_broker_ref', 'qd_is_broker')
    def _check_broker_link(self):
        for rec in self:
            if rec.qd_broker_id and rec.qd_broker_id == rec:
                raise ValidationError(_('"%s": an account cannot be its own '
                                        'broker.') % rec.name)
            # المعرّفُ لا يُشترط عند الربط: لا يُعرف قبل أول طلبٍ
            # حقيقيّ. فيُترك فارغاً، ويُلتقط ما يُرسله الوسيط فعلاً
            # في "الوارد من التجّار"، ثم يُنسخ منه.
            #
            # **ولا يُخمَّن**: وثيقةٌ تقول 'merchantId' ونظامٌ يُرسل
            # 'store_ref' - والفرقُ لا يُكتشف إلا من حمولةٍ حقيقية.
            if rec.qd_broker_id and not rec.qd_broker_id.qd_is_broker:
                raise ValidationError(_('"%(name)s": "%(broker)s" is not a '
                                        'broker.')
                    % {'name': rec.name, 'broker': rec.qd_broker_id.name})
            if not rec.qd_is_broker and rec.qd_brokered_client_ids:
                # ولولا هذا لانقطعت شحناتُ تجّاره صامتةً: مفتاحُه
                # يبقى صحيحاً فيُقبل، ثم لا يُحلّ له تاجرٌ فيُردّ
                # كلُّ طلبٍ بـunknown_merchant - ويُقال "الربط يعمل
                # أمس ولا يعمل اليوم" بلا سببٍ ظاهر.
                raise ValidationError(
                    _('"%(name)s" is the broker for %(count)s merchants: '
                      'detach the merchants before removing the broker '
                      'flag, otherwise every order of theirs is '
                      'rejected.') % {'name': rec.name,
                                  'count': len(rec.qd_brokered_client_ids)})

    _broker_ref_uniq = models.Constraint(
        'unique(qd_broker_id, qd_broker_ref)',
        'This reference belongs to another merchant under the same '
        'broker - were it repeated, a parcel would be attributed to '
        'the wrong owner.')

    @api.model
    def _qd_merchant_ref_in(self, data):
        """المعرّفُ من حمولة الوسيط - بالهجاءات الثلاثة.

        **وموضعٌ واحد لا موضعان**: الباب يقرؤه عند الإنشاء، والوارد
        يقرؤه عند إعادة التحويل. ولو كُتب في كلٍّ منهما نسخةٌ لافترقا
        يوم يُضاف هجاءٌ رابع - فيُقبل الطلبُ من الباب ويُرفض من
        الشاشة بالحمولة نفسها، ولا يُفهم لماذا.
        """
        if not isinstance(data, dict):
            return ''
        merchant = data.get('merchant')
        return str(data.get('merchant_ref')
                   or data.get('merchantRef')
                   or (merchant.get('ref') if isinstance(merchant, dict)
                       else None)
                   or '').strip()

    @api.model
    def _qd_merchant_of_broker(self, broker, ref):
        """تاجرُ هذا الوسيط بهذا المعرّف، أو سجلٌّ فارغ.

        **وهذا هو الحارس نفسه لا فحصٌ إلى جانبه**: النطاق يقصُر
        البحثَ على تجّار هذا الوسيط، فلا يستطيع مفتاحُ وسيطٍ إنشاءَ
        شحنةٍ تُحاسَب على تاجر وسيطُه غيرُه. وفحصٌ مكتوبٌ بعد البحث
        يُنسى؛ ونطاقٌ في البحث لا يُنسى.
        """
        ref = (ref or '').strip()
        if not broker or not ref:
            return self.browse()
        return self.sudo().search([
            ('qd_broker_id', '=', broker.id),
            ('qd_broker_ref', '=', ref),
            ('is_qcommerce_client', '=', True),
        ], limit=1)

    def action_qd_view_stores(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Branches of %s') % self.name,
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
    # مَن أوصل الطلب إلينا، لا مَن يملكه: يُختم لحظةَ الإنشاء ولا
    # يُقرأ من بطاقة التاجر بعدها. فالقناةُ تتغيّر - يُلغى التعاقد
    # مع الوسيط - ولو قُرئت من البطاقة لانقلب تاريخُ ما مضى.
    broker_id = fields.Many2one(
        'res.partner', string='Arrived via broker', readonly=True, index=True,
        ondelete='restrict', copy=False)

    store_id = fields.Many2one(
        'quick.delivery.store', string='Registered branch', readonly=True,
        index=True, ondelete='restrict', copy=False,
        help='The branch resolved from store_code at creation time. Empty for '
             'an account with no branches yet, and for goods that were '
             'already with the driver.')

    is_warehouse = fields.Boolean(
        string='Warehouse shipment', readonly=True, copy=False, index=True,
        help='Read from the branch - or from the account card when there is '
             'no branch - at creation, and does not change afterwards: were '
             'it live, the parcels of yesterday would be reclassified the day '
             'the merchant contract changes.')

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
                        _('The pickup point is missing: send store_name with '
                          'its coordinates, or store_code for a registered '
                          'branch.'),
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
                # **الأكواد المسجَّلة تُذكر في الرفض**: وبدونها يقف
                # المُتَّصِل أمام "كود لا نعرفه" ولا يدري ما نعرفه،
                # فيسأل بالبريد ويُنتظر الجواب يوماً. وليس إفشاءً:
                # من يحمل مفتاحاً لهذا الحساب مأذونٌ له به أصلاً.
                known = Store.search(
                    [('client_id', '=', client.id)], limit=10).mapped('code')
                more = ('، ...' if client.qd_store_count > len(known) else '')
                raise StoreError(
                    _('A branch code we do not know for account "%(client)s": '
                      '"%(code)s". Registered with us: %(known)s%(more)s')
                    % {'client': client.name, 'code': code,
                       'known': '، '.join(known) or '(لا فروع)',
                       'more': more},
                    'unknown_store')
        elif vals.get('broker_id') and client.qd_store_count:
            # الشرطُ انتقل من الحساب إلى **القناة**: الوسيط لم يبقَ
            # حساباً. ومَن يُرسل عن غيره لا يقف في المتجر، فبلا كودٍ
            # لا نعرف من أيّ فرعٍ نستلم - وتاجرُ الفرع الواحد لا
            # يُسأل عنه.
            raise StoreError(
                _('The order for "%s" arrived through a broker: the branch '
                  'code (store_code) is required - without it we do not know '
                  'which branch to collect from.')
                % client.name,
                'store_code_required')
        return Store.browse()
