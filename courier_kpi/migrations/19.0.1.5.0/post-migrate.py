# -*- coding: utf-8 -*-
"""الترقية تُصلح ما فات بلا انتظار:

- المطابقة صارت تبحث في كل الشركات: تُعاد للحسابات التي بلا ربط.
- أوقات الحضور بالإنجليزية («17 Dec 2026 at 13:10:29») صارت تُقرأ: تُعاد
  معالجة دفعات الحضور في آخر أسبوع على خامها المحفوظ، فتمتلئ الأوقات.
"""
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['courier.kpi.account'].search(
        [('link_state', 'in', ('unlinked', 'review'))])._match_employee()
    since = fields.Datetime.now() - timedelta(days=7)
    batches = env['courier.kpi.batch'].search(
        [('kind', '=', 'daily'), ('create_date', '>=', since)],
        order='id')
    for batch in batches:
        batch._process()
