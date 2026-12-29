/* لوحة التاجر - جافاسكربت بلا إطار، كتطبيق المندوب.
 *
 * النصوص مفاتيحها عربية، وجدول EN يترجمها. والأرقام كلها من
 * /merchant/api: لا يُحسب في المتصفح شيءٌ يُحاسَب عليه.
 */
(function () {
    'use strict';

    var root = document.getElementById('md-app');
    if (!root) { return; }
    var preview = root.dataset.preview || '';
    // اللغة رمزان لا أكثر: ما خزّنه المتصفح، ثم لغة المستخدم.
    var lang = String(localStorage.getItem('md_lang') || root.dataset.lang || 'ar').slice(0, 2);
    if (lang !== 'en') { lang = 'ar'; }
    var REFRESH_MS = 30000;

    var EN = {
        'خروج': 'Log out',
        'معاينة: هذا ما يراه التاجر': 'Preview: this is what the merchant sees',
        'اليوم': 'Today', 'أمس': 'Yesterday', 'آخر 7 أيام': 'Last 7 days',
        'هذا الشهر': 'This month', 'فترة محددة': 'Custom range', 'عرض': 'Show',
        'ابحث برقم الطلب أو اسم العميل أو جواله': 'Search by order no., customer name or mobile',
        'كل الحالات': 'All statuses', 'قيد التوصيل': 'In progress',
        'تم التسليم': 'Delivered', 'فشل التوصيل': 'Delivery failed', 'ملغي': 'Cancelled',
        'كل الفروع': 'All branches', 'تصدير Excel': 'Export to Excel',
        'رقم طلبك': 'Your order no.', 'رقم التتبع': 'Tracking no.', 'الوقت': 'Time',
        'الفرع': 'Branch', 'العميل': 'Customer', 'الحالة': 'Status', 'المندوب': 'Driver',
        'التحصيل': 'COD', 'المدة': 'Time taken',
        'لا توجد طلبات في هذه الفترة': 'No orders in this period',
        'جاري البحث عن مندوب': 'Looking for a driver', 'تم تعيين مندوب': 'Driver assigned',
        'المندوب في الفرع': 'Driver at the branch', 'في الطريق إلى العميل': 'On the way',
        'إجمالي الطلبات': 'Total orders', 'قيد التوصيل الآن': 'In progress now',
        'متأخر': 'late', 'فشل أو ملغي': 'Failed or cancelled',
        'متوسط مدة التوصيل': 'Average delivery time', 'دقيقة': 'min',
        'التسليم في الوقت': 'Delivered on time',
        'حصّله المناديب': 'Collected by drivers',
        'استلمته الشركة من المناديب': 'Received by the company',
        'ما زال مع المناديب': 'Still with drivers', 'رسوم التوصيل': 'Delivery fees',
        'من الطلبات المسلّمة بالدفع عند الاستلام': 'From delivered cash-on-delivery orders',
        'على الطلبات المسلّمة': 'On delivered orders',
        'ريال': 'SAR', 'يتحدث تلقائياً · آخر تحديث': 'Auto-refreshing · last update',
        'تعذّر التحديث، سنحاول مجدداً': 'Could not refresh, retrying',
        'صفحة': 'Page', 'من': 'of', 'طلب': 'orders', 'تجريبي': 'Test',
        'مراحل الطلب': 'Order timeline', 'تفاصيل': 'Details',
        'الجوال': 'Mobile', 'المدينة': 'City', 'ملاحظات العنوان': 'Address notes',
        'الأكياس': 'Bags', 'الدفع': 'Payment', 'الدفع عند الاستلام': 'Cash on delivery',
        'مدفوع مسبقاً': 'Prepaid', 'مبلغ التحصيل': 'COD amount',
        'استلمته الشركة': 'Received by the company', 'مع المندوب': 'With the driver',
        'رسم التوصيل': 'Delivery fee', 'الموعد المستهدف': 'Target time',
        'وقت التسليم': 'Delivered at', 'إثبات التسليم': 'Proof of delivery',
        'رمز التحقق من العميل': 'Code from the customer', 'صورة عند الباب': 'Photo at the door',
        'سبب الفشل': 'Failure reason', 'ملاحظة': 'Note',
        'العميل لا يرد': 'Customer does not answer',
        'العنوان أو الموقع خاطئ': 'Address or location is wrong',
        'العميل رفض الطلب': 'Customer refused the order',
        'تأخر الفرع في تجهيز الطلب': 'The branch was late preparing the order',
        'ألغاه التاجر': 'Cancelled by the merchant',
        'فتح التتبع الحي': 'Open live tracking', 'تأخر عن الموعد': 'Past the target time',
        'تعذّر فتح الطلب': 'Could not open the order', 'اتصال': 'Call',
        'بانتظار رد العميل': 'Waiting for the customer',
        'اليوم {day} من {days}': 'day {day} of {days}',
        'محاولة اتصال - لم يرد العميل': 'Call attempt - no answer',
        'محاولات الاتصال': 'Call attempts',
        'آخر يوم للمحاولة': 'Last calling day',
        'المندوب يعاود الاتصال بالعميل كل يوم، ويُلغى الطلب إن لم يرد حتى نهاية المهلة.':
            'The driver calls the customer again every day; the order is cancelled '
            + 'if there is no answer by the end of the calling days.'
    };
    var STATES = {
        searching_driver: 'جاري البحث عن مندوب', driver_assigned: 'تم تعيين مندوب',
        arrived_at_store: 'المندوب في الفرع', picked_up: 'في الطريق إلى العميل',
        delivered: 'تم التسليم', failed: 'فشل التوصيل', cancelled: 'ملغي'
    };
    var FAILURES = {
        customer_no_answer: 'العميل لا يرد', wrong_address: 'العنوان أو الموقع خاطئ',
        customer_refused: 'العميل رفض الطلب', store_delayed: 'تأخر الفرع في تجهيز الطلب',
        cancelled_by_merchant: 'ألغاه التاجر'
    };
    var PODS = { otp: 'رمز التحقق من العميل', photo: 'صورة عند الباب' };
    var OPEN = ['searching_driver', 'driver_assigned', 'arrived_at_store', 'picked_up'];

    var view = { period: 'today', from: '', to: '', q: '', state: '', branch: '', page: 1 };
    var cache = { summary: null, orders: null, detail: null };
    var lastUpdate = null;
    var failed = false;

    function $(id) { return document.getElementById(id); }
    function t(text) { return lang === 'en' ? (EN[text] || text) : text; }
    function tf(text, values) {
        return t(text).replace(/\{(\w+)\}/g, function (m, key) {
            return values[key] === undefined ? m : values[key];
        });
    }
    /** الحالة كما تُقرأ: "في الطريق" لا تصدق على عميلٍ لم يردّ منذ يومين. */
    function stateText(o) {
        if (o.awaiting) {
            return t('بانتظار رد العميل') + ' · '
                + tf('اليوم {day} من {days}', { day: number(o.followup_day),
                                                 days: number(o.followup_days) });
        }
        return t(STATES[o.state] || o.state);
    }
    function esc(value) {
        return String(value === null || value === undefined ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }
    function locale() { return lang === 'ar' ? 'ar-u-nu-latn-ca-gregory' : 'en-GB'; }
    function money(value) {
        return new Intl.NumberFormat(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })
            .format(value || 0) + ' ' + t('ريال');
    }
    function number(value) { return new Intl.NumberFormat(locale()).format(value || 0); }
    function when(iso, timeOnly) {
        if (!iso) { return ''; }
        var options = timeOnly ? { hour: '2-digit', minute: '2-digit' }
            : { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' };
        return new Intl.DateTimeFormat(locale(), options).format(new Date(iso));
    }
    function isToday(iso) {
        var d = new Date(iso), n = new Date();
        return d.getFullYear() === n.getFullYear() && d.getMonth() === n.getMonth() && d.getDate() === n.getDate();
    }
    function stateClass(state, late) {
        if (state === 'delivered') { return late ? 'is-done is-late' : 'is-done'; }
        if (state === 'failed') { return 'is-failed'; }
        if (state === 'cancelled') { return 'is-cancelled'; }
        if (state === 'awaiting') { return 'is-open is-late'; }
        return late ? 'is-open is-late' : 'is-open';
    }

    function query(extra) {
        var p = new URLSearchParams();
        p.set('period', view.period);
        if (view.period === 'custom') { p.set('date_from', view.from); p.set('date_to', view.to); }
        if (view.q) { p.set('q', view.q); }
        if (view.state) { p.set('state', view.state); }
        if (view.branch) { p.set('branch', view.branch); }
        if (preview) { p.set('merchant_id', preview); }
        Object.keys(extra || {}).forEach(function (k) { p.set(k, extra[k]); });
        return p.toString();
    }
    function get(url) {
        return fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
            .then(function (response) {
                if (response.redirected && response.url.indexOf('/web/login') !== -1) {
                    window.location.href = '/web/login?redirect=/merchant';
                    throw new Error('session');
                }
                if (!response.ok) { throw new Error(String(response.status)); }
                return response.json();
            });
    }
    function toast(text) {
        var box = $('mdToast');
        box.textContent = text;
        box.hidden = false;
        clearTimeout(toast.timer);
        toast.timer = setTimeout(function () { box.hidden = true; }, 3500);
    }

    // ------------------------------------------------------------------
    // الرسم
    // ------------------------------------------------------------------
    function card(label, value, note, tone) {
        return '<div class="md-card' + (tone ? ' md-card--' + tone : '') + '">'
            + '<div class="md-card__label">' + esc(t(label)) + '</div>'
            + '<div class="md-card__value">' + value + '</div>'
            + (note ? '<div class="md-card__note">' + note + '</div>' : '') + '</div>';
    }
    function renderSummary() {
        var s = cache.summary;
        if (!s) { return; }
        var lost = (s.counts.failed || 0) + (s.counts.cancelled || 0);
        $('mdCards').innerHTML = [
            card('إجمالي الطلبات', number(s.total)),
            card('قيد التوصيل الآن', number(s.active_now),
                [s.late_now ? esc(number(s.late_now) + ' ' + t('متأخر')) : '',
                 s.awaiting_now ? esc(number(s.awaiting_now) + ' ' + t('بانتظار رد العميل')) : '']
                    .filter(Boolean).join(' · '),
                (s.late_now || s.awaiting_now) ? 'warn' : 'info'),
            card('تم التسليم', number(s.counts.delivered), '', 'ok'),
            card('فشل أو ملغي', number(lost), '', lost ? 'bad' : ''),
            card('متوسط مدة التوصيل', s.avg_minutes === null ? '—'
                : esc(number(Math.round(s.avg_minutes)) + ' ' + t('دقيقة'))),
            card('التسليم في الوقت', s.on_time_rate === null ? '—' : esc(number(s.on_time_rate) + '%'))
        ].join('');
        $('mdMoney').innerHTML = [
            card('حصّله المناديب', esc(money(s.cod_collected)), esc(t('من الطلبات المسلّمة بالدفع عند الاستلام'))),
            card('استلمته الشركة من المناديب', esc(money(s.cod_received)), '', 'ok'),
            card('ما زال مع المناديب', esc(money(s.cod_with_drivers)), '', s.cod_with_drivers > 0 ? 'warn' : ''),
            card('رسوم التوصيل', esc(money(s.fees)), esc(t('على الطلبات المسلّمة')))
        ].join('');
        var select = $('mdBranch');
        var current = view.branch;
        select.innerHTML = '<option value="">' + esc(t('كل الفروع')) + '</option>'
            + s.branches.map(function (b) {
                return '<option value="' + esc(b) + '"' + (b === current ? ' selected' : '') + '>' + esc(b) + '</option>';
            }).join('');
    }
    function renderOrders() {
        var data = cache.orders;
        if (!data) { return; }
        $('mdRows').innerHTML = data.orders.map(function (o) {
            return '<tr data-id="' + o.id + '" tabindex="0">'
                + '<td class="c-ref"><b>' + esc(o.order_id) + '</b>'
                + (o.sandbox ? ' <span class="md-tag">' + esc(t('تجريبي')) + '</span>' : '') + '</td>'
                + '<td class="c-trk md-mono">' + esc(o.tracking_number) + '</td>'
                + '<td class="c-time">' + esc(when(o.created, isToday(o.created))) + '</td>'
                + '<td class="c-branch">' + esc(o.branch) + '</td>'
                + '<td class="c-cust">' + esc(o.customer) + '<div class="md-sub" dir="ltr">' + esc(o.phone) + '</div></td>'
                + '<td class="c-state"><span class="md-badge ' + stateClass(o.awaiting ? 'awaiting' : o.state, o.late) + '">'
                + esc(stateText(o)) + '</span></td>'
                + '<td class="c-driver">' + esc(o.driver || '—') + '</td>'
                + '<td class="c-cod">' + (o.cod ? esc(money(o.cod)) : '') + '</td>'
                + '<td class="c-min">' + (o.minutes === null ? '—' : esc(number(o.minutes) + ' ' + t('دقيقة'))) + '</td>'
                + '</tr>';
        }).join('');
        $('mdEmpty').hidden = data.orders.length > 0;
        $('mdPage').textContent = t('صفحة') + ' ' + number(data.page) + ' ' + t('من') + ' '
            + number(data.pages) + ' · ' + number(data.total) + ' ' + t('طلب');
        $('mdPrev').disabled = data.page <= 1;
        $('mdNext').disabled = data.page >= data.pages;
    }
    function renderLive() {
        $('mdLive').classList.toggle('is-error', failed);
        $('mdLiveText').textContent = failed ? t('تعذّر التحديث، سنحاول مجدداً')
            : (lastUpdate ? t('يتحدث تلقائياً · آخر تحديث') + ' ' + when(lastUpdate.toISOString(), true) : '');
    }
    function line(label, value, raw) {
        if (value === '' || value === null || value === undefined) { return ''; }
        return '<div class="md-line"><span>' + esc(t(label)) + '</span><b>' + (raw ? value : esc(value)) + '</b></div>';
    }
    function renderDetail() {
        var o = cache.detail;
        if (!o) { return; }
        // المحاولاتُ بين المراحل بأوقاتها: "في الطريق" ثم ثلاثُ محاولاتٍ
        // ثم "فشل" تقول ما جرى، والمراحلُ وحدها لا تقوله.
        var steps = o.events.map(function (e) {
            return { at: e.at, label: t(STATES[e.state] || e.state), attempt: false };
        }).concat((o.contact_attempts || []).map(function (a) {
            return { at: a.at, label: t('محاولة اتصال - لم يرد العميل'), attempt: true };
        })).sort(function (a, b) { return (a.at || '') < (b.at || '') ? -1 : (a.at || '') > (b.at || '') ? 1 : 0; });
        var timeline = steps.map(function (e, i) {
            var last = i === steps.length - 1;
            var cls = e.attempt ? 'is-attempt' : '';
            if (last) {
                cls += ' ' + stateClass(o.awaiting ? 'awaiting' : o.state, false) + ' is-last';
            } else if (!e.attempt) {
                cls += ' is-past';
            }
            return '<li class="' + cls.trim() + '">'
                + '<span class="md-tl__dot"></span><span class="md-tl__label">' + esc(e.label)
                + '</span><span class="md-tl__time">' + esc(when(e.at)) + '</span></li>';
        }).join('');
        var phone = o.phone ? '<a href="tel:' + esc(o.phone) + '" dir="ltr">' + esc(o.phone) + '</a>' : '';
        var driverPhone = o.driver_phone
            ? ' · <a href="tel:' + esc(o.driver_phone) + '">' + esc(t('اتصال')) + '</a>' : '';
        var photoUrl = '/merchant/order/' + o.id + '/photo' + (preview ? '?merchant_id=' + preview : '');
        $('mdDetail').innerHTML =
            '<div class="md-detail__head"><div class="md-detail__ref">' + esc(o.order_id) + '</div>'
            + '<div class="md-sub md-mono">' + esc(o.tracking_number) + '</div>'
            + '<span class="md-badge ' + stateClass(o.awaiting ? 'awaiting' : o.state, o.late) + '">' + esc(stateText(o)) + '</span>'
            + (o.late ? ' <span class="md-tag md-tag--warn">' + esc(t('تأخر عن الموعد')) + '</span>' : '')
            + '</div>'
            + (o.awaiting ? '<p class="md-note">' + esc(t('المندوب يعاود الاتصال بالعميل كل يوم، ويُلغى الطلب إن لم يرد حتى نهاية المهلة.')) + '</p>' : '')
            + (o.tracking_url && OPEN.indexOf(o.state) !== -1
                ? '<a class="md-btn md-btn--block" target="_blank" rel="noopener noreferrer" href="' + esc(o.tracking_url) + '">' + esc(t('فتح التتبع الحي')) + '</a>' : '')
            + '<h3>' + esc(t('مراحل الطلب')) + '</h3><ol class="md-tl">' + timeline + '</ol>'
            + '<h3>' + esc(t('تفاصيل')) + '</h3><div class="md-lines">'
            + line('الفرع', o.branch)
            + line('العميل', o.customer)
            + line('الجوال', phone, true)
            + line('المدينة', o.customer_city)
            + line('ملاحظات العنوان', o.address_notes)
            + line('الأكياس', o.bags ? number(o.bags) : '')
            + line('المندوب', o.driver ? esc(o.driver) + driverPhone : '', true)
            + line('الدفع', t(o.payment === 'COD' ? 'الدفع عند الاستلام' : 'مدفوع مسبقاً'))
            + (o.payment === 'COD' ? line('مبلغ التحصيل', money(o.cod)
                + (o.state === 'delivered' ? ' · ' + t(o.cod_settled ? 'استلمته الشركة' : 'مع المندوب') : '')) : '')
            + line('رسم التوصيل', o.state === 'delivered' ? money(o.fee) : '')
            + line('الموعد المستهدف', when(o.deadline))
            + line('وقت التسليم', when(o.delivered))
            + line('المدة', o.minutes === null ? '' : number(o.minutes) + ' ' + t('دقيقة'))
            + line('إثبات التسليم', o.pod_method ? t(PODS[o.pod_method] || o.pod_method) : '')
            + line('سبب الفشل', o.failure_reason ? t(FAILURES[o.failure_reason] || o.failure_reason) : '')
            + line('ملاحظة', o.failure_notes)
            + line('محاولات الاتصال', o.attempts ? number(o.attempts) : '')
            + line('آخر يوم للمحاولة', o.followup_last_day || '')
            + '</div>'
            + (o.has_photo ? '<img class="md-photo" loading="lazy" alt="" src="' + esc(photoUrl) + '"/>' : '');
    }
    function translateStatic() {
        document.documentElement.lang = lang;
        document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
        $('mdLang').textContent = lang === 'ar' ? 'English' : 'العربية';
        Array.prototype.forEach.call(document.querySelectorAll('[data-t]'), function (el) {
            el.textContent = t(el.dataset.t);
        });
        Array.prototype.forEach.call(document.querySelectorAll('[data-tp]'), function (el) {
            el.placeholder = t(el.dataset.tp);
        });
    }
    function renderAll() {
        translateStatic(); renderSummary(); renderOrders(); renderLive(); renderDetail();
    }

    // ------------------------------------------------------------------
    // التحميل
    // ------------------------------------------------------------------
    function load(withSummary) {
        var jobs = [get('/merchant/api/orders?' + query({ page: view.page })).then(function (d) { cache.orders = d; renderOrders(); })];
        if (withSummary) {
            jobs.push(get('/merchant/api/summary?' + query()).then(function (d) { cache.summary = d; renderSummary(); }));
        }
        return Promise.all(jobs).then(function () {
            failed = false; lastUpdate = new Date(); renderLive();
        }).catch(function (error) {
            if (error.message !== 'session') { failed = true; renderLive(); }
        });
    }
    function openOrder(id) {
        get('/merchant/api/order/' + id + (preview ? '?merchant_id=' + preview : '')).then(function (d) {
            cache.detail = d; renderDetail(); $('mdDrawer').hidden = false;
        }).catch(function (error) {
            if (error.message !== 'session') { toast(t('تعذّر فتح الطلب')); }
        });
    }
    function closeOrder() { $('mdDrawer').hidden = true; cache.detail = null; }

    // ------------------------------------------------------------------
    // الأحداث
    // ------------------------------------------------------------------
    $('mdPeriods').addEventListener('click', function (event) {
        var button = event.target.closest('[data-period]');
        if (!button) { return; }
        Array.prototype.forEach.call(this.querySelectorAll('[data-period]'), function (b) {
            b.classList.toggle('is-on', b === button);
        });
        var custom = button.dataset.period === 'custom';
        $('mdCustom').hidden = !custom;
        if (custom) {
            if (!$('mdFrom').value) {
                var today = new Date().toISOString().slice(0, 10);
                $('mdFrom').value = today; $('mdTo').value = today;
            }
            return;
        }
        view.period = button.dataset.period; view.page = 1; load(true);
    });
    $('mdApply').addEventListener('click', function () {
        if (!$('mdFrom').value || !$('mdTo').value) { return; }
        view.period = 'custom'; view.from = $('mdFrom').value; view.to = $('mdTo').value;
        view.page = 1; load(true);
    });
    var searchTimer;
    $('mdSearch').addEventListener('input', function () {
        var value = this.value.trim();
        clearTimeout(searchTimer);
        searchTimer = setTimeout(function () { view.q = value; view.page = 1; load(false); }, 350);
    });
    $('mdState').addEventListener('change', function () { view.state = this.value; view.page = 1; load(false); });
    $('mdBranch').addEventListener('change', function () { view.branch = this.value; view.page = 1; load(false); });
    $('mdPrev').addEventListener('click', function () { if (view.page > 1) { view.page -= 1; load(false); } });
    $('mdNext').addEventListener('click', function () { view.page += 1; load(false); });
    $('mdExport').addEventListener('click', function () {
        window.location.href = '/merchant/export.xlsx?' + query({ lang: lang });
    });
    $('mdRows').addEventListener('click', function (event) {
        var row = event.target.closest('tr[data-id]');
        if (row && !event.target.closest('a')) { openOrder(row.dataset.id); }
    });
    $('mdRows').addEventListener('keydown', function (event) {
        var row = event.target.closest('tr[data-id]');
        if (row && event.key === 'Enter') { openOrder(row.dataset.id); }
    });
    $('mdClose').addEventListener('click', closeOrder);
    $('mdDrawerBack').addEventListener('click', closeOrder);
    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !$('mdDrawer').hidden) { closeOrder(); }
    });
    $('mdLang').addEventListener('click', function () {
        lang = lang === 'ar' ? 'en' : 'ar';
        localStorage.setItem('md_lang', lang);
        renderAll();
    });

    // التحديث التلقائي: لا نداءَ والصفحةُ مخفيّة، ونداءٌ فوريّ عند العودة.
    setInterval(function () {
        if (document.visibilityState === 'visible') { load(true); }
    }, REFRESH_MS);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible' && lastUpdate
                && Date.now() - lastUpdate.getTime() > REFRESH_MS) { load(true); }
    });

    renderAll();
    load(true);
}());
