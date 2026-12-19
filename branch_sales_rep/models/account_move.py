# -*- coding: utf-8 -*-
"""المندوب على فاتورة البيع وإشعارها الدائن.

يأتي من أمر البيع إن فُوترت منه، ومن العميل إن أُنشئت الفاتورة مباشرة.
والإشعارُ الدائن يحمله بالنسخ: المرتجعُ يُخصم من مبيعات المندوب نفسه.
"""
from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    branch_rep_id = fields.Many2one(
        'branch.sales.rep', string='Branch representative',
        compute='_compute_branch_rep_id', store=True, readonly=False,
        precompute=True, index=True, tracking=True, check_company=True,
        help='The branch sales representative credited with this invoice.')

    @api.depends('partner_id', 'company_id', 'move_type')
    def _compute_branch_rep_id(self):
        Rep = self.env['branch.sales.rep']
        for move in self:
            if not move.is_sale_document(include_receipts=True):
                move.branch_rep_id = Rep
                continue
            if move.state != 'draft':
                continue
            if not move.partner_id or not move.company_id:
                move.branch_rep_id = Rep
                continue
            partner = move.partner_id.sudo().with_company(move.company_id)
            rep = partner.branch_rep_id \
                or partner.commercial_partner_id.branch_rep_id
            if rep.company_id != move.company_id or not rep.active:
                rep = Rep
            move.branch_rep_id = Rep.browse(rep.id)
