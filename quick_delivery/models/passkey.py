# -*- coding: utf-8 -*-
"""الدخول بالبصمة أو بالوجه (WebAuthn / مفاتيح المرور).

الجوالُ يولّد زوجَ مفاتيح لا يخرج سرُّه منه أبداً، ويحفظه خلف بصمة
صاحبه أو وجهه. والخادمُ لا يحفظ إلا المفتاحَ العامّ: يرسل تحدّياً
عشوائياً، فيوقّعه الجوالُ بعد أن يتعرّف على صاحبه، ويتحقّق الخادمُ من
التوقيع. فلا رمزَ يُسرق من قاعدة البيانات، ولا يُخمَّن، ولا يُدخَل على
موقعٍ مزوَّر: التوقيعُ مربوطٌ باسم موقعنا نفسه.

والتحقّقُ هنا مكتوبٌ بيدٍ على مكتبة cryptography التي يحملها أودو
أصلاً - لا مكتبة إضافية تُثبَّت على Odoo.sh. والمطلوبُ منه قليل:
"none" للإثبات (لا نسأل عن صانع الجوال)، وخوارزميتا ES256 وRS256 وهما
ما تولّده آيفون وأندرويد وويندوز.
"""
import base64
import hashlib
import json
import secrets
import struct
from datetime import timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from odoo import _, api, fields, models
from odoo.exceptions import UserError

CHALLENGE_SECONDS = 120
MAX_PASSKEYS = 5
FLAG_UP = 0x01   # المستخدم حاضر
FLAG_UV = 0x04   # تحقّق الجوال من صاحبه (بصمة / وجه / رمز الجهاز)
FLAG_AT = 0x40   # يحمل بيانات مفتاحٍ جديد
ALG_ES256 = -7
ALG_RS256 = -257


class PasskeyError(Exception):
    """رفضٌ متوقَّع - يُترجم إلى ردٍّ مفهوم لا إلى خطأ 500."""


def b64url_encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def b64url_decode(text):
    text = str(text or '')
    try:
        return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    except (ValueError, TypeError) as error:
        raise PasskeyError('bad base64') from error


# ----------------------------------------------------------------------
# CBOR - القدرُ الذي يحتاجه WebAuthn وحده
# ----------------------------------------------------------------------
def cbor_decode(data, offset=0):
    """يفكّ قيمةً واحدة ويُعيد (القيمة، موضع ما بعدها)."""
    try:
        head = data[offset]
    except IndexError as error:
        raise PasskeyError('truncated CBOR') from error
    major, info = head >> 5, head & 0x1F
    offset += 1
    if info < 24:
        arg = info
    elif info in (24, 25, 26, 27):
        size = {24: 1, 25: 2, 26: 4, 27: 8}[info]
        if offset + size > len(data):
            raise PasskeyError('truncated CBOR')
        arg = int.from_bytes(data[offset:offset + size], 'big')
        offset += size
    else:
        raise PasskeyError('unsupported CBOR length')
    if major == 0:
        return arg, offset
    if major == 1:
        return -1 - arg, offset
    if major in (2, 3):
        end = offset + arg
        if end > len(data):
            raise PasskeyError('truncated CBOR')
        chunk = bytes(data[offset:end])
        return (chunk if major == 2 else chunk.decode('utf-8')), end
    if major == 4:
        items = []
        for _index in range(arg):
            item, offset = cbor_decode(data, offset)
            items.append(item)
        return items, offset
    if major == 5:
        mapping = {}
        for _index in range(arg):
            key, offset = cbor_decode(data, offset)
            value, offset = cbor_decode(data, offset)
            mapping[key] = value
        return mapping, offset
    if major == 7 and info in (20, 21, 22):
        return {20: False, 21: True, 22: None}[info], offset
    raise PasskeyError('unsupported CBOR item')


def _client_data(raw, kind, challenge, origin):
    try:
        data = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as error:
        raise PasskeyError('bad clientDataJSON') from error
    if data.get('type') != kind:
        raise PasskeyError('wrong ceremony type')
    if not challenge or not secrets.compare_digest(
            str(data.get('challenge') or ''), challenge):
        raise PasskeyError('challenge mismatch')
    if data.get('origin') != origin:
        raise PasskeyError('origin mismatch')
    return data


def _auth_data(raw, rp_id):
    """يقرأ بيانات المُصادِق ويتحقّق من اسم الموقع وحضور صاحبه."""
    if len(raw) < 37:
        raise PasskeyError('short authenticator data')
    if raw[:32] != hashlib.sha256(rp_id.encode('utf-8')).digest():
        raise PasskeyError('rp id mismatch')
    flags = raw[32]
    if not flags & FLAG_UP or not flags & FLAG_UV:
        raise PasskeyError('user not verified')
    sign_count = struct.unpack('>I', raw[33:37])[0]
    return flags, sign_count


def verify_registration(client_data_raw, attestation_raw, challenge, origin,
                        rp_id):
    """تسجيل مفتاحٍ جديد - يُعيد (معرّف المفتاح، مفتاحه العامّ، العدّاد)."""
    _client_data(client_data_raw, 'webauthn.create', challenge, origin)
    attestation, _end = cbor_decode(attestation_raw)
    if not isinstance(attestation, dict) or 'authData' not in attestation:
        raise PasskeyError('bad attestation object')
    auth = attestation['authData']
    flags, sign_count = _auth_data(auth, rp_id)
    if not flags & FLAG_AT:
        raise PasskeyError('no credential data')
    if len(auth) < 55:
        raise PasskeyError('short credential data')
    length = struct.unpack('>H', auth[53:55])[0]
    credential_id = auth[55:55 + length]
    if len(credential_id) != length or not length:
        raise PasskeyError('bad credential id')
    key_start = 55 + length
    cose, key_end = cbor_decode(auth, key_start)
    public_key = _cose_public_key(cose)   # يرفض الخوارزمية غير المدعومة الآن
    del public_key
    return credential_id, bytes(auth[key_start:key_end]), sign_count


def _cose_public_key(cose):
    if not isinstance(cose, dict):
        raise PasskeyError('bad COSE key')
    alg = cose.get(3)
    try:
        if alg == ALG_ES256 and cose.get(1) == 2 and cose.get(-1) == 1:
            numbers = ec.EllipticCurvePublicNumbers(
                int.from_bytes(cose[-2], 'big'),
                int.from_bytes(cose[-3], 'big'), ec.SECP256R1())
            return alg, numbers.public_key()
        if alg == ALG_RS256 and cose.get(1) == 3:
            numbers = rsa.RSAPublicNumbers(int.from_bytes(cose[-2], 'big'),
                                           int.from_bytes(cose[-1], 'big'))
            return alg, numbers.public_key()
    except (KeyError, TypeError, ValueError) as error:
        raise PasskeyError('bad COSE key') from error
    raise PasskeyError('unsupported algorithm')


def verify_assertion(public_key_cose, stored_count, client_data_raw,
                     auth_data_raw, signature, challenge, origin, rp_id):
    """الدخول - يُعيد العدّاد الجديد، أو يرفض."""
    _client_data(client_data_raw, 'webauthn.get', challenge, origin)
    _flags, sign_count = _auth_data(auth_data_raw, rp_id)
    cose, _end = cbor_decode(public_key_cose)
    alg, key = _cose_public_key(cose)
    signed = auth_data_raw + hashlib.sha256(client_data_raw).digest()
    try:
        if alg == ALG_ES256:
            key.verify(signature, signed, ec.ECDSA(hashes.SHA256()))
        else:
            key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as error:
        raise PasskeyError('bad signature') from error
    # عدّادٌ لا يتقدّم يعني نسخةً من المفتاح على جهازٍ آخر. والصفرُ من
    # الطرفين مقبول: مفاتيحُ آبل وجوجل المتزامنة لا تعدّ أصلاً.
    if sign_count and stored_count and sign_count <= stored_count:
        raise PasskeyError('cloned authenticator')
    return sign_count


# ----------------------------------------------------------------------
class QuickDeliveryDriverPasskey(models.Model):
    _name = 'quick.delivery.driver.passkey'
    _description = 'Driver passkey (fingerprint / face sign-in)'
    _order = 'create_date desc'

    driver_id = fields.Many2one('quick.delivery.driver', string='Driver',
                                required=True, index=True, ondelete='cascade')
    credential_id = fields.Char(string='Credential ID', required=True,
                                index=True, readonly=True)
    public_key = fields.Char(string='Public key', required=True,
                             readonly=True,
                             help='The public half only. The private key '
                                  'never leaves the phone.')
    sign_count = fields.Integer(string='Signature counter', readonly=True)
    device = fields.Char(string='Device', readonly=True)
    last_used = fields.Datetime(string='Last used', readonly=True)

    _credential_uniq = models.Constraint(
        'unique(credential_id)',
        'This passkey is already registered.',
    )


class QuickDeliveryDriver(models.Model):
    _inherit = 'quick.delivery.driver'

    passkey_ids = fields.One2many(
        'quick.delivery.driver.passkey', 'driver_id', string='Passkeys',
        groups='quick_delivery.group_qd_manager')
    passkey_count = fields.Integer(
        string='Fingerprint / face sign-in', compute='_compute_passkey_count',
        compute_sudo=True)
    passkey_challenge = fields.Char(
        copy=False, groups='quick_delivery.group_qd_manager')
    passkey_challenge_expiry = fields.Datetime(
        copy=False, groups='quick_delivery.group_qd_manager')

    def _compute_passkey_count(self):
        groups = self.env['quick.delivery.driver.passkey'].sudo()._read_group(
            [('driver_id', 'in', self.ids)], ['driver_id'], ['__count'])
        counts = {driver.id: count for driver, count in groups}
        for rec in self:
            rec.passkey_count = counts.get(rec.id, 0)

    def _qd_new_challenge(self):
        """تحدٍّ عشوائيٌّ لمرّةٍ واحدة ودقيقتين - يُمحى بعد استعماله."""
        self.ensure_one()
        challenge = b64url_encode(secrets.token_bytes(32))
        self.sudo().write({
            'passkey_challenge': challenge,
            'passkey_challenge_expiry': fields.Datetime.now()
            + timedelta(seconds=CHALLENGE_SECONDS),
        })
        return challenge

    def _qd_take_challenge(self):
        """يُعيد التحدّي الساري ويمحوه: لا يُعاد استعمالُ توقيعٍ مسجَّل."""
        self.ensure_one()
        me = self.sudo()
        challenge = me.passkey_challenge
        expiry = me.passkey_challenge_expiry
        me.write({'passkey_challenge': False,
                  'passkey_challenge_expiry': False})
        if not challenge or not expiry or expiry <= fields.Datetime.now():
            return False
        return challenge

    def _qd_register_passkey(self, client_data, attestation, origin, rp_id,
                             device=None):
        self.ensure_one()
        Passkey = self.env['quick.delivery.driver.passkey'].sudo()
        if Passkey.search_count([('driver_id', '=', self.id)]) \
                >= MAX_PASSKEYS:
            raise UserError(_('You already have %s devices with '
                              'fingerprint sign-in. Remove one first.')
                            % MAX_PASSKEYS)
        credential_id, cose, count = verify_registration(
            client_data, attestation, self._qd_take_challenge(), origin,
            rp_id)
        encoded = b64url_encode(credential_id)
        if Passkey.search_count([('credential_id', '=', encoded)]):
            raise PasskeyError('already registered')
        return Passkey.create({
            'driver_id': self.id,
            'credential_id': encoded,
            'public_key': base64.b64encode(cose).decode('ascii'),
            'sign_count': count,
            'device': (device or '')[:120],
        })

    def _qd_passkey_login(self, credential_id, client_data, auth_data,
                          signature, origin, rp_id):
        """يتحقّق من توقيع الجوال - ولا يفتح الجلسة بنفسه."""
        self.ensure_one()
        challenge = self._qd_take_challenge()
        passkey = self.env['quick.delivery.driver.passkey'].sudo().search([
            ('driver_id', '=', self.id),
            ('credential_id', '=', str(credential_id or '')),
        ], limit=1)
        if not passkey:
            raise PasskeyError('unknown passkey')
        count = verify_assertion(
            base64.b64decode(passkey.public_key), passkey.sign_count,
            client_data, auth_data, signature, challenge, origin, rp_id)
        passkey.write({'sign_count': count,
                       'last_used': fields.Datetime.now()})
        return passkey

    def action_revoke_sessions(self):
        """جوالٌ مفقود: تُنهى جلساته ويُمحى مفتاحُ بصمته معها - فالمفتاحُ
        في الجوال المفقود نفسه."""
        self.env['quick.delivery.driver.passkey'].sudo().search(
            [('driver_id', 'in', self.ids)]).unlink()
        return super().action_revoke_sessions()

    def action_remove_passkeys(self):
        self.env['quick.delivery.driver.passkey'].sudo().search(
            [('driver_id', 'in', self.ids)]).unlink()
        return True

    @api.model
    def _qd_passkey_driver(self, phone):
        """المندوبُ النشط بهذا الجوال ممّن فعّل البصمة - أو لا أحد."""
        key = self._phone_key(phone)
        if not key:
            return self.browse()
        driver = self.sudo().search([('login_key', '=', key)], limit=1)
        if not driver or not driver.passkey_count:
            return self.browse()
        return driver
