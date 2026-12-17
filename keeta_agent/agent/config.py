# -*- coding: utf-8 -*-
"""الإعدادات وكلمة مرور الواجهة - في ملفٍ واحد بمجلد البيانات.

رمز الوكيل يُحفظ هنا لأن الوكيل يحتاجه في كل دورة بلا إنسان. فالملف
يُقيَّد بصاحبه على Linux (600)، ومجلد البيانات لا يُشارك: فيه أيضاً جلسة
البوابة.
"""
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

DEFAULTS = {
    'odoo_url': '',
    'token': '',
    'portal_url': 'https://courier-keemart.mykeeta.com/courier/ehr/list.html',
    'interval_minutes': 120,   # كل ساعتين، وزرُّ أودو للتحديث الفوري
    'days_back': 1,           # اليوم + أمس: أمسُ يكتمل في البوابة متأخراً
    'paused': False,
    'password_hash': '',
}

PBKDF2_ROUNDS = 240_000


class Config:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / 'config.json'
        self.data = dict(DEFAULTS)
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text('utf-8')))

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def update(self, values):
        self.data.update(values)
        self.save()

    def save(self):
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                       'utf-8')
        if os.name != 'nt':
            os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    @property
    def profile_dir(self):
        return self.dir / 'browser'

    def public(self):
        """ما يُعرض في الواجهة: الرمز لا يُعاد كاملاً أبداً."""
        token = self['token'] or ''
        return {
            'odoo_url': self['odoo_url'],
            'token_set': bool(token),
            'token_hint': ('…' + token[-4:]) if token else '',
            'portal_url': self['portal_url'],
            'interval_minutes': self['interval_minutes'],
            'days_back': self['days_back'],
            'paused': self['paused'],
        }

    # ------------------------------------------------------------ كلمة المرور
    @property
    def has_password(self):
        return bool(self['password_hash'])

    def set_password(self, password):
        if len(password or '') < 8:
            raise ValueError('password must be at least 8 characters')
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt,
                                     PBKDF2_ROUNDS)
        self.update({'password_hash': '%s$%s' % (salt.hex(), digest.hex())})

    def check_password(self, password):
        stored = self['password_hash'] or ''
        if '$' not in stored:
            return False
        salt, digest = stored.split('$', 1)
        candidate = hashlib.pbkdf2_hmac('sha256', (password or '').encode(),
                                        bytes.fromhex(salt), PBKDF2_ROUNDS)
        return hmac.compare_digest(candidate.hex(), digest)
