<div dir="rtl">
<div align="center">
# ارکستراتور محلی پروژه‌های هوش مصنوعی (<bdi>LAPO v1.3.2</bdi>)
**تبدیل مدل‌های زبانی محلی (<bdi>Strata</bdi>، <bdi>llama.cpp</bdi>، <bdi>LM Studio</bdi> و <bdi>vLLM</bdi>) به عامل مهندسی چندفازه، خودکار و بدون توقف**
<br>
[صفحه اصلی (<bdi>README.md</bdi>)](README.md) &nbsp;•&nbsp;
[**English Docs (<bdi>README_EN.md</bdi>)**](README_EN.md) &nbsp;•&nbsp;
[مدل امنیتی (<bdi>SECURITY.md</bdi>)](SECURITY.md) &nbsp;•&nbsp;
[تغییرات (<bdi>CHANGELOG.md</bdi>)](CHANGELOG.md)
</div>
---
## ۱. معرفی پروژه
**ارکستراتور محلی پروژه‌های هوش مصنوعی (<bdi>LAPO</bdi>)** یک سیستم نظارتی و اجرای خودکار با پایتون ۳.۱۰ به بالا برای ویندوز و لینوکس است که برای اجرای پروژه‌های طولانی و چندفازه روی مدل‌های محلی طراحی شده است.
این ابزار یک چت‌بات ساده نیست؛ بلکه به‌عنوان ناظر مهندسی بین کاربر و مدل قرار می‌گیرد و موارد زیر را به‌صورت یکپارچه مدیریت می‌کند:
- اجرای مرحله‌به‌مرحله و ایزوله بر اساس فازهای تعریف‌شده در `phase_execution_plan.json`
- موتور ترمینال سه‌پروفایله با تأییدیه هوشمند ریسک، کنترل درخت پردازش‌ها و لاگ ممیزی <bdi>JSONL</bdi>
- بکاپ اتمیک پایان فاز (<bdi>Milestone</bdi>)، دوره‌ای و <bdi>Stop & Save</bdi> به همراه **بازگشت و پیش‌روی (<bdi>Rollback / Roll-Forward</bdi>)** مقاوم در برابر کرش
- تغییر زنده تنظیمات حین اجرا (<bdi>Live Settings Hot-Reload</bdi>) و تزریق دستورات زنده کاربر (`user_request.json`)
- فشرده‌سازی هوشمند کانتکست بدون شکستن <bdi>KV-Cache</bdi> به همراه ثبت نمادهای کلیدی فایل‌ها
- قفل‌گذاری فایل‌های نهایی با اثر انگشت <bdi>SHA-256</bdi>، بازیابی نشست از نقطه دلخواه و گزارش دقیق توکن‌ها
---
## ۲. تازه‌های نسخه <bdi>v1.3.2</bdi> (هات‌فیکس پایداری)
نسخه **`1.3.2`** یک هات‌فیکس متمرکز روی `1.3.1` با حفظ سازگاری کامل است:
- **امنیت کش تست (`Verification Cache`):** کش پیش‌فرض فقط برای رانرهای محلی شناخته‌شده فعال است، دستورات خارجی/یکپارچه را بدون مجوز صریح کش نمی‌کند و Fingerprint را قبل و بعد از اجرا بررسی می‌کند.
- **یکپارچگی شواهد بصری و گزارش خطای Decode:** ثبت شواهد بصری فقط پس از پاسخ معنادار و کامل با هویت مدل شامل Endpoint امن‌شده (بدون اطلاعات احراز هویت)، ثبت خطای `IMAGE_DECODE_ERROR` در گزارش‌های نهایی، عدم Fallback اشتباه به اولین مدل در `/v1/models` و اتصال پنجره Resume به ابزارهای فوکوس Modal.
### مروری بر نسخه <bdi>v1.3.1</bdi> (به‌روزرسانی پایداری، Vision و تست هوشمند)
نسخه **`1.3.1`** با حفظ سازگاری کامل با پروژه‌ها و بکاپ‌های `1.3.0`، پنج ارتقای کلیدی زیر را اضافه می‌کند:
- **رفع دائمی قفل پنجره Minimize و پاپ‌آپ در ویندوز ۱۱ (`lapo/ui/window_focus.py`):** بازگردانی خودکار پنجره اصلی با امضاهای دقیق ۶۴بیتی Win32، نجات مختصات `-32000` و آوردن مستقیم پنجره‌های `Final Project Review`، `Manual Approval` و `Terminal Approval` به جلوی سایر برنامه‌ها.
- **تشخیص خودکار قابلیت Vision و گزارش‌دهی صادقانه:** تشخیص وضعیت Vision صرفاً از متادیتای `/props` و `/v1/models` (بدون حدس از روی نام مدل). در مدل‌های متنی، گام‌های بصری با هشدار قرمز ثبت و بدون توقف پروژه رد می‌شوند، در بخش `Unverified Visual Checks` گزارش نهایی می‌آیند و تصاویر اصلی در `journal.json` برای ادامه با مدل Vision‌دار دست‌نخورده می‌مانند.
- **گارد تصویر خراب و حذف Retryهای کور روی خطای `400/422`:** بررسی سلامت ساختار تصویر قبل از ارسال به سرور (`IMAGE_DECODE_ERROR`) بدون غیرفعال کردن Vision، و تفکیک خطاهای قطعی `400/422` (`NonRetryableAPIError`) برای حذف حلقه‌های انتظار ۵×۲۰ ثانیه‌ای.
- **کش محافظه‌کارانه Fingerprint و تست هدفمند در فازهای میانی:** ذخیره نتایج موفق در `.orchestrator/verification_cache.json` بر اساس `(دستور + هش کل پروژه + Runtime)` با باطل شدن خودکار پس از هر تغییر در کد/تست/کانفیگ، و انتقال Regression کامل به فاز نهایی.
- **Handoff هوشمند، Test Inventory و کش شواهد بصری:** تزریق `Runtime Capabilities`، فهرست تست‌های موجود (`Test Inventory`) و شواهد بصری تأییدشده (با کلید `SHA-256 + تسک + مدل` و امکان `force_recheck=true`) در Handoff همراه با هشدار غیرمسدودکننده `[TEST GUARD ADVISORY]` برای جلوگیری از ساخت تست‌های تکراری.
### مروری بر امکانات پایه نسخه <bdi>v1.3.0</bdi>
نسخه **`1.3.0`** یک جهش معماری بزرگ نسبت به `1.2.0` است و سه ستون کلیدی **ترمینال چندپروفایله**، **بکاپ و رولبک اتمیک** و **بازطراحی کامل رابط کاربری با تنظیمات زنده** را اضافه می‌کند:
- **موتور ترمینال چندپروفایله و ممیزی امنیتی:** سه سطح دسترسی `Restricted` (پیش‌فرض)، `Approved Full Access` (پاپ‌آپ تأییدیه با تحلیل ریسک `LOW`/`MEDIUM`/`HIGH` و میان‌بر **`Approve + Auto LOW (Phase)`** برای راحتی در همان فاز) و `Trusted Full Access` (اجرای شبانه بدون پاپ‌آپ با تأیید صریح کاربر)؛ همراه با بستن قطعی درخت پردازش‌ها (<bdi>Windows Job Object</bdi> / <bdi>POSIX Process Group</bdi>)، سانسور خودکار کلیدها و توکن‌های محرمانه، سیاست محافظت از فایل‌های قفل‌شده (`quarantine` / `auto_restore`) و لاگ ممیزی `terminal_audit.jsonl` (`lapo audit`).
- **اسنپ‌شات اتمیک، <bdi>Stop & Save</bdi> و رولبک ژورنال‌دار:** ثبت خودکار بکاپ‌های `Milestone` پایان هر فاز (طوری که بازگردانی فازهای میانی مستقیماً روی شروع صفر فاز بعدی آماده اجراست)، بکاپ دوره‌ای هوشمند، و اسنپ‌شات اختصاصی **`Latest Active [Stop & Save]`** هنگام توقف دستی؛ همراه با ذخیره پیش‌فرض بیرون از <bdi>Workspace</bdi>، ایجاد خودکار بکاپ ایمنی `pre_rollback` پیش از هر بازگردانی، دکمه یک‌کلیکی **`Rollback & Resume`** و حذف پاک تک‌تایی یا گروهی بکاپ‌ها.
- **تنظیمات تب‌بندی‌شده و اعمال زنده حین اجرا (<bdi>Live Hot-Reload</bdi>):** یکپارچه‌سازی تنظیمات موتور، ترمینال و بکاپ در پنجره تب‌بندی‌شده با قابلیت تغییر زنده پروکسی‌ها، تایم‌اوت‌ها، پروفایل ترمینال و برنامه بکاپ وسط اجرا بدون متوقف کردن پروژه؛ همراه با امکان بازرسی فقط‌خواندنی بکاپ‌ها حین اجرا.
- **ارتقای ارگونومی رابط کاربری و جداول هوشمند:** ساده‌سازی صفحه اصلی به یک دکمه واحد **`Backups / Rollback`**، فعال‌سازی دکمه تمام‌صفحه (<bdi>Maximize</bdi>) روی پنجره‌های Settings و Backup Manager، انتخاب‌گر نقطه شروع در **`Recover / Resume`** (با اولویت `Latest Active [Stop & Save]`) و ماژول مشترک جداول (`TreeviewEnhancer`) با رنگ‌بندی یک‌درمیان (<bdi>Zebra</bdi>)، مرتب‌سازی با کلیک روی سرستون، Auto-Fit شبیه اکسل با دبل‌کلیک بین ستون‌ها، لغو انتخاب در فضای خالی و اسکرول افقی حساس به طول واقعی متن سطرها.
- **سخت‌سازی هسته و محافظت از داده:** گارد جلوگیری از حذف بی‌سروصدا در `patch_file` هنگام ارسال نکردن `replacement_snippet` (`PATCH_MISSING_REPLACEMENT`)، درج خودکار نمادهای سطح بالا (`__all__`، `class`، `def`) در رسید فشرده‌سازی تاریخچه، معافیت خواندن لاگ‌های ترمینال از گارد Stall، پشتیبانی از فایل‌های <bdi>JSON</bdi> دارای <bdi>UTF-8 BOM</bdi> و توقف خوانا (`pause`) هنگام خطا در `run_windows.bat`.
---
## ۳. نصب و راه‌اندازی
### پیش‌نیازها
- **پایتون ۳.۱۰ یا جدیدتر**
- یک سرور استنتاج محلی در حال اجرا (مانند <bdi>Strata</bdi>، <bdi>llama.cpp</bdi> یا <bdi>LM Studio</bdi>)
- در لینوکس دبیان و اوبونتو (فقط برای رابط گرافیکی): نصب بسته‌ی `python3-tk`
### روش ۱: لانچر خودکار (پیشنهادی)
**در ویندوز:** روی `run_windows.bat` دوبار کلیک کنید یا در <bdi>PowerShell</bdi> بزنید:
<div dir="ltr">
```powershell
.\run_windows.bat
```
</div>
**در لینوکس:**
<div dir="ltr">
```bash
chmod +x run_linux.sh
./run_linux.sh
```
</div>
### روش ۲: نصب دستی
<div dir="ltr">
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux:
source .venv/bin/activate
pip install -r requirements.txt
pip install .
# Launch GUI:
lapo
# Show CLI help:
lapo --help
```
</div>
---
## ۴. راهنمای سریع رابط گرافیکی (<bdi>Desktop GUI</bdi>)
1. **تنظیم سرور و مدل:** آدرس سرور را در `API URL` وارد کنید (مثلاً `http://127.0.0.1:47831/v1`)، **Fetch Models** را بزنید و مدل فعال را انتخاب کنید.
2. **پوشه کاری و تنظیمات پروژه:** پوشه `Workspace` (و در صورت نیاز پوشه فقط‌خواندنی `Skills`) را انتخاب کنید. تنظیمات هر پروژه به‌صورت خودکار در `.orchestrator/project_settings.json` ذخیره و بارگذاری می‌شود.
3. **پنجره <bdi>Settings</bdi>:** از سه تب **General & Engine**، **Terminal & Security** و **Backup & Rollback** سیاست‌های اجرا، پروکسی، ترمینال و بکاپ را تنظیم کنید. حین اجرای پروژه نیز می‌توانید این پنجره را باز کرده و پروکسی، پروفایل ترمینال یا زمان‌بندی بکاپ را به‌صورت زنده تغییر دهید.
4. **مدیریت فازها و اجرا:** فازها را در **Phase Builder** بسازید، **Finish Phases Input** را بزنید و با **Start** اجرا را آغاز کنید. حین کار می‌توانید از کادر **Live Mid-Flight User Request** دستور زنده بفرستید.
5. **بکاپ، رولبک و بازیابی:** با دکمه **`Backups / Rollback`** تمام اسنپ‌شات‌ها را با پیش‌نمایش دقیق تغییرات ببینید، از **`Rollback & Resume`** برای بازگشت و ادامه فوری استفاده کنید، یا پس از توقف با **`Stop & Save`**، دفعه بعد از طریق **`Recover / Resume`** نقطه شروع دلخواه خود را انتخاب کنید.
---
## ۵. دستورات خط فرمان (<bdi>CLI</bdi>)
<div dir="ltr">
```bash
# List installed Strata models & active API models
lapo models --url http://127.0.0.1:47831/v1
# Show Strata-HotRod profiles
lapo profiles
# Run interactively or from config
lapo run --workspace ./my_workspace --url http://127.0.0.1:47831/v1 --model my-model --interactive-phases
lapo run --config ./examples/project.example.json
# Inspect status, backups, rollback & terminal audit log
lapo status --workspace ./my_workspace
lapo backups --workspace ./my_workspace
lapo rollback --workspace ./my_workspace --snapshot phase1/backup_20261130_112720
lapo delete-backup --workspace ./my_workspace --snapshot phase1/backup_20261130_105535
lapo audit --workspace ./my_workspace --limit 20
# Resume an interrupted session or send a live mid-flight request
lapo resume --workspace ./my_workspace --url http://127.0.0.1:47831/v1 --model my-model
lapo request --workspace ./my_workspace --phase 2 --prompt "Add edge-case validation"
```
</div>
---
## ۶. تست‌های خودکار و نتایج راستی‌آزمایی
مجموعه تست‌های خودکار پروژه در نسخه **`v1.3.1`** به **۱۱۹ تست سبز** گسترش یافته است (همراه با سرور شبیه‌سازی‌شده `MockStrataServer`):
<div dir="ltr">
```bash
python -m pytest -q
# یا:
python -m unittest discover -s tests -v
```
</div>
### جدول نتایج آزمون‌های واقعی (<bdi>RTX 4070 12GB · Windows 11</bdi>)
| آزمون / نسخه | موتور | وضعیت اجرا | بازیافت کش | Compaction | تست‌ها |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **آزمون واقعی <bdi>LAPO v1.3.0</bdi> (`512K`)** | `qwen3.8-flash-next-gyro-gyro-m` | ۳ فاز · `exit 0` (۲۱ دستور ممیزی‌شده، ۲۶ بکاپ، دستور زنده + Rollback & Resume) | بالا (Append-Only) | **0** | **243/243 (پروژه) · 100/100 (LAPO)** |
| **آزمون طولانی <bdi>LAPO v1.2.0</bdi> (`Version3`, `512K`)** | `qwen3.8-flash-next-gyro-gyro-m` | **۸۶.۷ ساعت** (`2,439` درخواست، `2,788` ابزار، `6.88M` کاراکتر فشرده‌سازی) | بالا (Append-Only) | **0** | **60 / 60 OK** |
| **تست زنده <bdi>LAPO v1.1.0</bdi> (`gyro_m_256k_native`)** | `0.1.67` | ۲ فاز · `exit 0` (۲۳ درخواست، صفر خطا) | **88.83%** | **0** | **100% OK** |
---
## ۷. عیب‌یابی سریع
| مشکل | راه‌حل |
| :--- | :--- |
| **عدم اتصال به `127.0.0.1` هنگام روشن بودن <bdi>VPN</bdi>** | برنامه به‌صورت خودکار پروکسی را برای لوکال‌هاست و شبکه داخلی بای‌پس می‌کند؛ پورت دقیق سرور را در `API URL` چک کنید. |
| **عدم امکان ادامه (<bdi>Resume</bdi>) پس از رولبک به آخرین بکاپ** | بکاپ `Milestone` آخرین فاز وضعیت پایان‌یافته (`Project Finished`) را ذخیره می‌کند. برای ادامه دادن کار، یک اسنپ‌شات `periodic`، `stop_save` یا `Milestone` فازهای میانی را انتخاب کنید. |
| **خطای اجرای گرافیکی در سرور لینوکس بدون مانیتور** | از دستورات <bdi>CLI</bdi> (`./run_linux.sh run --config ...`) استفاده کنید؛ محیط گرافیکی نیازمند <bdi>DISPLAY</bdi> و بسته‌ی `python3-tk` است. |
</div>