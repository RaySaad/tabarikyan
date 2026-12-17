# -*- coding: utf-8 -*-
from odoo.tests import new_test_user, tagged

from .common import KEETA_STAFF, KpiCase


@tagged('post_install', '-at_install')
class TestMatching(KpiCase):

    def test_a_unique_masked_iqama_links_the_employee(self):
        marwan = self._employee('Marwan Hasan', '2612345606')
        self._employee('Other', '2712345606')
        batch = self._staff([KEETA_STAFF])
        self.assertEqual(batch.state, 'done', batch.log)
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(account.employee_id, marwan)
        self.assertEqual(account.link_state, 'auto')

    def test_an_iqama_written_only_in_the_name_still_links(self):
        """صيغة السداد البنكي «الاسم|الإقامة» ورقم الهوية فارغ."""
        hisham = self.Employee.create({'name': 'هشام عبده|2615642309'})
        self.Employee.create({'name': 'آخر|2715642309'})
        self._staff([dict(KEETA_STAFF, identityId='26******09')])
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(account.employee_id, hisham)
        self.assertEqual(account.link_state, 'auto')

    def test_an_employee_of_a_sister_company_links(self):
        """ملف الموظف في شركةٍ غير شركة المنصة: الإقامة تكفي."""
        sister = self.env['res.company'].create({'name': 'Sister Co'})
        marwan = self.Employee.create({
            'name': 'مروان|2612679106', 'company_id': sister.id})
        self._staff([KEETA_STAFF])
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(account.employee_id, marwan)

    def test_the_mobile_settles_two_iqamas_with_the_same_mask(self):
        self._employee('Ali', '2611111106', '0551111190')
        marwan = self._employee('Marwan', '2622222206', '0571234590')
        self._staff([KEETA_STAFF])
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(account.employee_id, marwan)

    def test_an_unsettled_match_waits_for_review_and_is_not_guessed(self):
        """ربطٌ خاطئ ينسب أداء رجلٍ ومكافأته لغيره: الالتباس يُعرض."""
        a = self._employee('Ali', '2611111106')
        b = self._employee('Omar', '2622222206')
        row = dict(KEETA_STAFF, mobile='')
        self._staff([row])
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertFalse(account.employee_id)
        self.assertEqual(account.link_state, 'review')
        self.assertEqual(account.candidate_ids, a | b)
        account.employee_id = b
        self.assertEqual(account.link_state, 'manual')
        self.assertFalse(account.candidate_ids)

    def test_a_reimport_keeps_the_link_and_updates_the_platform_data(self):
        marwan = self._employee('Marwan', '2612345606')
        self._staff([KEETA_STAFF])
        self._staff([dict(KEETA_STAFF, dutyStatus=0, cityName='Jeddah')])
        account = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '421155')])
        self.assertEqual(len(account), 1, 'إعادة الاستيراد لا تكرّر')
        self.assertEqual(account.employee_id, marwan)
        self.assertEqual(account.platform_state, 'left')
        self.assertEqual(account.city, 'Jeddah')

    def test_an_employee_already_linked_is_not_offered_again(self):
        marwan = self._employee('Marwan', '2612345606')
        self._staff([KEETA_STAFF])
        self._staff([dict(KEETA_STAFF, riderId=999, staffId=1)])
        second = self.env['courier.kpi.account'].search(
            [('external_ref', '=', '999')])
        self.assertFalse(second.employee_id)
        self.assertNotIn(marwan, second.candidate_ids)

    def test_a_kpi_manager_without_hr_rights_can_match(self):
        """رقم الإقامة محصورٌ بالموارد البشرية، ومنسّق المؤشرات يربط بلا
        أن يقرأه."""
        self._employee('Marwan', '2612345606')
        account = self.env['courier.kpi.account'].create({
            'platform_id': self.keeta.id, 'external_ref': '5',
            'identity_masked': '26******06',
        })
        user = new_test_user(self.env, 'kpi_mgr',
                             groups='courier_kpi.group_kpi_manager')
        account.with_user(user).action_match()
        self.assertEqual(account.link_state, 'auto')
