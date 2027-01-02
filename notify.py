"""اعلان‌های کوتاه ربات سانیار را از سایت می‌گیرد و به تلگرام می‌دهد. هاست خودش به تلگرام دسترسی ندارد.

فقط BOT_TOKEN را از محیط می‌خواند. در خروجی هیچ شماره گفت‌وگو یا متنی چاپ نمی‌شود.
"""
import hashlib
import json
import os
import urllib.error
import urllib.request

TOKEN = os.environ['BOT_TOKEN'].strip()
SITE = os.environ.get('SABT_SITE', 'https://sabt.sanyar.co') + '/telegram/outbox/'
API = os.environ.get('TELEGRAM_API', 'https://api.telegram.org')
KEY = hashlib.sha256(('sabt-outbox:' + TOKEN).encode()).hexdigest()


def post(url, body, headers=None):
    q = urllib.request.Request(url, json.dumps(body).encode(), {'Content-Type': 'application/json', 'User-Agent': 'sabt-notify', **(headers or {})})
    with urllib.request.urlopen(q, timeout=25) as r:
        return json.loads(r.read())


def main():
    try:
        items = post(SITE, {}, {'X-Sabt-Key': KEY})['items']
    except urllib.error.HTTPError:
        raise
    except OSError:
        # مسیر خارج از ایران به هاست گاهی قطع است؛ نوبت بعد دوباره امتحان می‌شود.
        print('site unreachable, retry next run')
        return
    done = []
    failed = 0
    for i in items:
        try:
            post(f'{API}/bot{TOKEN}/sendMessage', {'chat_id': i['chat'], 'text': i['text']})
        except urllib.error.HTTPError as e:
            # 400 و 403 یعنی کاربر ربات را بسته یا گفت‌وگو دیگر نیست؛ دوباره تلاش نمی‌شود.
            if e.code not in (400, 403):
                failed += 1
                continue
        except OSError:
            failed += 1
            continue
        done.append({k: i[k] for k in ('chat', 'log', 'msg', 'ticket')})
    if done:
        post(SITE, {'ack': done}, {'X-Sabt-Key': KEY})
    print(f'sent {len(done)} failed {failed}')
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    try:
        main()
    except (urllib.error.URLError, OSError) as e:
        # نشانی تلگرام توکن دارد؛ خطا بدون نشانی چاپ می‌شود.
        raise SystemExit('connection failed: ' + type(e).__name__) from None
