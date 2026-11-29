<div dir="rtl">

<div align="center">

# ارکستراتور محلی پروژه‌های هوش مصنوعی (<bdi>LAPO</bdi>)

**تبدیل مدل‌های زبانی محلی (<bdi>Strata</bdi>، <bdi>llama.cpp</bdi>، <bdi>LM Studio</bdi> و <bdi>vLLM</bdi>) به عامل مهندسی چندفازه، خودکار و بدون توقف**

<br>

[صفحه اصلی (<bdi>README.md</bdi>)](README.md) &nbsp;•&nbsp;
[**English Docs (<bdi>README_EN.md</bdi>)**](README_EN.md) &nbsp;•&nbsp;
[مدل امنیتی (<bdi>SECURITY.md</bdi>)](SECURITY.md) &nbsp;•&nbsp;
[تغییرات (<bdi>CHANGELOG.md</bdi>)](CHANGELOG.md)

</div>

---

## ۱. معرفی پروژه

**ارکستراتور محلی پروژه‌های هوش مصنوعی** (<bdi>Local AI Project Orchestrator</bdi>) یک سیستم نظارتی و اجرای خودکار با پایتون ۳.۱۰ به بالا برای ویندوز و لینوکس است که برای مدیریت پروژه‌های طولانی و چندمرحله‌ای روی مدل‌های محلی طراحی شده است.

این ابزار یک چت‌بات ساده نیست؛ بلکه به‌عنوان ناظر مهندسی بین کاربر و مدل قرار می‌گیرد و موارد زیر را به‌صورت خودکار مدیریت می‌کند:

- اجرای مرحله‌به‌مرحله و منظم پروژه بر اساس فازهای تعریف‌شده توسط کاربر
- دسترسی کنترل‌شده و امن به فایل‌های پوشه‌ی کاری (<bdi>Workspace</bdi>) و پوشه‌ی فقط‌خواندنی راهنماها (<bdi>Skills</bdi>)
- تست‌گیری خودکار در پایان هر فاز بدون نیاز به حضور کاربر پای سیستم
- فشرده‌سازی و صفر کردن کانتکست هنگام پر شدن حافظه بدون باطل کردن <bdi>KV-Cache</bdi> سرور
- قفل‌گذاری فایل‌های نهایی هر فاز با اثر انگشت <bdi>SHA-256</bdi>
- دریافت دستورات جدید کاربر در میانه‌ی اجرا بدون توقف فرآیند
- بازیابی دقیق نشست پس از کرش یا قطع برق و گزارش کامل مصرف توکن‌ها

---

## ۲. ویژگی‌های کلیدی

| بخش | عملکرد در <bdi>LAPO</bdi> |
| :--- | :--- |
| **یک هسته مشترک (<bdi>GUI + CLI</bdi>)** | رابط دسکتاپ (<bdi>Tkinter</bdi>) و خط فرمان بدون گرافیک (<bdi>lapo</bdi>) هر دو دقیقاً از یک موتور واحد در مسیر `lapo/core/` استفاده می‌کنند. |
| **اتصال داینامیک و کشف مدل‌ها** | بدون هیچ پورت هاردکدشده؛ هر آدرس و پورتی را وارد کنید تا لیست مدل‌ها با برچسب‌های `[ACTIVE]`، `[INSTALLED - NOT LOADED]` و `[API ONLY]` نمایش داده شود. |
| **حالت تمام‌خودکار (<bdi>Unattended Mode</bdi>)** | به صورت پیش‌فرض فعال است؛ در نبود دستور تست دستی، خودش سینتکس و تست‌های پروژه (`unittest`، `tsc`، `vitest`، `go test`، `cargo check`) را اجرا می‌کند و پس از موفقیت، فاز را قفل کرده و به فاز بعدی می‌رود. |
| **فشرده‌سازی بدون شکستن <bdi>KV-Cache</bdi>** | شمارش دقیق توکن‌ها با `POST /tokenize`؛ هنگام رسیدن به آستانه، ابزارها در سمت پایتون قفل می‌شوند اما اسکیمای ابزارها از درخواست حذف نمی‌شود تا کش سرور حفظ شود؛ پس از خلاصه‌سازی، کانتکست صفر شده و کار دقیقاً در همان فاز فعال ادامه می‌یابد. |
| **پروتکل دوگانه نوشتن فایل** | علاوه بر ابزارهای `write_file` و `patch_file`، بلوک‌های مستقیم `<file path="...">...</file>` را از متن پاسخ مدل استخراج می‌کند تا مشکل بریده شدن <bdi>JSON</bdi> در فایل‌های طولانی کاملاً حل شود. |
| **سازگار با شرایط واقعی مدل‌های محلی** | بای‌پس خودکار پروکسی سیستم و <bdi>VPN</bdi> برای آدرس‌های `127.0.0.1` و `localhost`، دیکودینگ صریح <bdi>UTF-8</bdi> در استریم <bdi>SSE</bdi> برای نمایش صحیح فارسی، و تایم‌اوت طولانی (پیش‌فرض ۹۰ دقیقه) برای مدل‌های سنگین <bdi>MoE</bdi>. |
| **دستور زنده در میانه کار** | ناظر پس‌زمینه فایل `user_request.json` را به‌صورت لحظه‌ای می‌خواند، به فاز هدف هدایت می‌کند و بلافاصله نام آن را به `readed_user_request_<timestamp>.json` تغییر می‌دهد تا دوباره خوانده نشود. |
| **قفل فایل و تعمیر کنترل‌شده** | فایل‌های نهایی با هش <bdi>SHA-256</bdi> قفل می‌شوند و مدل حق تغییر آن‌ها را ندارد؛ فقط با مجوز کاربر (<bdi>Unlock for Repair</bdi>) امکان اصلاح و تست مجدد فاز مالک آن‌ها فراهم می‌شود. |
| **گزارش دقیق توکن و <bdi>Unload</bdi>** | تفکیک دقیق توکن‌های خواندن (<bdi>Read</bdi>)، تفکر (<bdi>Think</bdi>) و تولید (<bdi>Write</bdi>) بدون شمارش مضاعف، ذخیره گزارش <bdi>JSON</bdi> و <bdi>Markdown</bdi>، و ارسال دستور <bdi>Unload</bdi> پس از تایید نهایی کاربر. |

---

## ۳. نصب و راه‌اندازی

### پیش‌نیازها
- **پایتون ۳.۱۰ یا جدیدتر**
- یک سرور استنتاج محلی در حال اجرا (مانند <bdi>Strata</bdi>، <bdi>llama.cpp</bdi> یا <bdi>LM Studio</bdi>)
- در لینوکس دبیان و اوبونتو (صرفاً برای محیط گرافیکی): نصب بسته‌ی `python3-tk`

### روش ۱: اجرای سریع با لانچر خودکار (پیشنهادی)
لانچرها به‌صورت خودکار نسخه‌ی پایتون را بررسی می‌کنند، محیط مجازی `.venv` می‌سازند، وابستگی‌ها را نصب کرده و برنامه را اجرا می‌کنند:

**در ویندوز:** روی فایل `run_windows.bat` دوبار کلیک کنید یا در <bdi>PowerShell</bdi> اجرا کنید:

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

### روش ۲: نصب دستی و فعال‌سازی دستور <bdi>lapo</bdi>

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

1. **تنظیم سرور و انتخاب مدل:** در کادر `API URL` آدرس و پورت سرور محلی خود را وارد کنید (مثلاً `http://127.0.0.1:47831/v1`)، دکمه‌ی **Fetch Models** را بزنید و مدل فعال را از منوی کشویی انتخاب کنید.
2. **مسیر پروژه و <bdi>Skills</bdi>:** پوشه‌ی کاری پروژه (`Workspace`) و در صورت نیاز پوشه‌ی فقط‌خواندنی راهنماها (`Skills`) را انتخاب کنید.
3. **تنظیمات کانتکست و اجرای بدون توقف:** کانتکست را روی `auto` (تشخیص خودکار ظرفیت سرور) یا عدد دلخواه (`32K` تا `1M`) بگذارید و تیک **Auto-Verify & Continue Between Phases** را روشن نگه دارید تا برنامه در غیاب شما متوقف نشود.
4. **تعریف فازها:** در بخش **Phase Builder** فازهای پروژه را با دکمه‌ی **+ Add Phase** اضافه کنید، پرامپت و در صورت تمایل دستورات تست هر فاز را بنویسید و در پایان روی **Finish Phases Input** کلیک کنید.
5. **شروع و مانیتور زنده:** دکمه‌ی **Start** را بزنید. روند تفکر مدل در تب **Thinking Stream**، متن خروجی در **Generated Output** و وضعیت ابزارها، فشرده‌سازی کانتکست و تست‌ها در تب **Activity** به‌صورت آنلاین نمایش داده می‌شود.
6. **ارسال دستور زنده حین اجرا:** هر زمان حین کار مدل نیاز به اصلاح یا تذکر داشتید، فاز هدف را انتخاب کرده و متن را در بخش **Live Mid-Flight User Request** ارسال کنید.
7. **بررسی نهایی و آزادسازی حافظه:** پس از اتمام تمام فازها، گزارش کامل زمان اجرا و مصرف توکن‌ها نمایش داده می‌شود و در صورت تایید شما، دستور <bdi>Unload</bdi> برای آزاد کردن حافظه گرافیکی به سرور ارسال می‌گردد.

---

## ۵. دستورات خط فرمان (<bdi>CLI</bdi>) برای ویندوز و سرورهای لینوکس

<div dir="ltr">

```bash
# List installed Strata models & active API models
lapo models --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1)

# Generate a starter project.json configuration
lapo init-config --directory ./my_project

# Start an interactive multi-phase project run
lapo run --workspace ./my_workspace --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1) --model my-model --interactive-phases

# Run directly from a saved JSON config
lapo run --config ./examples/project.example.json

# Resume an interrupted session after crash or power loss
lapo resume --workspace ./my_workspace --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1) --model my-model

# Inject a live user instruction targeting Phase 2
lapo request --workspace ./my_workspace --phase 2 --prompt "Add edge-case validation"

# Inspect session status and SHA-256 lock integrity
lapo status --workspace ./my_workspace

# Authorize controlled repair on a locked file
lapo unlock --workspace ./my_workspace --file src/core.py --reason "Fix boundary condition"

# Verify live Strata server connectivity with a smoke test
lapo run --workspace ./my_workspace --url [http://127.0.0.1:47831/v1](http://127.0.0.1:47831/v1) --smoke-test
```

</div>

---

## ۵.۴ تازه‌های نسخه <bdi>v1.2.0 (همگام‌سازی Strata 0.2.23 و HotRod)</bdi>
- **سازگاری با <bdi>Strata 0.2.23</bdi> و تفکیک نسخه اجزا:** ثبت تفکیک‌شده نسخه‌های <bdi>app</bdi>، <bdi>control</bdi> و <bdi>engine</bdi>، حفظ کشف مدل‌های سفارشی و تفکیک <bdi>ENGINE_FAULT</bdi> از <bdi>ENGINE_TERMINATED</bdi> و خطای واقعی <bdi>OOM</bdi>.
- **تله‌متری دقیق، گاردهای امنیتی و سقف بودجه:** تفکیک شمارنده‌های دلتا از نسبت‌ها/Gaugeها، ثبت وضعیت <bdi>Expert Tier</bdi> و کش و سخت‌افزار، مسدودسازی نوشتن متن <bdi>Compaction Stub</bdi>، اصلاح پارسر <bdi>`<file>`</bdi> و استثنای <bdi>`.lapo-command/`</bdi>، تلاش مجدد روی قفل موقت ویندوزی (<bdi>WinError 5 / 32</bdi>) و غیربحرانی کردن ذخیره <bdi>usage.json</bdi>.

## ۵.۵ تازه‌های نسخه <bdi>v1.1.0 (HotRod & Strata 0.1.67)</bdi>
- **یکپارچگی بومی با موتور <bdi>Strata 0.1.67</bdi>:** شناسایی خودکار نسخه موتور و سقف کانتکست از <bdi>`/v1/status`</bdi>، ثبت دلتای تله‌متری <bdi>`/metrics`</bdi> (تفکیک <bdi>`prompt_tokens_read`</bdi> از <bdi>`prompt_tokens_reused`</bdi> و نرخ پذیرش درفترهای <bdi>DFlash2 / MTP</bdi>) در گزارش نهایی، و مدیریت وضعیت توقف نهایی <bdi>`ENGINE_TERMINATED`</bdi>.
- **پاک‌سازی <bdi>Append-Only</bdi> تاریخچه (سازگار با <bdi>Conversation Cache</bdi>):** حذف بلوک تفکر و تبدیل بدنه حجیم <bdi>`write_file`</bdi> و بلاک‌های <bdi>`<file>`</bdi> به رسید یک‌خطی صرفاً یک‌بار هنگام ثبت نوبت، بدون تغییر پیام‌های قبلی تا نرخ بازیافت کش <bdi>0.1.67</bdi> حفظ شود.
- **محافظ زنده تفکر (<bdi>Thought Watchdog</bdi>):** قطع کنترل‌شده استریم در صورت رشد بیش‌ازحد تفکر بدون خروجی یا فراخوانی ابزار و هدایت مدل به کدنویسی مستقیم.
- **سقف قطعی خلاصه <bdi>Compaction</bdi> و تزریق خودکار نقشه <bdi>AST</bdi>:** محدود کردن حجم JSON ادامه کار (پیش‌فرض ۴۰۰۰ کاراکتر) و تزریق خودکار امضای کلاس‌ها و توابع پایتون (<bdi>`python_ast_map`</bdi>) برای حذف بازخوانی‌های تکراری پس از ریست.
- **ابزار امن <bdi>`delete_file`</bdi> و پروفایل‌های آماده <bdi>HotRod</bdi>:** حذف فایل‌های موقتِ قفل‌نشده با بکاپ خودکار، همراه با دستور <bdi>`lapo profiles`</bdi>، فلگ <bdi>`--profile`</bdi> و نوار انتخاب پروفایل در رابط گرافیکی.
### جدول نتایج آزمون‌های واقعی (<bdi>RTX 4070 12GB · Windows 11</bdi>)
| آزمون / پروفایل | نسخه موتور | وضعیت اجرا | بازیافت کش پرامپت | پذیرش درفتر | Compaction | تست واحد |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **تست زنده <bdi>LAPO v1.1.0</bdi> (<bdi>`gyro_m_256k_native`</bdi>)** | `0.1.67` | ۲ فاز · `exit 0` (۲۳ درخواست، صفر خطا، ۱۹.۹K پاک‌سازی) | **88.83%** | **83.4%** (`DFlash2`) | **0** | **100% OK** |
| **مرجع پایه (<bdi>`Gyro-M 512K`</bdi> · `mini_kv`)** | `0.1.64` | ۳ فاز · `exit 0` (۱۱۰ درخواست، ۱۵۶ دقیقه) | **98.83%** | **84.43%** (`DFlash2`) | **0** | **199 / 199 OK** |
| **آزمون Ablation (<bdi>`Coder IQ1_M 64K`</bdi> · `mini_kv`)** | `0.1.66` | ۲ فاز · `exit 0` (۸۶ درخواست، ۱۳۳.۶ دقیقه) | **85.28%** | **75.19%** (`MTP`) | 6 | **108 / 108 OK** |
```bash
# نمایش پروفایل‌های تاییدشده Strata-HotRod
python -m lapo.cli profiles
# اجرا با پروفایل بهینه Gyro-M 256K Native روی Strata 0.1.67
python -m lapo.cli run --config project.json --profile gyro_m_256k_native --non-interactive
```
---
## ۶. اجرای تست‌های خودکار

برای اطمینان از سلامت کامل موتور، ۲۲ تست واحد و تست یکپارچه (با سرور شبیه‌سازی‌شده‌ی `MockStrataServer`) در پروژه قرار داده شده است:

<div dir="ltr">

```bash
python -m unittest discover -s tests -v
```

</div>

---

## ۷. عیب‌یابی سریع

| مشکل | راه‌حل |
| :--- | :--- |
| **عدم اتصال به `127.0.0.1` هنگام روشن بودن <bdi>VPN</bdi>** | برنامه به‌صورت خودکار پروکسی را برای لوکال‌هاست بای‌پس می‌کند؛ صرفاً مطمئن شوید سرور مدل روی همان پورتی که در `API URL` وارد کرده‌اید در حال اجراست. |
| **نمایش برچسب `[INSTALLED - NOT LOADED]`** | ابتدا مدل را داخل <bdi>Strata</bdi> لود کنید و سپس دوباره روی **Fetch Models** کلیک کنید تا وضعیت آن به `[ACTIVE]` تغییر کند. |
| **خطای اجرای گرافیکی در سرور لینوکس بدون مانیتور** | از دستورات خط فرمان (`./run_linux.sh run --config ...`) استفاده کنید؛ محیط گرافیکی نیازمند <bdi>DISPLAY</bdi> و بسته‌ی `python3-tk` است. |
| **عدم تایید خودکار <bdi>Unload</bdi>** | برخی سرورهای سازگار با <bdi>OpenAI</bdi> اندپوینت <bdi>Unload</bdi> ندارند. برنامه هرگز پیام موفقیت جعلی نشان نمی‌دهد؛ در این حالت مدل را مستقیماً از پنل سرور خود <bdi>Unload</bdi> کنید. |


---

## تازه‌های نسخه <bdi>v1.2.0</bdi> (<bdi>Strata</bdi>، <bdi>HotRod</bdi> و گاردهای اجرایی)

نسخه <bdi>1.2.0</bdi> یک جهش چندبخشی شامل به‌روزرسانی‌های <bdi>Strata</bdi>، پروفایل‌ها و کنترل‌های <bdi>HotRod</bdi>، تله‌متری دقیق‌تر و گاردهای محافظتی در حین اجراست:

* **همگام‌سازی با <bdi>Strata</bdi> و تله‌متری تفکیکی:** پشتیبانی از <bdi>component_versions</bdi> (`app`, `control`, `engine`, `service`) در کنار <bdi>engine_version</bdi>، بهبود کشف مدل‌های سفارشی (`--model-path`) و راهنمای خطای اتصال، تفکیک شمارنده‌های دلتا از معیارهای لحظه‌ای/نسبتی و ثبت داده‌های <bdi>expert_tier_activity</bdi>، <bdi>conversation_cache</bdi> و <bdi>system_resource_usage</bdi>.
* **پروفایل‌ها و کنترل‌های <bdi>HotRod</bdi> به همراه محدودیت بودجه و گاردهای درجا زدن:** هم‌راستاسازی پروفایل‌های <bdi>HotRod</bdi> با تنظیمات تست‌شده سخت‌افزار/موتور، افزودن سقف‌های <bdi>--max-turns</bdi>، <bdi>--max-elapsed-seconds</bdi> و <bdi>--max-errors</bdi>، اتصال واقعی <bdi>max_same_file_edits</bdi> (`--max-same-file-edits` با قابلیت غیرفعال‌سازی از طریق `0` یا `None`) و افزودن <bdi>Read/Probe Stall Guard</bdi> (`--max-read-probe-streak`، پیش‌فرض `6` و پس از قبولی <bdi>run_checks</bdi> برابر `3`) برای شکستن چرخه‌های خواندن/پروب بدون ویرایش.
* **محافظت از فایل‌های قفل‌شده در <bdi>run_terminal</bdi>، لاگ کامل خروجی و <bdi>UTF-8</bdi> در <bdi>PowerShell</bdi>:** بررسی هش فایل‌های قفل‌شده قبل و بعد از <bdi>run_terminal</bdi> و بازگردانی خودکار بایت‌به‌بایت (`--no-auto-restore-locked-on-terminal`)، ذخیره خروجی کاملِ بریده‌شده در `.orchestrator/logs/terminal_*.log` همراه با <bdi>full_output_path</bdi> و امکان مطالعه فقط‌خواندنی با <bdi>read_file</bdi>، و تنظیم <bdi>UTF-8</bdi> و کد خروج دقیق در اجرای <bdi>PowerShell</bdi>/<bdi>pwsh</bdi>.
* **جستجوی تک‌فایل در <bdi>search_text</bdi> و استاب ضدتقلید:** رفع مشکل <bdi>search_text</bdi> روی فایل تکی و شفاف‌سازی متن استاب <bdi>Compaction</bdi> همراه با مسدودسازی نوشتن یا پچ کردن متن استاب به‌جای محتوای واقعی.
* **پوشش تست و پایداری در اجراهای طولانی:** قبولی کامل **۶۰ از ۶۰** تست (`python -m pytest -q`) و راستی‌آزمایی در اجرای چندفازه طولانی شامل اجرای ۵٬۲۰۲.۳۷ دقیقه‌ای <bdi>Version3</bdi> (`2,439` درخواست و `2,788` فراخوانی ابزار با `0` کامپکشن و `0` خطای تکراری).

</div>