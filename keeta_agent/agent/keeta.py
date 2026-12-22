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
- التوصيل: صفحة /courier/board/delivery.html (انظر DeliveryBoard).
"""
import asyncio
import datetime as dt
import json
import logging
from collections import Counter
from urllib.parse import urljoin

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



# ---------------------------------------------------------------- لوحة التوصيل
# صفحة «Partner Delivery Dashboard» تطلب بياناتها بتوقيعٍ تضيفه بنفسها، ولا
# يُعاد إرسال طلبها. لذلك يشغّلها الوكيل كما تفعل أنت: يختار المدينة واليوم
# من عناصرها، ويقرأ الردود التي تحمّلها الصفحة لنفسها.
DELIVERY_PATH = '/courier/board/delivery.html'
JIMU_FRAME = '/jimu/data/osg-partner-delivery'
OSG_API = '/api/osg/getdetail/'
TREE_ID = '17452'       # شجرة المدن والمتاجر (bizLevel 1 = مدينة)
RIDERS_ID = '17675'     # مناديب المدينة في اليوم - فارغة = لا بيانات
COURIERS_ID = '17671'   # مؤشرات التوصيل لكل مندوب
DELIVERY_WAIT = 45      # ثوانٍ لكل (مدينة، يوم)


def city_names(staff):
    """مدن المناديب كما في قائمتهم: كل مندوبٍ يُسحب من مدينته."""
    names = {}
    for row in staff:
        name = ' '.join(str(row.get('cityName') or '').split())
        if name:
            names.setdefault(name.lower(), name)
    return sorted(names.values())


def label_rows(rows, metas):
    """يضيف إلى كل صفٍّ عناوين الأعمدة كما في ملف Download، بجانب رموزها."""
    labels = {m.get('fieldCode'): m.get('name') for m in metas or ()
              if isinstance(m, dict) and m.get('fieldCode') and m.get('name')}
    out = []
    for row in rows:
        row = dict(row)
        for code, label in labels.items():
            if code in row and label not in row:
                row[label] = row[code]
        out.append(row)
    return out


class DeliveryBoard:
    """يقرأ «Courier Delivery Indicators» لكل مدينةٍ ويوم."""

    def __init__(self, browser, log):
        self.browser = browser
        self.log = log
        self.cities = {}           # الاسم بحروفٍ صغيرة ← (المعرّف، الاسم)
        self.results = {}          # (cityId, YYYYMMDD) ← (الصفوف، metas)
        self._tasks = set()

    # --------------------------------------------------------- الردود
    def _on_response(self, response):
        if OSG_API in response.url:
            task = asyncio.ensure_future(self._read(response))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _read(self, response):
        report = response.url.split('?')[0].rstrip('/').rsplit('/', 1)[-1]
        try:
            body = json.loads(response.request.post_data or '{}')
            data = await response.json()
        except (PWError, ValueError, TypeError):
            return
        payload = data.get('data') or {}
        rows = payload.get('body') or []
        if report == TREE_ID and data.get('code') == 0:
            for node in rows:
                if str(node.get('bizLevel')) == '1' and node.get('name'):
                    name = ' '.join(str(node['name']).split())
                    self.cities[name.lower()] = (str(node['id']), name)
            return
        params = body.get('customParams') or {}
        area = params.get('bizRegionCityOrPoiIds') or {}
        cities = [str(c) for c in area.get('cityIds') or ()]
        stores = [str(p) for p in area.get('poiIds') or ()]
        dates = params.get('referenceDatekey') or []
        if params.get('dateType') != 'day' or len(cities) != 1 \
                or stores not in ([], ['-1']) or len(set(dates)) != 1:
            return     # أسبوع أو شهر أو متجرٌ واحد: ليس ما نطلبه
        key = (cities[0], str(dates[0]))
        if report == RIDERS_ID and data.get('code') == 0 and not rows:
            self.results.setdefault(key, ([], []))
        elif report == COURIERS_ID and data.get('code') == 0:
            self.results[key] = (rows, payload.get('metas') or [])

    async def _wait(self, key, seconds=DELIVERY_WAIT):
        for _ in range(int(seconds * 4)):
            if key in self.results:
                return self.results[key]
            await asyncio.sleep(0.25)
        return None

    # --------------------------------------------------------- عناصر الصفحة
    async def _frame(self, page):
        for _ in range(160):
            for frame in page.frames:
                if JIMU_FRAME in frame.url:
                    return frame
            if any(h in page.url.lower() for h in LOGIN_HINTS):
                raise LoginRequired('the portal asks to sign in')
            await asyncio.sleep(0.25)
        raise PortalError('the delivery dashboard did not open')

    async def _city_select(self, frame):
        """فلتر المدينة: الـselect الذي يعرض اسم مدينة. لا نعتمد على موضعه،
        فالفلاتر تلتفّ سطرين في الشاشات الأضيق ويسبقها فلتر المندوب."""
        names = [name for _id, name in self.cities.values()]
        for _ in range(60):     # الصفحة قد تعيد رسم فلاترها بعد كل طلب
            if await self._mark_city_select(frame, names):
                return frame.locator('[data-kpi-city]').first
            await asyncio.sleep(0.25)
        texts = await frame.evaluate(
            "() => [...document.querySelectorAll('.ant-select')]"
            ".map(e => (e.innerText || '').trim().slice(0, 30))")
        raise PortalError('the city filter was not found on the delivery '
                          'dashboard (filters: %s)' % texts)

    @staticmethod
    async def _mark_city_select(frame, names):
        return await frame.evaluate(
            """(names) => {
                document.querySelectorAll('[data-kpi-city]').forEach(
                    e => e.removeAttribute('data-kpi-city'));
                const text = e => (e.innerText || '').replace(/\\s+/g, ' ')
                    .trim();
                const el = [...document.querySelectorAll('.ant-select')]
                    .find(e => names.includes(text(e)));
                if (!el) return false;
                el.setAttribute('data-kpi-city', '1');
                return true;
            }""", names)

    async def _pick_city(self, frame, name):
        await frame.page.keyboard.press('Escape')
        select = await self._city_select(frame)
        if ' '.join((await select.inner_text()).split()) == name:
            return     # مختارةٌ أصلاً: إعادة النقر عليها قد تلغي اختيارها
        await select.click()
        dropdown = frame.locator('.select-tree-content:visible').first
        await dropdown.wait_for(timeout=15000)
        holder = dropdown.locator('.ant-tree-list-holder').first
        # القائمة افتراضية: لا يُرسم إلا ما يظهر، فنمرّرها حتى تظهر المدينة.
        found = await holder.evaluate(
            """async (holder, title) => {
                const pick = () => [...holder.querySelectorAll(
                    'span.ant-tree-node-content-wrapper')].find(
                    s => (s.getAttribute('title') || '').trim() === title);
                for (let y = 0; y <= holder.scrollHeight + 300; y += 150) {
                    holder.scrollTop = y;
                    holder.dispatchEvent(new Event('scroll'));
                    await new Promise(r => setTimeout(r, 120));
                    const node = pick();
                    if (node) { node.scrollIntoView({block: 'center'});
                                return true; }
                }
                return false;
            }""", name)
        if not found:
            await frame.page.keyboard.press('Escape')
            raise PortalError('city %s is not in the delivery dashboard list'
                              % name)
        await dropdown.locator(
            'span.ant-tree-node-content-wrapper[title="%s"]' % name).first \
            .click()
        await frame.locator('button:visible').filter(has_text='Confirm') \
            .first.click()

    async def _pick_day(self, frame, day):
        iso = day.isoformat()
        await frame.page.keyboard.press('Escape')
        await frame.locator('.ant-picker-range').first.click()
        panel = frame.locator('.ant-picker-dropdown:visible').first
        await panel.wait_for(timeout=15000)
        cell = panel.locator('td.ant-picker-cell-in-view[title="%s"]' % iso)
        for _step in range(48):
            if await cell.count():
                break
            first = await panel.locator('td.ant-picker-cell-in-view').first \
                .get_attribute('title')
            arrow = '.ant-picker-header-prev-btn:visible' if iso < (first or '') \
                else '.ant-picker-header-next-btn:visible'
            await panel.locator(arrow).first.click()
        else:
            raise PortalError('day %s is not in the date picker' % iso)
        if 'disabled' in (await cell.first.get_attribute('class') or ''):
            await frame.page.keyboard.press('Escape')
            raise PortalError('day %s cannot be chosen on the delivery '
                              'dashboard' % iso)
        # يومٌ واحد: بدايةُ المدى ونهايته الخليةُ نفسها.
        await cell.first.click()
        await cell.first.click()

    # --------------------------------------------------------- السحب
    async def _open_board(self, page):
        url = urljoin(self.browser.portal_url, DELIVERY_PATH)
        try:
            await page.goto(url, wait_until='domcontentloaded', timeout=45000)
        except PWError as exc:
            raise PortalError('the delivery dashboard did not open: %s'
                              % str(exc).splitlines()[0]) from exc
        if any(h in page.url.lower() for h in LOGIN_HINTS):
            raise LoginRequired('the portal asks to sign in')
        frame = await self._frame(page)
        for _ in range(160):
            if self.cities:
                return frame
            await asyncio.sleep(0.25)
        raise PortalError('the delivery dashboard sent no city list')

    async def _city_days(self, frame, city_id, name, days, out):
        """أيام مدينةٍ واحدة. ما قُرئ يبقى في out ولو تعثّر ما بعده."""
        await self._pick_city(frame, name)
        # اللوحة تفتح على اليوم، وتعطّل خليته متى انتقلت إلى يومٍ سابق:
        # فاليوم أولاً ما دامت الصفحة جديدة، ثم الأيام السابقة.
        today = riyadh_today()
        for day in sorted(days, key=lambda d: (d != today, d)):
            if day in out.get(name, {}):
                continue
            key = (city_id, day.strftime('%Y%m%d'))
            if key not in self.results and day != today:
                await self._pick_day(frame, day)
            found = await self._wait(key)
            if found is None:
                raise PortalError('no answer for %s' % day.isoformat())
            rows, metas = found
            out.setdefault(name, {})[day] = label_rows(rows, metas)
            self.log('delivery %s %s: %d couriers'
                     % (name, day.isoformat(), len(rows)))

    async def pull(self, wanted_cities, days):
        """{يوم: صفوف} لكل يومٍ فيه بيانات، من كل مدن المناديب.

        تعثُّر مدينةٍ لا يُضيّع غيرها: تُعاد الصفحة وتُحاول المدينة مرةً
        ثانية، ثم يُكمل الوكيل بما قرأه."""
        page = await self.browser.ctx.new_page()
        page.on('response', self._on_response)
        out = {}
        try:
            await self._open_board(page)       # قائمة المدن
            for wanted in wanted_cities:
                city = self.cities.get(wanted.lower())
                if not city:
                    self.log('delivery: city %s is not on the delivery '
                             'dashboard - skipped' % wanted, 'error')
                    continue
                city_id, name = city
                for attempt in (1, 2):
                    try:
                        # صفحةٌ جديدة لكل مدينة: تبدأ على اليوم.
                        frame = await self._open_board(page)
                        await self._city_days(frame, city_id, name, days, out)
                        break
                    except (PortalError, PWError) as exc:
                        self.log('delivery %s: %s%s' % (
                            name, str(exc).splitlines()[0],
                            ' - retrying' if attempt == 1 else ''), 'error')
        finally:
            page.remove_listener('response', self._on_response)
            await page.close()
        merged = {}
        for per_day in out.values():
            for day, rows in per_day.items():
                if rows:
                    merged.setdefault(day, []).extend(rows)
        return merged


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
                await self._delivery(staff, days, odoo, summary)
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
                # نصوص الورديات كما تكتبها البوابة - بلا أسماء: يُعرف منها
                # أتُقرأ نوافذ الورديات صحيحة في أودو.
                shifts = Counter(str(r.get('arrangeRange') or '')
                                 for r in rows)
                self.log('attendance %s shifts: %s' % (
                    day.isoformat(), ', '.join(
                        '%r×%d' % item for item in shifts.most_common())))
                if result.get('errors') and result.get('first_error'):
                    self.log('Odoo says: %s' % result['first_error'],
                             'error')
            await self._delivery(staff, days, odoo, summary)
            return summary
        finally:
            await page.close()

    async def _delivery(self, staff, days, odoo, summary):
        """مؤشرات التوصيل لكل مدينةٍ فيها مناديب. خطؤها لا يُسقط الدورة:
        المناديب والحضور وصلوا أودو قبلها."""
        cities = city_names(staff)
        summary['delivery'] = {}
        if not cities:
            self.log('no city on the couriers - delivery indicators skipped')
            return
        try:
            found = await DeliveryBoard(self.browser, self.log).pull(
                cities, days)
        except (PortalError, PWError, asyncio.TimeoutError) as exc:
            self.log('delivery indicators: %s'
                     % str(exc).splitlines()[0], 'error')
            return
        for day in sorted(found):
            rows = found[day]
            result = await odoo.send({'kind': 'daily',
                                      'date': day.isoformat(),
                                      'rows': rows})
            summary['delivery'][day.isoformat()] = len(rows)
            self.log('delivery %s: %d rows, %s errors in Odoo'
                     % (day.isoformat(), len(rows), result.get('errors')))
            if result.get('errors') and result.get('first_error'):
                self.log('Odoo says: %s' % result['first_error'], 'error')

