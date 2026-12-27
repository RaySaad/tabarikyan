# -*- coding: utf-8 -*-
"""«ملفي» في تطبيق المندوب: بياناته، والدخول بالبصمة أو بالوجه.

والوثائقُ ومسيّرُ الراتب يُضيفهما جسرُ الموظفين بمساراته هو: التوصيلُ
لا يعرف الموارد البشرية.
"""
import logging

from odoo import fields, http
from odoo.http import request

from ..models.passkey import (ALG_ES256, ALG_RS256, PasskeyError,
                              b64url_decode, b64url_encode)
from .main import (BadRequest, _body_json, _json_response, _session_driver,
                   _throttle, api_endpoint)

_logger = logging.getLogger(__name__)

PASSKEY_REFUSED = 'تعذّر التحقّق من البصمة - ادخل برمزك السري وأعد تفعيلها.'


def _relying_party():
    """اسمُ الموقع وأصلُه كما يراهما متصفّحُ المندوب.

    التوقيعُ مربوطٌ بهما: مفتاحٌ سُجّل على testkyan.odoo.com لا يفتح
    tabarikyan.com، ولا يفتح موقعاً مزوَّراً يشبههما.
    """
    url_root = request.httprequest.host_url.rstrip('/')
    host = request.httprequest.host.split(':')[0]
    return url_root, host


def _passkeys_payload(driver):
    keys = request.env['quick.delivery.driver.passkey'].sudo().search(
        [('driver_id', '=', driver.id)])
    return [{
        'id': key.id,
        'credential_id': key.credential_id,
        'device': key.device or '',
        'created': fields.Datetime.to_string(key.create_date),
        'last_used': fields.Datetime.to_string(key.last_used)
        if key.last_used else False,
    } for key in keys]


class DriverProfileController(http.Controller):

    @http.route('/api/v1/driver/profile', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=True)
    @api_endpoint
    def driver_profile(self, **kwargs):
        driver = _session_driver()
        phone = driver.phone or ''
        return _json_response({
            'status': 'success',
            'name': driver.name,
            # آخرُ أربعة أرقام: الشاشةُ تُرى في الشارع، والرقمُ كاملاً
            # يعرفه صاحبه.
            'phone_tail': phone[-4:],
            # كاملاً لتسجيل البصمة: يدخل به على هذا الجوال لاحقاً.
            'phone': phone,
            'kind': driver.driver_kind,
            'work': driver._qd_work_payload(),
            'vehicle_plate': driver.vehicle_plate or '',
            'passkeys': _passkeys_payload(driver),
        })

    # ------------------------------------------------------------------
    # تسجيل البصمة - بعد الدخول بالرمز السري
    # ------------------------------------------------------------------
    @http.route('/api/v1/driver/passkey/register/options', type='http',
                auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def passkey_register_options(self, **kwargs):
        driver = _session_driver()
        _throttle('login', 'passkey-reg-%s' % driver.id)
        _origin, rp_id = _relying_party()
        existing = request.env['quick.delivery.driver.passkey'].sudo().search(
            [('driver_id', '=', driver.id)])
        return _json_response({
            'status': 'success',
            'publicKey': {
                'challenge': driver._qd_new_challenge(),
                'rp': {'name': 'Tabari Kayan', 'id': rp_id},
                'user': {
                    # معرّفٌ ثابتٌ لا يحمل جوالاً ولا اسماً: يُحفظ في الجهاز.
                    'id': b64url_encode(b'qd-driver-%d' % driver.id),
                    'name': driver.phone or driver.name,
                    'displayName': driver.name,
                },
                'pubKeyCredParams': [
                    {'type': 'public-key', 'alg': ALG_ES256},
                    {'type': 'public-key', 'alg': ALG_RS256},
                ],
                'authenticatorSelection': {
                    'authenticatorAttachment': 'platform',
                    'userVerification': 'required',
                    'residentKey': 'preferred',
                },
                'attestation': 'none',
                'timeout': 60000,
                'excludeCredentials': [
                    {'type': 'public-key', 'id': key.credential_id}
                    for key in existing],
            },
        })

    @http.route('/api/v1/driver/passkey/register', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def passkey_register(self, **kwargs):
        driver = _session_driver()
        data = _body_json()
        origin, rp_id = _relying_party()
        try:
            passkey = driver._qd_register_passkey(
                b64url_decode(data.get('clientDataJSON')),
                b64url_decode(data.get('attestationObject')),
                origin, rp_id,
                device=str(data.get('device') or '')
                or request.httprequest.headers.get('User-Agent', ''))
        except PasskeyError as error:
            _logger.info('رُفض تسجيل بصمة للمندوب %s: %s', driver.id, error)
            raise BadRequest(PASSKEY_REFUSED, 400, code='passkey_refused')
        _logger.info('فعّل المندوب %s (id=%s) الدخول بالبصمة',
                     driver.name, driver.id)
        return _json_response({'status': 'success',
                               'credential_id': passkey.credential_id,
                               'passkeys': _passkeys_payload(driver)})

    @http.route('/api/v1/driver/passkey/<int:passkey_id>/delete',
                type='http', auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def passkey_delete(self, passkey_id, **kwargs):
        driver = _session_driver()
        passkey = request.env['quick.delivery.driver.passkey'].sudo().search(
            [('id', '=', passkey_id), ('driver_id', '=', driver.id)])
        if not passkey:
            raise BadRequest('غير موجود', 404)
        passkey.unlink()
        return _json_response({'status': 'success',
                               'passkeys': _passkeys_payload(driver)})

    # ------------------------------------------------------------------
    # الدخول بالبصمة
    # ------------------------------------------------------------------
    @http.route('/api/v1/driver/passkey/login/options', type='http',
                auth='none', methods=['POST'], csrf=False,
                save_session=False, readonly=False)
    @api_endpoint
    def passkey_login_options(self, **kwargs):
        _throttle('login', request.httprequest.remote_addr)
        data = _body_json()
        Driver = request.env['quick.delivery.driver'].sudo()
        phone = str(data.get('phone') or '')
        _throttle('login', 'phone-%s' % Driver._phone_key(phone))
        driver = Driver._qd_passkey_driver(phone)
        # رسالةٌ واحدة للرقم المجهول ولمن لم يفعّل البصمة.
        if not driver:
            raise BadRequest('الدخول بالبصمة غير مفعّل لهذا الرقم - ادخل '
                             'برمزك السري.', 404, code='passkey_off')
        locked = Driver._qd_login_lock_minutes(phone)
        if locked:
            raise BadRequest(
                'الدخول مقفول بعد محاولات خاطئة - أعد المحاولة بعد %d دقيقة '
                'أو راجع غرفة العمليات.' % locked, 429)
        _origin, rp_id = _relying_party()
        keys = request.env['quick.delivery.driver.passkey'].sudo().search(
            [('driver_id', '=', driver.id)])
        return _json_response({
            'status': 'success',
            'publicKey': {
                'challenge': driver._qd_new_challenge(),
                'rpId': rp_id,
                'userVerification': 'required',
                'timeout': 60000,
                'allowCredentials': [
                    {'type': 'public-key', 'id': key.credential_id}
                    for key in keys],
            },
        })

    @http.route('/api/v1/driver/passkey/login', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False,
                readonly=False)
    @api_endpoint
    def passkey_login(self, **kwargs):
        _throttle('login', request.httprequest.remote_addr)
        data = _body_json()
        Driver = request.env['quick.delivery.driver'].sudo()
        phone = str(data.get('phone') or '')
        driver = Driver._qd_passkey_driver(phone)
        if not driver:
            raise BadRequest(PASSKEY_REFUSED, 401, code='passkey_refused')
        if Driver._qd_login_lock_minutes(phone):
            raise BadRequest('الدخول مقفول بعد محاولات خاطئة - راجع غرفة '
                             'العمليات.', 429)
        origin, rp_id = _relying_party()
        try:
            driver._qd_passkey_login(
                data.get('id'),
                b64url_decode(data.get('clientDataJSON')),
                b64url_decode(data.get('authenticatorData')),
                b64url_decode(data.get('signature')),
                origin, rp_id)
        except PasskeyError as error:
            _logger.warning('رُفض دخول بالبصمة للمندوب %s: %s',
                            driver.id, error)
            driver._qd_register_failed_login()
            raise BadRequest(PASSKEY_REFUSED, 401, code='passkey_refused')
        device = request.httprequest.headers.get('User-Agent', '')
        token = driver._qd_open_session(device)
        return _json_response({
            'status': 'success',
            'token': token,
            'expires_at': fields.Datetime.to_string(driver.session_expiry),
            'driver': {
                'id': driver.id,
                'name': driver.name,
                'status': driver.driver_status,
                'kind': driver.driver_kind,
                'work': driver._qd_work_payload(),
            },
        })
