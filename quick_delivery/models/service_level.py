# -*- coding: utf-8 -*-
"""صنف الخدمة: ما نبيعه، وما نرفضه على الباب.

OTO وسيطٌ بين المتاجر وشركات الشحن، فالتسجيل عنده لعدة أصناف
(طعام، فوري، نفس اليوم) تكاملٌ واحد لا عدة تكاملات: المفتاح واحد
والنداءات نفسها، والصنف يصل حقلاً في الطلب.

والفرق الحقيقي بين الأصناف **متى يُسنَد المندوب**، لا شكل النداء:

- الطعام والفوري: يُسنَد الآن، ويحمل المندوب طلباً واحداً.
- نفس اليوم وما بعده: يُجمَّع في خط سير، ويحمل المندوب عشرات الطرود.

والشيفرة اليوم تُنفّذ الأول وحده: الإنشاء يستدعي الإسناد فوراً وبلا
شرط، والمندوب المُسنَد يصير busy، ونطاق المرشَّحين يشترط online -
فالمشغول خارج الأسطول حتى يُغلق طلبه. فشحنة "نفس اليوم" تُسنَد في
التاسعة صباحاً لطرفٍ يُسلَّم مساءً، وتخصم مندوباً من الأسطول يوماً
كاملاً.

وكان ذلك ممكناً اليوم بلا تسجيل شيء: المدة تصل رقماً حرّاً
(sla_minutes) بلا سقف، فـ720 تُقبل كما تُقبل 30.

فهذا الملف حارسٌ لا محرِّك: جدولٌ بما نخدمه، وسقفُ مدةٍ لكل صنف،
ورفضٌ على الباب لما لا نخدمه - برمزٍ يفهمه نظام الشريك فيصلح طرفه
بلا بريد. وإضافة صنفٍ لاحقاً صفٌّ في الجدول لا تعديل شيفرة.

وحدّ الحراسة مقصود: الباب وحده - أي النداءات الآتية من الخارج. أما
غرفة العمليات فتُنشئ ما تراه يدوياً، لأن قراراً بشرياً بعينٍ ترى
ليس كسيلٍ آليّ.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# سقف المدة حين لا يُحَلّ صنف (شريكٌ قديم لا يُرسل الصنف، ولا صنف
# افتراضي على بطاقته). بلا هذا السقف يبقى ثقب الـ720 مفتوحاً لمن لم
# تُضبط بطاقته بعد.
DEFAULT_MAX_SLA_MINUTES = 240
PARAM_MAX_SLA = 'quick_delivery.max_sla_minutes'


class ServiceLevelError(ValidationError):
    """رفضٌ على الباب يحمل رمزاً.

    الوارد من الخارج يحتاج رمزاً ثابتاً لا نصاً عربياً: نظام الشريك
    يُفرّق به بين "صنف لا نعرفه" و"صنف أوقفناه" و"مدة تجاوزت السقف"،
    وكلٌّ منها إصلاحٌ مختلف عنده. والنصّ للبشر، والرمز لبرنامجه.
    """

    def __init__(self, message, code):
        super().__init__(message)
        self.qd_code = code


class QuickDeliveryServiceLevel(models.Model):
    _name = 'quick.delivery.service.level'
    _description = 'Delivery service level'
    _order = 'sequence, name'

    name = fields.Char(string='Service level', required=True, translate=False)
    code = fields.Char(
        string='Code', required=True,
        help='ما يُرسله نظام الوسيط في حقل service_level - اكتبه كما '
             'يكتبونه هم بالحرف.')
    sequence = fields.Integer(string='Order', default=10)
    active = fields.Boolean(
        string='We serve', default=True,
        help='أطفئه لتوقف بيع الصنف: يُرفض على الباب برمز '
             'service_level_unavailable بدل أن يُقبل ثم لا يُنفَّذ.')

    # الصنف لا يوصف بمدته بل بطريقة إسناده: هنا يسكن الفرق الذي يجعل
    # "نفس اليوم" عملاً آخر لا رقماً أكبر.
    dispatch_mode = fields.Selection([
        ('immediate', 'إسناد فوري - مندوب لطلب'),
        ('batched', 'خط سير مُجمَّع - مندوب لعدة طرود'),
    ], string='Assignment method', default='immediate', required=True,
        help='المُجمَّع غير منفَّذ في الشيفرة بعد، فلا يُفعَّل صنفٌ به.')

    max_sla_minutes = fields.Integer(
        string='Maximum allowed time (min)', default=120,
        help='أطول مدة يقبلها الباب لهذا الصنف. ما تجاوزها يُرفض لا '
             'يُقصَّر: لو قُصّر صامتاً لظنّ الوسيط مدةً وظننا أخرى، '
             'ووصلت الشكوى من العميل لا من النظام.')

    order_count = fields.Integer(string='Order count',
                                 compute='_compute_order_count')

    _code_uniq = models.Constraint(
        'unique(code)', 'كود صنف الخدمة مستخدم بالفعل.')

    def _compute_order_count(self):
        counts = dict(self.env['quick.delivery.order'].sudo()._read_group(
            [('service_level_id', 'in', self.ids)],
            groupby=['service_level_id'], aggregates=['__count']))
        for rec in self:
            rec.order_count = counts.get(rec, 0)

    @api.constrains('active', 'dispatch_mode')
    def _check_dispatch_mode_is_implemented(self):
        """الرفض وقت الإعداد لا وقت الطلب.

        لو سُمح بتفعيل صنفٍ مُجمَّع، لانكشف العيب حين يرسل الوسيط أول
        شحنة - أي عند عميلٍ ينتظر. فيُمنع هنا: من يُفعّله يقرأ السبب
        في الحال وهو جالس في الإعدادات.
        """
        for rec in self:
            if rec.active and rec.dispatch_mode != 'immediate':
                raise ValidationError(_('Service class "%s" is assigned in '
                                        'batches, and the code does not run '
                                        'routing yet: a driver carries one '
                                        'order, so the first parcel takes '
                                        'them out of the fleet for a whole '
                                        'day. Leave it unserved until routing '
                                        'is built.') % rec.name)

    @api.constrains('max_sla_minutes')
    def _check_max_sla_minutes(self):
        for rec in self:
            if rec.max_sla_minutes <= 0:
                raise ValidationError(
                    _('The maximum time for service class "%s" must be '
                      'greater than zero.')
                    % rec.name)

    @api.model
    def _qd_by_code(self, code):
        """الصنف بكوده - مؤرشفاً كان أو نشطاً.

        active_test معطَّل عمداً: لولاه لصار الصنف الموقوف "غير
        معروف"، فيُرسل الوسيط كوداً صحيحاً ويُقال له إنه خطأ.
        """
        code = (code or '').strip().upper()
        if not code:
            return self.browse()
        return self.with_context(active_test=False).search(
            [('code', '=ilike', code)], limit=1)


class QuickDeliveryOrderServiceLevel(models.Model):
    _inherit = 'quick.delivery.order'

    service_level_id = fields.Many2one(
        'quick.delivery.service.level', string='Service level',
        index=True, ondelete='restrict',
        help='يصل من نظام الوسيط، أو الصنف الافتراضي على بطاقة التاجر.')

    @api.model
    def _qd_max_sla_minutes(self):
        """السقف العام - لطلبٍ لم يُحَلّ له صنف."""
        raw = self.env['ir.config_parameter'].sudo().get_param(
            PARAM_MAX_SLA, DEFAULT_MAX_SLA_MINUTES)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            _logger.warning('%s ليست رقماً: %r - يُستخدم %s',
                            PARAM_MAX_SLA, raw, DEFAULT_MAX_SLA_MINUTES)
            return DEFAULT_MAX_SLA_MINUTES
        return value if value > 0 else DEFAULT_MAX_SLA_MINUTES

    @api.model
    def _qd_service_vals(self, client, code, sla_minutes):
        """حارس الباب: يُرجع قيم الإنشاء أو يرفض برمز.

        ثلاثة مخارج للرفض، وكلٌّ منها إصلاحٌ مختلف عند الشريك:
        كودٌ لا نعرفه (كتابة خاطئة عنده)، وصنفٌ أوقفناه (قرارٌ عندنا
        يُبلَّغ به)، ومدةٌ تجاوزت السقف (صنفٌ غير الذي صرّح به).
        """
        Level = self.env['quick.delivery.service.level'].sudo()
        level = Level._qd_by_code(code) if code else Level.browse()

        if code and not level:
            served = Level.search([]).mapped('code')
            raise ServiceLevelError(
                _('Unknown service class: %(sent)s. Served: %(served)s.')
                % {'sent': code,
                   'served': ', '.join(served) or 'لا شيء بعد'},
                'unknown_service_level')

        # لا صنف في الحمولة: الافتراضي على بطاقة التاجر. والعثيم وأمثاله
        # لا يُرسلون الصنف أصلاً، فبطاقتهم هي التصريح.
        if not level and client:
            level = client.sudo().qd_service_level_id

        if level and not level.active:
            raise ServiceLevelError(
                _('Service class "%(name)s" (%(code)s) is not served at '
                  'present.')
                % {'name': level.name, 'code': level.code},
                'service_level_unavailable')

        cap = level.max_sla_minutes if level else self._qd_max_sla_minutes()
        if sla_minutes and sla_minutes > cap:
            raise ServiceLevelError(
                _('The requested %(asked)s minutes exceed the cap of %(cap)s '
                  'minutes%(scope)s. A long window is a batched shipment, not '
                  'instant delivery.')
                % {'asked': sla_minutes, 'cap': cap,
                   'scope': (' لصنف "%s"' % level.name) if level else ''},
                'sla_exceeds_service_level')

        return {'service_level_id': level.id}


class QuickDeliveryClientServiceLevel(models.Model):
    _inherit = 'res.partner'

    qd_service_level_id = fields.Many2one(
        'quick.delivery.service.level', string='Default service level',
        help='يُستخدم حين لا يُرسل نظام التاجر الصنف. اتركه فارغاً لمن '
             'يُرسله في كل طلب.')
