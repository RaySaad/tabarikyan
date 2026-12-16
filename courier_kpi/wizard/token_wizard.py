# -*- coding: utf-8 -*-
from odoo import fields, models


class CourierKpiTokenWizard(models.TransientModel):
    """يعرض رمز الوكيل مرةً واحدة: المخزَّن بصمته، فلا يُستعاد بعد الإغلاق.

    والسجل المؤقت يُمحى بتنظيف أودو الدوري للنماذج المؤقتة.
    """
    _name = 'courier.kpi.token.wizard'
    _description = 'Agent Token'

    platform_id = fields.Many2one('courier.kpi.platform', readonly=True)
    token = fields.Char(string='Token', readonly=True)
