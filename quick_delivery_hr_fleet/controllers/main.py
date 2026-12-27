# -*- coding: utf-8 -*-
"""مسارات الإجازة والأداء في تطبيق المندوب.

كلُّ مسارٍ يعمل على **صاحب رمز الجلسة وحده**: الموظفُ يُشتقّ من الرمز لا
من مُعرّفٍ يرسله التطبيق، فتغييرُ رقمٍ في الطلب لا يقرأ رصيدَ غيره.
"""
from odoo import http, _
from odoo.exceptions import UserError, ValidationError
from odoo.http import Response

from odoo.addons.quick_delivery.controllers.main import (
    API_SECURITY_HEADERS, BadRequest, _body_json, _json_response,
    _session_driver, _throttle, _transport_headers, api_endpoint,
)


def _file_response(content, mime, filename):
    return Response(content, status=200, headers=[
        ('Content-Type', mime or 'application/octet-stream'),
        ('Content-Disposition', 'inline; filename="%s"' % filename),
    ] + API_SECURITY_HEADERS + _transport_headers())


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

    # ------------------------------------------------------------------
    # وثائقي
    # ------------------------------------------------------------------
    @http.route('/api/v1/driver/documents', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_documents(self, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'docs-%s' % driver.id)
        return _json_response(dict(driver._qd_documents_payload(),
                                   status='success'))

    @http.route('/api/v1/driver/documents/upload', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_document_upload(self, **kwargs):
        driver = _session_driver()
        # كلُّ رفعٍ نشاطٌ في صندوق موظّف: الحدُّ الضيّق.
        _throttle('login', 'doc-up-%s' % driver.id)
        try:
            driver._qd_upload_document(_body_json())
        except (UserError, ValidationError) as error:
            raise BadRequest(error.args[0] if error.args
                             else _('تعذّر رفع الوثيقة.'), 400)
        return _json_response(dict(
            driver._qd_documents_payload(), status='success',
            message=_('رُفعت الوثيقة، وتُعتمد بعد مراجعة الموارد البشرية.')))

    @http.route('/api/v1/driver/documents/<int:doc_id>/file', type='http',
                auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_document_file(self, doc_id, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'docs-%s' % driver.id)
        content, mime = driver._qd_document_file(doc_id)
        if not content:
            raise BadRequest('No file', 404)
        ext = 'pdf' if mime == 'application/pdf' else 'jpg'
        return _file_response(content, mime, 'document-%s.%s' % (doc_id, ext))

    # ------------------------------------------------------------------
    # مسيّر الراتب
    # ------------------------------------------------------------------
    @http.route('/api/v1/driver/payslips', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def driver_payslips(self, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'slips-%s' % driver.id)
        return _json_response(dict(driver._qd_payslips_payload(),
                                   status='success'))

    @http.route('/api/v1/driver/payslips/<int:slip_id>/pdf', type='http',
                auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def driver_payslip_pdf(self, slip_id, **kwargs):
        driver = _session_driver()
        _throttle('driver', 'slips-%s' % driver.id)
        content = driver._qd_payslip_pdf(slip_id)
        if not content:
            raise BadRequest('No payslip', 404)
        return _file_response(content, 'application/pdf',
                              'payslip-%s.pdf' % slip_id)
