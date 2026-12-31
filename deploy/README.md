# استقرار ربات روی سرور (۲۴/۷)

پکیج استقرار آماده است. هر سرور لینوکسی (Ubuntu/Debian) با دسترسی SSH کافی است.

## فایل‌ها
- `server_setup.sh`: نصبself-contained روی سرور + ثبت سرویس systemd با `Restart=always`
- `sanyarcobot.service`: واحد سرویس systemd
- `deploy.ps1`: اسکریپت یک‌فرمانه از ویندوز برای آپلود و راه‌اندازی
- `../Dockerfile` و `../docker-compose.yml`: اجرا با Docker (`restart: unless-stopped`)

## روش ۱:سرور اختصاصی / VPS (توصیه می‌شود)
پس از گرفتن IP، یوزر و کلید SSH:

```powershell
cd "C:\Users\Darya-PC\Desktop\telegram-bot"
.\deploy\deploy.ps1 -HostIp "IP_SERVER" -User root -KeyPath "C:\path\to\key.ppk_or_pem"
```

یا به‌صورت دستی روی سرور:
```bash
mkdir -p /opt/sanyarcobot_src
# bot.py, requirements.txt, .env, deploy/* را به این پوشه کپی کنید
bash /opt/sanyarcobot_src/server_setup.sh
```

پس از آن:
```bash
systemctl status sanyarcobot
journalctl -u sanyarcobot -f
```

## روش ۲: Docker روی سرور
```bash
docker compose up -d --build
docker compose logs -f
```

## نکات
- فایل `.env` (حاوی توکن) فقط روی سرور کپی می‌شود و دسترسی آن `600` تنظیم می‌گردد.
- سرویس systemd به‌صورت خودکار موقع بوت و در صورت کرش، ربات را دوباره اجرا می‌کند.
- برای آپدیت کد، دوباره `deploy.ps1` را اجرا کنید (سرویس ری‌استارت می‌شود).
- گزینه رایگان دائمی: Oracle Cloud Always Free (VM.Amd64 / ARM، ۲۴GB RAM)؛ گزینه‌های پولی ارزان: Hetzner CX22، DigitalOcean Basic.
