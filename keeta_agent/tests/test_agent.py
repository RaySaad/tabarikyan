# -*- coding: utf-8 -*-
"""اختبار الوكيل على بوابةٍ وأودو وهميَّين محليَّين:  python tests/test_agent.py

البوابة الوهمية تحاكي ما رأيناه في Keeta: صفحةٌ فيها iframe يطلب قائمة
المناديب عند فتحه، وواجهتا API بترقيم صفحات. لا شيء يُرسل إلى الإنترنت.
"""
import asyncio
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

from aiohttp import ClientSession, CookieJar, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import Config            # noqa: E402
from agent.core import Agent               # noqa: E402
from agent.keeta import day_start_ms       # noqa: E402
from agent.web import AgentWeb             # noqa: E402

TOKEN = 'test-token'
SUPPLIER = 384001
STAFF = [{'riderId': 1000 + i, 'staffId': i, 'name': 'R%d' % i,
          'identityId': '26******%02d' % i,
          'bindSiteList': [{'siteId': 23 if i % 2 else 24}]}
         for i in range(45)]

OUTER = """<!doctype html><title>portal</title>
<iframe src="/courier-alias/ehr/list.html" style="width:100%;height:600px"></iframe>"""
INNER = """<!doctype html><body>couriers<script>
fetch('/api/s/peisong/staff/list/query', {method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({dutyStatus: 1, paging: {offset: 0, limit: 20},
                        supplierId: %d, dutyStatusList: [1]})});
</script></body>""" % SUPPLIER


def portal_app(state):
    async def page(request):
        if state['logged_out']:
            raise web.HTTPFound('/login')
        return web.Response(text=OUTER, content_type='text/html')

    async def inner(request):
        return web.Response(text=INNER, content_type='text/html')

    async def login(request):
        return web.Response(text='<form>sign in</form>',
                            content_type='text/html')

    async def staff(request):
        if state['logged_out']:
            return web.json_response({'code': 401, 'msg': 'login required'})
        body = await request.json()
        assert body['supplierId'] == SUPPLIER
        paging = body['paging']
        state['limits'].append(paging['limit'])
        if paging['limit'] > 50:   # مثل قوائم تحدّ الصفحة
            return web.json_response({'code': 1, 'msg': 'limit too big'})
        chunk = STAFF[paging['offset']:paging['offset'] + paging['limit']]
        return web.json_response({'code': 0, 'data': {
            'total': len(STAFF), 'staffInfoList': chunk}})

    async def attendance(request):
        body = await request.json()
        state['attendance'].append(body)
        assert body['startDate'] == body['endDate']
        rows = [{'riderId': s['riderId'], 'totalDeliveryOrders': 10}
                for s in STAFF if s['bindSiteList'][0]['siteId']
                in body['siteIds']]
        chunk = rows[body['paging']['offset']:
                     body['paging']['offset'] + body['paging']['limit']]
        return web.json_response({'code': 0, 'data': {
            'total': len(rows), 'attendanceStatisticsSingleDayInfos': chunk}})

    app = web.Application()
    app.add_routes([
        web.get('/courier/ehr/list.html', page),
        web.get('/courier-alias/ehr/list.html', inner),
        web.get('/login', login),
        web.post('/api/s/peisong/staff/list/query', staff),
        web.post('/api/s/peisong/rideroms/atten/statistics/list', attendance),
    ])
    return app


def odoo_app(received, flags=None):
    flags = flags if flags is not None else {}

    async def poll(request):
        if request.headers.get('Authorization') != 'Bearer ' + TOKEN:
            return web.json_response({'ok': False}, status=401)
        wanted = flags.pop('sync', False)
        return web.json_response({'ok': True, 'sync': wanted})

    async def ingest(request):
        if request.headers.get('Authorization') != 'Bearer ' + TOKEN:
            return web.json_response({'ok': False, 'error': 'invalid token'},
                                     status=401)
        payload = await request.json()
        received.append(payload)
        return web.json_response({'ok': True, 'created': 0, 'updated': 0,
                                  'errors': 0, 'state': 'done'})
    app = web.Application()
    app.add_routes([web.post('/courier_kpi/ingest', ingest),
                    web.post('/courier_kpi/agent/poll', poll)])
    return app


async def serve(app):
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, 'http://127.0.0.1:%d' % port


async def main():
    state = {'logged_out': False, 'limits': [], 'attendance': []}
    received = []
    flags = {}
    portal_runner, portal = await serve(portal_app(state))
    odoo_runner, odoo = await serve(odoo_app(received, flags))
    data_dir = Path(tempfile.mkdtemp())
    config = Config(data_dir)
    config.update({'odoo_url': odoo, 'token': TOKEN, 'paused': True,
                   'portal_url': portal + '/courier/ehr/list.html'})
    agent = Agent(config, headless=True)
    await agent.start()
    try:
        # ---------------------------------------------------- دورة كاملة
        day = dt.date(2026, 12, 16)
        summary = await agent.run_cycle([day - dt.timedelta(days=1), day])
        assert summary, list(agent.logs)
        assert summary['staff'] == 45, summary
        staff = [p for p in received if p['kind'] == 'staff']
        assert len(staff[0]['rows']) == 45, 'كل الصفحات تُقلَّب'
        assert 100 in state['limits'] and 20 in state['limits'], \
            'يرجع إلى صفحة العشرين حين تُرفض المئة'
        daily = [p for p in received if p['kind'] == 'daily']
        assert [p['date'] for p in daily] == ['2026-12-15', '2026-12-16']
        assert len(daily[1]['rows']) == 45
        assert state['attendance'][-1]['siteIds'] == [23, 24], \
            'المتاجر من بيانات المناديب'
        assert state['attendance'][-1]['startDate'] == day_start_ms(day)
        assert received[-1] == {'kind': 'status', 'state': 'ok',
                                'message': ''}
        assert agent.state['portal'] == 'ok'

        # ---------------------------------------------------- انتهاء الجلسة
        state['logged_out'] = True
        received.clear()
        assert await agent.run_cycle([day]) is None
        assert agent.state['portal'] == 'login', agent.state
        assert received == [{'kind': 'status', 'state': 'login',
                             'message': 'the portal asks to sign in'}], \
            received
        state['logged_out'] = False

        # ---------------------------------------------------- رمز خاطئ
        config.update({'token': 'wrong'})
        await agent.run_cycle([day])
        assert agent.state['odoo'] == 'error'
        config.update({'token': TOKEN})

        # ---------------------------------------------------- زر أودو
        received.clear()
        flags['sync'] = True
        poller = asyncio.create_task(agent._poll_loop(every=0.2))
        for _ in range(150):
            await asyncio.sleep(0.2)
            if any(p['kind'] == 'status' for p in received):
                break
        poller.cancel()
        assert any(p['kind'] == 'staff' for p in received),             'طلب التحديث من أودو يُطلق مزامنةً فورية'
        assert 'sync' not in flags

        # ---------------------------------------------------- الواجهة
        web_runner, ui = await serve(AgentWeb(agent).app())
        # unsafe=True: جرّة aiohttp تُهمل كوكي العناوين الرقمية (127.0.0.1) افتراضاً.
        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as http:
            headers = {'X-Agent': '1'}
            r = await http.get(ui + '/api/status')
            assert r.status == 401, 'الحالة لا تُقرأ بلا دخول'
            r = await http.post(ui + '/api/setup',
                                json={'password': 'secret-pass'})
            assert r.status == 403, 'POST بلا X-Agent مرفوض'
            r = await http.post(ui + '/api/setup', headers=headers,
                                json={'password': 'short'})
            assert r.status == 400
            r = await http.post(ui + '/api/setup', headers=headers,
                                json={'password': 'secret-pass'})
            assert r.status == 200, await r.text()
            r = await http.get(ui + '/api/status')
            status = await r.json()
            assert r.status == 200 and status['config']['token_set']
            assert TOKEN not in json.dumps(status), 'الرمز لا يُعاد كاملاً'
            r = await http.get(ui + '/api/screen')
            assert r.status == 200 and r.content_type == 'image/jpeg'
            r = await http.post(ui + '/api/input', headers=headers,
                                json={'type': 'click', 'x': 10, 'y': 10})
            assert r.status == 200
            r = await http.post(ui + '/api/config', headers=headers,
                                json={'odoo_url': 'ftp://x'})
            assert r.status == 400
            r = await http.post(ui + '/api/setup', headers=headers,
                                json={'password': 'another-pass'})
            assert r.status == 409, 'كلمة المرور لا تُستبدل من setup'
        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as stranger:
            r = await stranger.post(ui + '/api/login', headers=headers,
                                    json={'password': 'nope-nope'})
            assert r.status == 401
            r = await stranger.post(ui + '/api/login', headers=headers,
                                    json={'password': 'secret-pass'})
            assert r.status == 200
        await web_runner.cleanup()
        print('OK - agent tests passed')
    finally:
        await agent.stop()
        await portal_runner.cleanup()
        await odoo_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
