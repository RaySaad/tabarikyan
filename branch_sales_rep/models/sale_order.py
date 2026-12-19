# -*- coding: utf-8 -*-
"""المندوب على أمر البيع، ومنه إلى الفاتورة.

حقلُ البائع الأصلي (user_id) يبقى كما هو - للمنسّق أو فارغاً - فلا
يتعارض شيءٌ في أودو مع المندوب. والمندوب يُعبّأ من العميل في المسودّة،
ويُعدَّل يدوياً، ويُقفَل مع التأكيد كبقية الأمر.
"""
from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    branch_rep_id = fields.Many2one(
        'branch.sales.rep', string='Branch representative',
        compute='_compute_branch_rep_id', store=True, readonly=False,
        precompute=True, index=True, tracking=True, check_company=True,
        help='The branch sales representative credited with this order. '
             'Filled from the customer and carried to the invoice.')
    rep_app_submitted = fields.Boolean(
        string='Submitted from the representative app', readonly=True,
        copy=False, index=True)
    rep_app_ref = fields.Char(string='App reference', readonly=True,
                              copy=False)
    partner_rep_app_pending = fields.Boolean(
        related='partner_id.commercial_partner_id.rep_app_pending_review',
        string='Customer awaiting review')

    _rep_app_ref_uniq = models.UniqueIndex(
        '(branch_rep_id, rep_app_ref) WHERE rep_app_ref IS NOT NULL',
        'This order was already submitted from the representative app.',
    )

    @api.depends('partner_id', 'company_id')
    def _compute_branch_rep_id(self):
        for order in self:
            if order.state not in ('draft', 'sent'):
                continue
            order.branch_rep_id = order._branch_rep_from_partner()

    def _branch_rep_from_partner(self):
        self.ensure_one()
        if not self.partner_id or not self.company_id:
            return self.env['branch.sales.rep']
        partner = self.partner_id.sudo().with_company(self.company_id)
        rep = partner.branch_rep_id \
            or partner.commercial_partner_id.branch_rep_id
        if rep.company_id != self.company_id or not rep.active:
            return self.env['branch.sales.rep']
        return self.env['branch.sales.rep'].browse(rep.id)

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        vals['branch_rep_id'] = self.branch_rep_id.id
        return vals

    def _get_invoice_grouping_keys(self):
        # أمران لعميلٍ واحد بمندوبَين يُفوتَران معاً فاتورةً واحدة في
        # أودو - فتذهب مبيعاتُ أحدهما للآخر. المندوبُ مفتاحُ تجميعٍ هنا.
        return super()._get_invoice_grouping_keys() + ['branch_rep_id']
