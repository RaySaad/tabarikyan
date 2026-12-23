# -*- coding: utf-8 -*-
"""جاهز وكيتا وهنقرستيشن منصاتٌ من «رابح»: تُنشأ المنصات الثلاث واتصال
رابح، وينتظر الاتصالُ اسم المستخدم وكلمة المرور من مدير المؤشرات."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['courier.kpi.rabeh']._ensure_setup()
