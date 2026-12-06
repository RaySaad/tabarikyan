# -*- coding: utf-8 -*-
"""ما مع المندوب الآن - وإثباتُه بالمسح لا بالثقة.

"تم الاستلام" كانت ضغطة زرٍّ بلا مُتعلَّق: المندوب يقف عند كاونتر فيه
خمس أكياس لخمسة طلبات، فيضغط ويأخذ ما تناوله. وإن أخذ الخطأ لم يعلم
أحدٌ حتى يُطرق بابٌ ويُقال "هذا ليس طلبي". ولا سجلّ يقول أيّ شحنة
خرجت مع أيّ رجل ومتى.

فالمسح يربط الضغطة بشيءٍ مادّي: الرمز الذي على الكيس يُقرأ، ويُطابَق
على **شحنات هذا المندوب وحدها**، فالشحنة التي ليست له تُرفض في يده لا
عند باب العميل.

وعمداً يقبل حقلٌ واحد نوعين: رقم الشحنة (رقمنا أو رقم التاجر) ورقم
الشريحة. فالمندوب لا يختار "أمسح شحنةً أم شريحة" - يمسح، والخادم
يعرف ما مسح. وحقلٌ واحد يقبل كل شيء أقلُّ خطأً من حقلين يُختار
بينهما في الشمس.

والرفض مفصَّل بثلاثة رموز لأن كلاًّ منها فعلٌ مختلف: رمزٌ لا نعرفه
(كيسٌ من شركة أخرى)، وشحنةٌ ليست في عهدته (أخذ الخطأ - يُعيده)، ورمزٌ
فارغ (الماسح لم يقرأ - يُعيد المسح).
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .sim import normalise_serial

_logger = logging.getLogger(__name__)

# الشحنة "مع المندوب" حين أخذها من الفرع ولم يُغلقها بعد. والمُسندة
# التي لم تُستلم ليست في عهدته: ليست في يده، ويُسحب منها بالمهلة.
CUSTODY_STATE = 'picked_up'
# ما يُقبل مسحُه: المُسندة والتي عند الفرع تُمسح لتُستلم، والمستلمة
# تُمسح للتحقّق قبل الباب.
SCANNABLE_STATES = ('driver_assigned', 'arrived_at_store', 'picked_up')

# '=ilike' يقرأ '_' و'%' محرفَي بدل، ورقمُ التاجر يأتي من نظامه لا من
# عندنا: 'INV_0012' يُطابق 'INVX0012'، و'%' وحده يُطابق كل شيء. فما
# دام الرمزُ يُسلَّم عهدةً - أو يُؤخَذ بمسحة - فالتهريب ليس تجميلاً.
LIKE_WILDCARDS = str.maketrans({'\\': '\\\\', '_': '\\_', '%': '\\%'})


class ScanError(UserError):
    """رفض مسحٍ يحمل رمزاً.

    التطبيق يُفرّق بالرمز لا بالنص: "ليست في عهدتك" تُلوّن الشاشة
    حمراء وتهتزّ، و"رمز غير معروف" تُعيد التركيز على الحقل بلا
    إفزاع - وكلٌّ منهما تصرّفٌ مختلف من الرجل.
    """

    def __init__(self, message, code):
        super().__init__(message)
        self.qd_code = code


class QuickDeliveryOrderCustody(models.Model):
    _inherit = 'quick.delivery.order'

    custody_at = fields.Datetime(
        string='Entered custody', readonly=True, copy=False,
        help='The moment the driver took the parcel from the branch.')
    custody_scan_code = fields.Char(
        string='Scanned code', readonly=True, copy=False,
        help='What the scanner read, character for character. Stored as it '
             'arrived, not normalised: when it differs from our own number, '
             'that difference is itself the answer - the merchant label '
             'carries their number, not ours.')
    in_driver_custody = fields.Boolean(
        string='In driver custody', compute='_compute_in_driver_custody',
        store=True, index=True)

    @api.depends('state', 'driver_id')
    def _compute_in_driver_custody(self):
        for rec in self:
            rec.in_driver_custody = bool(
                rec.driver_id) and rec.state == CUSTODY_STATE

    def write(self, vals):
        """ختم العهدة على كل طريق لا على طريق المسح وحده.

        غرفة العمليات تُعلّم الاستلام يدوياً أحياناً (ماسحٌ معطَّل،
        أو مندوب بلا جوال)، فلو خُتم في نداء المسح وحده لظهرت شحنات
        في العهدة بلا وقت دخول - ولا يُعرف أيّ الطريقين سلكت.
        """
        result = super().write(vals)
        if vals.get('state') == CUSTODY_STATE:
            fresh = self.filtered(lambda order: not order.custody_at)
            if fresh:
                # super على المجموعة لا على كل سجل: نداءٌ واحد، ولا
                # يُعاد الدخول إلى هذا التجاوز.
                super(QuickDeliveryOrderCustody, fresh).write(
                    {'custody_at': fields.Datetime.now()})
        return result

    @api.model
    def _qd_code_domain(self, code):
        """نطاقُ مطابقةِ رمزٍ على رقمنا أو رقم التاجر.

        ورقمُ التاجر مقبولٌ عمداً: الملصق الذي على الكرتون يحمل رقمه
        هو. والمطابقة غيرُ حسّاسةٍ للحالة لأن ملصقه قد يُطبع بحالةٍ
        غير التي أرسلها - ومحرفا البدل يُهرَّبان قبلها.
        """
        safe = (code or '').strip().upper().translate(LIKE_WILDCARDS)
        return ['|', ('name', '=ilike', safe),
                ('merchant_order_id', '=ilike', safe)]

    @api.model
    def _qd_scan_held(self, driver, code):
        """شحنةٌ في يد هذا المندوب بهذا الرمز، أو سجلٌّ فارغ.

        منفصلةٌ عن _qd_scan لأن حمولةَ العدّ تحتاج هذا السؤال وحده:
        "أهذا طرفٌ مُسجَّل معي؟" - فإن كان أُجيب عنه، وإلا كان أخذاً
        بالعدد. وبلا الفصل كان الجوابُ يأتي برفضٍ ("غير معروف")
        يسبق الأخذ.
        """
        upper = (code or '').strip().upper()
        if not upper:
            return self.browse()
        return self.sudo().search([
            ('driver_id', '=', driver.id),
            ('state', 'in', SCANNABLE_STATES),
        ] + self._qd_code_domain(upper), limit=1)

    @api.model
    def _qd_scan(self, driver, code):
        """ما يعنيه هذا الرمز لهذا المندوب - أو رفضٌ برمزه.

        الترتيب مقصود: الشحنة أولاً ثم الشريحة. فالشحنة هي ما يُمسح في
        الفرع عشرات المرات يومياً، والشريحة تُمسح للتحقّق - والأكثر
        تكراراً يُفحص أولاً.

        ثم - وقبل الرفض - الطرفُ **المتاح للأخذ**: مندوبٌ واقفٌ في
        مستودع تاجرٍ ليس له فيه أمينُ مستودعٍ يمسح باسمه. فلولا هذا
        الفرعُ لردّ عليه الخادم عشرين مرة "ليست في عهدتك" وهي في
        يده.
        """
        raw = (code or '').strip()
        if not raw:
            raise ScanError(_('No code was read - scan again.'), 'empty_code')
        upper = raw.upper()
        code_domain = self._qd_code_domain(upper)

        order = self._qd_scan_held(driver, upper)
        if order:
            return {'kind': 'order', 'record': order}

        Sim = self.env['quick.delivery.sim'].sudo()
        serial = normalise_serial(raw)
        sim = Sim.search([('driver_id', '=', driver.id),
                          ('state', '=', 'with_driver'),
                          ('serial', '=', serial)], limit=1)
        if sim:
            return {'kind': 'sim', 'record': sim}

        # لم يُنفَّذ الأخذ هنا: هذا بحثٌ محض، والأخذ يحتاج موقعاً
        # وسقفاً - ويجريه المتحكّم بـ_qd_claim كما يُجري تغييرَ
        # الحالة. فالبحثُ لا يُغيّر، والمُغيّر لا يَبحث.
        claimable = self._qd_claimable(upper)
        if claimable:
            return {'kind': 'claim', 'record': claimable}

        # الفرق بين "ليست لك" و"لا نعرفه" هو الفرق بين كيسٍ أخذه خطأً
        # من كاونتر الفرع وكيسٍ لشركة أخرى. والأول يُعاد إلى الرفّ،
        # والثاني لا شأن له بنا - ورسالةٌ واحدة لهما تُربك الرجل.
        known = self.sudo().search_count(
            code_domain) or Sim.search_count([('serial', '=', serial)])
        if known:
            _logger.info('مسحٌ لشحنة ليست في عهدة %s (id=%s): %s',
                         driver.name, driver.id, raw)
            raise ScanError(
                _('This parcel is not in your custody - return it to the '
                  'branch and scan your own parcel.'), 'not_your_shipment')
        # يُسجَّل، وهو أحقُّ بالسجل من أخيه: "ليست في عهدتك" جوابُها
        # في حالة الطرف - تُقرأ من الشاشة. أما هذا فجوابُه في **النصّ
        # نفسه**: ملصقُ التاجر يحمل رقمه الداخلي لا ما أرسله، أو
        # الماسح يُلحق بادئة GS1 أو يقتطع أصفاراً بادئة. وبلا سجلٍّ
        # لا يُعرف ذلك إلا بأن يُقرأ الرمزُ من جوال المندوب بالهاتف -
        # مرةً مرة، فلا يُرى النمط أبداً.
        _logger.warning(
            'رمز لا يُطابق شيئاً - مسحه %s (id=%s): %r. ليس في جدول '
            'الطلبات (لا رقمنا ولا رقم التاجر) ولا شريحةً.',
            driver.name, driver.id, raw)
        raise ScanError(_('Unknown code: %s') % raw, 'unknown_code')

    @api.model
    def _qd_scan_payload(self, kind, record, took):
        """ما يراه المندوب على الشاشة بعد المسح."""
        if kind == 'sim':
            return {
                'kind': 'sim',
                'serial': record.serial,
                'operator': record.operator_id.name or '',
                'message': _('A %(operator)s SIM is in your custody.')
                % {'operator': record.operator_id.name or ''},
            }
        # ثلاث رسائل لا رسالتان: "في عهدتك" قبل الاستلام كذبٌ صغير
        # يُطمئن المندوب على ما لم يأخذه بعد، فيمضي وقد تركه على
        # الكاونتر.
        if took:
            message = _('Parcel %s picked up.') % record.name
        elif record.state == CUSTODY_STATE:
            message = _('Parcel %s is in your custody.') % record.name
        else:
            message = _('This is your parcel (%s) - not picked up yet. Tap '
                        '"Arrived at branch" then scan.') % record.name
        return {
            'kind': 'order',
            'tracking_number': record.name,
            'took': took,
            'state': record.state,
            'message': message,
        }


class QuickDeliveryDriverCustody(models.Model):
    _inherit = 'quick.delivery.driver'

    custody_order_ids = fields.One2many(
        'quick.delivery.order', 'driver_id', string='Shipments in his custody',
        domain=[('state', '=', CUSTODY_STATE)])
    custody_order_count = fields.Integer(
        string='Shipments in custody', compute='_compute_custody_order_count',
        compute_sudo=True)

    def _compute_custody_order_count(self):
        """استعلامٌ واحد للقائمة كلها - القائمة تُفتح بكل المندوبين."""
        counts = {driver.id: count for driver, count
                  in self.env['quick.delivery.order'].sudo()._read_group(
                      [('driver_id', 'in', self.ids),
                       ('state', '=', CUSTODY_STATE)],
                      groupby=['driver_id'], aggregates=['__count'])}
        for rec in self:
            rec.custody_order_count = counts.get(rec.id, 0)

    def action_qd_view_custody(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Custody of %s') % self.name,
            'res_model': 'quick.delivery.order',
            'view_mode': 'list,form',
            'domain': [('driver_id', '=', self.id),
                       ('state', '=', CUSTODY_STATE)],
        }
