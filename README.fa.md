<p align="center"><img src="assets/lapo-banner.svg" alt="LAPO Banner" width="760" /></p>

<h1 align="center">LAPO — ارکستراتور محلی پروژه با هوش مصنوعی</h1>

<p align="center"><strong>ارکستراتور خودکار و فازبندی‌شده برای اجرای پروژه‌های واقعی روی مدل‌های محلی سازگار با OpenAI API</strong></p>

<p align="center"><a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.7"><img src="https://img.shields.io/badge/Release-v1.4.7-2563EB?style=flat-square" alt="Release" /></a> <a href="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml"><img src="https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/actions/workflows/ci.yml/badge.svg" alt="CI" /></a> <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" /></a> <a href="tests/"><img src="https://img.shields.io/badge/Tests-195%20passed-16A34A?style=flat-square" alt="Tests" /></a> <a href="#شروع-سریع"><img src="https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-0F766E?style=flat-square" alt="Interface" /></a></p>

<p align="center"><a href="README.md"><strong>English</strong></a> &nbsp;|&nbsp; <strong>فارسی</strong> &nbsp;|&nbsp; <a href="CHANGELOG.md"><strong>تاریخچه تغییرات (Changelog)</strong></a></p>

---

<div dir="rtl">

## معرفی

**LAPO (Local AI Project Orchestrator)** سرورهای استنتاج محلی سازگار با OpenAI API (مانند **Strata Engine**، **llama.cpp**، **Ollama** و **LM Studio**) را به یک عامل مهندسی نرم‌افزار پایدار تبدیل می‌کند که می‌تواند جلسات چندساعته و چندفازی را روی کدبیس‌های واقعی و بدون نیاز به نظارت مداوم اجرا کند.

به‌جای اینکه مدل محلی فایل‌های بزرگ را خراب کند، دچار سرریز کانتکست شود یا بدون پاس شدن تست‌ها پایان کار را اعلام کند، LAPO با **برنامه فازبندی‌شده**، **پچ اتمی چندبخشی**، **گیت‌های اعتبارسنجی واقعی**، **قفل‌گذاری فایل‌ها** و **بکاپ/بازگشت فوری** مسیر اجرا را کنترل می‌کند.

---

## قابلیت‌های کلیدی

| بخش | امکانات ارائه‌شده در LAPO |
| :--- | :--- |
| **اجرای فازبندی‌شده و Phase Gate** | مدیریت برنامه چندفازی (`phase_execution_plan.json`)، اجرای خودکار چک‌های هر فاز (`run_checks` مانند `tsc`، `eslint` و `pytest`) و قفل‌گذاری اتمی فایل‌های تکمیل‌شده (`locks.json`) هنگام `complete_phase`. |
| **ویرایش امن فایل‌های بزرگ** | ابزارهای `patch_file`، `multi_patch_file` (اعمال چند پچ اتمی روی فایل‌های ۵۰ تا ۱۰۰ کیلوبایتی بدون بازنویسی کامل) و `append_file` همراه با **Large-File Rewrite Guard**، **Shrink Guard** و بکاپ خودکار پیش از هر ویرایش. |
| **مدیریت کانتکست و گاردهای پایداری** | حذف متن تفکر (`reasoning`) از نوبت‌های قدیمی، خلاصه‌سازی هوشمند نوشتن فایل‌های بزرگ با رسید وضعیت دقیق (`WRITE STATUS: PENDING / SUCCESS`) و خلاصه نمادها، به همراه گاردهای **Thought Watchdog**، **Anti-Thrashing** و **Read/Probe Stall**. |
| **سیستم Skill فقط‌خواندنی** | ابزارهای `list_skills` و `read_skill` با خواندن تکه‌تکه خطوط، خروجی یکدست `read_paths`، پشتیبانی از نام یکتای فایل، اعلام `candidates` در حالت ابهام و مسدودسازی کامل Path Traversal. |
| **امنیت ترمینال و Failover پروکسی** | سه سطح دسترسی ترمینال (`restricted`، `approved_full_access` و `trusted_full_access`)، محافظت از فایل‌های قفل‌شده (`auto_restore` / `warn_only` / `quarantine`)، پوشش UTF-8 برای PowerShell در ویندوز، ذخیره لاگ‌های بلند در فایل و سوئیچ خودکار پروکسی اصلی/پشتیبان با دور زدن خودکار آدرس‌های لوکال و LAN. |
| **اسنپ‌شات و بازگشت (Rollback)** | بکاپ خودکار در پایان هر فاز (Milestone) + بکاپ دوره‌ای زمان‌بندی‌شده (پیش‌فرض هر ۳۰ دقیقه) همراه با بازگشت آنی و ساخت خودکار نسخه ایمن `pre_rollback`. |
| **پروفایل‌های HotRod برای Strata** | پروفایل‌های آماده اجرا (`gyro_m_256k_native`، `gyro_m_512k`، `coder_iq1_m_128k`، `coder_iq1_m_64k` و `coder_iq1_m_64k_mtp_int8`) با تله‌متری زنده موتور. |

---

## تغییرات نسخه v1.4.7
- **پشتیبانی دقیق `reasoning_effort` برای Qwen4 روی Strata `q4_lite` (`>= 0.1.77`):** تشخیص فقط‌خواندنی نسخهٔ مستقل موتور `q4_lite` از CLI استراتا و فعال‌سازی ارسال معتبر `reasoning_effort` (`low`/`medium`/`high`/`xhigh`) صرفاً برای مدل‌های Qwen4 تطبیق‌یافته روی استراتا، بدون شل کردن گاردها برای سایر مدل‌ها یا سرورهای دیگر.
- **پروفایل اختیاری نمونه‌برداری Thinking برای Qwen4 (GUI، CLI و Config):** افزودن `qwen4_sampling_profile` (فلگ‌های `--qwen4-sampling-profile` و `--temperature` و چک‌باکس **Qwen4 Thinking Sampling** در پنجرهٔ `SettingsDialog` با پیش‌فرض خاموش) برای اعمال پارامترهای رسمی Thinking-mode (`top_p=0.95`، `top_k=20`، `min_p=0.0`، `presence_penalty=0.0`، `repetition_penalty=1.0`) بدون تغییر در پیش‌فرض `temperature=0.15` خود LAPO.
- **تله‌متری صادقانه و تست‌های رگرسیون جدید:** حفظ گزارش صریح `unavailable` هنگام بازگشت HTML از `/metrics` در پروکسی Strata Desktop به‌همراه ۸ تست رگرسیون اختصاصی (`195 passed`).
- **بنچمارک واقعی Qwen4 (`Loop 2-Step` در برابر `DFlash2`):** اجرای کامل و بدون خطای پروژهٔ ۹ فازی (`0` خطا، `0` Retry و بالای `94%` کش KV) همراه با فایل‌های خام خروجی در [`examples/qwen4-strata-benchmark/`](examples/qwen4-strata-benchmark/).
---
## بنچمارک واقعی: Qwen4 روی Strata 0.2.29 (`Loop 2-Step` در برابر `DFlash2`)
دو اجرای کنترل‌شده و کاملاً خودکار روی یک پروژهٔ ۹ فازی ساخت اپلیکیشن تعاملی گل سه‌بعدی PBR با Three.js و اسکریپت باندلر تک‌فایل (`realistic-3d-flower.html`) روی سخت‌افزار و تنظیمات یکسان LAPO انجام شد:
- **سخت‌افزار:** NVIDIA GeForce RTX 4070 (12 GB VRAM)، پردازنده Intel Core i5-13600K، رم 32 GB
- **موتور و مدل:** Strata App `0.2.29` / Control `0.1.78` / Engine `q4_lite 0.1.77` (`cuda`)، مدل `qwen4-35b-a3b-gsq-rco-iq3_xxs` با کانتکست `512K`
- **تنظیمات یکسان LAPO:** `reasoning_effort="xhigh"`، `temperature=1.0`، `seed=42`، `qwen4_sampling_profile=true`، `max_gen_tokens=65536`، `thought_watchdog_max_chars=131072` ([نمونه JSON تنظیمات](examples/qwen4-strata-benchmark/lapo_qwen4_xhigh_preset.json))
- **نکتهٔ معماری استراتا:** در موتور `q4_lite`، دو قابلیت **Loop (2 steps)** و **Speculative Drafting (`DFlash2` / `MTP`)** هم‌زمان فعال نمی‌شوند و جایگزین یکدیگرند.
| شاخص | Run B — `Loop (2 steps): On`، `Drafting: Off (MTP auto)` | Run C — `Drafting: DFlash2`، `Loop: Off` | مقایسه (Run C نسبت به Run B) |
| :--- | :--- | :--- | :--- |
| **مدت زمان کل (۹ فاز)** | **۱۲۶.۵ دقیقه** (`2h 06m 28s`) | **۸۹.۷ دقیقه** (`1h 29m 42s`) | **۳۶.۸ دقیقه سریع‌تر (`29.1%-` / `1.41x`)** |
| **نرخ مؤثر تولید خروجی (کل مسیر)** | `~65.6 tok/s` | **`~102.2 tok/s`** | **۵۵.۹٪ سریع‌تر** |
| **تعداد درخواست API / فراخوانی ابزار** | `236` / `306` | **`187` / `236`** | ۲۰.۸٪ درخواست کمتر |
| **توکن خروجی (تفکر / کد و ابزار)** | `497,464` (`367,320` دقیق = `73.84%` / `130,144`) | `550,024` (`425,421` تخمینی = `77.35%` / `124,603`) | ۱۵.۸٪ تفکر بیشتر (طبیعی با خاموش شدن Loop) |
| **نرخ استفادهٔ مجدد کش (KV Prefix Reuse)** | **95.86%** (`9.88M / 10.31M`) | **94.63%** (`7.31M / 7.72M`) | هر دو بالای ۹۴٪ |
| **خطا / Retry / Compaction** | `0` / `0` / `0` | **`0` / `0` / `0`** | پایداری ۱۰۰٪ در هر دو اجرا |
| **فعال‌شدن Thought Watchdog** | `0` بار | `2` بار (بازیابی سالم بدون خطا) | عملکرد ایمن در زنجیرهٔ طولانی `xhigh` |
| **پیک دما و توان مصرفی GPU (مشاهده‌شده)** | حداکثر `~55°C` / پیک `~120W` | حداکثر `~62°C` / پیک `~150W` | پیک مصرف بالاتر در تأیید موازی DFlash2 |
| **خروجی تک‌فایل خام** | [`run_b_loop2step/realistic-3d-flower.html`](examples/qwen4-strata-benchmark/run_b_loop2step/realistic-3d-flower.html) (`102.7 KB`، [usage.json](examples/qwen4-strata-benchmark/run_b_loop2step/usage.json)) | [`run_c_dflash2/realistic-3d-flower.html`](examples/qwen4-strata-benchmark/run_c_dflash2/realistic-3d-flower.html) (`108.5 KB`، [usage.json](examples/qwen4-strata-benchmark/run_c_dflash2/usage.json)) | Run C بدون باگ مشهود + ساخت خودکار `test_bundle.py` |
> **صداقت بنچمارک:** هر دو فایل `.html` خروجی بدون کوچک‌ترین ویرایش دستی مستقیماً از فاز ۹ ذخیره شده‌اند تا مقایسه برای کاربران واقعی باشد. در **Run B** دکمهٔ بستن منو داخل پنل قرار گرفته (با رفرش صفحه دوباره ظاهر می‌شود) و چند قطرهٔ شبنم داخل گلبرگ/غنچه افتاده‌اند؛ اما در **Run C** مدل هر دو مورد را از فاز ۱ پیش‌بینی کرده و خروجی تمیز بدون باگ مشهود تحویل داده است.
## تغییرات نسخه v1.4.6
- **سازگاری کامل و تست‌های Regression برای Strata 0.2.29:** افزودن تست‌های جامع برای تفکیک نسخهٔ مؤلفه‌ها (`app: 0.2.29`، `control: 0.1.77` و نسخهٔ مستقل هر موتور از جمله `0.1.77` با `mtp`/`dflash2` و `0.1.72` / `hotrod_qwen`)، شناسه‌های مدل Custom تا ۱۲۸ کاراکتر، پاسخ‌های دارای Code Fence بلافاصله پس از `</think>` و مسیر Fallback مربوط به `stream_options={"include_usage": True}`.
- **پشتیبانی اختیاری از `seed` (`RuntimeConfig`، CLI `--seed` و پنجرهٔ Settings):** ارسال شرطی `seed` در payload فقط هنگام تعیین توسط کاربر (بدون تحمیل به سایر سرورهای OpenAI-compatible) در کنار `temperature=0.15` صریح جهت تکرارپذیری Tool Calling.
- **راهنمای Regex در `search_text`:** در صورت صفر شدن نتیجهٔ جستجوی literal روی الگوهای شبه‌Regex، راهنمای کوتاه `is_regex=true` برگردانده می‌شود (با حفظ کامل ثبات پیشوند KV Cache و منطق تله‌متری نسخهٔ `1.4.5`).
- **نکات عملیاتی Strata 0.2.29:** در زمان فعال بودن تولید پاسخ روی GPUهای NVIDIA از ارسال هم‌زمان درخواست Vision از کلاینت دیگر روی همان موتور پرهیز کنید؛ همچنین اگر Strata حین پاسخ‌گویی Crash یا Force Close شد، پیش از تلاش مجدد برای آپدیت، یک بار Strata را Restart کرده و یک پیام ساده ارسال کنید.
## تغییرات نسخه v1.4.5
- **دقت محاسبات تله‌متری و ایمنی کانترهای ناموجود:** بازنویسی `_counter_delta_opt` به‌طوری که نبودن مقدار پایه هرگز به `0` تبدیل نشود و کاهش کانتر به `0` محدود نگردد، ضمن حفظ دلتای معتبر `0 -> 0` و تفکیک نبودن هر کانتر از سایر کانترها.
- **مدیریت دقیق Epoch (`matched` / `reset` / `unknown`):** نرمال‌سازی `strata_metrics_start`، جلوگیری از تطابق کاذب `None == None` هنگام نبودن `since` و جلوگیری از محاسبهٔ دلتا پس از ریست با پایهٔ خالی.
- **گزارش دقیق وضعیت تله‌متری و حفظ `hit_rate = 0.0`:** حفظ مقدار معتبر `0.0` برای `hit_rate` و خواندن `experts_total` نرمال‌شده در گزارش نهایی، اعلام وضعیت `complete` فقط در صورت وجود دلتاهای اصلی و دادهٔ سخت‌افزاری، و ثبت هشدار شفاف در گزارش برای حالت `epoch_status=unknown`.
## تغییرات نسخه v1.4.4
- **بازرسی قابلیت‌محور Strata و آمادگی Qwen4:** تشخیص سه‌حالتهٔ قابلیت‌های زمان اجرا (`supported` / `unsupported` / `unknown`) با ثبت منبع هر ادعا، گزارش تفکیک‌شدهٔ نسخهٔ اجزا (`app`، `control`، `engine`، `service`)، تطبیق دقیق مدل انتخاب‌شده و بررسی آمادگی واقعی API برای Qwen4 بدون هاردکد کردن سقف کانتکست.
- **کنترل‌های اختیاری استدلال در سطح پروژه و هر فاز:** پشتیبانی اعتبارسنجی‌شده و گیت‌شدهٔ `reasoning_effort` و `reasoning_budget_tokens` (حفظ صریح `0` و عدم ارسال `inherit`) در تنظیمات پروژه، ویرایشگر فازها، رابط گرافیکی و CLI (`--reasoning-effort` و `--reasoning-budget-tokens`).
- **نرمال‌سازی متریک‌های HotRod `looper.v2` و تله‌متری مرحله‌ای:** پارس ایمن JSON اندپوینت `/metrics`، ثبت کم‌سربار تله‌متری شروع و پایان هر فاز (`phase_engine_telemetry`) با تشخیص ریست `since`، افزودن بخش `Inference Engine & Resource Summary` در گزارش نهایی و رعایت کامل حریم خصوصی.
- **شفاف‌سازی `LAPO Execution Profile` و اسکن فقط‌خواندنی فایل‌های مدل:** شفاف‌سازی اینکه پروفایل‌های LAPO فقط بودجه و محافظ‌های سمت LAPO را تنظیم می‌کنند (با حفظ `STRATA_HOTROD_PROFILES` به‌عنوان alias و هشدار هنگام بزرگ‌تر بودن کانتکست پروفایل از ظرفیت سرور) به‌همراه ابزار تشخیصی فقط‌خواندنی `Inspect Model Files...` و دستور `lapo scan-model`.
## تغییرات نسخه v1.4.3

- **اتصال کامل `write_compaction_min_chars` به Desktop GUI و Hot-Reload:** افزودن فیلد `Write Compact Min` در `SettingsDialog`، حفظ مقدار سفارشی در مسیرهای بارگذاری/ذخیره/Export در `window_config_helpers.py` و پشتیبانی از تغییر زنده حین اجرا در `apply_live_settings`.
- **اعتبارسنجی دقیق پارامتر `content` در `append_file`:** جایگزینی تبدیل سادهٔ رشته‌ای با `_validate_required_str_param(..., allow_empty=True)` تا ورودی‌های خالی، `null` یا غیررشته‌ای به‌جای نوشتن `'None'` خطای استاندارد JSON برگردانند.
- **راه‌اندازی GitHub Actions CI و تست مرز ۴۰۰۰/۴۰۰۱:** افزودن `.github/workflows/ci.yml` (اجرای خودکار `pytest -q` روی پایتون ۳.۱۰ تا ۳.۱۲ در لینوکس و ویندوز + تست ساخت و نصب آزمایشی `.whl`) همراه با تست‌های رگرسیون `tests/test_v143_improvements.py` (`157 passed`).
- **شامل تمام بهبودهای v1.4.2 و v1.4.1:** آستانه مستقل Write Compaction، مسیرهای یکدست `read_paths` در Skillها، اعتبارسنجی ساختاریافته پارامترها، رسیدهای دقیق `WRITE STATUS: PENDING / SUCCESS` و بررسی fingerprint پس از سبز شدن تست‌ها.

---

## شروع سریع

### ۱. نصب از سورس

</div>

```bash
git clone https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator.git
cd LAPO---Local-Ai-Project-Orchestrator
pip install -e .
```

<div dir="rtl">

یا فایل `.whl` آماده را مستقیماً از بخش [GitHub Releases](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator/releases/tag/v1.4.7) دریافت و نصب کنید.

### ۲. اجرای LAPO

</div>

```bash
lapo   # lapo_app:main
```

<div dir="rtl">

### ۳. اجرای تست‌های واحد

</div>

```bash
pytest -q
```

<div dir="rtl">

---

## تنظیمات کلیدی اجرا (`RuntimeConfig`)

| پارامتر | پیش‌فرض | کاربرد |
| :--- | :--- | :--- |
| `context_setting` | `"auto"` | تشخیص خودکار سقف کانتکست موتور یا تعیین دستی (`64K`، `256K`، `512K`). |
| `compaction_threshold_pct` | `0.75` | فعال‌سازی Compaction کلی مکالمه هنگام رسیدن به ۷۵٪ سقف کانتکست. |
| `write_compaction_min_chars` | `4000` | حداقل طول محتوای فایل نوشته‌شده برای خلاصه‌سازی در تاریخچه (قابل تنظیم در GUI و CLI و قابل Hot-Reload). |
| `large_file_rewrite_min_bytes` / `min_lines` | `15360` / `300` | آستانه محافظت از فایل‌های بزرگ در برابر بازنویسی کامل و هدایت به `multi_patch_file`. |
| `max_same_file_edits` / `max_read_probe_streak` | `4` / `6` | آستانه فعال‌سازی گاردهای Anti-Thrashing و Read/Probe Stall. |
| `terminal.profile` | `"restricted"` | پروفایل امنیتی ترمینال: `restricted`، `approved_full_access` یا `trusted_full_access`. |
| `terminal.locked_file_policy` | `"auto_restore"` | رفتار در برابر تغییر فایل قفل‌شده حین اجرای دستور ترمینال (`auto_restore`، `warn_only`، `quarantine`). |
| `backup.periodic_interval_value` | `30` دقیقه | بازه زمانی تهیه اسنپ‌شات دوره‌ای در کنار بکاپ اجباری پایان هر فاز. |
| `primary_proxy` / `fallback_proxy` | `None` | تست TCP و سوئیچ خودکار پروکسی برای زیرفرآیندها با دور زدن خودکار آدرس‌های محلی و LAN. |

---

## ساختار پوشه وضعیت پروژه

</div>

```text
<workspace>/
└── .orchestrator/
    ├── project_settings.json       # تنظیمات پروژه (بدون کلید API)
    ├── phase_execution_plan.json   # برنامه فازها، دستورات تست و وضعیت
    ├── locks.json                  # فهرست فایل‌های قفل‌شده هر فاز
    ├── journal.json                # تاریخچه قابل ادامه (Resume)
    ├── state.json                  # نقطه توقف و فاز فعال
    ├── usage.json                  # آمار مصرف توکن و صرفه‌جویی Compaction
    ├── backups/                    # بکاپ خودکار پیش از هر ویرایش فایل
    ├── logs/                       # خروجی بلند دستورات ترمینال
    └── reports/                    # گزارش‌ها و خروجی‌های اعتبارسنجی
```

<div dir="rtl">

---

## سازگاری با سرورهای مدل محلی

LAPO با هر سرور سازگار با **`/v1/chat/completions`** کار می‌کند؛ از جمله **Strata Engine**، **llama.cpp server**، **Ollama** و **LM Studio**.

</div>
