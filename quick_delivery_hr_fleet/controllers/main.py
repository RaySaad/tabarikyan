# -*- coding: utf-8 -*-
"""مسارات الإجازة والأداء في تطبيق المندوب.

كلُّ مسارٍ يعمل على **صاحب رمز الجلسة وحده**: الموظفُ يُشتقّ من الرمز لا
من مُعرّفٍ يرسله التطبيق، فتغييرُ رقمٍ في الطلب لا يقرأ رصيدَ غيره.
"""
from odoo import http, _
from odoo.exceptions import UserError, ValidationError

from odoo.addons.quick_delivery.controllers.main import (
    BadRequest, _body_json, _json_response, _session_driver, _throttle,
    api_endpoint,
)


class QuickDeliveryDriverHr(http.Controller):

    @http.route('/api/v1/driver/leave/options', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_leave_options(self, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'leave-%s' % driver.id)
        return _json_response(dict(driver._qd_leave_options(),
                                   status='success'))

    @http.route('/api/v1/driver/leave/request', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_leave_request(self, **kwargs):
        driver = _session_driver()
        # حدُّ الدخول الضيّق: كلُّ نداءٍ طلبُ إجازةٍ في صندوق مديرٍ.
        _throttle('login', 'leave-new-%s' % driver.id)
        data = _body_json()
        try:
            leave = driver._qd_request_leave(
                data.get('date_from'), data.get('date_to'),
                str(data.get('note') or ''))
        except (UserError, ValidationError) as error:
            raise BadRequest(error.args[0] if error.args
                             else _('تعذّر رفع طلب الإجازة.'), 400)
        return _json_response({
            'status': 'success',
            'name': leave.holiday_status_id.display_name,
            'message': _('رُفع طلب إجازتك، وهو الآن بانتظار الموافقة.'),
        })

    @http.route('/api/v1/driver/leave/<int:leave_id>/cancel', type='http',
                auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_leave_cancel(self, leave_id, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'leave-%s' % driver.id)
        try:
            done = driver._qd_cancel_leave(leave_id)
        except (UserError, ValidationError) as error:
            raise BadRequest(error.args[0] if error.args else 'Error', 400)
        if not done:
            raise BadRequest('Forbidden', 403)
        return _json_response({'status': 'success'})

    @http.route('/api/v1/driver/kpi', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_kpi(self, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'kpi-%s' % driver.id)
        return _json_response(dict(driver._qd_kpi_summary(),
                                   status='success'))
