# -*- coding: utf-8 -*-
"""خطة كيمارت اختفت من Staging: تُعاد كما أرسلها التشغيل، أو تُفعَّل إن
كانت مؤرشفة، ثم تُعاد الفترات المفتوحة."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['courier.kpi.pay.plan']._ensure_keemart_plan()
    env['courier.kpi.period'].search(
        [('state', '=', 'open')]).action_compute()
