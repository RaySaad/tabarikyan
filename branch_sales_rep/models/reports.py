# -*- coding: utf-8 -*-
"""المندوب في تحليل المبيعات وتحليل الفواتير - ليُجمَّع به في Pivot."""
from odoo import fields, models
from odoo.tools import SQL


class SaleReport(models.Model):
    _inherit = 'sale.report'

    branch_rep_id = fields.Many2one('branch.sales.rep',
                                    string='Branch representative',
                                    readonly=True)

    def _select_additional_fields(self):
        res = super()._select_additional_fields()
        res['branch_rep_id'] = 's.branch_rep_id'
        return res

    def _group_by_sale(self):
        return super()._group_by_sale() + ',\n            s.branch_rep_id'


class AccountInvoiceReport(models.Model):
    _inherit = 'account.invoice.report'

    _depends = {'account.move': ['branch_rep_id']}

    branch_rep_id = fields.Many2one('branch.sales.rep',
                                    string='Branch representative',
                                    readonly=True)

    def _select(self) -> SQL:
        return SQL('%s,\n                move.branch_rep_id AS branch_rep_id',
                   super()._select())
