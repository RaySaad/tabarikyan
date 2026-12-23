# -*- coding: utf-8 -*-
from . import models
from . import controllers
from . import wizard


def post_init_hook(env):
    """تثبيتٌ جديد (الإنتاج مثلاً) يبدأ بخطة كيمارت جاهزة."""
    env['courier.kpi.pay.plan']._ensure_keemart_plan()
