# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    # الرابطُ إلى العقد لا العكسَ وحده: المحاسب يفتح الفاتورة فيسأل
    # "أجرةُ أي مركبة ولأي مدة؟"، والعقدُ يسأل "ما الذي فُوتر؟" -
    # والسؤالان يُجابان من حقلٍ واحد.
    fleet_rental_contract_id = fields.Many2one(
        'fleet.rental.contract', string='عقد تأجير المركبة',
        readonly=True, copy=False, index='btree_not_null',
        ondelete='restrict',
    )
