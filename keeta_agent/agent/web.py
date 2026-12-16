# -*- coding: utf-8 -*-
"""واجهة الوكيل: صفحة ويب عربية تتحكم به وتعرض متصفحه.

الواجهة تتحكم بجلسة Keeta مسجّلة الدخول، فحمايتها جادّة:
- تستمع على 127.0.0.1 وحده افتراضاً: من الخادم تُفتح عبر نفق SSH.
- كلمة مرور (PBKDF2) تُضبط أول مرة من الجهاز نفسه فقط.
- كوكي جلسةٍ عشوائي HttpOnly وSameSite=Strict، وكل POST يشترط ترويسة
  X-Agent: موقعٌ آخر لا يرسلها بلا إذن CORS، فلا تزوير طلبات.
- محاولات كلمة المرور الخاطئة تُبطئ.
"""
import asyncio
import datetime as dt
import ipaddress
import secrets
import time
from pathlib import Path

from aiohttp import web

STATIC = Path(__file__).parent / 'static'
COOKIE = 'keeta_agent_session'
SESSION_HOURS = 12
OPEN_PATHS = {'/', '/api/auth', '/api/login', '/api/setup',
              '/static/app.js', '/static/app.css'}


def _is_local(request):
    try:
        return ipaddress.ip_address(request.remote or '').is_loopback
    except ValueError:
        return False


class AgentWeb:
    def __init__(self, agent):
        self.agent = agent
        self.sessions = {}      # token → انتهاء الصلاحية
        self.failures = {}      # ip → (عدد، آخر محاولة)

    # ------------------------------------------------------------- الحماية
    def _session_ok(self, request):
        token = request.cookies.get(COOKIE)
        expiry = self.sessions.get(token or '')
        if not expiry or expiry < time.time():
            self.sessions.pop(token or '', None)
            return False
        return True

    @web.middleware
    async def guard(self, request, handler):
        if request.method == 'POST' and request.headers.get('X-Agent') != '1':
            return web.json_response({'error': 'missing header'}, status=403)
        if request.path not in OPEN_PATHS and not self._session_ok(request):
            return web.json_response({'error': 'login required'}, status=401)
        response = await handler(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    def _new_session(self, response):
        token = secrets.token_urlsafe(32)
        self.sessions[token] = time.time() + SESSION_HOURS * 3600
        response.set_cookie(COOKIE, token, httponly=True, samesite='Strict',
                            max_age=SESSION_HOURS * 3600)

    # ------------------------------------------------------------- الصفحات
    async def index(self, request):
        return web.FileResponse(STATIC / 'index.html')

    async def auth(self, request):
        return web.json_response({
            'has_password': self.agent.config.has_password,
            'logged_in': self._session_ok(request),
            'local': _is_local(request),
        })

    async def setup(self, request):
        """كلمة المرور الأولى من الجهاز نفسه وحده: لا يسبقك إليها غريب."""
        if self.agent.config.has_password:
            return web.json_response({'error': 'already set'}, status=409)
        if not _is_local(request):
            return web.json_response({'error': 'set it from the server'},
                                     status=403)
        data = await request.json()
        try:
            self.agent.config.set_password(data.get('password'))
        except ValueError as exc:
            return web.json_response({'error': str(exc)}, status=400)
        response = web.json_response({'ok': True})
        self._new_session(response)
        return response

    async def login(self, request):
        ip = request.remote or '?'
        count, last = self.failures.get(ip, (0, 0))
        if count >= 5 and time.time() - last < 60:
            return web.json_response({'error': 'too many attempts - wait a '
                                      'minute'}, status=429)
        data = await request.json()
        if not self.agent.config.check_password(data.get('password')):
            self.failures[ip] = (count + 1, time.time())
            await asyncio.sleep(1)
            return web.json_response({'error': 'wrong password'}, status=401)
        self.failures.pop(ip, None)
        response = web.json_response({'ok': True})
        self._new_session(response)
        return response

    async def logout(self, request):
        self.sessions.pop(request.cookies.get(COOKIE, ''), None)
        response = web.json_response({'ok': True})
        response.del_cookie(COOKIE)
        return response

    # ------------------------------------------------------------- الحالة
    async def status(self, request):
        return web.json_response(dict(self.agent.snapshot(),
                                      logs=list(self.agent.logs)[-200:]))

    async def save_config(self, request):
        data = await request.json()
        values = {}
        if 'odoo_url' in data:
            url = str(data['odoo_url'] or '').strip().rstrip('/')
            if url and not url.startswith(('https://', 'http://')):
                return web.json_response(
                    {'error': 'the Odoo URL must start with https://'},
                    status=400)
            values['odoo_url'] = url
        if data.get('token'):
            values['token'] = str(data['token']).strip()
        for key, low, high in (('interval_minutes', 5, 1440),
                               ('days_back', 0, 7)):
            if key in data:
                try:
                    values[key] = max(low, min(high, int(data[key])))
                except (TypeError, ValueError):
                    return web.json_response({'error': '%s must be a number'
                                              % key}, status=400)
        if 'paused' in data:
            values['paused'] = bool(data['paused'])
        self.agent.config.update(values)
        self.agent.log('settings saved')
        return web.json_response({'ok': True,
                                  'config': self.agent.config.public()})

    async def test_odoo(self, request):
        ok, error = await self.agent.test_odoo()
        return web.json_response({'ok': ok, 'error': error})

    async def sync(self, request):
        if self.agent.lock.locked():
            return web.json_response({'error': 'a sync is already running'},
                                     status=409)
        asyncio.create_task(self.agent.run_cycle())
        return web.json_response({'ok': True})

    async def backfill(self, request):
        data = await request.json()
        try:
            start = dt.date.fromisoformat(data.get('date_from') or '')
            end = dt.date.fromisoformat(data.get('date_to') or '')
            if end < start or (end - start).days >= 62:
                raise ValueError
        except ValueError:
            return web.json_response({'error': 'choose a valid range of at '
                                      'most 62 days'}, status=400)
        if self.agent.lock.locked():
            return web.json_response({'error': 'a sync is already running'},
                                     status=409)
        asyncio.create_task(self.agent.backfill(start, end))
        return web.json_response({'ok': True})

    # ------------------------------------------------------------- المتصفح
    async def screen(self, request):
        try:
            image = await self.agent.browser.screenshot()
        except Exception as exc:
            return web.json_response({'error': str(exc)[:200]}, status=503)
        return web.Response(body=image, content_type='image/jpeg')

    async def input(self, request):
        data = await request.json()
        try:
            await self.agent.browser.send_input(data)
        except ValueError as exc:
            return web.json_response({'error': str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({'error': str(exc)[:200]}, status=503)
        return web.json_response({'ok': True})

    async def navigate(self, request):
        data = await request.json()
        url = str(data.get('url') or self.agent.config['portal_url']).strip()
        if not url.startswith(('https://', 'http://')):
            return web.json_response({'error': 'the address must start with '
                                      'https://'}, status=400)
        await self.agent.browser.goto_view(url)
        return web.json_response({'ok': True,
                                  'url': self.agent.browser.view_url})

    # ------------------------------------------------------------- التطبيق
    def app(self):
        app = web.Application(middlewares=[self.guard],
                              client_max_size=1024 * 1024)
        app.add_routes([
            web.get('/', self.index),
            web.get('/api/auth', self.auth),
            web.post('/api/setup', self.setup),
            web.post('/api/login', self.login),
            web.post('/api/logout', self.logout),
            web.get('/api/status', self.status),
            web.post('/api/config', self.save_config),
            web.post('/api/test-odoo', self.test_odoo),
            web.post('/api/sync', self.sync),
            web.post('/api/backfill', self.backfill),
            web.get('/api/screen', self.screen),
            web.post('/api/input', self.input),
            web.post('/api/navigate', self.navigate),
            web.static('/static', STATIC),
        ])
        return app
