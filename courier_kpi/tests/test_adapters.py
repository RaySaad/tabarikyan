# -*- coding: utf-8 -*-
import datetime as dt

from odoo.tests import TransactionCase, tagged

from odoo.addons.courier_kpi.models import adapters
from odoo.addons.courier_kpi.models.account import (
    mask_like, mobile_matches)

from .common import KEETA_STAFF


@tagged('post_install', '-at_install')
class TestAdapters(TransactionCase):

    def test_keeta_staff_row_is_read(self):
        vals = adapters.staff_values(KEETA_STAFF)
        self.assertEqual(vals['external_ref'], '421155',
                         'رقم المندوب هو riderId لا staffId')
        self.assertEqual(vals['staff_code'], '49377')
        self.assertEqual(vals['identity_masked'], '26******06')
        self.assertEqual(vals['platform_state'], 'active')
        self.assertEqual(vals['store'], 'Riyadh002-Ghirnatah')
        self.assertFalse(vals['left_on'], 'resignTime صفر يعني لم يغادر')
        # 1797439412948 ملّي = 2026-12-16 19:43 بتوقيت الرياض
        self.assertEqual(vals['joined_on'], dt.date(2026, 12, 16))

    def test_exported_file_headers_read_like_json_keys(self):
        """عنوان العمود في ملف Excel ومفتاح JSON يُطبَّعان إلى شيءٍ واحد."""
        vals = adapters.staff_values({
            'courier ID': 421155.0, 'Name': 'MARWAN',
            'MIS account': 'km_MARWANHASAN', 'Mobile number': '966_57*****90',
            'Employment status': 'Employed',
            'Registration time': '16 Dec 2026 at 19:43:32',
        })
        self.assertEqual(vals['external_ref'], '421155')
        self.assertEqual(vals['login'], 'km_MARWANHASAN')
        self.assertEqual(vals['joined_on'], dt.date(2026, 12, 16))
        ref, name, day, daily = adapters.daily_values({
            'Courier ID': '421155', 'Rider Name': 'MARWAN',
            'Total Delivery Orders': '23',
            'Actual Attendance Days': 1,
            'Required Attendance Duration (hours)': '10',
            'Actual Attendance Duration (hours)': '9.5',
            'Late arrival count': '1',
        }, dt.date(2026, 12, 16))
        self.assertEqual((ref, day), ('421155', dt.date(2026, 12, 16)))
        self.assertEqual(daily['orders_delivered'], 23)
        self.assertEqual(daily['worked_hours'], 9.5)
        self.assertEqual(daily['required_hours'], 10.0)
        self.assertEqual(daily['late_count'], 1)

    def test_a_row_without_courier_or_date_is_refused(self):
        with self.assertRaises(ValueError):
            adapters.staff_values({'name': 'x'})
        with self.assertRaises(ValueError):
            adapters.daily_values({'riderId': 1})

    def test_masks(self):
        self.assertEqual(mask_like('26******06'), '26______06')
        self.assertEqual(mask_like('2612345606'), '2612345606')
        self.assertIsNone(mask_like('**********'), 'قناعٌ بلا رقمٍ لا يُضيّق')
        self.assertIsNone(mask_like('n/a'))
        self.assertTrue(mobile_matches('966_57*****90', '0571234590'))
        self.assertTrue(mobile_matches('966_57*****90', '+966 57 123 4590'))
        self.assertFalse(mobile_matches('966_57*****90', '0551234590'))
