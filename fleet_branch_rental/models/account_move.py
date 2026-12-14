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
    # المدةُ على الفاتورة نفسها، لا على العقد وحده. ومنها يُحسب
    # "مفوتَرٌ حتى" - فإن حُذفت الفاتورة أو أُلغيت رجعت المدةُ قابلةً
    # للفوترة من تلقائها. وكانت المدةُ مكتوبةً على العقد كتابةً
    # مستقلّة، فحذفُ مسودّةٍ يختم شهراً "مفوتَراً" ويُسقط إيرادَه صامتاً.
    fleet_rental_date_from = fields.Date(
        string='أجرةٌ من', readonly=True, copy=False)
    fleet_rental_date_to = fields.Date(
        string='أجرةٌ إلى', readonly=True, copy=False,
        help='آخرُ يومٍ تغطّيه هذه الفاتورة، شاملاً.')
