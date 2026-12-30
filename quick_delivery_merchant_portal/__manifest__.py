# -*- coding: utf-8 -*-
{
    'name': 'التوصيل: لوحة التاجر',
    'version': '19.0.1.1.1',
    'author': 'Tabarikyan',
    'category': 'Operations/Logistics',
    'summary': 'لوحةٌ يتابع منها التاجر شحناته وأرقامه ومبالغ التحصيل - بمستخدم بوابةٍ مجاني',
    # موديول جسرٍ منفصل: quick_delivery يبقى قابلاً للتثبيت بلا البوابة،
    # ومن لا يفتح لتجّاره لوحةً لا يُفرض عليه تطبيقٌ زائد.
    'depends': ['quick_delivery', 'portal'],
    'data': [
        'security/ir.model.access.csv',
        'views/partner_views.xml',
        'views/order_views.xml',
        'views/merchant_templates.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
