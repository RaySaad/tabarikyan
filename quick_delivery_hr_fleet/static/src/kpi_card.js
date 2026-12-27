/* بطاقةُ «أدائي» في الصفحة الأولى من تطبيق المندوب.
 *
 * من مؤشرات المناديب: هدفُ اليوم من خطّة أجره، وطلباتُ الشهر، والحضور،
 * والساعاتُ الفعّالة كما تحسبها المنصّة، وتقييمُ الشهر. والمندوبُ يرى
 * أين هو من يوميّته قبل أن يسأل المشرف.
 *
 * ملفٌّ يُضاف بوراثة القالب من جسر الموظفين: بلا مؤشرات المناديب يعود
 * الخادم "غير متاح" فلا تظهر البطاقة أصلاً. والنصوصُ عُقدٌ لا innerHTML.
 */
(function () {
    'use strict';

    var EN = {
        'أدائي': 'My performance',
        'طلبات اليوم': "Today's orders",
        'هدف اليوم {n}': "Today's target {n}",
        'بقي {n} طلباً لتحصل على اليومية كاملة': '{n} more orders for the full daily wage',
        'حققت هدف اليوم': "You reached today's target",
        'طلبات الشهر': 'Orders this month',
        'الحضور': 'Attendance',
        'النشاط': 'Activity',
        'غير متاح': 'N/A',
        'حققت الهدف في {n} من {d} يوم': 'Target reached on {n} of {d} days',
        'تقييم الشهر': "This month's rating",
        'ترتيبك {r} من {n}': 'You rank {r} of {n}',
        'آخر تحديث من المنصّة {t}': 'Last platform update {t}',
        'الوردية جارية': 'Shift running',
        'الساعات الفعّالة ÷ ساعات الحضور': 'Effective hours ÷ attended hours'
    };
    var I18N = window.qdI18n;
    if (I18N && I18N.add) { I18N.add(EN); }

    function t(text, vars) {
        if (I18N && I18N.t) { return I18N.t(text, vars); }
        var out = text;
        Object.keys(vars || {}).forEach(function (key) {
            out = out.split('{' + key + '}').join(String(vars[key]));
        });
        return out;
    }
    function lang() { return I18N && I18N.lang ? I18N.lang() : 'ar'; }

    var API = '/api/v1/driver/kpi';
    var REFRESH_MS = 10 * 60 * 1000;
    var box = null;
    var data = null;
    var lastFetch = 0;
    var loading = false;

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = text; }
        return node;
    }
    function token() { return window.qdApp && window.qdApp.token(); }

    function when(value) {
        if (!value) { return ''; }
        var date = new Date(value.replace(' ', 'T') + 'Z');
        if (isNaN(date.getTime())) { return ''; }
        var locale = lang() === 'en' ? 'en-GB' : 'ar-u-ca-gregory-nu-latn';
        return date.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' });
    }

    function fetchKpi() {
        if (!token() || loading || navigator.onLine === false) { return; }
        loading = true;
        window.fetch(API, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json',
                       'Authorization': 'Bearer ' + token() },
            body: '{}'
        }).then(function (response) {
            return response.ok ? response.json() : null;
        }).then(function (json) {
            data = json;
            lastFetch = Date.now();
            render();
        }).catch(function () { /* البطاقة تبقى بآخر ما عرفته */ })
            .then(function () { loading = false; });
    }

    function tile(label, value, hint) {
        var node = el('div', 'qk-tile');
        node.appendChild(el('span', 'qk-tile__label', label));
        node.appendChild(el('span', 'qk-tile__value', value));
        if (hint) { node.appendChild(el('span', 'qk-tile__hint', hint)); }
        return node;
    }

    function render() {
        if (!box) { return; }
        box.textContent = '';
        if (!data || !data.available) { box.classList.add('hidden'); return; }
        box.classList.remove('hidden');
        var today = data.today || {};
        var month = data.month || {};

        var head = el('div', 'qk-head');
        var title = el('h2', 'qk-title', t('أدائي'));
        title.id = 'qkTitle';
        head.appendChild(title);
        if (data.platform) { head.appendChild(el('span', 'qk-chip', data.platform)); }
        box.appendChild(head);

        // اليوم: كم معي من الهدف؟ - أوّلُ ما يسأله المندوب.
        var hero = el('div', 'qk-hero');
        var line = el('div', 'qk-hero__line');
        var count = el('span', 'qk-hero__count', String(today.orders || 0));
        line.appendChild(count);
        if (today.target) {
            line.appendChild(el('span', 'qk-hero__of', '/ ' + today.target));
        }
        hero.appendChild(line);
        var caption = el('span', 'qk-hero__label', t('طلبات اليوم'));
        if (today.shift_running) {
            caption.appendChild(el('span', 'qk-live', t('الوردية جارية')));
        }
        hero.appendChild(caption);
        if (today.target) {
            var pct = Math.min(100, Math.round(100 * (today.orders || 0) / today.target));
            var bar = el('div', 'qk-bar');
            bar.setAttribute('role', 'progressbar');
            bar.setAttribute('aria-valuemin', '0');
            bar.setAttribute('aria-valuemax', String(today.target));
            bar.setAttribute('aria-valuenow', String(today.orders || 0));
            bar.setAttribute('aria-label', t('هدف اليوم {n}', { n: today.target }));
            var fill = el('div', 'qk-bar__fill' + (pct >= 100 ? ' is-done' : ''));
            fill.style.width = pct + '%';
            bar.appendChild(fill);
            hero.appendChild(bar);
            var left = today.target - (today.orders || 0);
            hero.appendChild(el('span', 'qk-hero__note' + (left <= 0 ? ' is-done' : ''),
                left > 0 ? t('بقي {n} طلباً لتحصل على اليومية كاملة', { n: left })
                    : t('حققت هدف اليوم')));
        }
        box.appendChild(hero);

        var grid = el('div', 'qk-grid');
        grid.appendChild(tile(t('طلبات الشهر'), String(month.orders || 0),
            month.closed_days && today.target
                ? t('حققت الهدف في {n} من {d} يوم', { n: month.target_days, d: month.closed_days })
                : null));
        grid.appendChild(tile(t('الحضور'),
            month.attendance_pct === null || month.attendance_pct === undefined
                ? t('غير متاح') : month.attendance_pct + '%',
            month.required_days ? (month.present_days + ' / ' + month.required_days) : null));
        grid.appendChild(tile(t('النشاط'),
            month.activity_pct === null || month.activity_pct === undefined
                ? t('غير متاح') : month.activity_pct + '%',
            t('الساعات الفعّالة ÷ ساعات الحضور')));
        box.appendChild(grid);

        var score = data.score || {};
        if (score.band) {
            var foot = el('div', 'qk-score');
            foot.appendChild(el('span', 'qk-score__value', String(score.value)));
            var text = el('span', 'qk-score__text');
            text.appendChild(el('span', 'qk-score__label', t('تقييم الشهر') + ': ' + score.band));
            if (score.rank) {
                text.appendChild(el('span', 'qk-score__rank',
                    t('ترتيبك {r} من {n}', { r: score.rank, n: score.of })));
            }
            foot.appendChild(text);
            box.appendChild(foot);
        }
        if (data.updated_at) {
            box.appendChild(el('p', 'qk-stamp',
                t('آخر تحديث من المنصّة {t}', { t: when(data.updated_at) })));
        }
    }

    function boot() {
        var home = document.getElementById('tabHome');
        if (!home) { return; }
        box = el('section', 'qk-card hidden');
        box.id = 'kpiCard';
        box.setAttribute('aria-labelledby', 'qkTitle');
        var main = home.querySelector('.qd-main');
        if (main) { main.insertBefore(box, main.firstChild); } else { home.appendChild(box); }
        if (I18N && I18N.onChange) { I18N.onChange(render); }
        window.setTimeout(fetchKpi, 1200);
        window.setInterval(function () {
            if (document.visibilityState === 'visible') { fetchKpi(); }
        }, REFRESH_MS);
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'visible' && Date.now() - lastFetch > 120000) {
                fetchKpi();
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
