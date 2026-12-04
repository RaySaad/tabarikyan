/* تطبيق المندوب - جافاسكربت خام، بلا إطار ولا مكتبة خارجية.
 *
 * بديل تطبيق Flutter/APK: نفس الوظائف، بلا توزيع ملف ولا تحديث يدوي
 * على كل جهاز - المندوب يفتح الرابط، يُثبّته على الشاشة الرئيسية، ثم
 * يدخل بجواله ورمزه السري.
 */
(function () {
    'use strict';

    var API_LOGIN = '/api/v1/driver/login';
    var API_LOGOUT = '/api/v1/driver/logout';
    var API_STATE = '/api/v1/driver/state';
    var API_PUSH_KEY = '/api/v1/driver/push/key';
    var API_ACCEPT = '/api/v1/driver/order/{id}/accept';
    var API_DECLINE = '/api/v1/driver/order/{id}/decline';
    var API_PUSH_SUB = '/api/v1/driver/push/subscribe';
    var SESSION_KEY = 'qd_driver_session';
    var POLL_MS = 8000;
    var pushSyncing = false;
    var acceptLeft = 0;
    var LATE_SECONDS = 600;

    var session = null;        // {token, name}
    var isOnline = false;      // حالة الوردية، لا حالة الشبكة
    var order = null;
    var remaining = 0;
    // الدقّة تُحفظ مع الإحداثيات: قاعدة "٢٠٠ متر" بلا معنى إن كان
    // الجوال يقول "±٥٠٠ متر"، فالخادم يحتاجها ليقرّر أيثق بالقراءة.
    // و at وقت القراءة: موقعٌ عمره دقائق لا يُثبت وقوفاً عند الباب.
    var position = { lat: null, lng: null, accuracy: null, at: 0 };
    var photoPayload = null;
    var pollTimer = null;
    var tickTimer = null;
    var geoWatch = null;
    var wakeLock = null;
    var busy = false;
    var audioCtx = null;
    var installEvent = null;
    var toastTimer = null;
    var swRegistration = null;
    // الطلب "مقروء" حين يراه المندوب فعلاً: قبلها يتكرّر التنبيه.
    // طلبٌ يصل والجوال في الجيب لا ينفع فيه تنبيه واحد.
    var orderSeen = false;
    var alertTimer = null;
    var ALERT_REPEAT_MS = 25000;

    function $(id) { return document.getElementById(id); }

    // ==================================================================
    // التخزين المحلي - قد يكون محجوباً في نافذة خاصة فلا نسقط لذلك
    // ==================================================================
    function loadSession() {
        try {
            var raw = window.localStorage.getItem(SESSION_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch (err) { return null; }
    }

    function saveSession(value) {
        try {
            if (value) {
                window.localStorage.setItem(SESSION_KEY, JSON.stringify(value));
            } else {
                window.localStorage.removeItem(SESSION_KEY);
            }
        } catch (err) { /* الجلسة تبقى في الذاكرة لهذه الصفحة */ }
    }

    // ==================================================================
    // التنبيهات
    // ==================================================================
    function toast(message, kind) {
        var box = $('toast');
        box.textContent = message;
        box.className = 'qd-toast' + (kind ? ' qd-toast--' + kind : '');
        box.classList.remove('hidden');
        if (toastTimer) { window.clearTimeout(toastTimer); }
        toastTimer = window.setTimeout(function () {
            box.classList.add('hidden');
        }, kind === 'error' ? 6000 : 3200);
    }

    /**
     * قناة الصوت في المتصفحات المحمولة تُفتح بإيماءة مستخدم فقط.
     * كان الصوت يُرفض صامتاً حين يفتح المندوب التطبيق فيجد طلباً
     * بانتظاره: لا إيماءة سبقت، فلا صوت - ولا يعلم أن ثمة طلباً.
     */
    function unlockAudio() {
        try {
            if (!audioCtx) {
                var Ctor = window.AudioContext || window.webkitAudioContext;
                if (!Ctor) { return; }
                audioCtx = new Ctor();
            }
            if (audioCtx.state === 'suspended') { audioCtx.resume(); }
        } catch (err) { /* ignore */ }
    }

    function beep() {
        // صوت مُولَّد محلياً: النسخة السابقة كانت تجلبه من
        // actions.google.com - فلا صوت بلا إنترنت ولا على شبكة محجوبة.
        try {
            if (!audioCtx) {
                var Ctor = window.AudioContext || window.webkitAudioContext;
                if (!Ctor) { return; }
                audioCtx = new Ctor();
            }
            if (audioCtx.state === 'suspended') { audioCtx.resume(); }
            [0, 0.18].forEach(function (offset) {
                var osc = audioCtx.createOscillator();
                var gain = audioCtx.createGain();
                osc.type = 'sine';
                osc.frequency.value = 880;
                gain.gain.setValueAtTime(0.0001, audioCtx.currentTime + offset);
                gain.gain.exponentialRampToValueAtTime(
                    0.3, audioCtx.currentTime + offset + 0.02);
                gain.gain.exponentialRampToValueAtTime(
                    0.0001, audioCtx.currentTime + offset + 0.15);
                osc.connect(gain);
                gain.connect(audioCtx.destination);
                osc.start(audioCtx.currentTime + offset);
                osc.stop(audioCtx.currentTime + offset + 0.16);
            });
        } catch (err) { /* الصوت ترف، لا نُسقط التطبيق لأجله */ }
        try {
            if (navigator.vibrate) { navigator.vibrate([200, 90, 200]); }
        } catch (err) { /* ignore */ }
    }

    /**
     * إشعار نظام حقيقي - يظهر والشاشة مطفأة والتطبيق في الخلفية.
     *
     * الصوت والاهتزاز داخل الصفحة يتوقّفان حين يُجمّد المتصفح
     * المؤقّتات، والمندوب يضع جواله في جيبه طوال الوردية. هذا يصل.
     *
     * بلا تفاصيل عمداً: لا اسم عميل ولا عنوان ولا مبلغ على شاشة
     * مقفلة في جهاز قد يُسلَّم لمندوب آخر غداً.
     */
    function systemNotify(title, body) {
        if (!('Notification' in window)
                || Notification.permission !== 'granted') {
            return;
        }
        var options = {
            body: body,
            icon: '/quick_delivery/static/src/driver_app/icon-192.png',
            badge: '/quick_delivery/static/src/driver_app/icon-192.png',
            vibrate: [300, 120, 300, 120, 300],
            // tag واحد: التنبيه المتكرّر يستبدل السابق ولا يُراكم
            // عشرة إشعارات على الشاشة.
            tag: 'qd-order',
            renotify: true,
            requireInteraction: true,
            lang: 'ar',
            dir: 'rtl'
        };
        try {
            if (swRegistration && swRegistration.showNotification) {
                swRegistration.showNotification(title, options);
            } else {
                new Notification(title, options);
            }
        } catch (err) { /* بعض المتصفحات ترفض بلا عامل خدمي */ }
    }

    function askNotificationPermission() {
        if (!('Notification' in window)) { return; }
        if (Notification.permission !== 'default') {
            renderNotifyBar();
            return;
        }
        // يُطلب عند بدء الوردية لا عند فتح الصفحة: السياق واضح
        // ("لتصلك الطلبات")، والطلب بلا سياق يُرفض عادةً.
        try {
            Notification.requestPermission().then(function (result) {
                renderNotifyBar();
                if (result === 'granted') { ensurePushSubscription(); }
            });
        } catch (err) {
            Notification.requestPermission(function (result) {
                renderNotifyBar();
                if (result === 'granted') { ensurePushSubscription(); }
            });
        }
    }

    function renderNotifyBar() {
        var bar = $('notifyBar');
        if (!bar) { return; }
        var blocked = ('Notification' in window)
            && Notification.permission === 'denied';
        bar.classList.toggle('hidden', !(blocked && isOnline));
    }

    /** يتكرّر التنبيه حتى يرى المندوب الطلب. */
    function startAlertLoop() {
        stopAlertLoop();
        alertTimer = window.setInterval(function () {
            if (!order || orderSeen) { stopAlertLoop(); return; }
            beep();
            systemNotify('طلب توصيل بانتظارك',
                         'لم يُفتح بعد - افتح التطبيق');
        }, ALERT_REPEAT_MS);
    }

    function stopAlertLoop() {
        if (alertTimer) { window.clearInterval(alertTimer); alertTimer = null; }
    }

    // ==================================================================
    // نداءات الخادم
    // ==================================================================
    function callApi(url, body, withAuth) {
        var headers = { 'Content-Type': 'application/json' };
        if (withAuth !== false && session) {
            headers.Authorization = 'Bearer ' + session.token;
        }
        return window.fetch(url, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(body || {})
        }).then(function (response) {
            setNetworkBar(false);
            return response.json().catch(function () {
                return { status: 'error', error: 'رد غير مفهوم من الخادم' };
            }).then(function (data) {
                if (!response.ok) {
                    var error = new Error(data.error || 'تعذّر تنفيذ الطلب');
                    error.code = data.code;
                    error.status = response.status;
                    throw error;
                }
                return data;
            });
        }, function () {
            setNetworkBar(true);
            var error = new Error('لا يوجد اتصال بالخادم - سنعيد المحاولة');
            error.offline = true;
            throw error;
        });
    }

    // ==================================================================
    // الدفع من الخادم (Web Push)
    // ==================================================================
    // تنبيه الصفحة لا يعمل إلا والتطبيق مفتوح: لا كود يعمل بعد إغلاقه
    // فلا أحد يسأل الخادم. الاشتراك هنا يجعل الخادم هو من يدفع، فيوقظ
    // المتصفحُ العاملَ الخدمي ولو كان الجوال في الجيب والتطبيق مغلقاً.
    function urlBase64ToUint8Array(value) {
        var padded = (value + '='.repeat((4 - value.length % 4) % 4))
            .replace(/-/g, '+').replace(/_/g, '/');
        var raw = window.atob(padded);
        var output = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) {
            output[i] = raw.charCodeAt(i);
        }
        return output;
    }

    function ensurePushSubscription() {
        if (!session || !swRegistration || !swRegistration.pushManager) {
            return;
        }
        if (!('Notification' in window)
                || Notification.permission !== 'granted') {
            return;
        }
        if (pushSyncing) { return; }
        pushSyncing = true;

        swRegistration.pushManager.getSubscription()
            .then(function (existing) {
                if (existing) { return existing; }
                return window.fetch(API_PUSH_KEY)
                    .then(function (response) { return response.json(); })
                    .then(function (data) {
                        if (!data || !data.public_key) {
                            throw new Error('لا مفتاح دفع');
                        }
                        return swRegistration.pushManager.subscribe({
                            // إلزاميّ في كروم: كل دفعة تُنتج إشعاراً
                            // مرئياً، ولا دفع صامت يتتبّع المندوب.
                            userVisibleOnly: true,
                            applicationServerKey:
                                urlBase64ToUint8Array(data.public_key)
                        });
                    });
            })
            .then(function (subscription) {
                // التسجيل يتكرّر عند كل إقلاع عمداً: الخادم يُحدِّث ولا
                // يُكرّر، وجوالٌ انتقل إلى مندوب آخر ينتقل معه تسجيله.
                return callApi(API_PUSH_SUB, subscription.toJSON());
            })
            .then(function () { pushSyncing = false; })
            .catch(function () {
                // لا رسالة للمندوب: التنبيه داخل التطبيق يعمل على كل
                // حال، وهذه طبقةٌ فوقه لا بديلٌ عنه.
                pushSyncing = false;
            });
    }

    function handleApiError(error) {
        if (error && error.code === 'session_expired') {
            endSession(false);
            toast('انتهت الجلسة - يُرجى الدخول من جديد', 'error');
            return;
        }
        if (error && error.offline) { return; }   // شريط الشبكة يكفي
        toast((error && error.message) || 'حدث خطأ', 'error');
    }

    // ==================================================================
    // الشبكة والموقع والشاشة
    // ==================================================================
    function setNetworkBar(down) {
        $('networkBar').classList.toggle('hidden', !down);
    }

    function startGeo() {
        if (geoWatch !== null || !navigator.geolocation) { return; }
        geoWatch = navigator.geolocation.watchPosition(function (pos) {
            position.lat = pos.coords.latitude;
            position.lng = pos.coords.longitude;
            position.accuracy = pos.coords.accuracy;
            position.at = Date.now();
        }, function (err) {
            if (err && err.code === 1) {
                toast('صلاحية الموقع مرفوضة - لن تصلك طلبات قريبة حتى '
                      + 'تسمح بالموقع من إعدادات المتصفح', 'error');
            }
        }, { enableHighAccuracy: true, maximumAge: 15000, timeout: 20000 });
    }

    function stopGeo() {
        if (geoWatch !== null && navigator.geolocation) {
            navigator.geolocation.clearWatch(geoWatch);
        }
        geoWatch = null;
    }

    function requestWakeLock() {
        if (!navigator.wakeLock || wakeLock) { return; }
        navigator.wakeLock.request('screen').then(function (lock) {
            wakeLock = lock;
            lock.addEventListener('release', function () { wakeLock = null; });
        }).catch(function () { /* غير مدعوم أو مرفوض */ });
    }

    function releaseWakeLock() {
        if (wakeLock) {
            try { wakeLock.release(); } catch (err) { /* ignore */ }
            wakeLock = null;
        }
    }

    // ==================================================================
    // الدخول والخروج
    // ==================================================================
    function showLoginError(message) {
        $('loginErrorText').textContent = message;
        $('loginError').classList.remove('hidden');
    }

    function showLogin() {
        $('screen-login').classList.remove('hidden');
        $('screen-app').classList.add('hidden');
    }

    function showApp() {
        $('screen-login').classList.add('hidden');
        $('screen-app').classList.remove('hidden');
    }

    function doLogin() {
        var phone = $('loginPhone').value.trim();
        var pin = $('loginPin').value.trim();
        if (!phone || !pin) {
            showLoginError('أدخل رقم الجوال ورمز الدخول');
            return;
        }
        // فحص محلّي قبل أي نداء: رسالة الخادم عامة عمداً (لا تكشف من
        // هو مندوب)، فخطأ مطبعي بسيط كان يبدو كرمز خاطئ.
        if (phone.replace(/\D/g, '').length < 9) {
            showLoginError('رقم الجوال ناقص - اكتبه كاملاً (مثل 05XXXXXXXX)');
            return;
        }
        var button = $('loginBtn');
        button.disabled = true;
        button.textContent = 'جاري الدخول...';
        $('loginError').classList.add('hidden');

        callApi(API_LOGIN, { phone: phone, pin: pin }, false).then(function (data) {
            session = { token: data.token, name: data.driver.name };
            saveSession(session);
            $('loginPin').value = '';
            startApp();
        }).catch(function (error) {
            showLoginError(error.message || 'تعذّر الدخول');
        }).then(function () {
            button.disabled = false;
            button.textContent = 'دخول';
        });
    }

    function endSession(callServer) {
        stopPolling();
        stopGeo();
        releaseWakeLock();
        isOnline = false;
        order = null;
        var token = session && session.token;
        session = null;
        saveSession(null);
        $('onlineSwitch').checked = false;
        showLogin();
        if (callServer && token) {
            window.fetch(API_LOGOUT, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json',
                           'Authorization': 'Bearer ' + token },
                body: '{}'
            }).catch(function () { /* الجلسة تنتهي بنفسها على الخادم */ });
        }
    }

    function startApp() {
        showApp();
        $('driverName').textContent = session.name || 'مندوب التوصيل';
        renderTopBar();
        startPolling();
        // نداء أول فوراً: المندوب قد يكون "متاح" على الخادم من جهاز آخر
        // أو من جلسة سابقة، وعليه طلب حيّ يجب أن يراه قبل ثماني ثوان.
        sync(null);
    }

    // ==================================================================
    // الوردية
    // ==================================================================
    function toggleOnline(checked) {
        isOnline = checked;
        renderTopBar();
        if (checked) {
            startGeo();
            requestWakeLock();
            unlockAudio();
            beep();            // يفتح قناة الصوت بإيماءة المستخدم
            askNotificationPermission();
        } else {
            releaseWakeLock();
            stopAlertLoop();
        }
        renderNotifyBar();
        sync(checked ? 'online' : 'offline');
    }

    function renderTopBar() {
        $('topBar').classList.toggle('is-online', isOnline);
        $('statusLabel').textContent = isOnline
            ? (order ? 'في مهمة توصيل' : 'متاح لاستقبال الطلبات')
            : 'غير متصل - لا تصلك طلبات';
    }

    function startPolling() {
        stopPolling();
        ensurePushSubscription();
        pollTimer = window.setInterval(function () { sync(null); }, POLL_MS);
        tickTimer = window.setInterval(tickCountdown, 1000);
    }

    function stopPolling() {
        if (pollTimer) { window.clearInterval(pollTimer); pollTimer = null; }
        if (tickTimer) { window.clearInterval(tickTimer); tickTimer = null; }
    }

    function sync(setStatus) {
        if (!session) { return; }
        var body = { lat: position.lat, lng: position.lng };
        if (setStatus) { body.set_status = setStatus; }
        // الطرف المختار يُعاد إرساله: بلا هذا يُعيدك كل استطلاع إلى
        // أول الحمولة وأنت واقف عند باب العاشر.
        if (focusId) { body.order_id = focusId; }
        callApi(API_STATE, body).then(function (data) {
            applyState(data);
        }).catch(function (error) {
            if (error && !error.offline && setStatus === 'offline') {
                // "لا يمكن الانصراف وعليك طلب حيّ": نُعيد المفتاح لحاله
                // بدل إظهار مندوب منصرف وهو في مهمة.
                isOnline = true;
                $('onlineSwitch').checked = true;
                renderTopBar();
            }
            handleApiError(error);
        });
    }

    var focusId = null;
    var parcels = [];
    var driverKind = 'instant';

    function applyState(data) {
        if (data.driver_name) { $('driverName').textContent = data.driver_name; }
        // الخادم هو المرجع في الحالة: جهاز آخر أو غرفة العمليات قد
        // تُغيّرها.
        isOnline = data.driver_status !== 'offline';
        $('onlineSwitch').checked = isOnline;

        var wallet = data.wallet || {};
        $('walletCod').textContent = formatMoney(wallet.cod_custody);
        $('walletOrders').textContent = wallet.today_orders || 0;
        $('walletEarnings').textContent = formatMoney(wallet.today_earnings);

        parcels = data.parcels || [];
        driverKind = data.driver_kind || 'instant';
        renderParcels();
        // الطرف الذي خرج من الحمولة (سُلّم أو رجع) لا يبقى مختاراً.
        if (focusId && !parcels.some(function (item) {
            return item.id === focusId;
        }) && parcels.length) {
            focusId = null;
        }

        var hadOrder = !!order;
        if (data.has_order) {
            var isNew = !hadOrder || order.id !== data.order.id;
            order = data.order;
            remaining = order.remaining_seconds;
            if (isNew) {
                // "رآه" فقط إن كان ينظر إلى الشاشة الآن.
                orderSeen = document.visibilityState === 'visible';
                beep();
                systemNotify('طلب توصيل جديد',
                             'اضغط لفتح التطبيق واستلام الطلب');
                if (!orderSeen) { startAlertLoop(); }
            }
            renderOrder();
        } else {
            order = null;
            orderSeen = false;
            stopAlertLoop();
            renderEmpty();
        }
        renderTopBar();
    }

    function formatMoney(value) {
        var number = Number(value || 0);
        return number.toFixed(2) + ' ر.س';
    }

    // ==================================================================
    // العرض
    // ==================================================================
    function renderEmpty() {
        $('orderBox').classList.add('hidden');
        $('failBox').classList.add('hidden');
        $('stateOffline').classList.toggle('hidden', isOnline);
        $('stateWaiting').classList.toggle('hidden', !isOnline);
        // مندوب المستودع لا يُسنَد إليه طلبٌ أبداً: ينتظر حمولته.
        if (driverKind === 'warehouse') {
            $('waitingTitle').textContent = 'بانتظار حمولتك من المستودع';
            $('waitingHint').textContent = 'ستظهر شحناتك هنا بعد أن'
                + ' يمسحها المستودع باسمك.';
        } else {
            $('waitingTitle').textContent = 'متاح وبانتظار أقرب طلب';
            $('waitingHint').textContent = 'أبقِ التطبيق مفتوحاً، وسيصلك'
                + ' تنبيه صوتي عند وصول طلب قريب منك.';
        }
    }

    function renderParcels() {
        var box = $('parcelBox');
        var showList = parcels.length > 1
            || (driverKind === 'warehouse' && parcels.length > 0);
        if (!showList) {
            box.classList.add('hidden');
            $('backToList').classList.add('hidden');
            return;
        }
        box.classList.remove('hidden');
        $('parcelCount').textContent = parcels.length;
        var list = $('parcelList');
        list.textContent = '';
        parcels.forEach(function (parcel) {
            var row = document.createElement('button');
            row.type = 'button';
            row.className = 'qd-parcel'
                + (parcel.id === focusId ? ' is-active' : '');
            var title = document.createElement('div');
            title.className = 'qd-parcel__name';
            title.textContent = parcel.customer_name || '-';
            var meta = document.createElement('div');
            meta.className = 'qd-parcel__meta';
            meta.textContent = parcel.tracking_number
                + (parcel.cod_amount > 0
                   ? ' · تحصيل ' + formatMoney(parcel.cod_amount) : '');
            row.appendChild(title);
            row.appendChild(meta);
            row.addEventListener('click', function () {
                focusId = parcel.id;
                sync(null);
            });
            list.appendChild(row);
        });
    }

    function renderOrder() {
        $('stateOffline').classList.add('hidden');
        $('stateWaiting').classList.add('hidden');
        $('orderBox').classList.remove('hidden');
        $('backToList').classList.toggle(
            'hidden', !(parcels.length > 1
                        || (driverKind === 'warehouse' && parcels.length)));

        $('orderRef').textContent = order.merchant_order_id;
        $('clientChip').textContent = order.client_name || '';
        $('storeName').textContent = order.store_name || '-';
        $('storeMeta').textContent = 'عدد الأكياس: ' + (order.bags_count || 1);
        $('customerName').textContent = order.customer_name || '-';
        $('customerMeta').textContent = (order.address_notes || 'بلا وصف عنوان');
        $('callBtn').href = 'tel:' + (order.customer_phone || '');

        var codBox = $('codBox');
        if (order.cod_amount > 0) {
            codBox.textContent = 'مطلوب تحصيل: ' + formatMoney(order.cod_amount);
            codBox.classList.remove('hidden');
        } else {
            codBox.classList.add('hidden');
        }

        var toStore = (order.state === 'driver_assigned'
                       || order.state === 'arrived_at_store');
        var lat = toStore ? order.store_lat : order.customer_lat;
        var lng = toStore ? order.store_lng : order.customer_lng;
        $('navBtn').href = 'https://www.google.com/maps/dir/?api=1'
            + '&destination=' + lat + ',' + lng + '&travelmode=driving';
        $('navBtn').textContent = toStore
            ? 'التوجّه إلى فرع ' + (order.store_name || 'السوبرماركت')
            : 'التوجّه إلى موقع العميل';

        renderTrack();

        // قبل القبول: لا شيء إلا "قبلت" أو "لا أستطيع". إظهار بقية
        // الأزرار يجعل المندوب يمضي بلا تأكيد، فيبقى العدّاد يسحب
        // منه طلباً هو في طريقه إليه فعلاً.
        var pending = (order.state === 'driver_assigned' && !order.accepted);
        acceptLeft = pending ? (order.accept_seconds_left || 0) : 0;
        $('acceptBox').classList.toggle('hidden', !pending);
        $('stepBtn').classList.toggle('hidden', pending);
        $('failToggle').classList.toggle('hidden', pending);
        // الردّ متاحٌ حتى يصل الفرع، لا قبل القبول وحده: الخادم
        // يقبله طالما الحالة "أُسند"، وإخفاؤه بعد القبول كان يترك
        // من انفجر إطاره بـ"تعذّر التسليم" وحدها - فيُغلق الطلب
        // إخفاقاً بدل أن يعود لمندوب آخر.
        $('declineBtn').classList.toggle(
            'hidden', order.state !== 'driver_assigned');
        renderAcceptTimer();

        var step = $('stepBtn');
        var pod = $('podBox');
        // المسح يظهر عند الفرع ليُستلم به، وبعد الاستلام للتحقّق قبل
        // الباب: "أهذا كيس هذا العميل؟" سؤالٌ يُسأل مرتين لا مرة.
        var scan = $('scanBox');
        // يظهر في كل حالاتِ طلبٍ مقبول، لا عند الفرع وحده: المندوب
        // الذي لا يرى الحقل يحسبه غير موجود. وقبل القبول يُخفى لأن
        // الشاشة حينها سؤالٌ واحد - أتقبل أم تردّ.
        var scannable = !pending && (order.state === 'driver_assigned'
            || order.state === 'arrived_at_store'
            || order.state === 'picked_up');
        if (scannable) {
            scan.classList.remove('hidden');
            if (order.state === 'driver_assigned') {
                $('scanHint').textContent = 'امسح للتأكّد أنها شحنتك.'
                    + ' الاستلام يُسجَّل بالمسح بعد وصولك الفرع.';
            } else if (order.state === 'arrived_at_store') {
                $('scanHint').textContent = 'امسح الرمز على الكيس'
                    + ' ليُسجَّل في عهدتك. الشحنة التي ليست لك تُرفض هنا.';
            } else {
                $('scanHint').textContent = 'امسح للتأكّد أن هذا كيس هذا'
                    + ' العميل قبل أن تطرق.';
            }
        } else {
            scan.classList.add('hidden');
            stopScanCamera();
        }
        if (order.state === 'driver_assigned') {
            pod.classList.add('hidden');
            step.textContent = 'وصلت إلى الفرع';
            step.className = 'qd-btn qd-btn--step';
        } else if (order.state === 'arrived_at_store') {
            pod.classList.add('hidden');
            step.textContent = 'استلمت الأكياس - بدء التوصيل';
            step.className = 'qd-btn qd-btn--nav';
        } else {
            pod.classList.remove('hidden');
            step.textContent = 'تأكيد التسليم للعميل';
            step.className = 'qd-btn qd-btn--primary';
        }
        tickCountdown(true);
    }

    function renderTrack() {
        // المرحلة المنجَزة والمرحلة الحالية: ثلاث خطوات لا خمس -
        // المندوب لا يعنيه "جارٍ البحث" ولا ما بعد التسليم.
        var reached = { driver_assigned: 0, arrived_at_store: 1,
                        picked_up: 2 }[order.state];
        if (reached === undefined) { reached = 0; }
        for (var i = 0; i < 3; i++) {
            var node = $('qdTrack' + i);
            if (!node) { continue; }
            node.classList.toggle('is-done', i < reached);
            node.classList.toggle('is-current', i === reached);
        }
    }

    function tickCountdown(force) {
        if (!order) { return; }
        if (!force && remaining > 0) { remaining -= 1; }
        var minutes = Math.floor(Math.abs(remaining) / 60);
        var seconds = Math.abs(remaining) % 60;
        var text = (remaining < 0 ? '-' : '')
            + String(minutes).padStart(2, '0') + ':'
            + String(seconds).padStart(2, '0');
        $('slaValue').textContent = text;
        $('slaBox').classList.toggle('is-late', remaining < LATE_SECONDS);
        $('slaLabel').textContent = remaining <= 0
            ? 'تجاوز الوقت المستهدف'
            : 'الوقت المتبقي للتسليم';
        if (!force && acceptLeft > 0) {
            acceptLeft -= 1;
            renderAcceptTimer();
        }
    }

    function renderAcceptTimer() {
        var box = $('acceptBox');
        if (!box || box.classList.contains('hidden')) { return; }
        $('acceptTimer').textContent = acceptLeft > 0
            ? acceptLeft + ' ثانية' : 'لحظات';
        box.classList.toggle('is-urgent', acceptLeft <= 15);
    }

    // ==================================================================
    // القبول والردّ
    // ==================================================================
    function acceptOrder() {
        if (!order) { return; }
        var button = $('acceptBtn');
        button.disabled = true;
        callApi(API_ACCEPT.replace('{id}', order.id), {})
            .then(function (data) {
                button.disabled = false;
                stopAlertLoop();
                applyState(data);
                toast('تم - الطلب لك', 'success');
            })
            .catch(function (error) {
                button.disabled = false;
                handleApiError(error);
            });
    }

    function declineOrder() {
        if (!order) { return; }
        // سببٌ اختياري: إلزامه بالكتابة وهو على الطريق يجعله يصمت
        // بدل أن يردّ - والصمت هو ما نحاربه.
        var reason = window.prompt('لماذا لا تستطيع؟ (اختياري)') || '';
        var button = $('declineBtn');
        button.disabled = true;
        callApi(API_DECLINE.replace('{id}', order.id), { reason: reason })
            .then(function (data) {
                button.disabled = false;
                stopAlertLoop();
                applyState(data);
                toast('رُدّ الطلب - سيُسنَد لمندوب آخر', 'success');
            })
            .catch(function (error) {
                button.disabled = false;
                handleApiError(error);
            });
    }

    // ==================================================================
    // الصورة: تصغير قبل الإرسال
    // ==================================================================
    function preparePhoto(file) {
        // صورة جوال خام = أربعة ميجابايت، أي خمسة ونصف بعد base64 على
        // شبكة جوال. نُصغّرها في الجهاز: الإثبات لا يحتاج دقة كاملة.
        return new Promise(function (resolve, reject) {
            var reader = new FileReader();
            reader.onerror = function () { reject(new Error('تعذّر قراءة الصورة')); };
            reader.onload = function () {
                var image = new Image();
                image.onerror = function () { reject(new Error('الملف ليس صورة')); };
                image.onload = function () {
                    var max = 1280;
                    var scale = Math.min(1, max / Math.max(image.width, image.height));
                    var canvas = document.createElement('canvas');
                    canvas.width = Math.round(image.width * scale);
                    canvas.height = Math.round(image.height * scale);
                    canvas.getContext('2d').drawImage(
                        image, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', 0.72));
                };
                image.src = reader.result;
            };
            reader.readAsDataURL(file);
        });
    }

    function onPhotoChosen(event) {
        var file = event.target.files && event.target.files[0];
        if (!file) { return; }
        preparePhoto(file).then(function (dataUrl) {
            photoPayload = dataUrl;
            $('photoLabel').classList.add('is-set');
            $('photoLabelText').textContent = 'تم التقاط صورة الإثبات ✓';
        }).catch(function (error) {
            photoPayload = null;
            toast(error.message, 'error');
        });
    }

    // ==================================================================
    // الانتقالات
    // ==================================================================
    function nextState() {
        if (!order) { return null; }
        if (order.state === 'driver_assigned') { return 'arrived_at_store'; }
        if (order.state === 'arrived_at_store') { return 'picked_up'; }
        if (order.state === 'picked_up') { return 'delivered'; }
        return null;
    }

    function advance() {
        if (busy || !order) { return; }
        var target = nextState();
        if (!target) { return; }
        var body = { state: target };
        if (target === 'delivered') {
            var otp = $('otpInput').value.trim();
            if (!otp && !photoPayload) {
                toast('أدخل رمز التحقق من العميل أو صوّر الطلب عند الباب',
                      'error');
                return;
            }
            if (otp) { body.otp_code = otp; }
            if (photoPayload) { body.photo_base64 = photoPayload; }
            // طلب شريحة: رقمها هو ما يُجيب لاحقاً على "أي شريحة بيد
            // من". والخادم يرفض الإغلاق بدونه، فسؤاله هنا أوضح من
            // رسالة خطأ بعد الضغط.
            if (order.needs_sim) {
                var serial = window.prompt(
                    'الرقم التسلسلي للشريحة (' + (order.sim_operator || '')
                    + ')') || '';
                if (!serial.trim()) {
                    toast('أدخل رقم الشريحة لإتمام التسليم', 'error');
                    return;
                }
                body.sim_serial = serial.trim();
                body.recipient_id = (window.prompt(
                    'رقم هوية المستلم') || '').trim();
            }
        }
        submitStatus(body, $('stepBtn'));
    }

    // ==================================================================
    // المسح
    // ==================================================================
    var scanStream = null;
    var scanTimer = null;

    function submitScan() {
        if (busy || !order) { return; }
        var code = $('scanInput').value.trim();
        if (!code) {
            toast('امسح الرمز أو اكتبه', 'error');
            $('scanInput').focus();
            return;
        }
        var body = { code: code };
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
            body.accuracy = position.accuracy;
            body.fix_age = Math.round((Date.now() - position.at) / 1000);
        }
        busy = true;
        var button = $('scanBtn');
        var label = button.textContent;
        button.disabled = true;
        button.textContent = 'جاري التحقّق...';
        callApi('/api/v1/driver/scan', body)
            .then(function (data) {
                $('scanInput').value = '';
                toast(data.message || 'تم', 'ok');
                // الرفض يهتزّ والقبول لا: اليد مشغولة بالكيس والعين
                // على الكاونتر، فالفرق يُحسّ لا يُقرأ.
                return sync(null);
            })
            .catch(function (error) {
                if (error.code === 'not_your_shipment') {
                    buzz([120, 60, 120]);
                }
                $('scanInput').select();
                return handleApiError(error);
            })
            .then(function () {
                busy = false;
                button.disabled = false;
                button.textContent = label;
            });
    }

    function buzz(pattern) {
        if (window.navigator && window.navigator.vibrate) {
            try { window.navigator.vibrate(pattern); } catch (error) { }
        }
    }

    function scanCameraSupported() {
        return typeof window.BarcodeDetector !== 'undefined'
            && window.navigator.mediaDevices
            && window.navigator.mediaDevices.getUserMedia;
    }

    function stopScanCamera() {
        if (scanTimer) { window.clearInterval(scanTimer); scanTimer = null; }
        if (scanStream) {
            scanStream.getTracks().forEach(function (track) {
                track.stop();
            });
            scanStream = null;
        }
        var video = $('scanVideo');
        if (video) { video.classList.add('hidden'); video.srcObject = null; }
    }

    function startScanCamera() {
        // BarcodeDetector أصليٌّ في كروم أندرويد - بلا مكتبة تُحمَّل
        // على شبكة الجوال. ومن لا يدعمه يكتب الرقم، فالحقل لا يُخفى
        // أبداً: ملصقٌ ممزَّق أو ماسحٌ فارغ البطارية يُقرأ بالعين.
        if (!scanCameraSupported()) {
            toast('الكاميرا غير متاحة - اكتب الرقم', 'error');
            return;
        }
        var video = $('scanVideo');
        var detector = new window.BarcodeDetector({
            formats: ['code_128', 'code_39', 'ean_13', 'qr_code', 'itf']
        });
        window.navigator.mediaDevices.getUserMedia({
            video: { facingMode: 'environment' }
        }).then(function (stream) {
            scanStream = stream;
            video.srcObject = stream;
            video.classList.remove('hidden');
            return video.play();
        }).then(function () {
            scanTimer = window.setInterval(function () {
                detector.detect(video).then(function (codes) {
                    if (!codes || !codes.length) { return; }
                    $('scanInput').value = codes[0].rawValue || '';
                    stopScanCamera();
                    submitScan();
                }).catch(function () { });
            }, 400);
        }).catch(function () {
            toast('تعذّر فتح الكاميرا - اكتب الرقم', 'error');
            stopScanCamera();
        });
    }

    function submitFailure() {
        if (busy || !order) { return; }
        submitStatus({
            state: 'failed',
            failure_reason: $('failReason').value,
            failure_notes: $('failNotes').value
        }, $('failSubmit'));
    }

    function submitStatus(body, button) {
        // الموقع يُرفق بكل تغيير حالة: الخادم كان يعرف آخر نبضة
        // استطلاع (كل ثماني ثوان) لا موقع لحظة الضغط - والفرق بينهما
        // هو ما يُحتجّ به.
        if (position.lat !== null && position.lng !== null) {
            body.lat = position.lat;
            body.lng = position.lng;
            body.accuracy = position.accuracy;
            body.fix_age = Math.round((Date.now() - position.at) / 1000);
        }
        busy = true;
        var label = button.textContent;
        button.disabled = true;
        button.textContent = 'جاري الإرسال...';
        callApi('/api/v1/driver/order/' + order.id + '/status', body)
            .then(function () {
                $('otpInput').value = '';
                $('photoInput').value = '';
                photoPayload = null;
                $('photoLabel').classList.remove('is-set');
                $('photoLabelText').textContent = 'صوّر الطلب عند الباب';
                $('failBox').classList.add('hidden');
                $('failNotes').value = '';
                if (body.state === 'delivered') {
                    toast('تم تسليم الطلب - أحسنت', 'ok');
                } else if (body.state === 'failed') {
                    toast('سُجِّل تعذّر التسليم', 'ok');
                }
                return sync(null);
            })
            .catch(handleApiError)
            .then(function () {
                busy = false;
                button.disabled = false;
                button.textContent = label;
            });
    }

    // ==================================================================
    // التثبيت على الشاشة الرئيسية والعامل الخدمي
    // ==================================================================
    function setupInstall() {
        window.addEventListener('beforeinstallprompt', function (event) {
            event.preventDefault();
            installEvent = event;
            $('installBox').classList.remove('hidden');
        });
        $('installBtn').addEventListener('click', function () {
            if (!installEvent) { return; }
            installEvent.prompt();
            installEvent = null;
            $('installBox').classList.add('hidden');
        });
        window.addEventListener('appinstalled', function () {
            $('installBox').classList.add('hidden');
        });
    }

    function setupServiceWorker() {
        if (!('serviceWorker' in navigator)) { return; }
        // النطاق /driver يحتاج ترويسة Service-Worker-Allowed، وهي
        // تُرسَل من مسار أودو لا من ملف static.
        navigator.serviceWorker.register('/driver/sw.js', { scope: '/driver' })
            .then(function () { return navigator.serviceWorker.ready; })
            .then(function (registration) {
                swRegistration = registration;
                ensurePushSubscription();
            })
            .catch(function () { /* يعمل التطبيق بلا تخزين مؤقت */ });
    }

    // ==================================================================
    // الإقلاع
    // ==================================================================
    function boot() {
        $('loginBtn').addEventListener('click', doLogin);
        $('loginPin').addEventListener('keydown', function (event) {
            if (event.key === 'Enter') { doLogin(); }
        });
        $('onlineSwitch').addEventListener('change', function (event) {
            toggleOnline(event.target.checked);
        });
        $('logoutBtn').addEventListener('click', function () {
            if (order) {
                toast('لا تخرج وعليك طلب لم يُغلق بعد', 'error');
                return;
            }
            endSession(true);
        });
        $('stepBtn').addEventListener('click', advance);
        $('scanBtn').addEventListener('click', submitScan);
        $('backToList').addEventListener('click', function () {
            focusId = null;
            $('orderBox').classList.add('hidden');
            renderParcels();
        });
        // الماسح السلكي يكتب الرقم ثم Enter: فالمسح يُرسل بلا ضغطة.
        $('scanInput').addEventListener('keydown', function (event) {
            if (event.key === 'Enter') { event.preventDefault(); submitScan(); }
        });
        if (scanCameraSupported()) {
            $('scanCamBtn').classList.remove('hidden');
            $('scanCamBtn').addEventListener('click', startScanCamera);
        }
        $('acceptBtn').addEventListener('click', acceptOrder);
        $('declineBtn').addEventListener('click', declineOrder);
        $('failToggle').addEventListener('click', function () {
            $('failBox').classList.toggle('hidden');
        });
        $('failSubmit').addEventListener('click', submitFailure);
        $('photoInput').addEventListener('change', onPhotoChosen);

        window.addEventListener('online', function () { setNetworkBar(false); });
        window.addEventListener('offline', function () { setNetworkBar(true); });
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState !== 'visible' || !session) { return; }
            // العودة من الخلفية: المتصفح يُوقف المؤقّتات، فنُحدّث فوراً
            // بدل إظهار طلب قديم ومؤقّت متأخّر.
            if (isOnline) { requestWakeLock(); }
            // عاد ينظر إلى الشاشة: الطلب صار مرئياً فيتوقّف التكرار.
            if (order) { orderSeen = true; stopAlertLoop(); }
            sync(null);
        });

        // أول لمسة على الصفحة تفتح قناة الصوت: قد يكون المندوب
        // "متاح" من جلسة سابقة فلا يمرّ على مفتاح الوردية أصلاً.
        document.addEventListener('pointerdown', function onFirstTouch() {
            unlockAudio();
            document.removeEventListener('pointerdown', onFirstTouch);
        }, { once: true });

        // لمس بطاقة الطلب = رآه: يتوقّف التكرار.
        $('orderBox').addEventListener('pointerdown', function () {
            orderSeen = true;
            stopAlertLoop();
        });

        setupInstall();
        setupServiceWorker();

        session = loadSession();
        if (session && session.token) { startApp(); } else { showLogin(); }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
