# -*- coding: utf-8 -*-
"""المفتاح الذي يحصر الميزة في الفرع.

لا اسمَ فرعٍ مكتوبٌ في الكود: الشركةُ التي يُفعَّل لها هذا المفتاح هي
وحدها التي يُنشأ فيها مندوب، ويدخل منها التطبيق. وفرعٌ ثانٍ لاحقاً
يُفعَّل بالإعداد لا بإصدارٍ جديد.
"""
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    sales_rep_enabled = fields.Boolean(
        string='Branch sales representatives',
        help='Allow sales representatives in this company. Only employees of '
             'a company with this option can be set up as representatives '
             'and sign in to the representative app.')
