# -*- coding: utf-8 -*-
"""سجلّ حالات الشحنة: متى دخلت كلَّ حالة.

الطلب يحفظ أوقاتاً متفرّقة (الإسناد، القبول، التسليم) ولا يحفظ وقت
الوصول إلى الفرع ولا وقت الاستلام. والتاجر يسأل "أين كان طلبي ومتى" -
فيُكتب هنا سطرٌ عند كل انتقال، ويُعرض في لوحته كما هو.
"""
from odoo import api, fields, models


class QuickDeliveryOrderEvent(models.Model):
    _name = 'quick.delivery.order.event'
    _description = 'سجل حالات الشحنة'
    # بترتيب الكتابة لا بالوقت: انتقالان في ثانيةٍ واحدة يتساوى وقتاهما،
    # ووقتُ الإنشاء يحمل كسور الثانية فيسبق ما بعده أو يتأخّر عنه.
    _order = 'id asc'

    order_id = fields.Many2one('quick.delivery.order', string='الشحنة',
                               required=True, ondelete='cascade', index=True)
    # نصٌّ لا اختيار: الحالات تُعرَّف في quick_delivery، ولو أُضيفت حالةٌ
    # هناك لما احتاج هذا السجلّ ترقيةً ليقبلها.
    state = fields.Char(string='رمز الحالة', required=True)
    at = fields.Datetime(string='الوقت', required=True,
                         default=fields.Datetime.now)
    state_label = fields.Char(string='الحالة', compute='_compute_state_label')

    def _compute_state_label(self):
        selection = dict(self.env['quick.delivery.order']
                         ._fields['state']._description_selection(self.env))
        for rec in self:
            rec.state_label = selection.get(rec.state, rec.state)


class QuickDeliveryOrder(models.Model):
    _inherit = 'quick.delivery.order'

    qd_event_ids = fields.One2many('quick.delivery.order.event', 'order_id',
                                   string='سجل الحالات', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        # الإسنادُ قد يقع داخل create نفسه فيكتب سطره من write قبل أن
        # نصل هنا - فلا يُكرَّر لمن له سطر.
        orders._qd_log_first_state()
        return orders

    def write(self, vals):
        if 'state' not in vals:
            return super().write(vals)
        before = {rec.id: rec.state for rec in self}
        result = super().write(vals)
        changed = self.filtered(lambda rec: before.get(rec.id) != rec.state)
        if changed:
            changed._qd_log_transition(before)
        return result

    def _qd_logged_ids(self):
        if not self:
            return set()
        groups = self.env['quick.delivery.order.event'].sudo()._read_group(
            [('order_id', 'in', self.ids)], groupby=['order_id'])
        return {order.id for (order,) in groups}

    def _qd_log_first_state(self):
        logged = self._qd_logged_ids()
        rows = [{'order_id': rec.id, 'state': rec.state,
                 'at': rec.create_date or fields.Datetime.now()}
                for rec in self if rec.id not in logged]
        if rows:
            self.env['quick.delivery.order.event'].sudo().create(rows)

    def _qd_log_transition(self, before):
        logged = self._qd_logged_ids()
        now = fields.Datetime.now()
        rows = []
        for rec in self:
            if rec.id not in logged and before.get(rec.id):
                # أول انتقالٍ لطلبٍ بلا سجلّ: حالته السابقة تبدأ من إنشائه،
                # فلا يبدأ تاريخه من منتصفه.
                rows.append({'order_id': rec.id, 'state': before[rec.id],
                             'at': min(rec.create_date or now, now)})
            rows.append({'order_id': rec.id, 'state': rec.state, 'at': now})
        self.env['quick.delivery.order.event'].sudo().create(rows)
