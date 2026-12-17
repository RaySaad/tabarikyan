# -*- coding: utf-8 -*-
"""المتصفح وسحب البيانات من بوابة Keeta.

كل طلبٍ يُرسَل **من داخل صفحة البوابة المسجّل دخولها** - بـfetch الصفحة
نفسها - تماماً كما تطلب الصفحة بياناتها حين تفتحها أنت. فلا التفاف على
حماية البوابة، ولا كلمة مرور تُحفظ: تسجّل الدخول بنفسك مرةً من الواجهة،
والجلسة تبقى في ملف المتصفح.

المفاتيح المؤكَّدة من البوابة (2026-12-16):
- المناديب: POST /api/s/peisong/staff/list/query
  {..., "supplierId": N, "paging": {"offset", "limit"}} ← data.staffInfoList
- الحضور:  POST /api/s/peisong/rideroms/atten/statistics/list
  {"siteIds": [...], "supplierId": N, "startDate": ms, "endDate": ms,
   "paging": {...}} ← data.attendanceStatisticsSingleDayInfos (لليوم الواحد)
"""
import asyncio
import datetime as dt
import json
import logging

from playwright.async_api import Error as PWError, async_playwright

_logger = logging.getLogger(__name__)

STAFF_API = '/api/s/peisong/staff/list/query'
ATTENDANCE_API = '/api/s/peisong/rideroms/atten/statistics/list'
RIYADH = dt.timezone(dt.timedelta(hours=3))   # بلا توقيتٍ صيفي
VIEWPORT = {'width': 1280, 'height': 800}
PAGE_LIMIT = 100
MAX_PAGES = 500
LOGIN_HINTS = ('login', 'passport', 'signin', 'sso')


class LoginRequired(Exception):
    """جلسة البوابة غير موجودة أو انتهت: يلزم تسجيل الدخول من الواجهة."""


class PortalError(Exception):
    """البوابة ردّت بما لا يُفهم أو برفض."""


def day_start_ms(day):
    """منتصف ليل اليوم بتوقيت الرياض، بالملّي ثانية - كما ترسله البوابة."""
    start = dt.datetime(day.year, day.month, day.day, tzinfo=RIYADH)
    return int(start.timestamp() * 1000)


def riyadh_today():
    return dt.datetime.now(RIYADH).date()


def first_list(data, preferred=()):
    """قائمة السجلات في data: بالاسم المعروف أولاً، ثم أول قائمة قواميس."""
    if not isinstance(data, dict):
        return []
    for key in preferred:
        if isinstance(data.get(key), list):
            return data[key]
    for value in data.values():
        if isinstance(value, list) and all(isinstance(v, dict) for v in value):
            return value
    return []


def site_ids_from_staff(rows):
    ids = set()
    for row in rows:
        for site in row.get('bindSiteList') or []:
            if isinstance(site, dict) and site.get('siteId') is not None:
                ids.add(site['siteId'])
    return sorted(ids)


class KeetaBrowser:
    """متصفحٌ واحد بملفٍّ محفوظ: صفحةٌ للعرض في الواجهة، وصفحاتٌ مؤقتة للسحب
    تتشارك الجلسة نفسها."""

    def __init__(self, profile_dir, portal_url, headless=True):
        self.profile_dir = str(profile_dir)
        self.portal_url = portal_url
        self.headless = headless
        self._pw = None
        self.ctx = None
        self.view = None

    async def start(self):
        self._pw = await async_playwright().start()
        try:
            # channel=chromium: وضع headless الجديد، متصفحٌ كامل لا نسخةٌ مقلّصة.
            self.ctx = await self._pw.chromium.launch_persistent_context(
                self.profile_dir, headless=self.headless, channel='chromium',
                viewport=VIEWPORT, locale='en-US', accept_downloads=False)
        except PWError:
            self.ctx = await self._pw.chromium.launch_persistent_context(
                self.profile_dir, headless=self.headless, viewport=VIEWPORT,
                locale='en-US', accept_downloads=False)
        self.view = self.ctx.pages[0] if self.ctx.pages \
            else await self.ctx.new_page()
        await self.goto_view(self.portal_url)

    async def stop(self):
        try:
            if self.ctx:
                await self.ctx.close()
        finally:
            if self._pw:
                await self._pw.stop()

    async def goto_view(self, url):
        try:
            await self.view.goto(url, wait_until='domcontentloaded',
                                 timeout=45000)
        except PWError as exc:
            _logger.warning('cannot open %s: %s', url, exc)

    @property
    def view_url(self):
        return self.view.url if self.view else ''

    async def screenshot(self):
        return await self.view.screenshot(type='jpeg', quality=60,
                                          timeout=10000)

    async def send_input(self, event):
        """أحداث الواجهة على صفحة العرض: الإحداثيات بنقاط الصفحة (1280×800)."""
        kind = event.get('type')
        mouse, keyboard = self.view.mouse, self.view.keyboard
        x = float(event.get('x') or 0)
        y = float(event.get('y') or 0)
        if kind == 'click':
            await mouse.click(x, y)
        elif kind == 'dblclick':
            await mouse.dblclick(x, y)
        elif kind == 'move':
            await mouse.move(x, y)
        elif kind == 'drag':
            await mouse.move(x, y)
            await mouse.down()
            await mouse.move(float(event.get('x2') or x),
                             float(event.get('y2') or y), steps=12)
            await mouse.up()
        elif kind == 'scroll':
            await mouse.move(x, y)
            await mouse.wheel(0, float(event.get('dy') or 0))
        elif kind == 'type':
            await keyboard.type(str(event.get('text') or '')[:500])
        elif kind == 'key':
            await keyboard.press(str(event.get('key') or '')[:40])
        else:
            raise ValueError('unknown input %r' % kind)


class KeetaSync:
    """دورة سحب: المناديب ثم حضور الأيام المطلوبة، كلُّها من صفحةٍ مؤقتة."""

    def __init__(self, browser, log):
        self.browser = browser
        self.log = log

    async def _open(self):
        page = await self.browser.ctx.new_page()
        captured = asyncio.get_running_loop().create_future()

        def on_request(req):
            if STAFF_API in req.url and req.method == 'POST' \
                    and not captured.done():
                captured.set_result((req.frame, req.post_data))

        page.on('request', on_request)
        try:
            await page.goto(self.browser.portal_url,
                            wait_until='domcontentloaded', timeout=45000)
        except PWError as exc:
            await page.close()
            raise PortalError('the portal did not open: %s'
                              % str(exc).splitlines()[0]) from exc
        if any(h in page.url.lower() for h in LOGIN_HINTS):
            await page.close()
            raise LoginRequired('the portal asks to sign in')
        try:
            frame, body = await asyncio.wait_for(captured, 40)
        except asyncio.TimeoutError:
            url = page.url.lower()
            await page.close()
            if any(h in url for h in LOGIN_HINTS):
                raise LoginRequired('the portal asks to sign in')
            raise PortalError('the couriers page did not request its list - '
                              'sign in again or check the portal URL')
        try:
            template = json.loads(body or '{}')
        except ValueError:
            template = {}
        if not template.get('supplierId'):
            await page.close()
            raise PortalError('the couriers request has no supplierId')
        return page, frame, template

    async def _call(self, frame, path, body):
        try:
            result = await frame.evaluate(
                """async ([path, body]) => {
                    const r = await fetch(path, {method: 'POST',
                        credentials: 'include',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(body)});
                    return {status: r.status, text: await r.text()};
                }""", [path, body])
        except PWError as exc:
            raise PortalError('the portal page closed: %s'
                              % str(exc).splitlines()[0]) from exc
        if result['status'] in (401, 403):
            raise LoginRequired('the portal session has expired')
        try:
            data = json.loads(result['text'])
        except ValueError:
            if '<html' in result['text'][:500].lower():
                raise LoginRequired('the portal answered with a sign-in page')
            raise PortalError('the portal answered HTTP %s'
                              % result['status'])
        if data.get('code') not in (0, None):
            message = str(data.get('msg') or data.get('message') or '')
            if any(h in message.lower() for h in ('login', 'token', 'auth')):
                raise LoginRequired(message or 'the portal session expired')
            raise PortalError('portal code %s: %s'
                              % (data.get('code'), message[:200]))
        return data.get('data') or {}

    async def _all_pages(self, frame, path, body, preferred):
        rows, offset, limit = [], 0, PAGE_LIMIT
        for _page in range(MAX_PAGES):
            request = dict(body, paging={'offset': offset, 'limit': limit})
            try:
                data = await self._call(frame, path, request)
            except PortalError:
                # بعض القوائم تحدّ الصفحة بعشرين: نرجع إليها مرةً واحدة.
                if offset == 0 and limit > 20:
                    limit = 20
                    continue
                raise
            batch = first_list(data, preferred)
            rows.extend(batch)
            offset += limit
            total = data.get('total')
            if not batch or len(batch) < limit \
                    or (isinstance(total, int) and offset >= total):
                break
        return rows

    async def run(self, days, odoo):
        """يسحب ويرسل. يعيد ملخصاً: {'staff': n, 'days': {date: n}}."""
        page, frame, template = await self._open()
        try:
            staff = await self._all_pages(frame, STAFF_API, template,
                                          ('staffInfoList',))
            self.log('couriers: %d rows from the portal' % len(staff))
            result = await odoo.send({'kind': 'staff', 'rows': staff})
            self.log('couriers sent to Odoo: %s created, %s updated, '
                     '%s errors' % (result.get('created'),
                                    result.get('updated'),
                                    result.get('errors')))
            if result.get('errors') and result.get('first_error'):
                self.log('Odoo says: %s' % result['first_error'], 'error')
            summary = {'staff': len(staff), 'days': {}}
            sites = site_ids_from_staff(staff)
            if not sites:
                self.log('no stores found on the couriers - attendance '
                         'skipped')
                return summary
            for day in days:
                start = day_start_ms(day)
                body = {'siteIds': sites, 'riderName': '',
                        'supplierId': template['supplierId'],
                        'vehicleType': None,
                        'startDate': start, 'endDate': start}
                rows = await self._all_pages(
                    frame, ATTENDANCE_API, body,
                    ('attendanceStatisticsSingleDayInfos',))
                result = await odoo.send({'kind': 'daily',
                                          'date': day.isoformat(),
                                          'rows': rows})
                summary['days'][day.isoformat()] = len(rows)
                self.log('attendance %s: %d rows, %s errors in Odoo'
                         % (day.isoformat(), len(rows), result.get('errors')))
                if result.get('errors') and result.get('first_error'):
                    self.log('Odoo says: %s' % result['first_error'],
                             'error')
            return summary
        finally:
            await page.close()

