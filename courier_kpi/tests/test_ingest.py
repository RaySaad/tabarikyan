# -*- coding: utf-8 -*-
import json

from odoo.tests import HttpCase, tagged

from .common import KEETA_STAFF


@tagged('post_install', '-at_install')
class TestIngest(HttpCase):

    def setUp(self):
        super().setUp()
        self.keeta = self.env.ref('courier_kpi.platform_keeta')
        action = self.keeta.action_generate_token()
        self.token = self.env['courier.kpi.token.wizard'].browse(
            action['res_id']).token

    def _post(self, body, token=None):
        return self.url_open(
            '/courier_kpi/ingest', data=json.dumps(body),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % (token or self.token)})

    def test_the_agent_sends_couriers_and_daily_rows(self):
        reply = self._post({'kind': 'staff', 'rows': [KEETA_STAFF]})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()['created'], 1)
        reply = self._post({'kind': 'daily', 'date': '2026-12-16', 'rows': [
            {'riderId': 421155, 'totalDeliveryOrders': 12}]})
        self.assertEqual(reply.json()['state'], 'done', reply.text)
        row = self.env['courier.kpi.daily'].search([
            ('account_id.external_ref', '=', '421155'),
            ('date', '=', '2026-12-16')])
        self.assertEqual(row.orders_delivered, 12)
        self.assertEqual(row.platform_id, self.keeta)
        self.assertTrue(self.keeta.last_sync_at)

    def test_a_wrong_or_replaced_token_is_refused(self):
        self.assertEqual(self._post({'kind': 'staff', 'rows': []},
                                    token='nope').status_code, 401)
        old = self.token
        self.keeta.action_generate_token()
        self.assertEqual(self._post({'kind': 'staff', 'rows': []},
                                    token=old).status_code, 401,
                         'الرمز الجديد يُبطل القديم')

    def test_the_token_is_not_stored_in_clear(self):
        self.assertNotIn(self.token, self.keeta.sudo().token_digest)
        self.assertTrue(self.keeta.token_hint.endswith(self.token[-4:]))

    def test_the_agent_reports_its_state_and_the_dashboard_warns(self):
        """جلسة بوابةٍ منتهية تظهر في اللوحة، لا في سجلٍّ لا يقرؤه أحد."""
        reply = self._post({'kind': 'status', 'state': 'login',
                            'message': 'portal session expired'})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(self.keeta.agent_state, 'login')
        today = '2026-12-16'
        alerts = self.env['courier.kpi.dashboard'].get_data(
            today, today)['agent_alerts']
        self.assertEqual([a['kind'] for a in alerts
                          if a['platform'] == self.keeta.name], ['login'])
        # بيانات تصل بعدها = الوكيل عاد يعمل، والتنبيه يزول.
        self._post({'kind': 'staff', 'rows': [KEETA_STAFF]})
        self.assertEqual(self.keeta.agent_state, 'ok')
        alerts = self.env['courier.kpi.dashboard'].get_data(
            today, today)['agent_alerts']
        self.assertFalse([a for a in alerts
                          if a['platform'] == self.keeta.name])
        self.assertEqual(self._post({'kind': 'status', 'state': 'odd'})
                         .status_code, 400)

    def test_the_update_button_reaches_the_agent_once(self):
        """زر «تحديث الآن»: الوكيل يجده في سؤاله التالي، ثم يُستهلك."""
        poll = lambda: self.url_open(
            '/courier_kpi/agent/poll', data='{}',
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer %s' % self.token}).json()
        self.assertFalse(poll()['sync'])
        self.env['courier.kpi.platform'].action_request_sync_all()
        self.assertTrue(self.keeta.sync_requested_at)
        self.assertTrue(poll()['sync'])
        self.assertFalse(poll()['sync'], 'الطلب يُلبّى مرةً واحدة')
        self.assertEqual(self.url_open(
            '/courier_kpi/agent/poll', data='{}',
            headers={'Authorization': 'Bearer nope'}).status_code, 401)

    def test_a_malformed_body_is_refused(self):
        self.assertEqual(self._post({'kind': 'orders', 'rows': []})
                         .status_code, 400)
        self.assertEqual(self._post({'kind': 'staff', 'rows': 'x'})
                         .status_code, 400)
