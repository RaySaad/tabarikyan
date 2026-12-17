# -*- coding: utf-8 -*-
"""المطابقة صارت تبحث عن الإقامة في الاسم أيضاً («الاسم|الإقامة»):
الحسابات التي بقيت بلا ربط تُطابَق من جديد عند الترقية، فلا ينتظر
أحدٌ المزامنة القادمة ولا يضغط زراً."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['courier.kpi.account'].search(
        [('link_state', 'in', ('unlinked', 'review'))])._match_employee()
