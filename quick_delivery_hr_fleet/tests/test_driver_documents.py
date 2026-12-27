# -*- coding: utf-8 -*-
"""وثائقُ المندوب وتنبيهاتُ انتهائها، ومسيّرُ راتبه في التطبيق."""
import base64
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

# أصغرُ PNG صالح: يمرّ فحصَ نوع الملف كصورةٍ حقيقية.
PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGA'
    'hKmMIQAAAABJRU5ErkJggg==')


@tagged('post_install', '-at_install')
class TestDriverDocuments(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = cls.env['res.users'].create({
            'name': 'مدير الموارد', 'login': 'qd_doc_hr_manager'})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'مندوب الوثائق', 'leave_manager_id': cls.manager.id})
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب الوثائق', 'phone': '0556660401', 'pin': '7391',
            'employee_id': cls.employee.id})
        cls.Doc = cls.env['qd.driver.document']
        cls.today = fields.Date.context_today(cls.Doc)

    def _doc(self, days, doc_type='driving_license'):
        return self.Doc.create({
            'driver_id': self.driver.id, 'doc_type': doc_type,
            'number': '1234', 'expiry_date': self.today + timedelta(days=days)})

    def _upload(self, **data):
        payload = {'photo_base64': base64.b64encode(PNG).decode()}
        payload.update(data)
        return self.driver._qd_upload_document(payload)

    def test_status_follows_the_expiry_date(self):
        self.assertEqual(self._doc(90).status, 'valid')
        self.assertEqual(self._doc(10, 'vehicle_insurance').status,
                         'expiring')
        self.assertEqual(self._doc(-1, 'periodic_inspection').status,
                         'expired')
        expiring = self.Doc.search([('driver_id', '=', self.driver.id),
                                    ('status', '=', 'expiring')])
        self.assertEqual(expiring.mapped('doc_type'), ['vehicle_insurance'])
        self.assertEqual(self.driver.document_alert_count, 2)

    def test_alerts_fire_once_per_threshold(self):
        doc = self._doc(25)
        Push = self.env['quick.delivery.push']
        with patch.object(type(Push), '_enqueue',
                          autospec=True) as patched:
            def mine():
                # ما يصل هذا المندوب وحده: وثائقُ غيره في القاعدة لا تُحسب.
                return [call for call in patched.call_args_list
                        if call.args[1] == self.driver]
            self.Doc._cron_qd_document_alerts()
            self.Doc._cron_qd_document_alerts()
            self.assertEqual(len(mine()), 1,
                             'التنبيهُ لا يتكرّر في اليوم نفسه')
            self.assertEqual(doc.alert_level, 30)
            self.assertTrue(doc.activity_ids, 'نشاطٌ لمدير الموارد')
            self.assertEqual(doc.activity_ids.user_id, self.manager)
            doc.expiry_date = self.today + timedelta(days=6)
            self.Doc._cron_qd_document_alerts()
            self.assertEqual(len(mine()), 2)
            self.assertEqual(doc.alert_level, 7)
        far = self._doc(200, 'passport')
        self.assertEqual(far.alert_level, 999)

    def test_the_driver_uploads_and_hr_approves(self):
        doc = self._doc(5)
        renewed = self.today + timedelta(days=365 * 2)
        uploaded = self._upload(document_id=doc.id,
                                expiry_date=str(renewed), number='9876')
        self.assertEqual(uploaded, doc)
        self.assertTrue(doc.has_pending)
        self.assertEqual(doc.expiry_date, self.today + timedelta(days=5),
                         'القديمةُ باقيةٌ حتى الاعتماد')
        self.assertTrue(doc.activity_ids)
        doc.action_approve_renewal()
        self.assertFalse(doc.has_pending)
        self.assertEqual(doc.expiry_date, renewed)
        self.assertEqual(doc.number, '9876')
        self.assertTrue(doc.file)
        self.assertEqual(doc.status, 'valid')
        self.assertEqual(doc.alert_level, 999)

    def test_rejection_needs_a_reason(self):
        doc = self._doc(5)
        self._upload(document_id=doc.id,
                     expiry_date=str(self.today + timedelta(days=100)))
        with self.assertRaises(UserError):
            doc.action_reject_renewal()
        doc.reject_reason = 'الصورة غير واضحة'
        doc.action_reject_renewal()
        self.assertFalse(doc.has_pending)
        self.assertEqual(doc.expiry_date, self.today + timedelta(days=5))

    def test_a_new_document_type_is_created_pending(self):
        doc = self._upload(doc_type='health_card',
                           expiry_date=str(self.today + timedelta(days=300)))
        self.assertEqual(doc.doc_type, 'health_card')
        self.assertFalse(doc.expiry_date)
        self.assertTrue(doc.has_pending)

    def test_bad_uploads_are_refused(self):
        with self.assertRaises(UserError):
            self._upload(doc_type='driving_license')   # بلا تاريخ
        with self.assertRaises(UserError):
            self._upload(doc_type='driving_license',
                         expiry_date=str(self.today - timedelta(days=1)))
        with self.assertRaises(UserError):
            self.driver._qd_upload_document({
                'photo_base64': base64.b64encode(b'not an image').decode(),
                'doc_type': 'other'})
        other = self.env['quick.delivery.driver'].create({
            'name': 'آخر', 'phone': '0556660402', 'pin': '7391'})
        foreign = self.Doc.create({'driver_id': other.id,
                                   'doc_type': 'passport'})
        with self.assertRaises(UserError):
            self._upload(document_id=foreign.id,
                         expiry_date=str(self.today + timedelta(days=30)))

    def test_iqama_from_the_employee_file_appears(self):
        if 'iqama_expiry_date' not in self.employee._fields:
            self.skipTest('recruitment_workflow غير مثبّت')
        self.employee.iqama_expiry_date = self.today + timedelta(days=20)
        rows = self.driver._qd_documents_payload()['documents']
        iqama = [row for row in rows if row['type'] == 'iqama']
        self.assertEqual(len(iqama), 1)
        self.assertEqual(iqama[0]['source'], 'employee')
        self.assertEqual(iqama[0]['status'], 'expiring')

    def test_payslips_are_soft(self):
        payload = self.driver._qd_payslips_payload()
        if 'hr.payslip' not in self.env:
            self.assertEqual(payload, {'available': False, 'payslips': []})
        else:
            self.assertTrue(payload['available'])


@tagged('post_install', '-at_install')
class TestDriverDocumentsApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Driver = cls.env['quick.delivery.driver']
        cls.driver = Driver.create({
            'name': 'مندوب وثائق HTTP', 'phone': '0556660411', 'pin': '8264'})
        cls.other = Driver.create({
            'name': 'مندوب آخر', 'phone': '0556660412', 'pin': '8264'})
        cls.doc = cls.env['qd.driver.document'].create({
            'driver_id': cls.driver.id, 'doc_type': 'driving_license',
            'expiry_date': fields.Date.today() + timedelta(days=10),
            'file': base64.b64encode(PNG), 'file_name': 'licence.png'})
        cls.env.cr.flush()

    def _post(self, url, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        return self.url_open(url, data=json.dumps(body or {}).encode('utf-8'),
                             headers=headers)

    def _token(self, phone):
        return self._post('/api/v1/driver/login',
                          {'phone': phone, 'pin': '8264'}).json()['token']

    def test_list_upload_and_view(self):
        token = self._token('0556660411')
        listed = self._post('/api/v1/driver/documents', {}, token).json()
        self.assertEqual([row['id'] for row in listed['documents']],
                         [self.doc.id])
        self.assertEqual(listed['documents'][0]['status'], 'expiring')
        self.assertIn('driving_license',
                      [row['code'] for row in listed['types']])

        image = self._post('/api/v1/driver/documents/%s/file' % self.doc.id,
                           {}, token)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.content, PNG)
        self.assertIn('no-store', image.headers.get('Cache-Control', ''))

        uploaded = self._post('/api/v1/driver/documents/upload', {
            'document_id': self.doc.id,
            'photo_base64': 'data:image/png;base64,'
                            + base64.b64encode(PNG).decode(),
            'expiry_date': str(fields.Date.today() + timedelta(days=700)),
        }, token)
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertTrue(uploaded.json()['documents'][0]['pending'])

    def test_another_driver_cannot_see_the_photo(self):
        token = self._token('0556660412')
        response = self._post(
            '/api/v1/driver/documents/%s/file' % self.doc.id, {}, token)
        self.assertEqual(response.status_code, 404)
        listed = self._post('/api/v1/driver/documents', {}, token).json()
        self.assertEqual(listed['documents'], [])

    def test_payslips_route_answers(self):
        token = self._token('0556660411')
        response = self._post('/api/v1/driver/payslips', {}, token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('available', response.json())
