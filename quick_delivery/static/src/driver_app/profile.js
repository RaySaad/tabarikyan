/* «ملفي» في تطبيق المندوب: بياناته وأنواع عمله، والدخول بالبصمة أو الوجه.
 *
 * والأقسامُ الأخرى (الوثائق، مسيّر الراتب) يُضيفها جسرُ الموظفين عبر
 * window.qdProfile.register - فلا يعرف هذا الملفُّ الموارد البشرية.
 * والنصوصُ عُقدٌ لا innerHTML، إلا الأيقونات الثابتة المكتوبة هنا.
 */
(function () {
    'use strict';

    var EN = {
        'ملفي': 'My profile',
        'فوري': 'Instant',
        'طرود': 'Parcels',
        'شرائح': 'SIM cards',
        'منصّات': 'Platforms',
        'لوحة المركبة {p}': 'Plate {p}',
        'الدخول بالبصمة أو الوجه': 'Fingerprint or face sign-in',
        'مفعّل على هذا الجوال': 'On for this phone',
        'ادخل بلمسةٍ أو نظرة بدل الرمز السري. لا تخرج بصمتك من جوالك أبداً.':
            'Sign in with a touch or a glance instead of your PIN. Your fingerprint never leaves your phone.',
        'تفعيل على هذا الجوال': 'Turn on for this phone',
        'إيقاف على هذا الجوال': 'Turn off for this phone',
        'جوالك أو متصفحك لا يدعم الدخول بالبصمة.': 'Your phone or browser does not support fingerprint sign-in.',
        'افتح التطبيق المثبّت على الشاشة الرئيسية لتفعيل البصمة.': 'Open the app installed on your home screen to turn on fingerprint sign-in.',
        'فُعّل الدخول بالبصمة': 'Fingerprint sign-in is on',
        'أُوقف الدخول بالبصمة على هذا الجوال': 'Fingerprint sign-in is off for this phone',
        'أُلغي التحقّق': 'Verification cancelled',
        'مفعّل أيضاً على {n} جهاز آخر': 'Also on {n} other device(s)',
        'جاري التحميل...': 'Loading...',
        'تعذّر تحميل ملفك': 'Could not load your profile',
        'إعادة المحاولة': 'Retry'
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

    var API_PROFILE = '/api/v1/driver/profile';
    var API_REG_OPTIONS = '/api/v1/driver/passkey/register/options';
    var API_REG = '/api/v1/driver/passkey/register';
    var API_DELETE = '/api/v1/driver/passkey/{id}/delete';
    var DISMISS_KEY = 'qd_passkey_hint_seen';

    var pane = null;
    var head = null;
    var host = null;
    var security = null;
    var data = null;
    var loading = false;
    var platformAuth = null;   // هل في الجوال بصمةٌ أو وجهٌ يتحقّق به؟
    var sections = [];

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = text; }
        return node;
    }
    function app() { return window.qdApp || {}; }
    function toast(message, kind) { if (app().toast) { app().toast(message, kind); } }

    function call(url, body) {
        if (navigator.onLine === false) {
            return Promise.reject(new Error(t('لا يوجد اتصال بالإنترنت')));
        }
        var payload = body || {};
        payload.lang = lang();
        return window.fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json',
                       'Authorization': 'Bearer ' + (app().token ? app().token() : '') },
            body: JSON.stringify(payload)
        }).then(function (response) {
            return response.json().catch(function () { return {}; }).then(function (json) {
                if (response.status === 401 && json.code === 'session_expired' && app().expired) {
                    app().expired();
                }
                if (!response.ok) { throw new Error(json.error || t('تعذّر تنفيذ الطلب')); }
                return json;
            });
        });
    }

    // ------------------------------------------------------------ الرأس
    function renderHead() {
        head.textContent = '';
        if (!data) { return; }
        var avatar = el('div', 'qp-avatar', (data.name || '?').trim().charAt(0));
        var info = el('div', 'qp-head__info');
        info.appendChild(el('div', 'qp-head__name', data.name));
        if (data.phone_tail) {
            info.appendChild(el('div', 'qp-head__phone', '•••• ' + data.phone_tail));
        }
        var chips = el('div', 'qp-chips');
        var work = data.work || {};
        [['instant', 'فوري'], ['parcels', 'طرود'], ['sims', 'شرائح'],
         ['platforms', 'منصّات']].forEach(function (pair) {
            if (work[pair[0]]) { chips.appendChild(el('span', 'qp-chip', t(pair[1]))); }
        });
        info.appendChild(chips);
        if (data.vehicle_plate) {
            info.appendChild(el('div', 'qp-head__plate',
                                t('لوحة المركبة {p}', { p: data.vehicle_plate })));
        }
        head.appendChild(avatar);
        head.appendChild(info);
    }

    // ------------------------------------------------------------ البصمة
    var FP_ICON = '<path d="M12 11v3M8.5 8.5a5 5 0 0 1 8 2.5c.3 2 .1 4-.6 6M7 12c0 2.5-.5 4.5-1.5 6M12 7a5 5 0 0 0-5 5"/>'
        + '<path d="M15 14c0 2-.4 3.8-1.2 5.4M9.6 14.5c0 1.8-.4 3.4-1.1 4.8"/>';

    function myPasskey() {
        var info = app().passkey && app().passkey.info();
        if (!info || !data) { return null; }
        var found = null;
        (data.passkeys || []).forEach(function (key) {
            if (key.credential_id === info.credential_id) { found = key; }
        });
        return found;
    }

    function renderSecurity() {
        security.textContent = '';
        var top = el('div', 'qp-card__top');
        var icon = el('span', 'qp-icon tone-green');
        icon.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + FP_ICON + '</svg>';
        top.appendChild(icon);
        var titles = el('div');
        titles.appendChild(el('h3', 'qp-card__title', t('الدخول بالبصمة أو الوجه')));
        var mine = myPasskey();
        if (mine) { titles.appendChild(el('div', 'qp-ok', t('مفعّل على هذا الجوال'))); }
        top.appendChild(titles);
        security.appendChild(top);

        security.appendChild(el('p', 'qp-hint',
            t('ادخل بلمسةٍ أو نظرة بدل الرمز السري. لا تخرج بصمتك من جوالك أبداً.')));

        var others = (data && data.passkeys || []).length - (mine ? 1 : 0);
        if (others > 0) {
            security.appendChild(el('p', 'qp-hint', t('مفعّل أيضاً على {n} جهاز آخر', { n: others })));
        }

        var pk = app().passkey;
        if (!pk || !pk.supported() || platformAuth === false) {
            security.appendChild(el('p', 'qp-warn', t('جوالك أو متصفحك لا يدعم الدخول بالبصمة.')));
            return;
        }
        var button = el('button', mine ? 'qd-btn qd-btn--ghost' : 'qd-btn qd-btn--primary',
                        mine ? t('إيقاف على هذا الجوال') : t('تفعيل على هذا الجوال'));
        button.type = 'button';
        button.addEventListener('click', function () {
            button.disabled = true;
            (mine ? turnOff(mine) : turnOn()).then(function () {
                button.disabled = false;
            });
        });
        security.appendChild(button);
    }

    function deviceLabel() {
        var ua = navigator.userAgent || '';
        if (/iPhone/.test(ua)) { return 'iPhone'; }
        if (/iPad/.test(ua)) { return 'iPad'; }
        if (/Android/.test(ua)) {
            var model = ua.match(/Android [\d.]+; ([^;)]+)/);
            return model ? 'Android - ' + model[1].trim() : 'Android';
        }
        return ua.slice(0, 60);
    }

    function turnOn() {
        var pk = app().passkey;
        var phone = (app().phone && app().phone()) || (data && data.phone);
        return call(API_REG_OPTIONS).then(function (res) {
            var options = res.publicKey;
            return navigator.credentials.create({ publicKey: {
                challenge: pk.toBuf(options.challenge),
                rp: options.rp,
                user: { id: pk.toBuf(options.user.id), name: options.user.name,
                        displayName: options.user.displayName },
                pubKeyCredParams: options.pubKeyCredParams,
                authenticatorSelection: options.authenticatorSelection,
                attestation: options.attestation,
                timeout: options.timeout,
                excludeCredentials: (options.excludeCredentials || []).map(function (item) {
                    return { type: item.type, id: pk.toBuf(item.id) };
                })
            } });
        }).then(function (credential) {
            return call(API_REG, {
                clientDataJSON: pk.toB64(credential.response.clientDataJSON),
                attestationObject: pk.toB64(credential.response.attestationObject),
                device: deviceLabel()
            });
        }).then(function (res) {
            pk.save({ phone: phone, credential_id: res.credential_id });
            data.passkeys = res.passkeys || [];
            markHintSeen();
            renderSecurity();
            toast(t('فُعّل الدخول بالبصمة'), 'ok');
        }).catch(function (error) {
            if (error && (error.name === 'NotAllowedError' || error.name === 'AbortError')) {
                toast(t('أُلغي التحقّق'), 'error');
            } else if (error && error.name === 'InvalidStateError') {
                // المفتاحُ مسجَّلٌ أصلاً على هذا الجوال (أُعيد تثبيت التطبيق).
                toast(t('جوالك أو متصفحك لا يدعم الدخول بالبصمة.'), 'error');
            } else {
                toast((error && error.message) || t('تعذّر تنفيذ الطلب'), 'error');
            }
        });
    }

    function turnOff(passkey) {
        return call(API_DELETE.replace('{id}', passkey.id)).then(function (res) {
            app().passkey.save(null);
            data.passkeys = res.passkeys || [];
            renderSecurity();
            toast(t('أُوقف الدخول بالبصمة على هذا الجوال'), 'ok');
        }).catch(function (error) {
            toast((error && error.message) || t('تعذّر تنفيذ الطلب'), 'error');
        });
    }

    // ------------------------------------------------------------ التحميل
    function load() {
        if (loading) { return; }
        loading = true;
        call(API_PROFILE).then(function (res) {
            data = res;
            renderHead();
            renderSecurity();
            updateHint();
        }).catch(function () {
            head.textContent = '';
            var box = el('div', 'qp-error');
            box.appendChild(el('p', '', t('تعذّر تحميل ملفك')));
            var retry = el('button', 'qd-btn qd-btn--ghost', t('إعادة المحاولة'));
            retry.type = 'button';
            retry.addEventListener('click', load);
            box.appendChild(retry);
            head.appendChild(box);
        }).then(function () { loading = false; });
        sections.forEach(function (section) {
            if (typeof section.refresh === 'function') {
                try { section.refresh(); } catch (err) { /* قسمٌ واحد لا يُسقط الشاشة */ }
            }
        });
    }

    // شارةٌ على التبويب حتى يرى عرضَ البصمة مرةً واحدة.
    function hintSeen() {
        try { return window.localStorage.getItem(DISMISS_KEY) === '1'; } catch (err) { return true; }
    }
    function markHintSeen() {
        try { window.localStorage.setItem(DISMISS_KEY, '1'); } catch (err) { /* لا بأس */ }
        if (window.qdTabs) { window.qdTabs.badge('profile', 0); }
    }
    function updateHint() {
        var pk = app().passkey;
        var show = pk && pk.supported() && platformAuth !== false && !pk.info() && !hintSeen();
        if (window.qdTabs) { window.qdTabs.badge('profile', show ? 1 : 0); }
    }

    window.qdProfile = {
        /** قسمٌ من وحدةٍ أخرى: {id, order, el, refresh}. */
        register: function (spec) {
            if (!spec || !spec.el || sections.some(function (s) { return s.id === spec.id; })) {
                return;
            }
            spec.order = typeof spec.order === 'number' ? spec.order : 50;
            sections.push(spec);
            sections.sort(function (a, b) { return a.order - b.order; });
            if (host) {
                sections.forEach(function (section) { host.appendChild(section.el); });
            }
        }
    };

    function init() {
        pane = document.getElementById('tabProfile');
        if (!pane || !window.qdTabs) { return; }
        pane.appendChild(el('h2', 'qp-title', t('ملفي')));
        head = el('div', 'qd-card qp-head');
        head.appendChild(el('p', 'qp-hint', t('جاري التحميل...')));
        host = el('div', 'qp-sections');
        security = el('div', 'qd-card qp-card');
        pane.appendChild(head);
        pane.appendChild(host);
        pane.appendChild(security);
        sections.forEach(function (section) { host.appendChild(section.el); });

        if (window.PublicKeyCredential
                && window.PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable) {
            window.PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()
                .then(function (ok) { platformAuth = !!ok; if (data) { renderSecurity(); } updateHint(); })
                .catch(function () { platformAuth = false; });
        } else {
            platformAuth = false;
        }

        window.qdTabs.register({
            id: 'profile', label: 'ملفي', order: 30, pane: pane,
            icon: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
            onShow: function () {
                markHintSeen();
                load();
            }
        });
        if (I18N && I18N.onChange) {
            I18N.onChange(function () {
                var title = pane.querySelector('.qp-title');
                if (title) { title.textContent = t('ملفي'); }
                if (data) { renderHead(); renderSecurity(); }
            });
        }
        // بعد الدخول: الشارةُ تُحسب بلا انتظار فتح التبويب.
        window.setTimeout(updateHint, 1500);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
}());
