# -*- coding: utf-8 -*-
from . import models
from . import controllers
from . import wizard


def post_init_hook(env):
    """تثبيتٌ جديد (الإنتاج مثلاً) يبدأ بخطة كيمارت جاهزة، وبمنصات رابح
    الثلاث واتصالها ينتظر اسم المستخدم وكلمة المرور."""
    env['courier.kpi.pay.plan']._ensure_keemart_plan()
    env['courier.kpi.rabeh']._ensure_setup()
