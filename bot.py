"""ربات پشتیبانی هورزاد — خدمات ثبت و تغییرات شرکت (hourzad.net)."""
import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, MessageEntity, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import hourzad_client as hz
import hourzad_data as data

load_dotenv()

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "logs" / "bot_state.json"
TICKETS_FILE = BASE / "logs" / "tickets.jsonl"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "").strip()
SITE = data.SITE
HIDE = "\u200b"  # zero-width space for invisible callback markers


def fa_num(n: int | float) -> str:
    return f"{int(n):,}".replace(",", "٬")


def money(n: int | float) -> str:
    return f"{fa_num(n)} تومان"


def esc(text: object) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def link(text: str, url: str) -> str:
    return f'<a href="{esc(url)}">{esc(text)}</a>'


def btn(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=cb)


def url_btn(text: str, url: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, url=url)


def kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(rows)


def back_btn(target: str = "menu") -> list[InlineKeyboardButton]:
    return [btn("🔙 بازگشت", target)]


def main_menu() -> InlineKeyboardMarkup:
    return kb([
        [btn("🏢 خدمات ثبت و تغییرات", "svc:list"), btn("💰 برآورد هزینه", "est:start")],
        [btn("⚖️ مقایسه انواع شرکت", "compare"), btn("📋 مراحل ثبت", "steps")],
        [btn("📚 مرکز راهنما و مدارک", "guide"), btn("✅ چک‌لیست مدارک", "checklist")],
        [btn("🔎 پیگیری پرونده", "track"), btn("❓ پرسش‌های متداول", "faq:0")],
        [btn("🆘 پشتیبانی و تماس", "support"), btn("ℹ️ درباره هورزاد", "about")],
        [url_btn("🌐 ورود به سامانه hourzad.net", SITE)],
    ])


# ───────────────────────── وضعیت گفتگو (پایدار روی دیسک) ─────────────────────────

STATES: dict[int, dict] = {}


def load_states() -> None:
    try:
        if STATE_FILE.exists():
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            cutoff = time.time() - 86400
            STATES.update({int(k): v for k, v in raw.items() if v.get("at", 0) > cutoff})
    except Exception as exc:
        logger.warning("Could not load states: %s", exc)


def save_states() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(STATES, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except Exception as exc:
        logger.warning("Could not save states: %s", exc)


def set_state(chat_id: int, flow: str, **payload) -> None:
    STATES[chat_id] = {"flow": flow, "at": time.time(), **payload}
    save_states()


def clear_state(chat_id: int) -> None:
    STATES.pop(chat_id, None)
    save_states()


def get_state(chat_id: int) -> dict | None:
    st = STATES.get(chat_id)
    if st and time.time() - st.get("at", 0) > 3600:
        clear_state(chat_id)
        return None
    return st


# ───────────────────────── صفحات ─────────────────────────

WELCOME = (
    "👋 سلام! به <b>ربات پشتیبانی هورزاد</b> خوش آمدید.\n\n"
    "سامانه تشکیل و پیگیری پرونده‌های تأسیس و ثبت تغییرات COMPANY: "
    + link("hourzad.net", SITE)
    + "\n\n"
    "از منوی زیر هر خدمت پشتیبانی را انتخاب کنید:\n"
    "• معرفی ۶ خدمت، مدارک و شرایط هر خدمت\n"
    "• برآورد تفکیکی هزینه (تعرفه ۱۴۰۵)\n"
    "• مقایسه مسئولیت محدود و سهامی خاص\n"
    "• مراحل ثبت، چک‌لیست مدارک و راهنمای عکس/قالب فایل\n"
    "• پرسش‌های متداول، پیگیری پرونده و پشتیبانی\n\n"
    f"🕒 {esc(data.SUPPORT_HOURS)}"
).replace("COMPANY", "شرکت")


async def show_main(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str = WELCOME) -> None:
    clear_state(update.effective_chat.id)
    await update.effective_message.reply_text(
        text, reply_markup=main_menu(), parse_mode=ParseMode.HTML, disable_web_page_preview=True
    )


async def edit_main(query, text: str) -> None:
    await query.answer()
    await query.edit_message_text(
        text, reply_markup=main_menu(), parse_mode=ParseMode.HTML, disable_web_page_preview=True
    )


async def send_or_edit(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, markup=None) -> None:
    await update.effective_message.reply_text(
        text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True
    )


async def services_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> None:
    svcs = hz.services()
    lines = ["🏢 <b>خدمات ثبت و تغییرات هورزاد</b>\n", "تأسیس شرکت:"]
    for s in [x for x in svcs if x["group"] == "formation"]:
        fee = money(s.get("base_fee", 0) + s.get("official_fee", 0))
        lines.append(f"• {link(esc(s['title']), f'{SITE}/#/service/{s['id']}')} — از {fee}")
    lines.append("\nثبت تغییرات:")
    for s in [x for x in svcs if x["group"] == "change"]:
        fee = money(s.get("base_fee", 0) + s.get("official_fee", 0))
        lines.append(f"• {link(esc(s['title']), f'{SITE}/#/service/{s['id']}')} — از {fee}")
    lines.append("\nبرای جزئیات، مدارک و برآورد دقیق، یک خدمت را انتخاب کنید:")
    rows = [[btn(s["short"], f"svc:{s['id']}") for s in svcs[i:i + 2]] for i in range(0, len(svcs), 2)]
    rows.append(back_btn())
    markup = kb(rows)
    text = "\n".join(lines)
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def service_detail(update: Update, context: ContextTypes.DEFAULT_TYPE, sid: str, query=None) -> None:
    s = hz.service_by_id(sid)
    if not s:
        await edit_main(query, "خدمت موردنظر پیدا نشد. از منو دوباره انتخاب کنید.")
        return
    group = "تأسیس شرکت" if s["group"] == "formation" else "ثبت تغییرات"
    sample = "\n".join(f"▫️ {esc(k)}: {esc(v)}" for k, v in s.get("items", []))
    s_fee = s.get("base_fee", 0)
    o_fee = s.get("official_fee", 0)
    text = (
        f"🏢 <b>{esc(s['title'])}</b>\n"
        f"<i>{group}</i> — {esc(s['description'])}\n\n"
        f"{esc(s['intro'])}\n\n"
        f"📌 <b>نمونه اطلاعات پرونده</b>\n{sample}\n\n"
        f"📄 <b>مدارک موردنیاز</b>\n{esc(s['docs'])}\n\n"
        f"📦 <b>خروجی پرونده</b>\n{esc(s['output'])}\n\n"
        f"💰 تعرفه پایه: {money(s_fee)} + هزینه رسمی تقریبی {money(o_fee)}\n"
        f"<small>برای {fa_num(s.get('included_members', 2))} عضو؛ هر عضو اضافی {money(s.get('per_member_fee', 0))}. مبلغ نهایی پس از بررسی مدارک در پیش‌فاکتور اعلام می‌شود.</small>\n\n"
        f"❓ <b>{esc(s['question'])}</b>\n{esc(s['answer'])}"
    )
    markup = kb([
        [btn("💰 برآورد هزینه", f"est:pick:{sid}"), btn("✅ چک‌لیست مدارک", "checklist")],
        [url_btn("📝 شروع پرونده در سامانه", f"{SITE}/#/entry/start/{sid}")],
        [btn("🔙 فهرست خدمات", "svc:list")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def estimate_pick(update: Update, context: ContextTypes.DEFAULT_TYPE, preset: str = "", query=None) -> None:
    svcs = hz.services()
    text = "💰 <b>برآورد هزینه (تعرفه ۱۴۰۵)</b>\n\nخدمت موردنظر را انتخاب کنید:"
    rows = [[btn(s["short"], f"est:pick:{s['id']}") for s in svcs[i:i + 2]] for i in range(0, len(svcs), 2)]
    rows.append(back_btn())
    if preset:
        set_state(update.effective_chat.id, "estimate", service=preset)
        text = (
            "👥 <b>تعداد شرکا / اعضا را وارد کنید</b>\n\n"
            f"خدمت انتخاب‌شده: <b>{esc(hz.service_by_id(preset)['title'])}</b>\n"
            "یک عدد بین ۱ تا ۵۰ بفرستید (مثلاً <code>۳</code>) یا /cancel بزنید."
        )
        rows = [back_btn("menu")]
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=kb(rows), parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, kb(rows))


async def estimate_result(update: Update, context: ContextTypes.DEFAULT_TYPE, sid: str, members: int, query=None) -> None:
    r = await hz.estimate(sid, members)
    s = hz.service_by_id(sid)
    if not r or not s:
        await send_or_edit(update, context, "برآورد در دسترس نیست. دوباره تلاش کنید.", main_menu())
        return
    clear_state(update.effective_chat.id)
    text = (
        f"💰 <b>برآورد اولیه — {esc(s['title'])}</b>\n\n"
        f"👥 تعداد اعضا: <b>{fa_num(members)}</b>\n"
        f"• حق‌الزحمه خدمات هورزاد: <b>{money(r['service_fee'])}</b>\n"
        f"• هزینه رسمی (تقریبی): <b>{money(r['official_fee'])}</b>\n"
        f"• اقلام مشروط: {esc(r.get('conditional_items') or 'نیازمند بررسی کارشناس')}\n"
        f"\n🧮 <b>جمع برآورد اولیه: {money(r['total'])}</b>\n\n"
        "<small>مبلغ قطعی پس از بررسی مدارک و صدور پیش‌فاکتور رسمی در پرونده اعلام می‌گردد.</small>"
    )
    markup = kb([
        [url_btn("📝 شروع همین پرونده", f"{SITE}/#/entry/start/{sid}")],
        [btn("💰 برآورد دیگری", "est:start"), btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, markup)


async def compare_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> None:
    rows = []
    for title, eyebrow, lead, specs, sid in data.COMPARE:
        spec = "\n".join(f"▫️ {esc(k)}: {esc(v)}" for k, v in specs)
        rows.append(
            f"<b>⚖️ {esc(title)}</b>\n<i>{esc(eyebrow)}</i>\n{esc(lead)}\n{spec}"
        )
    text = (
        "⚖️ <b>مقایسه ساختار حقوقی COMPANY</b>\n\n"
        + "\n\n".join(rows)
        + "\n\n📊 <b>جدول مقایسه</b>\n"
        "┌ ساختار سرمایه: مسئولیت محدود «سهم‌الشرکه» | سهامی خاص «سهام»\n"
        "├ ارکان: مسئولیت محدود «شرکا و مدیران» | سهامی خاص «سهام‌داران، مدیران و بازرسان»\n"
        "└ مدارک مشروط: مسئولیت محدود «نمایندگی/مجوز» | سهامی خاص «گواهی بانکی، مدارک سمت یا مجوز»"
    ).replace("COMPANY", "شرکت")
    markup = kb([
        [btn("مسئولیت محدود", "svc:limited"), btn("سهامی خاص", "svc:private")],
        [btn("💰 برآورد هزینه", "est:start"), btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, markup)


async def steps_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None, detailed: bool = False) -> None:
    proc = hz.process()
    lines = ["📋 <b>روند رسیدگی به پرونده</b>\n"]
    for i, (title, body) in enumerate(proc, 1):
        lines.append(f"{fa_num(i)}. <b>{esc(title)}</b>\n{esc(body)}")
    lines.append("\n🗂 <b>مراحل وضعیت پرونده در کارتابل</b>")
    lines.append(" → ".join(esc(x) for x in data.STAGES))
    if detailed:
        lines.append("\n📝 <b>مراحل ۹گانه تشکیل درخواست</b>")
        for i, (title, body) in enumerate(data.APPLICATION_STEPS, 1):
            lines.append(f"{fa_num(i)}) <b>{esc(title)}</b>: {esc(body)}")
    text = "\n".join(lines)
    markup = kb([
        [btn("📝 مراحل ۹گانه فرم" if not detailed else "خلاصه مراحل", "steps:form" if not detailed else "steps")],
        [url_btn("مشاهده صفحه مراحل", f"{SITE}/#/steps"), btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, markup)


async def guide_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None, idx: int | None = None) -> None:
    guides = hz.guides()
    if idx is not None and 0 <= idx < len(guides):
        title, body = guides[idx]
        text = f"📚 <b>راهنمای مدارک — {esc(title)}</b>\n\n{esc(body)}\n\n📌 {esc(data.DOCS_RULES)}"
        markup = kb([[btn("📄 بقیه نکات", "guide"), btn("✅ چک‌لیست مدارک", "checklist")], back_btn()])
    else:
        items = "\n".join(f"{fa_num(i + 1)}. <b>{esc(t)}</b> — {esc(b)}" for i, (t, b) in enumerate(guides))
        text = (
            "📚 <b>مرکز راهنما و آماده‌سازی مدارک</b>\n\n"
            + items
            + f"\n\n📌 <b>قالب و حجم فایل</b>\n{esc(data.DOCS_RULES)}\n\n"
            "🧭 سایر راهنماها: مقایسه انواع COMPANY، برآورد هزینه، پیگیری و رفع نقص پرونده."
        ).replace("COMPANY", "شرکت")
        rows = [[btn(t, f"guide:{i}") for i, (t, _) in enumerate(guides[:2])],
                [btn(t, f"guide:{i}") for i, (t, _) in enumerate(guides[2:4], 2)],
                [btn("✅ چک‌لیست مدارک", "checklist"), btn("❓ پرسش‌های متداول", "faq:0")],
                [url_btn("باز کردن مرکز راهنما", f"{SITE}/#/guide"), btn("🔙 منوی اصلی", "menu")]]
        markup = kb(rows)
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def checklist_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None, kind: str | None = None, done: frozenset = frozenset()) -> None:
    if kind is None:
        text = (
            "✅ <b>چک‌لیست پیش از تشکیل پرونده</b>\n\n"
            "نوع پرونده خود را انتخاب کنید تا فهرست مدارک لازم را علامت بزنید:"
        )
        markup = kb([
            [btn("مسئولیت محدود", "chk:limited"), btn("سهامی خاص", "chk:private")],
            [btn("ثبت تغییرات", "chk:change"), btn("🔙 منوی اصلی", "menu")],
        ])
    else:
        item = data.READINESS.get(kind)
        if not item:
            await edit_main(query, "نوع پرونده نامعتبر است.")
            return
        total = len(item["items"])
        rows = []
        for i, text_item in enumerate(item["items"]):
            mark = "☑️" if i in done else "⬜"
            rows.append([btn(f"{mark} {text_item}", f"chk:{kind}:{i}")])
        rows.append([btn("🔄 شروع دوباره", f"chk:{kind}:reset"), btn("🔙 منوی اصلی", "menu")])
        cta = {"limited": f"{SITE}/#/service/limited", "private": f"{SITE}/#/service/private", "change": f"{SITE}/#/services"}[kind]
        rows.insert(0, [url_btn("📝 ادامه به ثبت درخواست", cta)])
        text = (
            f"✅ <b>مدارک موردنیاز — {esc(item['label'])}</b>\n"
            f"پیشرفت: <b>{fa_num(len(done))} از {fa_num(total)} آماده</b>\n\n"
            "برای علامت زدن هر مورد، روی آن کلیک کنید:"
        )
        markup = kb(rows)
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def track_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> None:
    statuses = "\n".join(f"▫️ <b>{esc(k)}</b>: {esc(v)}" for k, v in data.CASE_STATUSES.items())
    text = (
        "🔎 <b>پیگیری پرونده در هورزاد</b>\n\n"
        "برای مشاهده وضعیت پرونده، مدارک، پیش‌فاکتور، پیام کارشناس و اسناد نهایی:\n"
        "1. وارد سامانه شوید و شماره همراهی را که درخواست با آن ثبت شده وارد کنید.\n"
        "2. کد یک‌بارمصرف پیامکی را تأیید کنید.\n"
        "3. از بخش «پرونده‌های من» وضعیت و اقدام بعدی را ببینید.\n\n"
        f"🕒 <b>ساعات رسیدگی:</b> {esc(data.SUPPORT_HOURS)}\n\n"
        "<b>معنی وضعیت‌ها:</b>\n" + statuses + "\n\n"
        "📌 نتیجه رسمی مرجع ثبت (کد پیگیری قانونی) جدا از وضعیت داخلی کارشناس در پرونده درج می‌شود."
    )
    markup = kb([
        [url_btn("🔎 ورود و پیگیری پرونده", f"{SITE}/#/tracking")],
        [btn("🆘 ارسال پیام به پشتیبانی", "ticket:start"), btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def faq_page(update: Update, context: ContextTypes.DEFAULT_TYPE, idx: int = 0, query=None) -> None:
    faqs = hz.faqs()
    if not faqs:
        await edit_main(query, "پرسش متداولی یافت نشد.")
        return
    idx = idx % len(faqs)
    q, a = faqs[idx]
    text = f"❓ <b>پرسش {fa_num(idx + 1)} از {fa_num(len(faqs))}</b>\n\n<b>{esc(q)}</b>\n\n{esc(a)}"
    markup = kb([
        [btn("⬅️ قبلی", f"faq:{(idx - 1) % len(faqs)}"), btn("بعدی ➡️", f"faq:{(idx + 1) % len(faqs)}")],
        [btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, markup)


async def support_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> None:
    text = (
        "🆘 <b>پشتیبانی و تماس با هورزاد</b>\n\n"
        f"🕒 <b>ساعات رسیدگی و پشتیبانی پرونده‌ها:</b>\n{esc(data.SUPPORT_HOURS)}\n\n"
        "<b>مسیرهای پشتیبانی:</b>\n"
        "1️⃣ <b>مکاتبه در پرونده فعال:</b> اگر پرونده ثبت‌شده دارید، پیام خود را مستقیم در همان پرونده برای کارشناس مسئول بفرستید تا در سوابق ثبت شود.\n"
        "2️⃣ <b>راهنمای خدمات و مدارک:</b> پیش از تشکیل پرونده، مدارک، مقایسه انواع COMPANY و برآورد هزینه را بررسی کنید.\n"
        "3️⃣ <b>پیام به پشتیبانی از همین ربات:</b> درخواست شما با شماره پیگیری ثبت می‌شود و مسیر پاسخ رسمی به شما اعلام می‌گردد.\n\n"
        "📌 برای پیگیری وضعیت، شماره پرونده و شماره همراه=self کافی است؛ از طریق ربات به مدارک هویتی دسترسی نداریم."
    ).replace("COMPANY", "شرکت").replace("self", "خودتان")
    markup = kb([
        [btn("✉️ ارسال پیام به پشتیبانی", "ticket:start")],
        [url_btn("مکاتبه در پرونده", f"{SITE}/#/tracking"), url_btn("مرکز راهنما", f"{SITE}/#/guide")],
        [btn("🔙 منوی اصلی", "menu")],
    ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def about_page(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None, sub: str = "") -> None:
    if sub == "terms":
        text = (
            "📄 <b>شرایط خدمات</b>\n\n"
            "خدمت انتخاب‌شده، نوع مدارک و مسیر بررسی را مشخص می‌کند. نتیجه رسمی پس از اعلام مرجع ثبت در پرونده درج می‌شود.\n"
            "مبلغ برآورد اولیه تقریبی است و مبلغ قطعی پس از بررسی مدارک در پیش‌فاکتور رسمی اعلام می‌گردد."
        )
        markup = kb([[btn("🔙 درباره هورزاد", "about"), btn("🔙 منوی اصلی", "menu")]])
    elif sub == "privacy":
        text = (
            "🔒 <b>حریم خصوصی</b>\n\n"
            "اطلاعات و مدارک براساس نقش اشخاص در پرونده نمایش داده می‌شوند. فایل‌ها خارج از مسیر عمومی سرور نگهداری می‌شوند و فقط با توکن معتبر قابل دریافت‌اند.\n"
            "ربات تلگرام فقط اطلاعاتی را که خودتان در پیام‌های پشتیبانی می‌فرستید ذخیره می‌کند و به مدارک پرونده دسترسی ندارد."
        )
        markup = kb([[btn("🔙 درباره هورزاد", "about"), btn("🔙 منوی اصلی", "menu")]])
    else:
        deliverables = "\n".join(f"• <b>{esc(t)}</b>: {esc(d)}" for _, t, d in data.DELIVERABLES)
        security = "\n".join(f"• <b>{esc(t)}</b>: {esc(d)}" for t, d in data.SECURITY)
        text = (
            "ℹ️ <b>درباره هورزاد</b>\n\n"
            "سامانه متمرکز تشکیل و پیگیری پرونده‌های تأسیس و ثبت تغییرات COMPANY، "
            "از بارگذاری مدارک تا تحویل اسناد رسمی.\n\n"
            "📦 <b>اسناد تحویلی پرونده</b>\n" + deliverables + "\n\n"
            "🛡 <b>امنیت و محرمانگی</b>\n" + security + "\n\n"
            f"🕒 {esc(data.SUPPORT_HOURS)}"
        ).replace("COMPANY", "شرکت")
        markup = kb([
            [btn("📄 شرایط خدمات", "about:terms"), btn("🔒 حریم خصوصی", "about:privacy")],
            [url_btn("🌐 وب‌سایت هورزاد", SITE), btn("🔙 منوی اصلی", "menu")],
        ])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        await send_or_edit(update, context, text, markup)


async def ticket_start(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> None:
    set_state(update.effective_chat.id, "ticket")
    text = (
        "✉️ <b>ارسال پیام به پشتیبانی هورزاد</b>\n\n"
        "متن پیام یا سؤال خود را بنویسید ( می‌توانید شماره پرونده را هم ذکر کنید ).\n"
        "پیام شما با یک شماره پیگیری ثبت می‌شود و برای تیم پشتیبانی ارسال می‌گردد.\n\n"
        "برای لغو، /cancel بزنید."
    )
    markup = kb([back_btn()])
    if query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await send_or_edit(update, context, text, markup)


def save_ticket(chat_id: int, user_name: str, text: str) -> str:
    ticket_id = f"TG-{int(time.time())}-{chat_id % 10000}"
    TICKETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "id": ticket_id,
        "chat_id": chat_id,
        "user": user_name,
        "text": text,
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with TICKETS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return ticket_id


async def ticket_received(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    chat_id = update.effective_chat.id
    user = update.effective_user
    name = " ".join(filter(None, [user.first_name, user.last_name])) or "کاربر"
    ticket_id = save_ticket(chat_id, name, text)
    logger.info("Support ticket %s from chat_id=%s (%s)", ticket_id, chat_id, name)
    clear_state(chat_id)
    followup = (
        "پیام شما برای اپراتور ربات ارسال شد و در ساعات رسیدگی پاسخ داده می‌شود. "
        if ADMIN_CHAT_ID
        else "برای تضمین پاسخ رسمی و ثبت در سوابق پرونده، حتماً پیام خود را در "
        + link("بخش تماس سامانه", f"{SITE}/#/contact")
        + " یا داخل پرونده فعال خود ارسال کنید. "
    )
    await send_or_edit(
        update,
        context,
        f"✅ <b>پیام شما ثبت شد</b>\n\n"
        f"شماره پیگیری: <code>{ticket_id}</code>\n"
        f"متن: {esc(text[:600])}\n\n"
        + followup
        + "برای پیگیری پرونده ثبتی خود از "
        + link("بخش پیگیری سامانه", f"{SITE}/#/tracking")
        + " هم می‌توانید استفاده کنید.",
        main_menu(),
    )
    if ADMIN_CHAT_ID:
        try:
            await context.bot.send_message(
                chat_id=int(ADMIN_CHAT_ID),
                text=(
                    f"📨 <b>پیام پشتیبانی جدید</b>\n"
                    f"شناسه: <code>{ticket_id}</code>\n"
                    f"از: {esc(name)} (<code>{chat_id}</code>)\n\n"
                    f"{esc(text[:1500])}\n\n"
                    f"پاسخ: /reply {chat_id} <متن>"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception as exc:
            logger.warning("Failed to notify admin: %s", exc)


# ───────────────────────── فرمان‌ها ─────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_main(update, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "🆘 <b>راهنمای ربات پشتیبانی هورزاد</b>\n\n"
        "/start — نمایش منوی اصلی\n"
        "/services — فهرست ۶ خدمت ثبت و تغییرات\n"
        "/estimate &lt;خدمت&gt; &lt;تعداد&gt; — برآورد هزینه (مثال: <code>/estimate limited 3</code>)\n"
        "/compare — مقایسه مسئولیت محدود و سهامی خاص\n"
        "/steps — مراحل رسیدگی و تشکیل درخواست\n"
        "/guide — راهنمای مدارک و قالب فایل‌ها\n"
        "/checklist — چک‌لیست مدارک پیش از شروع\n"
        "/faq — پرسش‌های متداول\n"
        "/track — پیگیری پرونده\n"
        "/support — پشتیبانی و ارسال پیام\n"
        "/about — درباره هورزاد، شرایط و حریم خصوصی\n"
        "/cancel — لغو عملیات جاری\n\n"
        "همچنین می‌توانید سؤال خود را به زبان فارسی بنویسید؛ ربات موضوع را تشخیص می‌دهد.\n\n"
        f"🌐 {link('سامانه هورزاد', SITE)}"
    )
    await send_or_edit(update, context, text, main_menu())


async def cmd_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await services_page(update, context)


async def cmd_estimate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) >= 2:
        sid = args[0].lower()
        try:
            members = max(1, min(50, int(re.sub(r"[^\d]", "", args[1]) or "2")))
        except ValueError:
            members = 2
        if hz.service_by_id(sid):
            await estimate_result(update, context, sid, members)
            return
    await estimate_pick(update, context)


def command_name(update: Update) -> str:
    for entity in update.message.entities or []:
        if entity.type == MessageEntity.BOT_COMMAND:
            return update.message.text[entity.offset + 1:entity.offset + entity.length].split("@")[0].lower()
    return ""


async def cmd_simple(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = command_name(update)
    if name == "compare":
        await compare_page(update, context)
    elif name == "steps":
        await steps_page(update, context)
    elif name in ("guide", "documents"):
        await guide_page(update, context)
    elif name == "checklist":
        await checklist_page(update, context)
    elif name == "track":
        await track_page(update, context)
    elif name == "faq":
        await faq_page(update, context)
    elif name == "support":
        await support_page(update, context)
    elif name == "about":
        await about_page(update, context)
    elif name == "terms":
        await about_page(update, context, sub="terms")
    elif name == "privacy":
        await about_page(update, context, sub="privacy")


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_main(update, context, "عملیات جاری لغو شد. از منوی اصلی انتخاب کنید:")


async def cmd_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not ADMIN_CHAT_ID or str(update.effective_chat.id) != ADMIN_CHAT_ID:
        return
    args = context.args or []
    if len(args) < 2:
        await send_or_edit(update, context, "استفاده: <code>/reply &lt;chat_id&gt; &lt;متن&gt;</code>", None)
        return
    try:
        target = int(args[0])
    except ValueError:
        await send_or_edit(update, context, "شناسه گفتگو عددی نیست.", None)
        return
    text = " ".join(args[1:])
    try:
        await context.bot.send_message(chat_id=target, text=f"💬 <b>پاسخ پشتیبانی هورزاد</b>\n\n{esc(text)}", parse_mode=ParseMode.HTML)
        await send_or_edit(update, context, f"✅ پاسخ به <code>{target}</code> ارسال شد.", None)
    except Exception as exc:
        await send_or_edit(update, context, f"❌ ارسال ناموفق بود: {esc(exc)}", None)


# ───────────────────────── دکمه‌های شیشه‌ای ─────────────────────────

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = update.effective_chat.id
    logger.info("Callback chat_id=%s data=%s", chat_id, query.data)
    cb = query.data or ""

    if cb == "menu":
        await edit_main(query, WELCOME)
        return
    if cb == "svc:list":
        await services_page(update, context, query)
        return
    if cb.startswith("svc:"):
        await service_detail(update, context, cb[4:], query)
        return
    if cb == "est:start":
        await estimate_pick(update, context, query=query)
        return
    if cb.startswith("est:pick:"):
        await estimate_pick(update, context, cb[9:], query)
        return
    if cb == "compare":
        await compare_page(update, context, query)
        return
    if cb in ("steps", "steps:form"):
        await steps_page(update, context, query, detailed=(cb == "steps:form"))
        return
    if cb == "guide":
        await guide_page(update, context, query)
        return
    if cb.startswith("guide:"):
        try:
            await guide_page(update, context, query, int(cb[6:]))
        except ValueError:
            await query.answer()
        return
    if cb == "checklist":
        await checklist_page(update, context, query)
        return
    if cb.startswith("chk:"):
        parts = cb.split(":")
        await query.answer()
        if len(parts) == 2:
            await checklist_page(update, context, query, parts[1])
            return
        kind, idx = parts[1], parts[2]
        st = get_state(chat_id) or {}
        done = set(st.get(f"chk:{kind}", []))
        if idx == "reset":
            done.clear()
        else:
            i = int(idx)
            done = done - {i} if i in done else done | {i}
        set_state(chat_id, "checklist", **{f"chk:{kind}": sorted(done)})
        await checklist_page(update, context, query, kind, frozenset(done))
        return
    if cb == "track":
        await track_page(update, context, query)
        return
    if cb.startswith("faq:"):
        try:
            await faq_page(update, context, int(cb[4:]), query)
        except ValueError:
            await query.answer()
        return
    if cb == "support":
        await support_page(update, context, query)
        return
    if cb == "ticket:start":
        await ticket_start(update, context, query)
        return
    if cb == "about":
        await about_page(update, context, query)
        return
    if cb.startswith("about:"):
        await about_page(update, context, query, sub=cb[6:])
        return
    await query.answer()


# ───────────────────────── پیام‌های متنی ─────────────────────────

KEYWORDS = [
    (r"هزینه|تعرفه|قیمت|برآورد|چقدر|مبلغ|پرداخت|پیش.?فاکتور", "estimate"),
    (r"مسئولیت محدود", "svc:limited"),
    (r"سهامی خاص", "svc:private"),
    (r"تغییر نشانی|نشانی Companies|آدرس", "svc:address"),
    (r"تغییر نام", "svc:rename"),
    (r"تغییر موضوع|موضوع فعالیت", "svc:activity"),
    (r"تغییر مدیر|حق امضا|مدیران", "svc:signers"),
    (r"خدمات|ثبت COMPANY|تأسیس|تاسیس", "svc:list"),
    (r"مقایسه|تفاوت|کدام COMPANY|کدوم شرکت", "compare"),
    (r"مراحل|روند|چطور|چگونه|چقدر طول", "steps"),
    (r"مدارک|چک.?لیست|کارت ملی|شناسنامه|عکس|قالب|پی.?دی.?اف|jpg|png|pdf|نقص", "guide"),
    (r"پیگیری|وضعیت پرونده|شماره پیگیری|کارتابل|ورود", "track"),
    (r"پشتیبانی|تماس|پیام دادن|سؤال بپرسم|سوال بپرسم|ارتباط|ساعات", "support"),
    (r"پرسش|سؤال متداول|سوال متداول|faq", "faq"),
    (r"درباره|حریم|شرایط|امنیت|اسناد تحویلی", "about"),
]


def route_text(text: str) -> str | None:
    t = text.replace("Companies", "شرکت").replace("COMPANY", "شرکت").lower()
    for pattern, target in KEYWORDS:
        if re.search(pattern, t):
            return target
    return None


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    logger.info("Message chat_id=%s user=%s", chat_id, update.effective_user.username)
    text = (update.message.text or "").strip()
    if not text:
        return
    st = get_state(chat_id)
    if st:
        flow = st["flow"]
        if flow == "estimate":
            members = re.sub(r"[^\d]", "", text)
            if not members or not (1 <= int(members) <= 50):
                await send_or_edit(update, context, "لطفاً یک عدد بین ۱ تا ۵۰ بفرستید (مثلاً <code>۳</code>) یا /cancel بزنید.", kb([back_btn()]))
                return
            await estimate_result(update, context, st["service"], int(members))
            return
        if flow == "ticket":
            if len(text) < 3:
                await send_or_edit(update, context, "متن پیام خیلی کوتاه است. لطفاً توضیح کامل‌تری بنویسید.", kb([back_btn()]))
                return
            await ticket_received(update, context, text[:3000])
            return
        if flow == "checklist":
            pass  # falls through to keyword routing

    target = route_text(text)
    if target == "estimate":
        await estimate_pick(update, context)
    elif target and target.startswith("svc:"):
        if target == "svc:list":
            await services_page(update, context)
        else:
            await service_detail(update, context, target[4:])
    elif target == "compare":
        await compare_page(update, context)
    elif target == "steps":
        await steps_page(update, context)
    elif target == "guide":
        await guide_page(update, context)
    elif target == "track":
        await track_page(update, context)
    elif target == "support":
        await support_page(update, context)
    elif target == "faq":
        await faq_page(update, context)
    elif target == "about":
        await about_page(update, context)
    else:
        await show_main(
            update,
            context,
            "🤖 سؤال شما را تشخیص ندادم. می‌توانید از منوی زیر استفاده کنید یا "
            + link("مرکز راهنما", f"{SITE}/#/guide")
            + " و "
            + link("پشتیبانی", f"{SITE}/#/contact")
            + " را ببینید.",
        )


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Error while handling update", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "یک خطای داخلی پیش آمد. لطفاً دوباره تلاش کنید یا /start بزنید."
            )
        except Exception:
            pass


async def post_init(app: Application) -> None:
    await hz.refresh()
    seconds = int(os.getenv("BOT_RUN_SECONDS", "0") or "0")
    if seconds > 0:
        logger.info("Session limited to %s seconds", seconds)

        async def _stop_later():
            await asyncio.sleep(seconds)
            logger.info("Session time finished; stopping gracefully")
            await app.stop()

        asyncio.create_task(_stop_later())


def get_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token or "توکن" in token:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")
    return token


def main() -> None:
    load_states()
    app = ApplicationBuilder().token(get_token()).post_init(post_init).build()

    for cmd, handler in [
        ("start", cmd_start), ("help", cmd_help), ("menu", cmd_start),
        ("services", cmd_services), ("estimate", cmd_estimate),
        ("compare", cmd_simple), ("steps", cmd_simple), ("guide", cmd_simple),
        ("documents", cmd_simple), ("checklist", cmd_simple), ("track", cmd_simple),
        ("faq", cmd_simple), ("support", cmd_simple), ("about", cmd_simple),
        ("terms", cmd_simple), ("privacy", cmd_simple),
        ("cancel", cmd_cancel), ("reply", cmd_reply),
    ]:
        app.add_handler(CommandHandler(cmd, handler))

    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)

    logger.info("Hoorzad support bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
