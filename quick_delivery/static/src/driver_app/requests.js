/* «طلباتي» في تطبيق المندوب: يرفع طلبه ويتابعه حتى يُجاب.
 *
 * كان كلُّ طلبٍ مكالمةً أو رسالة واتساب: لا رقمَ له، ولا يعرف المندوبُ
 * أين وصل، ويعيد الاتصال ليسأل. هنا لكلّ طلبٍ رقمٌ وحالةٌ وردٌّ مكتوب،
 * وإشعارٌ على جوّاله حين يُجاب.
 *
 * ملفٌّ مستقلّ يُسجّل تبويبه في app.js (qdTabs) ولا يلمس شيئاً غيره.
 * والنصوصُ تُبنى عُقداً لا innerHTML: ردُّ الإدارة ووصفُ المندوب نصٌّ
 * حرّ، ولا يُفسَّر شيءٌ منه كوسوم.
 */
(function () {
    'use strict';

    var EN = {
        'طلباتي': 'My requests',
        'قدّم طلبك وتابع حالته خطوةً بخطوة': 'File a request and follow it step by step',
        'طلب جديد': 'New request',
        'طلباتي الأخيرة': 'Recent requests',
        'تحديث': 'Refresh',
        'كشف حساب': 'Account statement',
        'كشفك الرسمي من المحاسبة': 'Your official statement from accounting',
        'طلب سلفة': 'Request an advance',
        'تُخصم من مستحقاتك': 'Deducted from your dues',
        'طلب إجازة': 'Request leave',
        'من رصيد إجازاتك': 'From your leave balance',
        'مستلزمات العمل': 'Work supplies',
        'شنطة، زيّ، حامل جوال': 'Bag, uniform, phone holder',
        'شرائح اتصال': 'SIM cards',
        'تُضاف إلى عهدتك': 'Added to your custody',
        'تحديث بياناتي': 'Update my details',
        'جوال، آيبان، عنوان': 'Mobile, IBAN, address',
        'شكوى أو اقتراح': 'Complaint or suggestion',
        'يصل الإدارة مباشرة': 'Goes straight to management',
        'جديد': 'New',
        'قيد المعالجة': 'In progress',
        'مُنجز': 'Done',
        'مرفوض': 'Declined',
        'أُلغي': 'Cancelled',
        'الكل': 'All',
        'مفتوحة': 'Open',
        'مُنجزة': 'Done',
        'مرفوضة': 'Declined',
        'لا طلبات هنا بعد': 'No requests here yet',
        'اختر نوع الطلب من الأعلى، وتصلك الإجابة هنا وعلى جوالك.':
            'Pick a request type above. The answer arrives here and on your phone.',
        'تعذّر تحميل طلباتك': 'Could not load your requests',
        'أعد المحاولة': 'Try again',
        'لا يوجد اتصال بالإنترنت': 'No internet connection',
        'إغلاق': 'Close',
        'إرسال الطلب': 'Send request',
        'جارٍ الإرسال...': 'Sending...',
        'وصل طلبك {name}': 'Request {name} received',
        'الفترة': 'Period',
        'الشهر الماضي': 'Last month',
        'هذا الشهر': 'This month',
        'آخر 3 أشهر': 'Last 3 months',
        'فترة أخرى': 'Other period',
        'من': 'From',
        'إلى': 'To',
        'ملاحظة (اختياري)': 'Note (optional)',
        'أخرى': 'Other',
        'جارٍ التحميل...': 'Loading...',
        'المبلغ': 'Amount',
        'ر.س': 'SAR',
        'الحد الأعلى {max} ر.س': 'Maximum {max} SAR',
        'سبب السلفة': 'Reason',
        'طريقة الاستلام': 'How you receive it',
        'تحويل بنكي': 'Bank transfer',
        'رقم الآيبان أو المحفظة': 'IBAN or wallet number',
        'مسار الموافقة: مدير المشروع ← المدير العام ← الصرف':
            'Approval: project manager → general manager → payment',
        'لا ملف موظف مرتبط بك - راجع الموارد البشرية.':
            'No employee file is linked to you - contact HR.',
        'لديك طلب سلفة لم يُحسم بعد. انتظر البتّ فيه قبل طلب آخر.':
            'You have an advance request still pending. Wait for a decision first.',
        'رصيدك': 'Your balance',
        '{n} يوم': '{n} days',
        'يُضاف 1.75 يوم كل شهر، و2.5 بعد خمس سنوات خدمة.':
            '1.75 days are added every month, 2.5 after five years of service.',
        'من تاريخ': 'From',
        'إلى تاريخ': 'To',
        'المطلوب {n} يوم تقويمي — يحسب النظام أيام العمل منها.':
            '{n} calendar days requested — the system counts the working days.',
        'المطلوب أكثر من رصيدك.': 'This is more than your balance.',
        'يوافق عليها مدير المشروع، ويصلك إشعار.':
            'Your project manager approves it, and you get a notification.',
        'ما الذي تحتاجه؟': 'What do you need?',
        'شنطة حرارية': 'Thermal bag',
        'زيّ العمل': 'Uniform',
        'حامل جوال': 'Phone holder',
        'خوذة': 'Helmet',
        'معطف مطر': 'Raincoat',
        'الكمية': 'Quantity',
        'إنقاص': 'Decrease',
        'زيادة': 'Increase',
        'صف ما تحتاجه': 'Describe what you need',
        'عدد الشرائح': 'Number of SIM cards',
        'ما الذي تريد تغييره؟': 'What do you want to change?',
        'رقم الجوال': 'Mobile number',
        'الآيبان': 'IBAN',
        'عنوان السكن': 'Home address',
        'جهة اتصال للطوارئ': 'Emergency contact',
        'القيمة الجديدة': 'New value',
        'لن يتغيّر شيءٌ قبل أن يراجعه الموظف معك.':
            'Nothing changes until an officer checks it with you.',
        'النوع': 'Kind',
        'شكوى': 'Complaint',
        'اقتراح': 'Suggestion',
        'اكتب التفاصيل': 'Write the details',
        'كلما كتبت أوضح، كان الرد أسرع.': 'The clearer you write, the faster the reply.',
        'قُدّم الطلب': 'Request filed',
        'بدأت معالجته': 'Being handled',
        'بانتظار الموظف': 'Waiting for an officer',
        'ردّ الإدارة': 'Reply from management',
        'تنزيل الملف': 'Download the file',
        'جارٍ التنزيل...': 'Downloading...',
        'تعذّر تنزيل الملف': 'Could not download the file',
        'إلغاء الطلب': 'Cancel request',
        'اضغط مرة أخرى لتأكيد الإلغاء': 'Tap again to confirm',
        'أُلغي الطلب': 'Request cancelled',
        'تفاصيلك': 'Your details',
        'اليوم {time}': 'Today {time}',
        'أمس {time}': 'Yesterday {time}',
        'تحديث جديد': 'New update',
        'تعذّر تنفيذ الطلب': 'The request could not be completed'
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

    var API_LIST = '/api/v1/driver/requests';
    var API_NEW = '/api/v1/driver/requests/new';
    var API_CANCEL = '/api/v1/driver/requests/{id}/cancel';
    var API_FILE = '/api/v1/driver/requests/{id}/file';
    var SEEN_KEY = 'qd_driver_requests_seen';
    var REFRESH_MS = 4 * 60 * 1000;

    // الأيقونات ثابتةٌ مكتوبةٌ هنا - النصُّ الوحيد الذي يُسلَّم لـinnerHTML.
    var ICON = {
        statement: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h4"/>',
        advance: '<rect x="2" y="6" width="20" height="13" rx="2"/><circle cx="12" cy="12.5" r="2.5"/><path d="M6 9.5v6M18 9.5v6"/>',
        leave: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M9 15l2 2 4-4"/>',
        supplies: '<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
        sim: '<path d="M8 3h7l4 4v14H5V6z"/><rect x="8.5" y="11" width="7" height="6" rx="1"/>',
        data_update: '<circle cx="10" cy="8" r="4"/><path d="M3 21c1-3.5 3.5-5.5 7-5.5M15 20l5-5-2-2-5 5v2z"/>',
        complaint: '<path d="M4 5h16v11H9l-5 4z"/><path d="M9 10h6"/>',
        close: '<path d="M6 6l12 12M18 6 6 18"/>',
        refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
        check: '<path d="m5 12 5 5 9-10"/>',
        download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
        inbox: '<path d="M4 13l2.5-7h11L20 13v6H4z"/><path d="M4 13h5l1 2h4l1-2h5"/>',
        minus: '<path d="M6 12h12"/>',
        plus: '<path d="M12 6v12M6 12h12"/>',
        alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>'
    };

    var TYPES = {
        statement: { label: 'كشف حساب', hint: 'كشفك الرسمي من المحاسبة', tone: 'blue' },
        supplies: { label: 'مستلزمات العمل', hint: 'شنطة، زيّ، حامل جوال', tone: 'violet' },
        sim: { label: 'شرائح اتصال', hint: 'تُضاف إلى عهدتك', tone: 'cyan' },
        data_update: { label: 'تحديث بياناتي', hint: 'جوال، آيبان، عنوان', tone: 'slate' },
        complaint: { label: 'شكوى أو اقتراح', hint: 'يصل الإدارة مباشرة', tone: 'rose' }
    };
    // الإجازةُ والسلفة أكبرُ ما يُطلب، فلهما البطاقتان الكبيرتان في الأعلى -
    // وتظهران فقط إن ثبّتت جسورُهما وأعلن الخادمُ عنهما.
    TYPES.leave = { label: 'طلب إجازة', hint: 'من رصيد إجازاتك', tone: 'blue', featured: true };
    TYPES.advance = { label: 'طلب سلفة', hint: 'تُخصم من مستحقاتك', tone: 'ink', featured: true };
    var TYPE_ORDER = ['leave', 'advance', 'statement', 'supplies', 'sim', 'data_update',
                      'complaint'];

    var STATES = {
        'new': { label: 'جديد', tone: 'info' },
        in_progress: { label: 'قيد المعالجة', tone: 'warn' },
        done: { label: 'مُنجز', tone: 'ok' },
        rejected: { label: 'مرفوض', tone: 'bad' },
        cancelled: { label: 'أُلغي', tone: 'mute' }
    };
    var FILTERS = [
        ['all', 'الكل'], ['open', 'مفتوحة'], ['done', 'مُنجزة'], ['rejected', 'مرفوضة']
    ];

    var pane = null;
    var data = { types: [], requests: [] };
    var loaded = false;
    var loading = false;
    var loadError = '';
    var filter = 'all';
    var sheet = null;          // الصفحة المنبثقة المفتوحة
    var flashId = null;
    var lastFetch = 0;
    var uid = 0;

    // ==================================================================
    // أدوات
    // ==================================================================
    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = text; }
        return node;
    }
    function icon(name, className) {
        var span = el('span', className || 'qr-ico');
        span.setAttribute('aria-hidden', 'true');
        span.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            + 'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
            + (ICON[name] || ICON.inbox) + '</svg>';
        return span;
    }
    function button(className, label, onClick) {
        var node = el('button', className, label);
        node.type = 'button';
        if (onClick) { node.addEventListener('click', onClick); }
        return node;
    }
    function nextId(prefix) { uid += 1; return prefix + uid; }
    function token() { return window.qdApp && window.qdApp.token(); }
    function toast(message, kind) {
        if (window.qdApp) { window.qdApp.toast(message, kind); }
    }

    function call(url, body, asBlob) {
        if (navigator.onLine === false) {
            return Promise.reject(new Error(t('لا يوجد اتصال بالإنترنت')));
        }
        var payload = body || {};
        payload.lang = lang();
        return window.fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json',
                       'Authorization': 'Bearer ' + token() },
            body: JSON.stringify(payload)
        }).then(function (response) {
            if (asBlob && response.ok) { return response.blob(); }
            return response.json().catch(function () { return {}; })
                .then(function (json) {
                    if (response.status === 401 && json.code === 'session_expired'
                            && window.qdApp) {
                        window.qdApp.expired();
                    }
                    if (!response.ok) {
                        throw new Error(t(json.error || 'تعذّر تنفيذ الطلب'));
                    }
                    return json;
                });
        });
    }

    function parseUtc(value) {
        if (!value) { return null; }
        var date = new Date(value.replace(' ', 'T') + 'Z');
        return isNaN(date.getTime()) ? null : date;
    }
    function locale() {
        // ميلاديٌّ بأرقامٍ لاتينية: ar-SA يعرض الهجريّ افتراضاً، والمبالغ
        // والأرقام في التطبيق كلّه لاتينية.
        return lang() === 'en' ? 'en-GB' : 'ar-u-ca-gregory-nu-latn';
    }
    function when(value) {
        var date = parseUtc(value);
        if (!date) { return ''; }
        var time = date.toLocaleTimeString(locale(), { hour: 'numeric', minute: '2-digit' });
        var today = new Date();
        var yesterday = new Date(today.getTime() - 86400000);
        if (date.toDateString() === today.toDateString()) {
            return t('اليوم {time}', { time: time });
        }
        if (date.toDateString() === yesterday.toDateString()) {
            return t('أمس {time}', { time: time });
        }
        return date.toLocaleDateString(locale(), { day: 'numeric', month: 'short' });
    }

    // ما رآه المندوب: الشارةُ على التبويب تُطفأ بفتحه، والنقطةُ على
    // السطر تُطفأ بفتح الطلب نفسه.
    function loadSeen() {
        try {
            var raw = window.localStorage.getItem(SEEN_KEY);
            var parsed = raw ? JSON.parse(raw) : {};
            return { tab: parsed.tab || {}, row: parsed.row || {} };
        } catch (e) { return { tab: {}, row: {} }; }
    }
    var seen = loadSeen();
    function saveSeen() {
        try { window.localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (e) { }
    }
    function isUpdate(req) { return req.state !== 'new' && req.state !== 'cancelled'; }
    function updateBadge() {
        var count = data.requests.filter(function (req) {
            return isUpdate(req) && seen.tab[req.id] !== req.state;
        }).length;
        if (window.qdTabs) { window.qdTabs.badge('requests', count); }
    }
    function markTabSeen() {
        data.requests.forEach(function (req) {
            if (isUpdate(req)) { seen.tab[req.id] = req.state; }
        });
        saveSeen();
        updateBadge();
    }

    // ==================================================================
    // الجلب
    // ==================================================================
    var lastToken = null;

    function fetchList(silent) {
        if (!token() || loading) { return Promise.resolve(); }
        if (token() !== lastToken) {
            // دخل مندوبٌ آخر على الجهاز نفسه: لا تُعرض عليه طلباتُ سابقه
            // ولو لحظة.
            lastToken = token();
            data = { types: [], requests: [] };
            loaded = false;
            silent = false;
        }
        loading = true;
        if (!silent) { loadError = ''; render(); }
        return call(API_LIST, {}).then(function (json) {
            data.types = json.types || [];
            data.requests = json.requests || [];
            loaded = true;
            loadError = '';
            lastFetch = Date.now();
        }).catch(function (error) {
            if (!silent || !loaded) { loadError = error.message; }
        }).then(function () {
            loading = false;
            if (window.qdTabs && window.qdTabs.current() === 'requests') {
                markTabSeen();
            } else {
                updateBadge();
            }
            render();
        });
    }

    // ==================================================================
    // الشاشة
    // ==================================================================
    function render() {
        if (!pane) { return; }
        pane.textContent = '';
        var head = el('div', 'qr-head');
        var titles = el('div', 'qr-head__text');
        var title = el('h1', 'qr-title', t('طلباتي'));
        title.id = 'qrTitle';
        titles.appendChild(title);
        titles.appendChild(el('p', 'qr-sub', t('قدّم طلبك وتابع حالته خطوةً بخطوة')));
        head.appendChild(titles);
        var refresh = button('qr-iconbtn' + (loading ? ' is-spinning' : ''), null,
                             function () { fetchList(false); });
        refresh.setAttribute('aria-label', t('تحديث'));
        refresh.appendChild(icon('refresh'));
        head.appendChild(refresh);
        pane.appendChild(head);

        pane.appendChild(el('h2', 'qr-section', t('طلب جديد')));
        var available = TYPE_ORDER.filter(function (type) {
            return data.types.length ? !!serverType(type) : !TYPES[type].featured;
        });
        var featured = el('div', 'qr-featured');
        available.filter(function (type) { return TYPES[type].featured; })
            .forEach(function (type) {
                var spec = TYPES[type];
                var big = button('qr-big tone-' + spec.tone, null, function () {
                    openNew(type);
                });
                big.appendChild(icon(type, 'qr-big__ico'));
                big.appendChild(el('span', 'qr-big__label', t(spec.label)));
                big.appendChild(el('span', 'qr-big__hint', t(spec.hint)));
                featured.appendChild(big);
            });
        if (featured.children.length) { pane.appendChild(featured); }
        var grid = el('div', 'qr-grid');
        available.filter(function (type) { return !TYPES[type].featured; })
            .forEach(function (type) {
                var spec = TYPES[type];
                var tile = button('qr-tile tone-' + spec.tone, null, function () {
                    openNew(type);
                });
                tile.appendChild(icon(type, 'qr-tile__ico'));
                var text = el('span', 'qr-tile__text');
                text.appendChild(el('span', 'qr-tile__label', t(spec.label)));
                text.appendChild(el('span', 'qr-tile__hint', t(spec.hint)));
                tile.appendChild(text);
                grid.appendChild(tile);
            });
        pane.appendChild(grid);

        pane.appendChild(el('h2', 'qr-section', t('طلباتي الأخيرة')));

        var chips = el('div', 'qr-chips');
        chips.setAttribute('role', 'tablist');
        FILTERS.forEach(function (pair) {
            var chip = button('qr-chip' + (filter === pair[0] ? ' is-on' : ''),
                              t(pair[1]), function () { filter = pair[0]; render(); });
            chip.setAttribute('role', 'tab');
            chip.setAttribute('aria-selected', filter === pair[0] ? 'true' : 'false');
            var count = filtered(pair[0]).length;
            if (loaded && count) { chip.appendChild(el('span', 'qr-chip__n', String(count))); }
            chips.appendChild(chip);
        });
        pane.appendChild(chips);

        pane.appendChild(renderList());
    }

    /** أنواعُ الخادم: قواميسُ {code, options_url, submit_url}، والقديمُ رموزٌ. */
    function serverType(code) {
        var found = null;
        data.types.forEach(function (item) {
            var entry = typeof item === 'string' ? { code: item } : item;
            if (entry.code === code) { found = entry; }
        });
        return found;
    }

    function filtered(key) {
        return data.requests.filter(function (req) {
            if (key === 'open') { return req.state === 'new' || req.state === 'in_progress'; }
            if (key === 'done') { return req.state === 'done'; }
            if (key === 'rejected') { return req.state === 'rejected'; }
            return true;
        });
    }

    function renderList() {
        if (!loaded && loading) {
            var skeleton = el('div', 'qr-list');
            for (var i = 0; i < 3; i += 1) {
                var row = el('div', 'qr-row is-skeleton');
                row.appendChild(el('span', 'qr-skel qr-skel--ico'));
                var lines = el('span', 'qr-row__main');
                lines.appendChild(el('span', 'qr-skel qr-skel--line'));
                lines.appendChild(el('span', 'qr-skel qr-skel--short'));
                row.appendChild(lines);
                skeleton.appendChild(row);
            }
            return skeleton;
        }
        if (loadError && !loaded) {
            var errorBox = el('div', 'qr-empty');
            errorBox.appendChild(icon('alert', 'qr-empty__ico is-bad'));
            errorBox.appendChild(el('p', 'qr-empty__title', t('تعذّر تحميل طلباتك')));
            errorBox.appendChild(el('p', 'qr-empty__hint', loadError));
            errorBox.appendChild(button('qr-btn qr-btn--ghost', t('أعد المحاولة'),
                                        function () { fetchList(false); }));
            return errorBox;
        }
        var list = filtered(filter);
        if (!list.length) {
            var empty = el('div', 'qr-empty');
            empty.appendChild(icon('inbox', 'qr-empty__ico'));
            empty.appendChild(el('p', 'qr-empty__title', t('لا طلبات هنا بعد')));
            empty.appendChild(el('p', 'qr-empty__hint',
                t('اختر نوع الطلب من الأعلى، وتصلك الإجابة هنا وعلى جوالك.')));
            return empty;
        }
        var box = el('div', 'qr-list');
        list.forEach(function (req) {
            var spec = TYPES[req.type] || { label: req.type, tone: 'slate' };
            var state = STATES[req.state] || STATES['new'];
            var row = button('qr-row' + (req.id === flashId ? ' is-flash' : ''), null,
                             function () { openDetail(req.id); });
            row.appendChild(icon(req.type, 'qr-row__ico tone-' + spec.tone));
            var main = el('span', 'qr-row__main');
            var top = el('span', 'qr-row__title', t(spec.label));
            if (isUpdate(req) && seen.row[req.id] !== req.state) {
                var dot = el('span', 'qr-dot');
                dot.setAttribute('role', 'img');
                dot.setAttribute('aria-label', t('تحديث جديد'));
                top.appendChild(dot);
            }
            main.appendChild(top);
            var meta = el('span', 'qr-row__meta',
                [req.summary, when(req.submitted_at)].filter(Boolean).join(' · '));
            meta.dir = 'auto';
            main.appendChild(meta);
            row.appendChild(main);
            // الرقمُ تحت الحالة لا في سطر الوصف: مختلطاً بالعربية كان
            // يُقطع من أوّله - وهو ما يذكره المندوب حين يتصل.
            var side = el('span', 'qr-row__side');
            side.appendChild(el('span', 'qr-pill tone-' + state.tone, t(state.label)));
            var number = el('span', 'qr-row__num', req.name);
            number.dir = 'ltr';
            side.appendChild(number);
            row.appendChild(side);
            box.appendChild(row);
        });
        return box;
    }

    // ==================================================================
    // الصفحة المنبثقة
    // ==================================================================
    function openSheet(titleText, build) {
        closeSheet(true);
        var overlay = el('div', 'qr-overlay');
        var panel = el('div', 'qr-sheet');
        panel.setAttribute('role', 'dialog');
        panel.setAttribute('aria-modal', 'true');
        panel.setAttribute('aria-labelledby', 'qrSheetTitle');
        var head = el('div', 'qr-sheet__head');
        var title = el('h2', 'qr-sheet__title', titleText);
        title.id = 'qrSheetTitle';
        head.appendChild(title);
        var close = button('qr-iconbtn', null, function () { closeSheet(); });
        close.setAttribute('aria-label', t('إغلاق'));
        close.appendChild(icon('close'));
        head.appendChild(close);
        panel.appendChild(el('span', 'qr-grabber'));
        panel.appendChild(head);
        var body = el('div', 'qr-sheet__body');
        panel.appendChild(body);
        var foot = el('div', 'qr-sheet__foot');
        panel.appendChild(foot);
        overlay.appendChild(panel);
        overlay.addEventListener('click', function (event) {
            if (event.target === overlay) { closeSheet(); }
        });
        panel.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') { closeSheet(); }
        });
        document.body.appendChild(overlay);
        document.body.classList.add('qr-locked');
        sheet = overlay;
        build(body, foot);
        window.requestAnimationFrame(function () { overlay.classList.add('is-open'); });
        try { close.focus({ preventScroll: true }); } catch (e) { close.focus(); }
    }

    function closeSheet(instant) {
        if (!sheet) { return; }
        var node = sheet;
        sheet = null;
        document.body.classList.remove('qr-locked');
        if (instant) { node.remove(); return; }
        node.classList.remove('is-open');
        window.setTimeout(function () { node.remove(); }, 240);
    }

    function errorBox() {
        var box = el('div', 'qr-error hidden');
        box.setAttribute('role', 'alert');
        return box;
    }
    function showError(box, message) {
        box.textContent = message;
        box.dir = 'auto';
        box.classList.remove('hidden');
        box.scrollIntoView({ block: 'nearest' });
    }

    function field(label, control, hint) {
        var wrap = el('div', 'qr-field');
        var id = nextId('qrf');
        var lab = el('label', 'qr-label', label);
        lab.setAttribute('for', id);
        control.id = id;
        wrap.appendChild(lab);
        wrap.appendChild(control);
        if (hint) { wrap.appendChild(el('p', 'qr-hint', hint)); }
        return wrap;
    }
    function input(type, placeholder, attrs) {
        var node = el(type === 'textarea' ? 'textarea' : 'input', 'qr-input');
        if (type !== 'textarea') { node.type = type; }
        if (placeholder) { node.placeholder = placeholder; }
        Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
        return node;
    }

    /** خياراتٌ تُلمس لا قائمةٌ منسدلة: قائمةٌ منسدلة في الشمس وباليد
     *  الأخرى على المقود خطأٌ مضمون. */
    function choices(label, options, value, onChange) {
        var wrap = el('div', 'qr-field');
        var id = nextId('qrg');
        var lab = el('span', 'qr-label', label);
        lab.id = id;
        wrap.appendChild(lab);
        var group = el('div', 'qr-choices');
        group.setAttribute('role', 'radiogroup');
        group.setAttribute('aria-labelledby', id);
        var current = value;
        function paint() {
            Array.prototype.forEach.call(group.children, function (node) {
                var on = node.dataset.value === current;
                node.classList.toggle('is-on', on);
                node.setAttribute('aria-checked', on ? 'true' : 'false');
            });
        }
        options.forEach(function (pair) {
            var node = button('qr-choice', t(pair[1]), function () {
                current = pair[0];
                paint();
                onChange(current);
            });
            node.setAttribute('role', 'radio');
            node.dataset.value = pair[0];
            group.appendChild(node);
        });
        paint();
        wrap.appendChild(group);
        return wrap;
    }

    function stepper(label, min, max, value, onChange) {
        var wrap = el('div', 'qr-field');
        wrap.appendChild(el('span', 'qr-label', label));
        var row = el('div', 'qr-stepper');
        var current = value;
        var out = el('output', 'qr-stepper__value', String(current));
        out.setAttribute('aria-live', 'polite');
        var down = button('qr-stepper__btn', null, function () { set(current - 1); });
        down.setAttribute('aria-label', t('إنقاص'));
        down.appendChild(icon('minus'));
        var up = button('qr-stepper__btn', null, function () { set(current + 1); });
        up.setAttribute('aria-label', t('زيادة'));
        up.appendChild(icon('plus'));
        function set(next) {
            current = Math.min(max, Math.max(min, next));
            out.textContent = String(current);
            down.disabled = current <= min;
            up.disabled = current >= max;
            onChange(current);
        }
        row.appendChild(down);
        row.appendChild(out);
        row.appendChild(up);
        wrap.appendChild(row);
        set(current);
        return wrap;
    }

    function isoDate(date) {
        var month = String(date.getMonth() + 1);
        var day = String(date.getDate());
        return date.getFullYear() + '-' + (month.length < 2 ? '0' : '') + month
            + '-' + (day.length < 2 ? '0' : '') + day;
    }
    function periodFor(key) {
        var now = new Date();
        var firstThis = new Date(now.getFullYear(), now.getMonth(), 1);
        var endLast = new Date(firstThis.getTime() - 86400000);
        if (key === 'this') { return [isoDate(firstThis), isoDate(now)]; }
        if (key === 'last3') {
            return [isoDate(new Date(now.getFullYear(), now.getMonth() - 3, 1)), isoDate(endLast)];
        }
        return [isoDate(new Date(now.getFullYear(), now.getMonth() - 1, 1)), isoDate(endLast)];
    }

    // ------------------------------------------------------------------
    // نموذج الطلب الجديد
    // ------------------------------------------------------------------
    var BUILDERS = {
        statement: function (container, body) {
            var range = periodFor('last');
            body.period_from = range[0];
            body.period_to = range[1];
            var custom = el('div', 'qr-row2 hidden');
            var today = isoDate(new Date());
            var from = input('date', null, { max: today });
            var to = input('date', null, { max: today });
            from.addEventListener('change', function () { body.period_from = from.value; });
            to.addEventListener('change', function () { body.period_to = to.value; });
            custom.appendChild(field(t('من'), from));
            custom.appendChild(field(t('إلى'), to));
            container.appendChild(choices(t('الفترة'), [
                ['last', 'الشهر الماضي'], ['this', 'هذا الشهر'],
                ['last3', 'آخر 3 أشهر'], ['custom', 'فترة أخرى']
            ], 'last', function (key) {
                custom.classList.toggle('hidden', key !== 'custom');
                if (key === 'custom') {
                    body.period_from = from.value;
                    body.period_to = to.value;
                } else {
                    var picked = periodFor(key);
                    body.period_from = picked[0];
                    body.period_to = picked[1];
                }
            }));
            container.appendChild(custom);
        },
        supplies: function (container, body) {
            body.supply_item = 'thermal_bag';
            body.quantity = 1;
            container.appendChild(choices(t('ما الذي تحتاجه؟'), [
                ['thermal_bag', 'شنطة حرارية'], ['uniform', 'زيّ العمل'],
                ['phone_holder', 'حامل جوال'], ['helmet', 'خوذة'],
                ['raincoat', 'معطف مطر'], ['other', 'أخرى']
            ], 'thermal_bag', function (value) { body.supply_item = value; }));
            container.appendChild(stepper(t('الكمية'), 1, 5, 1,
                function (value) { body.quantity = value; }));
        },
        sim: function (container, body) {
            body.quantity = 5;
            container.appendChild(stepper(t('عدد الشرائح'), 1, 50, 5,
                function (value) { body.quantity = value; }));
        },
        data_update: function (container, body) {
            body.update_field = 'phone';
            var value = input('text', '05XXXXXXXX',
                              { dir: 'ltr', inputmode: 'tel', maxlength: '200' });
            value.addEventListener('input', function () { body.new_value = value.value; });
            var hints = { phone: '05XXXXXXXX', iban: 'SA00 0000 0000 0000 0000 0000' };
            container.appendChild(choices(t('ما الذي تريد تغييره؟'), [
                ['phone', 'رقم الجوال'], ['iban', 'الآيبان'], ['address', 'عنوان السكن'],
                ['emergency_contact', 'جهة اتصال للطوارئ'], ['other', 'أخرى']
            ], 'phone', function (key) {
                body.update_field = key;
                var latin = key === 'phone' || key === 'iban';
                value.placeholder = hints[key] || '';
                value.dir = latin ? 'ltr' : 'auto';
                value.setAttribute('inputmode', key === 'phone' ? 'tel' : 'text');
            }));
            container.appendChild(field(t('القيمة الجديدة'), value,
                t('لن يتغيّر شيءٌ قبل أن يراجعه الموظف معك.')));
        },
        complaint: function (container, body) {
            body.complaint_kind = 'complaint';
            container.appendChild(choices(t('النوع'), [
                ['complaint', 'شكوى'], ['suggestion', 'اقتراح']
            ], 'complaint', function (value) { body.complaint_kind = value; }));
        }
    };

    function openNew(type) {
        if (TYPES[type].featured) { openFeatured(type); return; }
        var spec = TYPES[type];
        var body = { type: type };
        openSheet(t(spec.label), function (container, foot) {
            var error = errorBox();
            container.appendChild(error);
            BUILDERS[type](container, body);

            var notesLabel = type === 'complaint' ? t('اكتب التفاصيل')
                : (type === 'supplies' ? t('صف ما تحتاجه') : t('ملاحظة (اختياري)'));
            var notes = input('textarea', null,
                              { rows: type === 'complaint' ? '5' : '3', maxlength: '1000' });
            notes.addEventListener('input', function () { body.description = notes.value; });
            container.appendChild(field(notesLabel, notes,
                type === 'complaint' ? t('كلما كتبت أوضح، كان الرد أسرع.') : null));

            var submit = button('qr-btn qr-btn--primary', t('إرسال الطلب'), function () {
                if (submit.disabled) { return; }
                error.classList.add('hidden');
                submit.disabled = true;
                submit.textContent = t('جارٍ الإرسال...');
                call(API_NEW, body).then(function (json) {
                    var created = json.request;
                    data.requests.unshift(created);
                    flashId = created.id;
                    filter = 'all';
                    closeSheet();
                    render();
                    toast(t('وصل طلبك {name}', { name: created.name }), 'ok');
                    window.setTimeout(function () { flashId = null; }, 2400);
                }).catch(function (err) {
                    showError(error, err.message);
                }).then(function () {
                    submit.disabled = false;
                    submit.textContent = t('إرسال الطلب');
                });
            });
            foot.appendChild(submit);
        });
    }

    // ------------------------------------------------------------------
    // السلفة والإجازة: نموذجان تُجلب خياراتُهما من جسريهما أولاً
    // ------------------------------------------------------------------
    function openFeatured(type) {
        var entry = serverType(type) || {};
        var spec = TYPES[type];
        openSheet(t(spec.label), function (container, foot) {
            container.appendChild(el('p', 'qr-hint', t('جارٍ التحميل...')));
            call(entry.options_url, {}).then(function (options) {
                container.textContent = '';
                var builder = type === 'advance' ? buildAdvance : buildLeave;
                builder(container, foot, options, entry);
                // نموذجٌ محجوبٌ (سلفةٌ معلّقة، بلا ملف موظف) بلا زرّ: لا
                // يُترك شريطُ الأسفل أبيضَ فارغاً.
                foot.classList.toggle('hidden', !foot.children.length);
            }).catch(function (err) {
                container.textContent = '';
                var box = errorBox();
                container.appendChild(box);
                showError(box, err.message);
            });
        });
    }

    function blocked(container, message) {
        var box = el('div', 'qr-empty');
        box.appendChild(icon('alert', 'qr-empty__ico'));
        box.appendChild(el('p', 'qr-empty__title', message));
        container.appendChild(box);
    }

    function submitButton(foot, error, url, body, done) {
        var submit = button('qr-btn qr-btn--primary', t('إرسال الطلب'), function () {
            if (submit.disabled) { return; }
            error.classList.add('hidden');
            submit.disabled = true;
            submit.textContent = t('جارٍ الإرسال...');
            call(url, body).then(function (json) {
                closeSheet();
                filter = 'all';
                toast(json.message || t('وصل طلبك {name}', { name: json.name || '' }), 'ok');
                if (done) { done(json); }
                return fetchList(true);
            }).catch(function (err) {
                showError(error, err.message);
            }).then(function () {
                submit.disabled = false;
                submit.textContent = t('إرسال الطلب');
            });
        });
        foot.appendChild(submit);
    }

    function buildAdvance(container, foot, json, entry) {
        var options = json.advance || json;
        if (!options.can_request) {
            blocked(container, t('لا ملف موظف مرتبط بك - راجع الموارد البشرية.'));
            return;
        }
        if (options.one_at_a_time && options.open_count) {
            blocked(container, t('لديك طلب سلفة لم يُحسم بعد. انتظر البتّ فيه قبل طلب آخر.'));
            return;
        }
        var body = { amount: '', reason_id: '', method: 'bank_transfer',
                     detail: options.iban || '', note: '' };
        var error = errorBox();
        container.appendChild(error);

        var money = el('div', 'qr-money');
        var amount = input('number', '0', { inputmode: 'decimal', min: '1',
                                            max: String(options.max_amount || '') });
        amount.className = 'qr-money__input';
        amount.addEventListener('input', function () { body.amount = amount.value; });
        money.appendChild(amount);
        money.appendChild(el('span', 'qr-money__cur', t('ر.س')));
        container.appendChild(field(t('المبلغ'), money,
            options.max_amount ? t('الحد الأعلى {max} ر.س', { max: options.max_amount }) : null));
        // الحقلُ داخل غلاف: التسميةُ تُربط بالحقل نفسه لا بالغلاف.
        var moneyLabel = money.parentNode.querySelector('label');
        amount.id = money.id;
        money.removeAttribute('id');
        moneyLabel.setAttribute('for', amount.id);

        var reasons = (options.reasons || []).map(function (item) {
            return [String(item.id), item.name];
        });
        if (reasons.length) {
            body.reason_id = reasons[0][0];
            container.appendChild(choices(t('سبب السلفة'), reasons, reasons[0][0],
                function (value) { body.reason_id = value; }));
        }
        var detail = input('text', t('رقم الآيبان أو المحفظة'),
                           { dir: 'ltr', maxlength: '40' });
        detail.value = body.detail;
        detail.addEventListener('input', function () { body.detail = detail.value; });
        container.appendChild(choices(t('طريقة الاستلام'), [
            ['bank_transfer', 'تحويل بنكي'], ['stc_pay', 'STC Pay']
        ], 'bank_transfer', function (value) {
            body.method = value;
            detail.value = value === 'bank_transfer' ? (options.iban || '') : (options.phone || '');
            body.detail = detail.value;
        }));
        container.appendChild(field(t('رقم الآيبان أو المحفظة'), detail));
        var note = input('textarea', null, { rows: '2', maxlength: '500' });
        note.addEventListener('input', function () { body.note = note.value; });
        container.appendChild(field(t('ملاحظة (اختياري)'), note,
            t('مسار الموافقة: مدير المشروع ← المدير العام ← الصرف')));
        submitButton(foot, error, entry.submit_url, body);
    }

    function daysBetween(from, to) {
        if (!from || !to) { return 0; }
        var start = new Date(from + 'T00:00:00');
        var end = new Date(to + 'T00:00:00');
        return Math.round((end - start) / 86400000) + 1;
    }

    function buildLeave(container, foot, options, entry) {
        if (!options.can_request) {
            blocked(container, options.message
                || t('لا ملف موظف مرتبط بك - راجع الموارد البشرية.'));
            return;
        }
        var body = { date_from: '', date_to: '', note: '' };
        var error = errorBox();
        container.appendChild(error);

        var balance = el('div', 'qr-balance');
        balance.appendChild(el('span', 'qr-balance__label', t('رصيدك')));
        balance.appendChild(el('span', 'qr-balance__value',
            t('{n} يوم', { n: Number(options.balance || 0).toLocaleString(locale(),
                { maximumFractionDigits: 2 }) })));
        balance.appendChild(el('span', 'qr-balance__hint',
            t('يُضاف 1.75 يوم كل شهر، و2.5 بعد خمس سنوات خدمة.')));
        container.appendChild(balance);

        var today = isoDate(new Date());
        var range = el('div', 'qr-row2');
        var from = input('date', null, { min: today });
        var to = input('date', null, { min: today });
        range.appendChild(field(t('من تاريخ'), from));
        range.appendChild(field(t('إلى تاريخ'), to));
        container.appendChild(range);
        var count = el('p', 'qr-hint');
        container.appendChild(count);
        function refresh() {
            body.date_from = from.value;
            body.date_to = to.value;
            if (from.value && !to.value) { to.value = from.value; body.date_to = from.value; }
            to.min = from.value || today;
            var days = daysBetween(body.date_from, body.date_to);
            count.textContent = days > 0
                ? t('المطلوب {n} يوم تقويمي — يحسب النظام أيام العمل منها.', { n: days }) : '';
            count.classList.toggle('is-warn', days > Number(options.balance || 0));
            if (days > Number(options.balance || 0)) {
                count.textContent += ' ' + t('المطلوب أكثر من رصيدك.');
            }
        }
        from.addEventListener('change', refresh);
        to.addEventListener('change', refresh);
        var note = input('textarea', null, { rows: '2', maxlength: '500' });
        note.addEventListener('input', function () { body.note = note.value; });
        container.appendChild(field(t('ملاحظة (اختياري)'), note,
            t('يوافق عليها مدير المشروع، ويصلك إشعار.')));
        submitButton(foot, error, entry.submit_url, body);
    }

    // ------------------------------------------------------------------
    // تفاصيل الطلب
    // ------------------------------------------------------------------
    function openDetail(id) {
        var req = data.requests.filter(function (item) { return item.id === id; })[0];
        if (!req) { return; }
        seen.row[req.id] = req.state;
        seen.tab[req.id] = req.state;
        saveSeen();
        updateBadge();
        var spec = TYPES[req.type] || { label: req.type, tone: 'slate' };
        var state = STATES[req.state] || STATES['new'];
        openSheet(req.name, function (container, foot) {
            var hero = el('div', 'qr-hero tone-' + spec.tone);
            hero.appendChild(icon(req.type, 'qr-hero__ico'));
            var heroText = el('div', 'qr-hero__text');
            heroText.appendChild(el('span', 'qr-hero__label', t(spec.label)));
            if (req.summary) { heroText.appendChild(el('span', 'qr-hero__summary', req.summary)); }
            hero.appendChild(heroText);
            hero.appendChild(el('span', 'qr-pill tone-' + state.tone, t(state.label)));
            container.appendChild(hero);

            // المسار: أين وصل طلبي؟ - السؤال الذي كان يُسأل بالهاتف.
            var closed = req.state === 'done' || req.state === 'rejected'
                || req.state === 'cancelled';
            var steps = [
                { label: 'قُدّم الطلب', time: when(req.submitted_at), done: true },
                { label: req.state === 'new' ? 'بانتظار الموظف' : 'بدأت معالجته',
                  done: req.state !== 'new' && req.state !== 'cancelled',
                  current: req.state === 'new' || req.state === 'in_progress' },
                { label: STATES[closed ? req.state : 'done'].label,
                  time: closed ? when(req.responded_at) : '', done: closed,
                  bad: req.state === 'rejected' || req.state === 'cancelled' }
            ];
            var track = el('ol', 'qr-track');
            steps.forEach(function (step) {
                var item = el('li', 'qr-track__step'
                    + (step.done ? ' is-done' : '')
                    + (step.current && !step.done ? ' is-current' : '')
                    + (step.bad ? ' is-bad' : ''));
                var dot = el('span', 'qr-track__dot');
                if (step.done) { dot.appendChild(icon(step.bad ? 'close' : 'check')); }
                item.appendChild(dot);
                var text = el('span', 'qr-track__text');
                text.appendChild(el('span', 'qr-track__label', t(step.label)));
                if (step.time) { text.appendChild(el('span', 'qr-track__time', step.time)); }
                item.appendChild(text);
                track.appendChild(item);
            });
            container.appendChild(track);

            if (req.response) {
                var reply = el('div', 'qr-reply' + (req.state === 'rejected' ? ' is-bad' : ''));
                reply.appendChild(el('span', 'qr-reply__label', t('ردّ الإدارة')));
                var replyText = el('p', 'qr-reply__text', req.response);
                replyText.dir = 'auto';
                reply.appendChild(replyText);
                container.appendChild(reply);
            }
            if (req.description) {
                var mine = el('div', 'qr-note');
                mine.appendChild(el('span', 'qr-reply__label', t('تفاصيلك')));
                var mineText = el('p', 'qr-reply__text', req.description);
                mineText.dir = 'auto';
                mine.appendChild(mineText);
                container.appendChild(mine);
            }

            if (req.has_file) {
                var download = button('qr-btn qr-btn--primary', null, function () {
                    downloadFile(req, download);
                });
                download.appendChild(icon('download'));
                download.appendChild(el('span', 'qr-btn__label', t('تنزيل الملف')));
                foot.appendChild(download);
            }
            if (req.can_cancel) {
                var armed = false;
                var cancel = button('qr-btn qr-btn--danger-ghost', t('إلغاء الطلب'), function () {
                    // ضغطتان لا نافذةُ تأكيد: النوافذُ مكتومةٌ في بعض
                    // التطبيقات المثبَّتة، فيضغط المندوب ولا يحدث شيء.
                    if (!armed) {
                        armed = true;
                        cancel.textContent = t('اضغط مرة أخرى لتأكيد الإلغاء');
                        cancel.classList.add('is-armed');
                        return;
                    }
                    cancel.disabled = true;
                    call(req.cancel_url || API_CANCEL.replace('{id}', req.id), {})
                        .then(function () {
                        closeSheet();
                        toast(t('أُلغي الطلب'), 'ok');
                        return fetchList(true);
                    }).catch(function (err) {
                        cancel.disabled = false;
                        toast(err.message, 'error');
                    });
                });
                foot.appendChild(cancel);
            }
            if (!foot.children.length) { foot.classList.add('hidden'); }
        });
        render();
    }

    function downloadFile(req, node) {
        var label = node.querySelector('.qr-btn__label');
        node.disabled = true;
        label.textContent = t('جارٍ التنزيل...');
        call(req.file_url || API_FILE.replace('{id}', req.id), {}, true).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var link = document.createElement('a');
            link.href = url;
            link.download = req.filename || req.name;
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
        }).catch(function () {
            toast(t('تعذّر تنزيل الملف'), 'error');
        }).then(function () {
            node.disabled = false;
            label.textContent = t('تنزيل الملف');
        });
    }

    // ==================================================================
    // الإقلاع
    // ==================================================================
    function boot() {
        pane = document.getElementById('tabRequests');
        if (!pane || !window.qdTabs) { return; }
        window.qdTabs.register({
            id: 'requests', label: 'طلباتي', order: 20, pane: pane,
            icon: '<rect x="5" y="4" width="14" height="17" rx="2"/>'
                + '<path d="M9 3h6v3H9zM9 11h6M9 15h4"/>',
            onShow: function () {
                markTabSeen();
                if (!loaded || Date.now() - lastFetch > 30000) { fetchList(loaded); }
                else { render(); }
            }
        });
        render();
        if (I18N && I18N.onChange) {
            I18N.onChange(function () { closeSheet(true); render(); });
        }
        // الشارةُ تُحدَّث وهو في شاشة التوصيل: "قُبل طلبك" يُرى بلا فتح.
        window.setTimeout(function () { fetchList(true); }, 1500);
        window.setInterval(function () {
            if (document.visibilityState === 'visible' && token()) { fetchList(true); }
        }, REFRESH_MS);
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'visible' && token()
                    && Date.now() - lastFetch > 60000) {
                fetchList(true);
            }
        });
    }

    boot();
})();
