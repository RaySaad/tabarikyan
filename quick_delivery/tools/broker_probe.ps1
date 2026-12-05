# مِجَسُّ ربط الوسيط: يُحاكي نظام الوسيط خطوةً خطوة.
#
# الغرضُ أن تُجرّب الربط **كأنك الوسيط** قبل أن يُجرّبه هو - فترى
# أجوبتنا بعينها، وتُصلح ما يلزم قبل أن يُرسل طلباً حقيقياً.
#
# ولا يُكتب المفتاح في الملف: يُمرَّر عند التشغيل، فلا يبقى في
# المستودع ولا في سجلّ الأوامر إن مُرّر من متغيّر.
#
#   powershell -File tools\broker_probe.ps1 -Key "<المفتاح>"
#   powershell -File tools\broker_probe.ps1 -Key "<المفتاح>" -Ref "REDBULL"
#
# ويُستعمل curl.exe لا 'curl': في PowerShell 5.1 اسمُ 'curl' اختصارٌ
# لـInvoke-WebRequest، فصيغةُ curl المعتادة تنكسر فيه بلا سببٍ ظاهر.

param(
    [string]$Key = "",
    [string]$Ref = "",
    [string]$Base = "https://testkyan.odoo.com",
    [string]$StoreCode = "",
    [string]$OrderId = ""
)

# القوسان <> علامةُ موضعٍ في الشرح لا جزءٌ من المفتاح، ويُنسخان
# معه. والخادمُ يردّ 401 بحقّ - والسببُ لا يظهر في جوابه. فيُقشَّران
# هنا ويُنبَّه، بدل أن يُبحث عن العلّة في الخادم وهي في النسخ.
$Key = $Key.Trim()
if ($Key.StartsWith("<") -and $Key.EndsWith(">")) {
    $Key = $Key.Trim('<', '>')
    Write-Host "تنبيه: نُزعت <> من المفتاح - كانت علامةَ موضعٍ لا جزءاً منه." -ForegroundColor Yellow
}
# ولا يُمرَّر المفتاح في سطر الأوامر أصلاً: علامةُ الموضع في
# الشرح تُنسخ كما هي - وقع ذلك مرّتين، مرةً بالقوسين ومرةً بكلمة
# "المفتاح" نفسها. **فما لا يُكتب في الأمر لا يُنسخ خطأً**، ولا
# يبقى في سجلّ الأوامر.
if (-not $Key -or $Key.Length -lt 20) {
    if ($Key) {
        Write-Host "ما مُرّر يبدو علامةَ موضعٍ لا مفتاحاً." -ForegroundColor Yellow
    }
    Write-Host "ولّده من: التجّار ← الوسطاء ← توليد مفتاح." -ForegroundColor DarkGray
    $secure = Read-Host -Prompt "الصق مفتاح الوسيط" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $Key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $Key = $Key.Trim().Trim('<', '>')
}
if ($Key.Length -lt 20) {
    Write-Host "لم يُدخَل مفتاح." -ForegroundColor Red
    exit 1
}

if (-not $OrderId) { $OrderId = "PROBE-" + (Get-Date -Format "MMddHHmmss") }
$Url = "$Base/api/v1/qcommerce/orders"

function Show-Step {
    param([string]$Title, [string]$Why)
    Write-Host ""
    Write-Host "=== $Title ===" -ForegroundColor Cyan
    Write-Host $Why -ForegroundColor DarkGray
}

function Invoke-Probe {
    param([string[]]$CurlArgs)
    $out = & curl.exe -s -w "`n<<STATUS:%{http_code}>>" @CurlArgs
    $text = ($out -join "`n")
    if ($text -match '<<STATUS:(\d+)>>') {
        $code = $Matches[1]
        $body = ($text -replace '<<STATUS:\d+>>', '').Trim()
    } else {
        $code = '?'; $body = $text
    }
    Write-Host "HTTP $code" -ForegroundColor Yellow
    if ($body) { Write-Host $body }
    return $code
}

Show-Step "١. المسار حيّ؟" `
    "المتصفّح يفتح الروابط بـGET، وهذا الباب POST فقط. فـ405 دليلُ وجوده - و404 دليلُ خطأ في العنوان."
Invoke-Probe @("-X", "GET", $Url) | Out-Null

Show-Step "٢. بلا مفتاح" `
    "يجب أن يُردّ 401. ولو مرّ لكان الباب مفتوحاً لمن هبّ ودبّ."
Invoke-Probe @("-X", "POST", $Url, "-H", "Content-Type: application/json", "-d", "{}") | Out-Null

# حمولةٌ كاملة كما يُرسلها نظامُ وسيط
$store = if ($StoreCode) { "{""store_code"": ""$StoreCode""}" }
         else { "{""store_name"": ""فرع التجربة"", ""lat"": 24.7100, ""lng"": 46.6700}" }
$refLine = if ($Ref) { """merchant_ref"": ""$Ref""," } else { "" }
$body = @"
{
  $refLine
  "order_id": "$OrderId",
  "store": $store,
  "customer": {
    "name": "عميل التجربة",
    "phone": "0555000111",
    "lat": 24.7200, "lng": 46.6800,
    "short_address": "RRRD2929",
    "district": "النخيل"
  },
  "payment": { "method": "COD", "cod_amount": 85.5 }
}
"@

$label = if ($Ref) { "٣. بمفتاح الوسيط ومعرّف ""$Ref""" } else { "٣. بمفتاح الوسيط وبلا معرّف تاجر" }
$why = if ($Ref) {
    "إن كان المعرّف مسجّلاً على بطاقة تاجر: 201 ومعه رقم التتبّع. وإن لم يكن: 404 unknown_merchant - والحمولة تُحفظ."
} else {
    "يُنتظر 400 merchant_ref_required. والمهمّ أن الحمولة **تُحفظ** في: التجّار ← الوارد من التجّار - فاقرأ منها ما أرسله الوسيط فعلاً."
}
Show-Step $label $why

# الجسمُ يُكتب ملفاً بترميز UTF-8 **بلا BOM**، ويُمرَّر بـ@:
# PowerShell 5.1 يُسلّم الوسائط للبرامج الخارجية بترميز الطرفية
# (CP1256 عندنا)، فتصل العربيةُ محرّفةً ويُردّ "JSON غير صالح" -
# والعلّةُ في الطرفية لا في الخادم. والـBOM يُفسدها أيضاً، فلا
# يُستعمل Out-File ولا Set-Content.
$tmp = Join-Path $env:TEMP ("qd_probe_" + [guid]::NewGuid().ToString("N") + ".json")
[System.IO.File]::WriteAllText($tmp, $body, (New-Object System.Text.UTF8Encoding $false))
try {
    $code = Invoke-Probe @("-X", "POST", $Url,
                           "-H", "Content-Type: application/json; charset=utf-8",
                           "-H", "X-API-Key: $Key", "--data-binary", "@$tmp")
} finally {
    Remove-Item $tmp -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "رقم الطلب المستعمل: $OrderId" -ForegroundColor DarkGray
if ($code -eq "400" -or $code -eq "404") {
    Write-Host "افتح: التجّار ← الوارد من التجّار - وستجد الحمولة باسم الوسيط." -ForegroundColor Green
    Write-Host "انسخ منها معرّف التاجر، وضعه في بطاقته (معرّف التاجر عند الوسيط)، ثم أعد التشغيل بـ-Ref." -ForegroundColor Green
}
if ($code -eq "201") {
    Write-Host "نجح. وتحقّق من أن الشحنة نُسبت للتاجر لا للوسيط: الطلبات ← سجل الطلبات." -ForegroundColor Green
}
