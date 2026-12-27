# -*- coding: utf-8 -*-
"""الدخول بالبصمة أو بالوجه (WebAuthn).

الاختبارُ يصنع ما يصنعه الجوال بالضبط: زوجَ مفاتيح P-256، وبياناتِ
المُصادِق، وتوقيعاً على التحدّي - ثم يتحقّق أن الخادم يقبل الصحيح
ويرفض كلَّ تلاعب: تحدٍّ آخر، أصلٌ آخر، توقيعٌ مُعدَّل، وإعادةُ توقيعٍ
مسجَّل.
"""
import hashlib
import json
import os
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.quick_delivery.models.passkey import (
    PasskeyError, b64url_decode, b64url_encode, cbor_decode)

ORIGIN = 'https://driver.example.test'
RP_ID = 'driver.example.test'


def cbor(value):
    """مُرمِّز CBOR صغير للاختبار وحده."""
    def head(major, arg):
        if arg < 24:
            return bytes([major << 5 | arg])
        for info, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
            if arg < 1 << (8 * size):
                return bytes([major << 5 | info]) + arg.to_bytes(size, 'big')
        raise ValueError(arg)
    if isinstance(value, bool):
        return bytes([0xF5 if value else 0xF4])
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        raw = value.encode('utf-8')
        return head(3, len(raw)) + raw
    if isinstance(value, list):
        return head(4, len(value)) + b''.join(cbor(item) for item in value)
    if isinstance(value, dict):
        return head(5, len(value)) + b''.join(
            cbor(key) + cbor(item) for key, item in value.items())
    raise TypeError(value)


class FakePhone:
    """جوالٌ بمفتاحٍ واحد - يسجّل ويوقّع كما يفعل آيفون وأندرويد."""

    def __init__(self, rp_id=RP_ID, origin=ORIGIN):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = b'cred-' + os.urandom(8).hex().encode()
        self.rp_id = rp_id
        self.origin = origin
        self.count = 0

    def _cose(self):
        numbers = self.key.public_key().public_numbers()
        return cbor({1: 2, 3: -7, -1: 1,
                     -2: numbers.x.to_bytes(32, 'big'),
                     -3: numbers.y.to_bytes(32, 'big')})

    def _client(self, kind, challenge, origin=None):
        return json.dumps({'type': kind, 'challenge': challenge,
                           'origin': origin or self.origin}).encode()

    def register(self, challenge, flags=0x45):
        auth = (hashlib.sha256(self.rp_id.encode()).digest()
                + bytes([flags]) + struct.pack('>I', 0)
                + b'\0' * 16 + struct.pack('>H', len(self.credential_id))
                + self.credential_id + self._cose())
        attestation = cbor({'fmt': 'none', 'attStmt': {}, 'authData': auth})
        return self._client('webauthn.create', challenge), attestation

    def sign(self, challenge, origin=None, flags=0x05):
        self.count += 1
        auth = (hashlib.sha256(self.rp_id.encode()).digest()
                + bytes([flags]) + struct.pack('>I', self.count))
        client = self._client('webauthn.get', challenge, origin)
        signature = self.key.sign(auth + hashlib.sha256(client).digest(),
                                  ec.ECDSA(hashes.SHA256()))
        return client, auth, signature

    @property
    def id(self):
        return b64url_encode(self.credential_id)


@tagged('post_install', '-at_install')
class TestPasskeyModel(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب البصمة', 'phone': '0556660301', 'pin': '7391'})

    def _register(self, phone):
        client, attestation = phone.register(self.driver._qd_new_challenge())
        return self.driver._qd_register_passkey(client, attestation, ORIGIN,
                                                RP_ID, device='iPhone')

    def _login(self, phone, **kwargs):
        client, auth, signature = phone.sign(
            kwargs.pop('challenge', None) or self.driver._qd_new_challenge(),
            **kwargs)
        return self.driver._qd_passkey_login(phone.id, client, auth,
                                             signature, ORIGIN, RP_ID)

    def test_cbor_round_trip(self):
        value = {'a': [1, -7, b'\x01\x02'], 3: True, -1: 'نص'}
        decoded, end = cbor_decode(cbor(value))
        self.assertEqual(decoded, value)
        self.assertEqual(end, len(cbor(value)))
        with self.assertRaises(PasskeyError):
            cbor_decode(b'\x5a\x00\x00\x00\x10abc')

    def test_register_then_sign_in(self):
        phone = FakePhone()
        passkey = self._register(phone)
        self.assertEqual(passkey.credential_id, phone.id)
        self.assertEqual(self.driver.passkey_count, 1)
        self.assertNotIn('PRIVATE', passkey.public_key)
        used = self._login(phone)
        self.assertEqual(used, passkey)
        self.assertEqual(passkey.sign_count, 1)
        self.assertTrue(passkey.last_used)

    def test_a_signature_is_never_accepted_twice(self):
        phone = FakePhone()
        self._register(phone)
        challenge = self.driver._qd_new_challenge()
        client, auth, signature = phone.sign(challenge)
        self.driver._qd_passkey_login(phone.id, client, auth, signature,
                                      ORIGIN, RP_ID)
        with self.assertRaises(PasskeyError):
            self.driver._qd_passkey_login(phone.id, client, auth, signature,
                                          ORIGIN, RP_ID)

    def test_tampering_is_refused(self):
        phone = FakePhone()
        self._register(phone)
        # تحدٍّ لم يُصدره الخادم.
        self.driver._qd_new_challenge()
        with self.assertRaises(PasskeyError):
            self._login(phone, challenge=b64url_encode(b'x' * 32))
        # موقعٌ مزوَّر يشبه موقعنا.
        with self.assertRaises(PasskeyError):
            self._login(phone, origin='https://driver.example.test.evil')
        # بلا تحقّقٍ من صاحب الجوال (لا بصمة ولا وجه).
        with self.assertRaises(PasskeyError):
            self._login(phone, flags=0x01)
        # توقيعٌ مُعدَّل.
        challenge = self.driver._qd_new_challenge()
        client, auth, signature = phone.sign(challenge)
        broken = signature[:-1] + bytes([signature[-1] ^ 1])
        with self.assertRaises(PasskeyError):
            self.driver._qd_passkey_login(phone.id, client, auth, broken,
                                          ORIGIN, RP_ID)
        # مفتاحُ جوالٍ آخر لم يُسجَّل.
        with self.assertRaises(PasskeyError):
            self._login(FakePhone())

    def test_registration_needs_user_verification_and_our_site(self):
        phone = FakePhone()
        client, attestation = phone.register(self.driver._qd_new_challenge(),
                                             flags=0x41)
        with self.assertRaises(PasskeyError):
            self.driver._qd_register_passkey(client, attestation, ORIGIN,
                                             RP_ID)
        other = FakePhone(rp_id='evil.test')
        client, attestation = other.register(self.driver._qd_new_challenge())
        with self.assertRaises(PasskeyError):
            self.driver._qd_register_passkey(client, attestation, ORIGIN,
                                             RP_ID)

    def test_ending_sessions_removes_the_passkeys(self):
        self._register(FakePhone())
        self.driver.action_revoke_sessions()
        self.assertEqual(self.driver.passkey_count, 0)


@tagged('post_install', '-at_install')
class TestPasskeyApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.driver = cls.env['quick.delivery.driver'].create({
            'name': 'مندوب بصمة HTTP', 'phone': '0556660302', 'pin': '8264'})
        cls.env.cr.flush()

    def _post(self, url, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        return self.url_open(url, data=json.dumps(body or {}).encode('utf-8'),
                             headers=headers)

    def _phone(self):
        base = self.base_url()
        host = base.split('://', 1)[1].split(':')[0]
        return FakePhone(rp_id=host, origin=base)

    def test_full_flow_from_pin_to_fingerprint(self):
        login = self._post('/api/v1/driver/login',
                           {'phone': '0556660302', 'pin': '8264'}).json()
        token = login['token']
        phone = self._phone()

        options = self._post('/api/v1/driver/passkey/register/options', {},
                             token).json()['publicKey']
        self.assertEqual(options['rp']['id'], phone.rp_id)
        self.assertEqual(options['authenticatorSelection']['userVerification'],
                         'required')
        client, attestation = phone.register(options['challenge'])
        done = self._post('/api/v1/driver/passkey/register', {
            'clientDataJSON': b64url_encode(client),
            'attestationObject': b64url_encode(attestation),
            'device': 'iPhone'}, token)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()['credential_id'], phone.id)

        options = self._post('/api/v1/driver/passkey/login/options',
                             {'phone': '0556660302'}).json()['publicKey']
        self.assertEqual([item['id'] for item in options['allowCredentials']],
                         [phone.id])
        client, auth, signature = phone.sign(options['challenge'])
        signed_in = self._post('/api/v1/driver/passkey/login', {
            'phone': '0556660302', 'id': phone.id,
            'clientDataJSON': b64url_encode(client),
            'authenticatorData': b64url_encode(auth),
            'signature': b64url_encode(signature)})
        self.assertEqual(signed_in.status_code, 200, signed_in.text)
        new_token = signed_in.json()['token']
        state = self._post('/api/v1/driver/state', {}, new_token)
        self.assertEqual(state.status_code, 200, state.text)

        profile = self._post('/api/v1/driver/profile', {}, new_token).json()
        self.assertEqual(len(profile['passkeys']), 1)
        self.assertEqual(profile['phone_tail'], '0302')

    def test_a_forged_signature_is_refused_and_counted(self):
        token = self._post('/api/v1/driver/login',
                           {'phone': '0556660302', 'pin': '8264'}
                           ).json()['token']
        phone = self._phone()
        options = self._post('/api/v1/driver/passkey/register/options', {},
                             token).json()['publicKey']
        client, attestation = phone.register(options['challenge'])
        self._post('/api/v1/driver/passkey/register', {
            'clientDataJSON': b64url_encode(client),
            'attestationObject': b64url_encode(attestation)}, token)

        options = self._post('/api/v1/driver/passkey/login/options',
                             {'phone': '0556660302'}).json()['publicKey']
        intruder = self._phone()
        intruder.credential_id = b64url_decode(phone.id)
        client, auth, signature = intruder.sign(options['challenge'])
        refused = self._post('/api/v1/driver/passkey/login', {
            'phone': '0556660302', 'id': phone.id,
            'clientDataJSON': b64url_encode(client),
            'authenticatorData': b64url_encode(auth),
            'signature': b64url_encode(signature)})
        self.assertEqual(refused.status_code, 401)
        self.assertEqual(refused.json().get('code'), 'passkey_refused')
        self.driver.invalidate_recordset()
        self.assertEqual(self.driver.login_fail_count, 1)

    def test_no_passkey_no_options(self):
        response = self._post('/api/v1/driver/passkey/login/options',
                              {'phone': '0500000000'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json().get('code'), 'passkey_off')
