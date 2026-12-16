# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase

# صفٌّ كما ترده بوابة Keeta من staff/list/query (المفاتيح مؤكَّدة في
# 2026-12-16، والقيم مختلَقة).
KEETA_STAFF = {
    'staffId': 49377, 'riderId': 421155, 'mis': 'km_MARWANHASAN',
    'name': 'MARWAN', 'mobile': '966_57*****90', 'postName': 'Rider',
    'dutyStatus': 1, 'identityId': '26******06',
    'entryTime': 1797439412948, 'resignTime': 0, 'cityName': 'Riyadh',
    'bindSiteList': [{'siteId': 23, 'siteName': 'Riyadh002-Ghirnatah'}],
    'firstName': 'MARWAN', 'secondName': 'HASAN',
}


class KpiCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keeta = cls.env.ref('courier_kpi.platform_keeta')
        cls.Employee = cls.env['hr.employee']
        cls.Batch = cls.env['courier.kpi.batch']

    @classmethod
    def _employee(cls, name, iqama, mobile=False):
        return cls.Employee.create({
            'name': name, 'identification_id': iqama,
            'mobile_phone': mobile,
        })

    def _staff(self, rows):
        return self.Batch._receive(self.keeta, 'staff', rows, 'file')

    def _daily(self, rows, day=None):
        return self.Batch._receive(self.keeta, 'daily', rows, 'file',
                                   day=day)
