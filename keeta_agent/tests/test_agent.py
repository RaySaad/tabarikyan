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
from agent.keeta import DeliveryBoard, day_start_ms   # noqa: E402
from agent.web import AgentWeb             # noqa: E402

TOKEN = 'test-token'
SUPPLIER = 384001
STAFF = [{'riderId': 1000 + i, 'staffId': i, 'name': 'R%d' % i,
          'identityId': '26******%02d' % i,
          'cityName': 'Abha' if i == 44 else ('Nowhere' if i == 43
                                              else 'Riyadh'),
          'bindSiteList': [{'siteId': 23 if i % 2 else 24}]}
         for i in range(45)]

# لوحة التوصيل: مدنٌ كثيرة تُلزم بالتمرير، والرياض آخرها.
TREE = [{'id': '93', 'name': 'Madinah', 'bizLevel': '1', 'parentId': '0'}] + \
    [{'id': '93%d' % i, 'name': 'Madinah000%d' % i, 'bizLevel': '2',
      'parentId': '93'} for i in range(5)] + \
    [{'id': '5%d' % i, 'name': 'City%d' % i, 'bizLevel': '1',
      'parentId': '0'} for i in range(12)] + \
    [{'id': '11', 'name': 'Abha', 'bizLevel': '1', 'parentId': '0'},
     {'id': '81', 'name': 'Riyadh', 'bizLevel': '1', 'parentId': '0'},
     {'id': '811', 'name': 'Riyadh0018-Sahafah', 'bizLevel': '2',
      'parentId': '81'}]
DELIVERED = {'20261115': 2, '20261215': 3, '20261216': 4}
METAS = [{'fieldCode': 'transport_end_order_num', 'name': 'Orders delivered'},
         {'fieldCode': 'transport_push_order_num',
          'name': 'Push-to-delivery orders'}]

OUTER = """<!doctype html><title>portal</title>
<iframe src="/courier-alias/ehr/list.html" style="width:100%;height:600px"></iframe>"""
INNER = """<!doctype html><body>couriers<script>
fetch('/api/s/peisong/staff/list/query', {method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({dutyStatus: 1, paging: {offset: 0, limit: 20},
                        supplierId: %d, dutyStatusList: [1]})});
</script></body>""" % SUPPLIER

BOARD_OUTER = """<!doctype html><title>board</title>
<iframe src="/courier-alias/board/delivery.html" style="width:100%;height:700px">
</iframe>"""
BOARD_INNER = """<!doctype html><iframe src="/jimu/data/osg-partner-delivery?x=1"
style="width:100%;height:680px"></iframe>"""
# عناصر بأسماء أصناف Ant Design كما في اللوحة الحقيقية.
JIMU = r"""<!doctype html><style>
.hide{display:none} #holder{height:90px;overflow:auto}
span.ant-tree-node-content-wrapper{display:block;height:28px}
td{padding:2px}</style><body>
<div><div class="ant-picker ant-picker-range" id="range">dates</div>
<div class="ant-select" id="city"><div class="ant-select-selector"
 id="cityText"></div></div></div>
<div class="ant-picker-dropdown hide" id="cal">
 <button class="ant-picker-header-prev-btn" id="prev">&lt;</button>
 <button class="ant-picker-header-next-btn" id="next">&gt;</button>
 <table><tbody id="cells"></tbody></table></div>
<div class="select-tree-content hide" id="tree"><div class="ant-tree-list-holder"
 id="holder"></div><button id="cancel">Cancel</button>
 <button id="confirm">Confirm</button></div>
<script>
const $ = id => document.getElementById(id);
const pad = n => String(n).padStart(2, '0');
let cityId = null, date = '2026-12-16', view = [2026, 11], start = null,
    pending = null, tree = [];
async function osg(id, cp) {
  const r = await fetch('/api/osg/getdetail/' + id, {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({customParams: cp, supplierId: '1'})});
  return r.json();
}
function params(riders) {
  const k = date.replaceAll('-', '');
  return {dateType: 'day', referenceDatekey: [k, k], rider_id_list: riders,
          bizRegionCityOrPoiIds: {cityIds: [cityId], poiIds: ['-1']}};
}
async function load() {
  await osg('17671', params([]));          // يفشل بلا مناديب، كالحقيقية
  const r = await osg('17675', params([]));
  const ids = r.data.body.map(x => x.rider_id);
  if (ids.length) await osg('17671', params(ids));
}
function cells() {
  const [y, m] = view, days = new Date(y, m + 1, 0).getDate();
  $('cells').innerHTML = '<tr>' + Array.from({length: days}, (_, i) =>
    `<td class="ant-picker-cell ant-picker-cell-in-view"
      title="${y}-${pad(m + 1)}-${pad(i + 1)}">${i + 1}</td>`).join('') +
    '</tr>';
}
$('range').onclick = () => { cells(); $('cal').classList.remove('hide'); };
$('prev').onclick = () => { view = view[1] ? [view[0], view[1] - 1]
                                           : [view[0] - 1, 11]; cells(); };
$('next').onclick = () => { view = view[1] < 11 ? [view[0], view[1] + 1]
                                                : [view[0] + 1, 0]; cells(); };
$('cells').onclick = e => {
  const t = e.target.closest('td'); if (!t) return;
  if (!start) { start = t.title; return; }
  date = t.title; start = null; $('cal').classList.add('hide'); load();
};
$('city').onclick = () => $('tree').classList.remove('hide');
$('holder').onclick = e => {
  const n = e.target.closest('span'); if (n) pending = n.dataset.id; };
$('cancel').onclick = () => $('tree').classList.add('hide');
$('confirm').onclick = () => {
  $('tree').classList.add('hide');
  if (!pending) return;
  cityId = pending;
  $('cityText').textContent = tree.find(n => n.id === cityId).name;
  load();
};
(async () => {
  tree = (await osg('17452', {})).data.body;
  $('holder').innerHTML = tree.map(n => `<span data-id="${n.id}"
    class="ant-tree-node-content-wrapper" title="${n.name}">${n.name}</span>`
  ).join('');
  cityId = tree[0].id; $('cityText').textContent = tree[0].name; load();
})();
</script></body>"""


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

    async def board(request):
        return web.Response(text=BOARD_OUTER, content_type='text/html')

    async def board_inner(request):
        return web.Response(text=BOARD_INNER, content_type='text/html')

    async def jimu(request):
        return web.Response(text=JIMU, content_type='text/html')

    async def osg(request):
        report = request.match_info['report']
        body = await request.json()
        params = body.get('customParams') or {}
        state['osg'].append((report, params))
        if report == '17452':
            return web.json_response({'code': 0, 'data': {
                'total': 0, 'body': TREE, 'metas': []}})
        city = params['bizRegionCityOrPoiIds']['cityIds'][0]
        count = DELIVERED.get(params['referenceDatekey'][0], 0) \
            if city == '81' else 0
        riders = [{'rider_id': str(1000 + i), 'rider_name': 'R%d' % i}
                  for i in range(count)]
        if report == '17675':
            return web.json_response({'code': 0, 'data': {
                'total': 0, 'body': riders, 'metas': []}})
        if not params['rider_id_list']:
            return web.json_response({'code': -1, 'message': 'BiQuery'})
        rows = [dict(r, transport_end_order_num=str(5 + i),
                     transport_push_order_num=str(6 + i),
                     transport_supplier_delivery_case_num='null')
                for i, r in enumerate(riders)]
        return web.json_response({'code': 0, 'data': {
            'total': 0, 'body': rows, 'metas': METAS}})

    app = web.Application()
    app.add_routes([
        web.get('/courier/board/delivery.html', board),
        web.get('/courier-alias/board/delivery.html', board_inner),
        web.get('/jimu/data/osg-partner-delivery', jimu),
        web.post('/api/osg/getdetail/{report}', osg),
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
    state = {'logged_out': False, 'limits': [], 'attendance': [], 'osg': []}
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
        daily = [p for p in received if p['kind'] == 'daily'
                 and 'transport_push_order_num' not in p['rows'][0]]
        assert [p['date'] for p in daily] == ['2026-12-15', '2026-12-16']
        assert len(daily[1]['rows']) == 45

        # مؤشرات التوصيل: مدينة كل مندوب، ويومٌ يومٌ من عناصر الصفحة.
        delivery = [p for p in received if p['kind'] == 'daily'
                    and 'transport_push_order_num' in p['rows'][0]]
        assert [(p['date'], len(p['rows'])) for p in delivery] == \
            [('2026-12-15', 3), ('2026-12-16', 4)], delivery
        assert delivery[0]['rows'][0]['Orders delivered'] == '5', \
            'عناوين ملف Download تُضاف بجانب الرموز'
        assert summary['delivery'] == {'2026-12-15': 3, '2026-12-16': 4}
        asked = {(p['bizRegionCityOrPoiIds']['cityIds'][0],
                  p['referenceDatekey'][0])
                 for r, p in state['osg'] if r == '17675'}
        assert {('11', '20261215'), ('11', '20261216'),
                ('81', '20261215'), ('81', '20261216')} <= asked, asked
        assert any('Nowhere' in line['text'] for line in agent.logs), \
            'مدينةٌ ليست في اللوحة تُذكر في السجل'

        # يومٌ في شهرٍ سابق: يرجع التقويم إليه.
        board = DeliveryBoard(agent.browser, agent.log)
        found = await board.pull(['Riyadh'], [dt.date(2026, 11, 15)])
        assert [len(r) for r in found.values()] == [2], found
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
