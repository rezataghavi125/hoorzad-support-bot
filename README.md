# ربات پشتیبانی هورزاد — @sanyarcobot

ربات تلگرام پشتیبانی سامانه ثبت و تغییرات شرکت [hourzad.net](https://hourzad.net) با منوی دکمه‌ای فارسی و پوشش کامل خدمات پشتیبانی سایت.

## قابلیت‌ها
- فهرست ۶ خدمت (تأسیس مسئولیت محدود و سهامی خاص، تغییر نشانی، نام، موضوع فعالیت، مدیران/حق امضا) با مدارک، خروجی، تعرفه و پرسش هر خدمت
- برآورد تفکیکی هزینه از `/api/v1/estimate/` زنده سایت (با محاسبه محلی به‌عنوان پشتیبان)
- مقایسه مسئولیت محدود و سهامی خاص، مراحل ۳گانه رسیدگی و مراحل ۹گانه تشکیل درخواست
- چک‌لیست تعاملی مدارک، راهنمای عکس خوانا / قالب JPG، PNG، PDF (حداکثر ۱۰MB) و رفع نقص مدرک
- پیگیری پرونده و معنی وضعیت‌ها، ساعات پشتیبانی، اسناد تحویلی، شرایط خدمات و حریم خصوصی
- پرسش‌های متداول و ارسال پیام پشتیبانی (با شماره پیگیری و اعلان اختیاری به ادمین)
- درک پیام‌های متنی فارسی و هدایت خودکار به بخش مربوط

## اجرای ۲۴/۷ روی GitHub Actions (میزبان فعلی)
مخزن: `rezataghavi125/hoorzad-support-bot`

- `.github/workflows/bot.yml`: هر ۶ ساعت یک نشست ~۵ ساعت و ۵۰ دقیقه اجرا می‌کند و در صورت crashed بودن، بلافاصله ربات را restart می‌کند.
- `.github/workflows/keepalive.yml`: هر ۲۰ روز یک commit کوچک برای جلوگیری از غیرفعال شدن خودکار workflowهای زمان‌بندی‌شده.
- توکن ربات در **Settings → Secrets and variables → Actions → `BOT_TOKEN`** نگهداری می‌شود و در کد مخزن نیست.
- برای اجرای دستی: تب **Actions → Hoorzad Support Bot → Run workflow**.

نکته: یک نمونه ربات با یک توکن می‌تواند به‌صورت هم‌زمان polling کند؛ هنگام اجرای نسخه GitHub Actions، نسخه محلی را متوقف نگه دارید.

## اجرای محلی (ویندوز / PowerShell)
```powershell
cd "C:\Users\Darya-PC\Desktop\telegram-bot"
pip install -r requirements.txt
# فایل .env حاوی BOT_TOKEN=...
python bot.py
```

برای اجرای دائمی محلی دو تسک Task Scheduler ثبت شده است:
- `SanyarCoBot-Start`: هنگام ورود به ویندوز
- `SanyarCoBot-KeepAlive`: هر ۵ دقیقه بررسی و راه‌اندازی مجدد تک‌نمونه

## استقرار روی VPS (اختیاری)
پوشه `deploy/` شامل Docker (`Dockerfile`, `docker-compose.yml`) و systemd (`sanyarcobot.service`, `server_setup.sh`, `deploy.ps1`) آماده است.

## فایل‌ها
- `bot.py` — هندلرها، منو و جریان‌های گفتگو
- `hourzad_client.py` — ارتباط با API عمومی هورزاد + fallback
- `hourzad_data.py` — کپی محلی محتوای خدمات سایت
- `requirements.txt` — وابستگی‌ها
- `.env.example` — نمونه تنظیمات

## دستورها
`/start`، `/services`، `/estimate <خدمت> <تعداد>`، `/compare`، `/steps`، `/guide`، `/checklist`، `/faq`، `/track`، `/support`، `/about`، `/terms`، `/privacy`، `/help`، `/cancel`
