# -*- coding: utf-8 -*-
"""«كل المدن» في حقل المدينة صارت تعني كل المدن: تُعاد الفترات المفتوحة
فترتبط المستحقات بخططها دون انتظار حساب الليلة."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['courier.kpi.period'].search(
        [('state', '=', 'open')]).action_compute()
