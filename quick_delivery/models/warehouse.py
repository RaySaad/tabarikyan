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

_logger = logging.getLogger(__name__)


class ResPartnerFulfilment(models.Model):
    _inherit = 'res.partner'

    qd_fulfilment = fields.Selection([
        ('dispatch', 'إسناد فوري من الفرع'),
        ('warehouse', 'من المستودع بحمولة'),
    ], string='طريقة التنفيذ', default='dispatch', required=True,
        help='طريقة التنفيذ صفةُ التعاقد لا صفةُ كل شحنة: تاجرٌ تصل '
             'بضاعته مستودعَنا لا تُسنَد شحناته لأقرب مندوب - تنتظر '
             'حمولة. وسوبرماركت نخدم فروعه يُسنَد فوراً.')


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

    is_warehouse = fields.Boolean(
        string='شحنة مستودع', readonly=True, copy=False, index=True,
        help='تُقرأ من بطاقة التاجر عند الإنشاء ولا تتغيّر بعدها: لو '
             'كانت مرتبطةً بالبطاقة حيّاً لانقلب تصنيف شحنات الأمس '
             'يوم يُغيَّر تعاقد التاجر.')
    load_line_ids = fields.One2many('quick.delivery.load.line', 'order_id',
                                    string='سطور الحمولة')

    @api.model_create_multi
    def create(self, vals_list):
        # قبل super لا بعده: الإسناد التلقائي يجري داخل create
        # الأساسي، فكتابة العلَم بعده تأتي وقد أُسندت الشحنة.
        Partner = self.env['res.partner'].sudo()
        for vals in vals_list:
            if 'is_warehouse' not in vals and vals.get('client_id'):
                vals['is_warehouse'] = Partner.browse(
                    vals['client_id']).qd_fulfilment == 'warehouse'
        return super().create(vals_list)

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

    @api.depends('line_ids.result')
    def _compute_counts(self):
        for rec in self:
            results = rec.line_ids.mapped('result')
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
        return self.env['quick.delivery.order'].sudo().search([
            '|', ('name', '=ilike', upper),
            ('merchant_order_id', '=ilike', upper),
        ], limit=1), upper

    def action_scan_out(self, code):
        """تحميل طرفٍ على المندوب. المسحة هي الإسناد."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_('الحمولة %s ليست في التحميل.') % self.name)
        order, upper = self._qd_find_parcel(code)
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
        return {
            'type': 'ir.actions.act_window',
            'name': _('مسح طرود') if self.state == 'draft'
            else _('جرد الراجع'),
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
