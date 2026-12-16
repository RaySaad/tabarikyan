# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    courier_kpi_account_ids = fields.One2many(
        'courier.kpi.account', 'employee_id', string='Delivery Platforms',
        groups='courier_kpi.group_kpi_user')
