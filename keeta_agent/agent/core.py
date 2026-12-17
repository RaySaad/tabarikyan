# -*- coding: utf-8 -*-
"""قلب الوكيل: الجدولة والحالة والسجل - ما تعرضه الواجهة وما يُبلَّغ لأودو."""
import asyncio
import collections
import datetime as dt
import logging
import time

from .keeta import (KeetaBrowser, KeetaSync, LoginRequired, PortalError,
                    riyadh_today)
from .odoo import OdooClient, OdooError

_logger = logging.getLogger(__name__)

MAX_BACKFILL_DAYS = 62


class Agent:
    def __init__(self, config, headless=True):
        self.config = config
        self.browser = KeetaBrowser(config.profile_dir, config['portal_url'],
                                    headless=headless)
        self.logs = collections.deque(maxlen=500)
        self.lock = asyncio.Lock()
        self.state = {
            'portal': 'unknown',     # unknown | ok | login | error
            'odoo': 'unknown',       # unknown | ok | error
            'running': False,
            'message': '',
            'last_run': None,
            'last_success': None,
            'next_run': None,
            'last_summary': None,
        }
        self._task = None
        self._poll_task = None
        self._next = time.time() + 20   # مهلةٌ لتسجيل الدخول بعد التشغيل

    # ------------------------------------------------------------------ السجل
    def log(self, text, level='info'):
        stamp = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.logs.append({'at': stamp, 'level': level, 'text': text})
        getattr(_logger, 'warning' if level == 'error' else 'info')(text)

    def odoo(self):
        return OdooClient(self.config['odoo_url'], self.config['token'])

    # ------------------------------------------------------------------ الدورة
    async def start(self):
        await self.browser.start()
        self.log('browser started - %s' % self.browser.view_url)
        self._task = asyncio.create_task(self._loop())
        self._poll_task = asyncio.create_task(self._poll_loop())

    async def stop(self):
        for task in (self._task, self._poll_task):
            if task:
                task.cancel()
        await self.browser.stop()

    def schedule_now(self):
        self._next = time.time()

    async def _loop(self):
        while True:
            try:
                interval = max(5, int(self.config['interval_minutes'] or 30))
                if self.config['paused']:
                    self.state['next_run'] = None
                elif time.time() >= self._next:
                    self._next = time.time() + interval * 60
                    await self.run_cycle()
                if not self.config['paused']:
                    self.state['next_run'] = dt.datetime.fromtimestamp(
                        self._next).strftime('%Y-%m-%d %H:%M:%S')
            except asyncio.CancelledError:
                raise
            except Exception as exc:   # الحلقة لا تموت بخطأٍ واحد
                self.log('unexpected error: %s' % exc, 'error')
            await asyncio.sleep(2)

    async def _poll_loop(self, every=60):
        """كل دقيقة: هل ضُغط «تحديث الآن» في أودو؟ - ولو كانت المزامنة موقوفة،
        فالطلب الصريح من أودو يُلبّى."""
        while True:
            await asyncio.sleep(every)
            odoo = self.odoo()
            if not odoo.ready or self.lock.locked():
                continue
            try:
                if await odoo.poll():
                    self.log('update requested from Odoo')
                    asyncio.create_task(self.run_cycle())
            except OdooError:
                pass   # الدورة العادية تسجّل أخطاء أودو، فلا تكرار كل دقيقة
            except asyncio.CancelledError:
                raise

    def default_days(self):
        today = riyadh_today()
        back = max(0, min(7, int(self.config['days_back'] or 0)))
        return [today - dt.timedelta(days=n) for n in range(back, -1, -1)]

    async def run_cycle(self, days=None):
        if self.lock.locked():
            self.log('a sync is already running')
            return None
        async with self.lock:
            self.state['running'] = True
            self.state['last_run'] = dt.datetime.now().strftime(
                '%Y-%m-%d %H:%M:%S')
            odoo = self.odoo()
            try:
                if not odoo.ready:
                    raise OdooError('set the Odoo URL and agent token in '
                                    'Settings')
                summary = await KeetaSync(self.browser, self.log).run(
                    days or self.default_days(), odoo)
                await odoo.status('ok')
                self.state.update(portal='ok', odoo='ok', message='',
                                  last_summary=summary,
                                  last_success=self.state['last_run'])
                self.log('sync finished')
                return summary
            except LoginRequired as exc:
                self.state.update(portal='login', message=str(exc))
                self.log('sign in to the portal from the Browser tab: %s'
                         % exc, 'error')
                await self._report(odoo, 'login', str(exc))
            except PortalError as exc:
                self.state.update(portal='error', message=str(exc))
                self.log('portal: %s' % exc, 'error')
                await self._report(odoo, 'error', str(exc))
            except OdooError as exc:
                self.state.update(odoo='error', message=str(exc))
                self.log('Odoo: %s' % exc, 'error')
            finally:
                self.state['running'] = False
            return None

    async def _report(self, odoo, state, message):
        """يُبلغ أودو بالمشكلة فتظهر في لوحته - وفشلُ الإبلاغ نفسه يُسجَّل."""
        try:
            if odoo.ready:
                await odoo.status(state, message)
                self.state['odoo'] = 'ok'
        except OdooError as exc:
            self.state['odoo'] = 'error'
            self.log('Odoo: %s' % exc, 'error')

    async def backfill(self, date_from, date_to):
        if date_to < date_from:
            raise ValueError('the end date is before the start date')
        count = (date_to - date_from).days + 1
        if count > MAX_BACKFILL_DAYS:
            raise ValueError('at most %d days at once' % MAX_BACKFILL_DAYS)
        days = [date_from + dt.timedelta(days=n) for n in range(count)]
        self.log('backfill %s → %s (%d days)' % (date_from, date_to, count))
        return await self.run_cycle(days)

    async def test_odoo(self):
        try:
            await self.odoo().status(
                'ok' if self.state['portal'] in ('ok', 'unknown')
                else self.state['portal'], 'connection test')
            self.state['odoo'] = 'ok'
            return True, ''
        except OdooError as exc:
            self.state['odoo'] = 'error'
            return False, str(exc)

    def snapshot(self):
        return dict(self.state, view_url=self.browser.view_url,
                    config=self.config.public())
