"use strict";
// واجهة الوكيل: بلا مكتبات. كل طلب POST يحمل X-Agent (حماية من تزوير الطلبات).

const $ = (id) => document.getElementById(id);
const VIEW_W = 1280;
const VIEW_H = 800;

const MESSAGES = {
  "wrong password": "كلمة المرور غير صحيحة",
  "too many attempts - wait a minute": "محاولات كثيرة - انتظر دقيقة",
  "password must be at least 8 characters": "كلمة المرور 8 أحرف على الأقل",
  "set it from the server": "اضبط كلمة المرور الأولى من الخادم نفسه",
  "a sync is already running": "مزامنة تعمل الآن بالفعل",
  "the Odoo URL must start with https://": "رابط أودو يجب أن يبدأ بـ https://",
  "choose a valid range of at most 62 days": "اختر مدى صحيحاً لا يتجاوز 62 يوماً",
  "Odoo refused the agent token": "أودو رفض رمز الوكيل - ولّد رمزاً جديداً وضعه في الإعدادات",
  "Odoo URL or agent token is not set": "أدخل رابط أودو ورمز الوكيل في الإعدادات",
};
const ar = (text) => MESSAGES[text] || text;

async function api(path, body) {
  const options = body === undefined
    ? { credentials: "same-origin" }
    : {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Agent": "1" },
        body: JSON.stringify(body),
      };
  const response = await fetch(path, options);
  if (response.status === 401 && path !== "/api/login") {
    showGate();
    throw new Error("login required");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(ar(data.error || "HTTP " + response.status));
  }
  return data;
}

// ------------------------------------------------------------------ الدخول
let hasPassword = true;

async function showGate() {
  stopTimers();
  const auth = await (await fetch("/api/auth")).json();
  hasPassword = auth.has_password;
  $("app").hidden = true;
  $("gate").hidden = false;
  $("gate-confirm").hidden = $("gate-confirm-label").hidden = hasPassword;
  $("gate-confirm").required = !hasPassword;
  $("gate-submit").textContent = hasPassword ? "دخول" : "حفظ كلمة المرور";
  $("gate-hint").textContent = hasPassword
    ? ""
    : auth.local
      ? "أول تشغيل: اختر كلمة مرورٍ لهذه الواجهة (8 أحرف على الأقل)."
      : "أول تشغيل: اضبط كلمة المرور من الخادم نفسه (عبر نفق SSH).";
  $("gate-password").focus();
}

$("gate-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("gate-error").textContent = "";
  const password = $("gate-password").value;
  if (!hasPassword && password !== $("gate-confirm").value) {
    $("gate-error").textContent = "كلمتا المرور غير متطابقتين";
    return;
  }
  try {
    await api(hasPassword ? "/api/login" : "/api/setup", { password });
    $("gate-password").value = $("gate-confirm").value = "";
    openApp();
  } catch (error) {
    $("gate-error").textContent = error.message;
  }
});

$("logout").addEventListener("click", async () => {
  await api("/api/logout", {});
  showGate();
});

// ------------------------------------------------------------------ التبويبات
let activeTab = "status";
document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    activeTab = tab.dataset.tab;
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
    document.querySelectorAll(".panel").forEach((p) => (p.hidden = p.id !== "tab-" + activeTab));
    if (activeTab === "browser") {
      refreshScreen();
      $("screen-wrap").focus({ preventScroll: true });
    }
  });
});

// ------------------------------------------------------------------ الحالة
let statusTimer = null;
let screenTimer = null;
let settingsLoaded = false;

function chip(el, cls, text) {
  el.className = "chip " + cls;
  el.textContent = text;
}

function render(s) {
  const portal = {
    ok: ["ok", "✓ البوابة متصلة"],
    login: ["warn", "⚠ البوابة تحتاج تسجيل الدخول"],
    error: ["bad", "✕ خطأ في البوابة"],
    unknown: ["", "… البوابة لم تُفحص بعد"],
  }[s.portal];
  chip($("chip-portal"), portal[0], portal[1]);
  const odoo = { ok: ["ok", "✓ أودو متصل"], error: ["bad", "✕ خطأ في أودو"], unknown: ["", "… أودو لم يُفحص بعد"] }[s.odoo];
  chip($("chip-odoo"), odoo[0], odoo[1]);
  if (s.running) {
    chip($("chip-run"), "warn", "⟳ مزامنة تعمل الآن");
  } else if (s.config.paused) {
    chip($("chip-run"), "", "⏸ المزامنة موقوفة");
  } else {
    chip($("chip-run"), "", "القادمة " + (s.next_run ? s.next_run.slice(11, 16) : "—"));
  }

  const alert = $("alert");
  if (s.portal === "login") {
    alert.className = "alert warn";
    alert.textContent = "جلسة Keeta غير موجودة أو انتهت. افتح تبويب «متصفح Keeta» وسجّل الدخول، ثم اضغط «مزامنة الآن».";
    alert.hidden = false;
  } else if (s.message) {
    alert.className = "alert bad";
    alert.textContent = ar(s.message);
    alert.hidden = false;
  } else if (!s.config.token_set || !s.config.odoo_url) {
    alert.className = "alert warn";
    alert.textContent = "ابدأ من «الإعدادات»: رابط أودو ورمز الوكيل.";
    alert.hidden = false;
  } else {
    alert.hidden = true;
  }

  $("t-success").textContent = s.last_success ? s.last_success.slice(0, 16) : "—";
  const summary = s.last_summary || {};
  $("t-staff").textContent = summary.staff ?? "—";
  $("t-days").textContent = summary.days ? Object.keys(summary.days).length : "—";
  $("t-next").textContent = s.config.paused ? "موقوفة" : s.next_run ? s.next_run.slice(11, 16) : "—";
  $("sync-now").disabled = $("bf-run").disabled = s.running;
  if (!$("addr").matches(":focus")) {
    $("addr").value = s.view_url || "";
  }

  if (!settingsLoaded) {
    $("s-odoo").value = s.config.odoo_url || "";
    $("s-token").placeholder = s.config.token_set ? "محفوظ (" + s.config.token_hint + ") - اتركه فارغاً للإبقاء عليه" : "الصق الرمز هنا";
    $("s-interval").value = s.config.interval_minutes;
    $("s-days").value = s.config.days_back;
    $("s-paused").checked = s.config.paused;
    settingsLoaded = true;
  }

  const body = $("log-body");
  body.replaceChildren(
    ...s.logs.slice().reverse().map((entry) => {
      const tr = document.createElement("tr");
      tr.className = entry.level;
      const at = document.createElement("td");
      at.textContent = entry.at;
      const text = document.createElement("td");
      text.textContent = entry.text;
      tr.append(at, text);
      return tr;
    })
  );
}

async function refreshStatus() {
  try {
    render(await api("/api/status"));
  } catch (error) {
    /* يظهر الخطأ في الرقاقات عند الطلب التالي */
  }
}

// ------------------------------------------------------------------ المتصفح
let screenBusy = false;
async function refreshScreen() {
  if (activeTab !== "browser" || screenBusy || document.hidden) {
    return;
  }
  screenBusy = true;
  try {
    const response = await fetch("/api/screen", { credentials: "same-origin" });
    if (response.status === 401) {
      showGate();
      return;
    }
    if (!response.ok) {
      throw new Error();
    }
    const blob = await response.blob();
    const old = $("screen").src;
    $("screen").src = URL.createObjectURL(blob);
    if (old.startsWith("blob:")) {
      URL.revokeObjectURL(old);
    }
    $("screen-msg").hidden = true;
  } catch (error) {
    $("screen-msg").textContent = "تعذّر عرض المتصفح الآن…";
    $("screen-msg").hidden = false;
  } finally {
    screenBusy = false;
  }
}

function toPage(ev) {
  const rect = $("screen").getBoundingClientRect();
  return {
    x: Math.round(((ev.clientX - rect.left) / rect.width) * VIEW_W),
    y: Math.round(((ev.clientY - rect.top) / rect.height) * VIEW_H),
  };
}

async function sendInput(event) {
  try {
    await api("/api/input", event);
  } catch (error) {
    $("screen-msg").textContent = error.message;
    $("screen-msg").hidden = false;
  }
  setTimeout(refreshScreen, 250);
}

// السحب (لشريط تحقق مثلاً) يُرسل حركةً واحدة من نقطة الضغط إلى نقطة الإفلات.
let pressAt = null;
$("screen").addEventListener("mousedown", (ev) => {
  ev.preventDefault();
  $("screen-wrap").focus({ preventScroll: true });
  pressAt = toPage(ev);
});
$("screen").addEventListener("mouseup", (ev) => {
  if (!pressAt) {
    return;
  }
  const at = toPage(ev);
  const moved = Math.hypot(at.x - pressAt.x, at.y - pressAt.y) > 8;
  sendInput(moved ? { type: "drag", x: pressAt.x, y: pressAt.y, x2: at.x, y2: at.y } : { type: "click", ...at });
  pressAt = null;
});
$("screen").addEventListener("dblclick", (ev) => sendInput({ type: "dblclick", ...toPage(ev) }));
$("screen").addEventListener(
  "wheel",
  (ev) => {
    ev.preventDefault();
    sendInput({ type: "scroll", ...toPage(ev), dy: ev.deltaY });
  },
  { passive: false }
);

const KEYS = new Set(["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"]);
let typed = "";
let typeTimer = null;
function flushTyped() {
  if (typed) {
    sendInput({ type: "type", text: typed });
    typed = "";
  }
}
$("screen-wrap").addEventListener("keydown", (ev) => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey) {
    return; // اختصارات المتصفح المحلي تبقى له؛ اللصق من الحقل أسفل الشاشة
  }
  if (ev.key.length === 1) {
    ev.preventDefault();
    typed += ev.key; // تُجمع الأحرف المتتالية في طلبٍ واحد
    clearTimeout(typeTimer);
    typeTimer = setTimeout(flushTyped, 120);
  } else if (KEYS.has(ev.key)) {
    ev.preventDefault();
    flushTyped();
    sendInput({ type: "key", key: ev.key });
  }
});

$("paste-send").addEventListener("click", () => {
  const text = $("paste").value;
  if (text) {
    sendInput({ type: "type", text });
    $("paste").value = "";
  }
});
document.querySelectorAll(".key").forEach((button) => {
  button.addEventListener("click", () => sendInput({ type: "key", key: button.dataset.key }));
});

async function navigate(url) {
  try {
    await api("/api/navigate", url ? { url } : {});
  } catch (error) {
    alert(error.message);
  }
  refreshScreen();
}
$("addr-go").addEventListener("click", () => navigate($("addr").value.trim()));
$("addr").addEventListener("keydown", (ev) => ev.key === "Enter" && navigate($("addr").value.trim()));
$("addr-portal").addEventListener("click", () => navigate(""));

// ------------------------------------------------------------------ الأفعال
$("sync-now").addEventListener("click", async () => {
  try {
    await api("/api/sync", {});
  } catch (error) {
    alert(error.message);
  }
  refreshStatus();
});

$("bf-run").addEventListener("click", async () => {
  try {
    await api("/api/backfill", { date_from: $("bf-from").value, date_to: $("bf-to").value });
  } catch (error) {
    alert(error.message);
  }
  refreshStatus();
});

$("settings").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const body = {
    odoo_url: $("s-odoo").value.trim(),
    interval_minutes: $("s-interval").value,
    days_back: $("s-days").value,
    paused: $("s-paused").checked,
  };
  if ($("s-token").value.trim()) {
    body.token = $("s-token").value.trim();
  }
  try {
    const result = await api("/api/config", body);
    $("s-token").value = "";
    $("s-token").placeholder = result.config.token_set ? "محفوظ (" + result.config.token_hint + ") - اتركه فارغاً للإبقاء عليه" : "الصق الرمز هنا";
    $("s-msg").textContent = "✓ حُفظت الإعدادات";
  } catch (error) {
    $("s-msg").textContent = "✕ " + error.message;
  }
  refreshStatus();
});

$("s-test").addEventListener("click", async () => {
  $("s-msg").textContent = "… جارٍ الاختبار";
  try {
    const result = await api("/api/test-odoo", {});
    $("s-msg").textContent = result.ok ? "✓ الاتصال بأودو يعمل والرمز مقبول" : "✕ " + ar(result.error);
  } catch (error) {
    $("s-msg").textContent = "✕ " + error.message;
  }
  refreshStatus();
});

// ------------------------------------------------------------------ التشغيل
function stopTimers() {
  clearInterval(statusTimer);
  clearInterval(screenTimer);
}

function openApp() {
  $("gate").hidden = true;
  $("app").hidden = false;
  settingsLoaded = false;
  // التاريخ المحلي لا UTC: بعد منتصف الليل بتوقيتنا يبقى UTC في الأمس.
  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  $("bf-to").value = $("bf-to").value || today;
  refreshStatus();
  stopTimers();
  statusTimer = setInterval(refreshStatus, 3000);
  screenTimer = setInterval(refreshScreen, 900);
}

(async () => {
  const auth = await (await fetch("/api/auth")).json();
  if (auth.logged_in) {
    openApp();
  } else {
    showGate();
  }
})();
