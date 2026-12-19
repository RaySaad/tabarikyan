# -*- coding: utf-8 -*-
"""المندوب: الحصرُ في الفرع، والرمزُ السري، والجلسة."""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import PIN, BranchSalesCommon


@tagged('post_install', '-at_install')
class TestRepModel(BranchSalesCommon):

    # ------------------------------------------- الحصر في الفرع
    def test_a_rep_needs_a_company_with_the_feature(self):
        """موظفُ الشركة الأم لا يصير مندوباً: الميزةُ للفرع وحده."""
        with self.assertRaises(ValidationError):
            self.env['branch.sales.rep'].create({
                'employee_id': self.main_employee.id,
                'phone': '0561112223',
            })

    def test_the_rep_takes_the_company_of_its_employee(self):
        self.assertEqual(self.rep.company_id, self.branch)
        self.assertEqual(self.rep.name, 'Rep One')

    @mute_logger('odoo.sql_db')
    def test_one_rep_per_employee_and_per_mobile(self):
        with self.assertRaises(Exception), self.cr.savepoint():
            self.env['branch.sales.rep'].create({
                'employee_id': self.employee.id, 'phone': '0561112224'})
        employee = self.env['hr.employee'].create({
            'name': 'Rep Three', 'company_id': self.branch.id})
        with self.assertRaises(Exception), self.cr.savepoint():
            # 9665... و05... الرقمُ نفسه.
            self.env['branch.sales.rep'].create({
                'employee_id': employee.id, 'phone': '+966 55 123 4567'})

    # ------------------------------------------- الرمز السري
    def test_the_pin_is_stored_hashed_and_never_read_back(self):
        self.assertTrue(self.rep.has_pin)
        self.assertNotEqual(self.rep.pin_hash, PIN)
        self.assertNotIn(PIN, self.rep.pin_hash)
        self.assertEqual(self.rep.pin, '')

    def test_weak_and_malformed_pins_are_refused(self):
        for pin in ('1234', '000000', '12a4', '12', '1234567'):
            with self.assertRaises(ValidationError, msg=pin):
                self.rep_2.pin = pin

    def test_generated_pin_signs_in(self):
        action = self.rep_2.action_generate_pin()
        message = action['params']['message']
        pin = message.split('PIN: ')[1][:6]
        self.assertTrue(pin.isdigit())
        Rep = self.env['branch.sales.rep']
        self.assertEqual(Rep._authenticate('0559876543', pin), self.rep_2)

    def test_authentication_accepts_any_spelling_of_the_mobile(self):
        Rep = self.env['branch.sales.rep']
        for phone in ('0551234567', '966551234567', '+966 55 123 4567'):
            self.assertEqual(Rep._authenticate(phone, PIN), self.rep, phone)

    def test_wrong_pins_lock_the_account(self):
        Rep = self.env['branch.sales.rep']
        for _attempt in range(5):
            self.assertFalse(Rep._authenticate('0551234567', '999111'))
        self.assertTrue(self.rep.login_locked_until)
        self.assertGreater(Rep._login_lock_minutes('0551234567'), 0)
        # الرمزُ الصحيح نفسُه مرفوضٌ أثناء القفل.
        self.assertFalse(Rep._authenticate('0551234567', PIN))

    # ------------------------------------------- الجلسة
    def test_a_session_token_is_stored_as_a_digest(self):
        token = self.rep._open_session('test-device')
        self.assertNotEqual(self.rep.session_token_hash, token)
        Rep = self.env['branch.sales.rep']
        self.assertEqual(Rep._from_session(token), self.rep)
        self.assertFalse(Rep._from_session(token + 'x'))
        self.assertFalse(Rep._from_session(''))

    def test_an_expired_session_is_refused(self):
        token = self.rep._open_session()
        self.rep.sudo().session_expiry = fields.Datetime.now() - timedelta(
            minutes=1)
        self.assertFalse(self.env['branch.sales.rep']._from_session(token))

    def test_archiving_signs_the_rep_out(self):
        token = self.rep._open_session()
        self.rep.active = False
        self.assertFalse(self.rep.session_token_hash)
        self.assertFalse(self.env['branch.sales.rep']._from_session(token))

    def test_turning_the_feature_off_closes_the_app_at_once(self):
        """إطفاءُ الميزة عن الفرع يُخرج المندوب في نداءه التالي."""
        token = self.rep._open_session()
        self.branch.sales_rep_enabled = False
        self.assertFalse(self.env['branch.sales.rep']._from_session(token))

    def test_a_new_pin_ends_open_sessions(self):
        token = self.rep._open_session()
        self.rep.pin = '730194'
        self.assertFalse(self.env['branch.sales.rep']._from_session(token))
