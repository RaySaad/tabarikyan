# -*- coding: utf-8 -*-
"""شرائح الاتصالات: عهدةٌ سلعية مع المندوب.

النظام كان يعرف **عهدة النقد** (cod_custody_balance) ولا يعرف أن مع
المندوب خمسين شريحة. والفكرة واحدة: شيءٌ يأخذه من الشركة، ويخرج من
عهدته بالتسليم أو بالإرجاع، وما نقص بعدهما فرقٌ له قيمة.

وعمداً بلا سندات مناولة ولا دورة اعتماد: صرفٌ من شاشة واحدة، ورقمٌ
يُدخله المندوب عند التسليم، وزرّا إرجاع وفقدان. وما يحتاج دورةً
محاسبية يذهب إلى السداد البنكي حيث آلية الخصم قائمة.
"""
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# الرقم التسلسلي يُطبَّع عند الدخول: المندوب يقرؤه من البطاقة وقد
# يكتبه بفواصل أو مسافات، والماسح يُضيف أحياناً محرفاً. ولو تُرك
# للمقارنة لحظة التسليم لفشل الإغلاق ولم يفهم أحدٌ لماذا.
_SERIAL_NOISE = re.compile(r'[^0-9A-Za-z]')


def normalise_serial(value):
    return _SERIAL_NOISE.sub('', str(value or '')).upper()


class QuickDeliverySimOperator(models.Model):
    _name = 'quick.delivery.sim.operator'
    _description = 'Telecom operator'
    _order = 'name'

    name = fields.Char(string='Operator', required=True)
    code = fields.Char(string='Code', required=True,
                       help='Sent by the customer system in the order - such '
                            'as STC.')
    active = fields.Boolean(string='Active', default=True)

    _code_uniq = models.Constraint(
        'unique(code)', 'This operator code is already in use.')

    @api.model
    def _qd_by_code(self, code):
        code = (code or '').strip().upper()
        if not code:
            return self.browse()
        return self.with_context(active_test=False).search(
            [('code', '=ilike', code)], limit=1)


class QuickDeliverySim(models.Model):
    _name = 'quick.delivery.sim'
    _description = 'Telecom SIM'
    _order = 'id desc'
    _rec_name = 'serial'

    serial = fields.Char(string='Serial number (ICCID)', required=True,
                         index=True, copy=False)
    operator_id = fields.Many2one('quick.delivery.sim.operator',
                                  string='Operator', required=True,
                                  index=True, ondelete='restrict')
    state = fields.Selection([
        ('in_stock', 'In stock'),
        ('with_driver', 'In driver custody'),
        ('delivered', 'Delivered'),
        ('returned', 'Returned to stock'),
        ('lost', 'Lost'),
    ], string='Status', default='in_stock', required=True, index=True)
    driver_id = fields.Many2one('quick.delivery.driver', string='Driver',
                                index=True, ondelete='restrict', copy=False,
                                domain=[('driver_kind', '!=', 'platform')])
    order_id = fields.Many2one('quick.delivery.order', string='Order',
                               readonly=True, copy=False, ondelete='restrict')
    customer_name = fields.Char(string='Delivered to',
                                related='order_id.customer_name', store=True)
    issued_at = fields.Datetime(string='Issue date', readonly=True,
                                copy=False)
    delivered_at = fields.Datetime(string='Delivery date', readonly=True,
                                   copy=False)
    note = fields.Char(string='Note')

    # القيد في قاعدة البيانات لا في بايثون: استيرادان متزامنان لنفس
    # الملف يمرّان كلاهما من فحصٍ في الكود فتُسجَّل الشريحة مرتين.
    _serial_uniq = models.Constraint(
        'unique(serial)', 'This serial number is already registered.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('serial'):
                vals['serial'] = normalise_serial(vals['serial'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('serial'):
            vals['serial'] = normalise_serial(vals['serial'])
        return super().write(vals)

    @api.constrains('serial')
    def _check_serial(self):
        for rec in self:
            if len(rec.serial or '') < 8:
                raise ValidationError(_('Serial number too short (%s) - it '
                                        'looks incomplete.') % rec.serial)

    # ------------------------------------------------------------------
    def _qd_issue_to(self, driver):
        """صرف الشريحة لمندوب - من المخزن أو ممن أُرجعت منه."""
        if driver.driver_kind == 'platform':
            raise UserError(_('%s is a delivery-platform courier - SIM cards '
                              'are issued to company drivers only.')
                            % driver.name)
        for rec in self:
            if rec.state in ('delivered', 'lost'):
                raise UserError(_('SIM %(serial)s is in state "%(state)s" - '
                                  'it cannot be issued.'
                ) % {'serial': rec.serial,
                     'state': dict(rec._fields['state'].selection)[rec.state]})
        self.write({'driver_id': driver.id, 'state': 'with_driver',
                    'issued_at': fields.Datetime.now()})
        return True

    def action_return_to_stock(self):
        """آخر الوردية: ما لم يُسلَّم يعود. وهو ما يُقفل الفرق."""
        for rec in self:
            if rec.state != 'with_driver':
                raise UserError(_('SIM %s is not in anyone\'s '
                                  'custody.') % rec.serial)
        self.write({'state': 'returned', 'driver_id': False,
                    'issued_at': False})
        return True

    def action_mark_lost(self):
        """تُترك في عهدته عمداً: السؤال "عند من ضاعت" هو كل الفائدة."""
        for rec in self:
            if rec.state == 'delivered':
                raise UserError(_('SIM %s was handed to a customer - it '
                                  'cannot be marked lost.')
                    % rec.serial)
        self.write({'state': 'lost'})
        return True


class QuickDeliveryDriverSim(models.Model):
    _inherit = 'quick.delivery.driver'

    sim_ids = fields.One2many('quick.delivery.sim', 'driver_id',
                              string='SIMs in his custody',
                              domain=[('state', '=', 'with_driver')])
    sim_count = fields.Integer(string='SIMs in custody',
                               compute='_compute_sim_count', compute_sudo=True)

    def _compute_sim_count(self):
        """استعلامٌ واحد للقائمة كلها لا واحدٌ لكل مندوب."""
        counts = {driver.id: count for driver, count
                  in self.env['quick.delivery.sim'].sudo()._read_group(
                      [('driver_id', 'in', self.ids),
                       ('state', '=', 'with_driver')],
                      groupby=['driver_id'], aggregates=['__count'])}
        for rec in self:
            rec.sim_count = counts.get(rec.id, 0)


class QuickDeliveryOrderSim(models.Model):
    _inherit = 'quick.delivery.order'

    sim_operator_id = fields.Many2one('quick.delivery.sim.operator',
                                      string='SIM operator', index=True,
                                      ondelete='restrict')
    sim_id = fields.Many2one('quick.delivery.sim', string='SIM handed over',
                             readonly=True, copy=False)
    # مطلبٌ نظامي لا تحسيني: الشريحة تُربط بهوية مستلمها. والتحقق
    # الحيوي ليس عندنا ولا ندّعيه - هذا تسجيلٌ يُراجَع عند أي نزاع.
    recipient_id_number = fields.Char(string='Recipient ID', copy=False)

    @api.constrains('origin_type', 'sim_operator_id')
    def _check_sim_operator(self):
        for rec in self:
            if rec.origin_type == 'driver_stock' and not rec.sim_operator_id:
                raise ValidationError(_('An order from driver custody with no '
                                        'operator set - so we do not know '
                                        'which driver carries what is to be '
                                        'handed over.'))

    # ------------------------------------------------------- الإسناد
    def _qd_driver_domain(self, refused):
        domain = super()._qd_driver_domain(refused)
        if self.origin_type != 'driver_stock':
            return domain
        # أقربُ مندوبٍ لا يحمل شريحة ليس مرشّحاً: إسنادُه إليه يعني
        # ردّه بعد دقيقة، ثم يدور الطلب على الجميع بلا جدوى.
        holders = self.env['quick.delivery.sim'].sudo().search(
            [('state', '=', 'with_driver'),
             ('operator_id', '=', self.sim_operator_id.id)]).driver_id
        return domain + [('id', 'in', holders.ids)]

    def _qd_explain_no_driver(self, Driver, radius, ranked=None,
                              refused=None):
        """"لا مندوب متاح" و"لا أحد يحمل شريحة STC" قراران مختلفان."""
        if self.origin_type == 'driver_stock' and self.sim_operator_id:
            holders = self.env['quick.delivery.sim'].sudo().search_count(
                [('state', '=', 'with_driver'),
                 ('operator_id', '=', self.sim_operator_id.id)])
            if not holders:
                self.sudo().dispatch_note = _(
                    'No driver holds a %s SIM - issue SIMs first.'
                ) % self.sim_operator_id.name
                return False
        return super()._qd_explain_no_driver(Driver, radius, ranked, refused)

    # ------------------------------------------------------- التسليم
    def _qd_consume_sim(self, serial):
        """يُخرج الشريحة من عهدة المندوب ويربطها بالعميل.

        هذا هو الجواب الوحيد - بعد شهر - على "أي شريحةٍ بيد من".
        """
        self.ensure_one()
        serial = normalise_serial(serial)
        if not serial:
            raise UserError(_('Enter the SIM serial number before closing the '
                              'delivery.'))
        sim = self.env['quick.delivery.sim'].sudo().search(
            [('serial', '=', serial)], limit=1)
        if not sim:
            raise UserError(_('There is no SIM with number %s - check that '
                              'the number was read correctly.') % serial)
        if sim.state != 'with_driver' or sim.driver_id != self.driver_id:
            raise UserError(_('SIM %s is not in your custody - check with the '
                              'ops room.') % serial)
        if self.sim_operator_id and sim.operator_id != self.sim_operator_id:
            raise UserError(_('The SIM is %(have)s and the order is for '
                              '%(want)s.'
            ) % {'have': sim.operator_id.name,
                 'want': self.sim_operator_id.name})
        sim.write({'state': 'delivered', 'order_id': self.id,
                   'delivered_at': fields.Datetime.now()})
        self.sudo().sim_id = sim.id
        return sim

    def action_mark_delivered(self, otp_code=None, photo_base64=None,
                              sim_serial=None, recipient_id=None):
        self.ensure_one()
        if self.origin_type == 'driver_stock':
            # قبل الإغلاق لا بعده: رقمٌ خاطئ يجب أن يمنع التسليم، لا
            # أن يُغلق الطلب ثم تظهر رسالة خطأ.
            self._qd_consume_sim(sim_serial)
            recipient = str(recipient_id or '').strip()
            if recipient:
                self.sudo().recipient_id_number = recipient
        return super().action_mark_delivered(otp_code=otp_code,
                                             photo_base64=photo_base64)
