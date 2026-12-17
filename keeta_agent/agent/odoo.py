# -*- coding: utf-8 -*-
"""الإرسال إلى مدخل الموديول courier_kpi في أودو."""
import aiohttp


class OdooError(Exception):
    pass


class OdooClient:
    def __init__(self, url, token, timeout=120):
        self.url = (url or '').strip().rstrip('/')
        self.token = (token or '').strip()
        self.timeout = aiohttp.ClientTimeout(total=timeout)

    @property
    def ready(self):
        return bool(self.url.startswith(('http://', 'https://'))
                    and self.token)

    async def poll(self):
        """هل طُلب تحديثٌ من زر أودو؟"""
        data = await self._post('/courier_kpi/agent/poll', {})
        return bool(data.get('sync'))

    async def send(self, payload):
        return await self._post('/courier_kpi/ingest', payload)

    async def _post(self, path, payload):
        if not self.ready:
            raise OdooError('Odoo URL or agent token is not set')
        headers = {'Authorization': 'Bearer %s' % self.token,
                   'Content-Type': 'application/json'}
        try:
            async with aiohttp.ClientSession(timeout=self.timeout) as session:
                async with session.post(self.url + path,
                                        json=payload, headers=headers,
                                        allow_redirects=False) as resp:
                    text = await resp.text()
                    if resp.status in (301, 302, 303, 307, 308):
                        raise OdooError('Odoo redirects to %s - use that URL'
                                        % resp.headers.get('Location'))
                    if resp.status == 401:
                        raise OdooError('Odoo refused the agent token')
                    try:
                        data = await resp.json(content_type=None)
                    except ValueError:
                        raise OdooError('Odoo answered HTTP %s: %s'
                                        % (resp.status, text[:200]))
                    if resp.status != 200 or not data.get('ok'):
                        raise OdooError(data.get('error')
                                        or 'HTTP %s' % resp.status)
                    return data
        except aiohttp.ClientError as exc:
            raise OdooError('cannot reach Odoo: %s' % exc) from exc

    async def status(self, state, message=''):
        return await self.send({'kind': 'status', 'state': state,
                                'message': message})
