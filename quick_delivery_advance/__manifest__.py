# -*- coding: utf-8 -*-
{
    # الاسم كان يقول 'التوصيل الفوري'، وقد صار اسمُ الوحدة الأمّ
    # 'التوصيل' - ولا شيءَ فوريّاً في سلفة. وكشفُ الحساب كان هنا
    # فأُزيل: الرصيد المحاسبي موضعُه كشفُ الموظف في السداد البنكي.
    'name': 'التوصيل: طلب سلفة المندوب',
    'version': '19.0.1.2.0',
    'author': 'Tabarikyan',
    'category': 'Operations/Logistics',
    'summary': 'المندوب يرفع طلب سلفة من تطبيقه ويتابع حالته',
    # جسر ثالث منفصل: التوصيل الفوري لا يعرف السداد البنكي ولا يجوز أن
    # يعرفه - وإلا صار تثبيت التوصيل يستلزم نظام السداد كاملاً.
    'depends': ['quick_delivery_hr_fleet', 'bank_settlement'],
    'data': [
        'views/driver_account_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
