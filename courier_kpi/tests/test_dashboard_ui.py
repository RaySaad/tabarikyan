# -*- coding: utf-8 -*-
"""اللوحة تُفتح في متصفحٍ حقيقي وترسم أرقامها ورسومها بلا خطأ.

اختبار الأرقام (test_scorecard) يتحقق من الخادم وحده؛ وخطأٌ في قالب OWL
يُسقط اللوحة كلّها - وهي أول شاشة في التطبيق - ولا يراه اختبار خادم.
"""
import datetime as dt

from odoo.tests import HttpCase, tagged

from .common import KEETA_STAFF


@tagged('post_install', '-at_install')
class TestDashboardUi(HttpCase):

    def test_the_dashboard_renders_tiles_charts_and_tables(self):
        keeta = self.env.ref('courier_kpi.platform_keeta')
        self.env['hr.employee'].create({
            'name': 'Marwan', 'identification_id': '2612345606'})
        Batch = self.env['courier.kpi.batch']
        Batch._receive(keeta, 'staff', [
            KEETA_STAFF, dict(KEETA_STAFF, riderId=5, identityId='')],
            'file')
        # أودو يعمل بتوقيت UTC والمتصفح بتوقيت الجهاز: بين منتصف الليل
        # والثالثة فجراً «اليوم» عند المتصفح هو الغد عند الخادم. فتُزرع
        # الأيام من الغد، فيجد المتصفح يومه أينما وقع.
        today = dt.date.today() + dt.timedelta(days=1)
        for offset, orders in enumerate((18, 24, 21, 19)):
            Batch._receive(keeta, 'daily', [
                {'riderId': 421155, 'totalDeliveryOrders': orders,
                 'requiredAttendanceDays': 1, 'actualAttendanceDays': 1,
                 'requiredAttendanceDurationHours': 10,
                 'actualAttendanceDurationHours': 9},
                {'riderId': 5, 'totalDeliveryOrders': 7},
            ], 'file', day=today - dt.timedelta(days=offset))
        for day in (today, today - dt.timedelta(days=1)):
            Batch._receive(keeta, 'daily', [
                {'rider_id': '421155', 'transport_push_order_num': '20',
                 'transport_end_order_num': '20',
                 'transport_supplier_timeout_order_num': '2'},
            ], 'file', day=day)
        code = """
            const wait = (sel) => new Promise((ok, ko) => {
                const t0 = Date.now();
                const tick = () => {
                    if (document.querySelector(sel)) { return ok(); }
                    if (Date.now() - t0 > 15000) { return ko(new Error('missing ' + sel)); }
                    setTimeout(tick, 100);
                };
                tick();
            });
            (async () => {
                await wait('.o_courier_kpi_dashboard .o_kpi_tile');
                await wait('.o_kpi_chart svg .o_kpi_bar');
                await wait('.o_kpi_chart svg .o_kpi_line');
                await wait('.o_kpi_row');
                await wait('.o_kpi_podium_row');
                await wait('.o_kpi_delta');
                await wait('.o_kpi_att_status');
                await wait('.o_kpi_quality .o_kpi_q_stat');
                await wait('.o_kpi_quality .o_kpi_q_badge');
                // رقمٌ موجب لا قيمةٌ بعينها: «هذا الشهر» يُحسب بتاريخ
                // المتصفح، وقرب منتصف الليل يختلف عن تاريخ الخادم.
                const tiles = document.querySelectorAll('.o_kpi_tile_value');
                const orders = Number(tiles[1].textContent.replace(/,/g, ''));
                if (!(orders > 0)) {
                    throw new Error('orders tile shows ' + tiles[1].textContent);
                }
                if (!document.querySelector('.o_kpi_notice_warn button')) {
                    throw new Error('the unlinked accounts alert is missing');
                }
                await wait('.o_kpi_pill');
                // ملف المندوب: النقرة على الصدارة تفتحه، و«رجوع» تعيد اللوحة.
                document.querySelector('.o_kpi_podium_row').click();
                await wait('.o_kpi_profile .o_kpi_badge');
                await wait('.o_kpi_profile .o_kpi_q_stat');
                await wait('.o_kpi_profile .o_kpi_chart svg .o_kpi_bar');
                document.querySelector('.o_kpi_back').click();
                await wait('.o_courier_kpi_dashboard .o_kpi_tile');
                console.log('test successful');
            })().catch((e) => console.error(e.message));
        """
        self.browser_js(
            '/odoo/action-courier_kpi.action_courier_kpi_dashboard', code,
            login='admin', timeout=60)
