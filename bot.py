"""
Telegram Shop Bot - Madan ke liye
Screenshot wale InstaAccountBuy bot jaisa:
- Facebook Accounts / Instagram Accounts bechna
- My Balance / Add Balance (Razorpay se auto)
- My Purchases / Support

Setup:
  1. BotFather se bot banao, token lo
  2. .env file me TELEGRAM_BOT_TOKEN, RAZORPAY_KEY_ID,
     RAZORPAY_KEY_SECRET, ADMIN_ID bharo
  3. pip install -r requirements.txt
  4. python bot.py

Admin:
  /admin - stats
  /addstock facebook 100 username password
  /addstock instagram 100 username password
  /addbalance <user_id> <amount>  - manual UTR ke baad
"""
import os
import json
import sqlite3
import logging
from datetime import datetime

import requests
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from telegram.request import HTTPXRequest

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "")
UPI_ID = os.getenv("UPI_ID", "")
SHOP_NAME = os.getenv("SHOP_NAME", "BUY SELL")
DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "shop.db"))
PRODUCTS_FILE = os.path.join(os.path.dirname(__file__), "products.json")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------- Database ----------------

def db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance REAL DEFAULT 0,
            created_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT,
            title TEXT,
            price REAL,
            account_username TEXT,
            account_password TEXT,
            extra TEXT DEFAULT '',
            is_sold INTEGER DEFAULT 0,
            sold_to INTEGER,
            sold_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product_id INTEGER,
            price REAL,
            account_username TEXT,
            created_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            razorpay_link_id TEXT,
            razorpay_url TEXT,
            status TEXT DEFAULT 'created',
            created_at TEXT
        )
    """)
    conn.commit()
    # Seed sample stock from products.json only if table empty
    count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0 and os.path.exists(PRODUCTS_FILE):
        try:
            with open(PRODUCTS_FILE, encoding="utf-8") as f:
                items = json.load(f)
            for it in items:
                conn.execute(
                    "INSERT INTO products (category, title, price, account_username, account_password, extra) VALUES (?,?,?,?,?,?)",
                    (it.get("category"), it.get("title"), it.get("price", 100),
                     it.get("username", ""), it.get("password", ""),
                     it.get("extra", "")),
                )
            conn.commit()
            logger.info("Seeded %d products from products.json", len(items))
        except Exception as e:
            logger.error("Seed failed: %s", e)
    conn.close()

def get_or_create_user(update: Update):
    u = update.effective_user
    conn = db()
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (u.id,)).fetchone()
    if not row:
        conn.execute(
            "INSERT INTO users (user_id, username, first_name, balance, created_at) VALUES (?,?,?,?,?)",
            (u.id, u.username or "", u.first_name or "", 0, datetime.now().isoformat()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (u.id,)).fetchone()
    else:
        conn.execute(
            "UPDATE users SET username=?, first_name=? WHERE user_id=?",
            (u.username or "", u.first_name or "", u.id),
        )
        conn.commit()
    conn.close()
    return row

def get_balance(user_id: int) -> float:
    conn = db()
    row = conn.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return float(row["balance"]) if row else 0.0

def add_balance_to_user(user_id: int, amount: float):
    conn = db()
    conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
    conn.commit()
    conn.close()

# ---------------- Keyboards ----------------

FOOTER = "\n\n━━━━━━━━━━━━━━━\n🏪 BUY SELL • Instant Delivery • Secure Payment via Razorpay\n🆘 Support ke liye neeche Support dabayein"

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📘 Facebook Accounts", callback_data="cat_facebook"),
         InlineKeyboardButton("📸 Instagram Accounts", callback_data="cat_instagram")],
        [InlineKeyboardButton("💰 My Balance", callback_data="balance"),
         InlineKeyboardButton("➕ Add Balance", callback_data="add_balance")],
        [InlineKeyboardButton("🛍️ My Orders", callback_data="purchases"),
         InlineKeyboardButton("🆘 Support", callback_data="support")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help"),
         InlineKeyboardButton("📜 Rules & Refund", callback_data="terms")],
    ])

def back_menu():
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")]])

WELCOME_TEXT = """👋 Welcome to BUY SELL, {name}!

India ka trusted account shop — 100% instant delivery, secure payment.

✨ Kya milega yahan?
📘 Facebook Accounts — Verified, ready to use
📸 Instagram Accounts — Fresh & active accounts
⚡ Instant Delivery — Buy karte hi details milengi
🔒 Secure Payment — Razorpay se safe payment
💬 24x7 Support — Koi problem ho to hum hain

🛒 Kaise khareedein?
1️⃣ Add Balance se Razorpay se balance add karein
2️⃣ Facebook ya Instagram Accounts chunein
3️⃣ Buy dabayein — account details turant mil jayengi

👤 Aapki ID: `{user_id}`"""

# ---------------- Razorpay ----------------

def razorpay_configured() -> bool:
    return bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)

def create_razorpay_link(user_id: int, amount: float):
    """Returns (link_id, short_url) or (None, error). Amount in rupees."""
    url = "https://api.razorpay.com/v1/payment_links"
    payload = {
        "amount": int(amount * 100),  # paise
        "currency": "INR",
        "accept_partial": False,
        "description": f"{SHOP_NAME} - Add Balance Rs.{amount:.0f} (User {user_id})",
        "notify": {"sms": False, "email": False},
        "reminder_enable": True,
    }
    r = requests.post(url, json=payload,
                      auth=HTTPBasicAuth(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
                      timeout=30)
    if r.status_code not in (200, 201):
        logger.error("Razorpay link failed %s %s", r.status_code, r.text)
        return None, r.text[:300]
    data = r.json()
    return data.get("id"), data.get("short_url")

def check_razorpay_link(link_id: str):
    url = f"https://api.razorpay.com/v1/payment_links/{link_id}"
    r = requests.get(url, auth=HTTPBasicAuth(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET), timeout=30)
    if r.status_code != 200:
        return None
    return r.json()

# ---------------- Handlers ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    get_or_create_user(update)
    name = update.effective_user.first_name or "User"
    uid = update.effective_user.id
    text = WELCOME_TEXT.format(name=name, user_id=uid) + FOOTER
    if update.message:
        await update.message.reply_text(text, reply_markup=main_menu(), parse_mode="Markdown")
    elif update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=main_menu(), parse_mode="Markdown")

HELP_TEXT = """ℹ️ Help — BUY SELL

🛒 Order kaise karein?
1. Add Balance dabakar amount chunein
2. Razorpay se payment karein, balance auto add hoga
3. Facebook / Instagram Accounts me se account chunein
4. Buy dabayein — details turant milengi

💰 Balance kaise check karein?
My Balance dabayein.

🛍️ Pehle ke orders kahan dekhein?
My Orders dabayein.

🆘 Problem ho to?
Support dabakar apni User ID aur Order ID ke saath message bhejein. Hum jaldi reply karenge.

⚠️ Zaroori:
• Buy karne ke baad turant password change kar lein
• Account details kisi se share na karein"""

TERMS_TEXT = """📜 Rules & Refund Policy — BUY SELL

✅ Delivery:
• Payment / Buy karte hi account details instant milti hain.
• Details milte hi password aur email turant change kar lein.

⚠️ Rules:
• Ek account ek hi buyer ko milta hai, dobara nahi becha jata.
• Account details share karne par support nahi milega.
• Galat use (spam / fraud) ke liye hum zimmedar nahi hain.

💸 Refund:
• Agar account login hi na ho to 30 minute ke andar Support par screenshot ke saath batayein — check karke replacement ya refund diya jayega.
• Password change karne ke baad ya 30 minute ke baad refund nahi milega.

Facebook / Instagram accounts unki policy ke under band bhi ho sakte hain — ye risk buyer ka hoga, isliye khareedne se pehle samajh lein."""

async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(HELP_TEXT + FOOTER, reply_markup=back_menu())

async def show_terms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(TERMS_TEXT + FOOTER, reply_markup=back_menu())

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    get_or_create_user(update)
    await update.message.reply_text(HELP_TEXT + FOOTER, reply_markup=main_menu())

async def show_category(update: Update, context: ContextTypes.DEFAULT_TYPE, category: str):
    q = update.callback_query
    await q.answer()
    conn = db()
    rows = conn.execute(
        "SELECT * FROM products WHERE category=? AND is_sold=0 ORDER BY price, id",
        (category,),
    ).fetchall()
    conn.close()
    label = "Facebook" if category == "facebook" else "Instagram"
    if not rows:
        await q.edit_message_text(
            f"😔 {label} Accounts — Stock Out\n\nAbhi stock khatm hai. Stock aate hi yahan dikh jayega.\nSupport par poochh sakte hain kab aayega." + FOOTER,
            reply_markup=back_menu(),
        )
        return
    text = f"📋 {label} Accounts — Available: {len(rows)}\n⚡ Instant Delivery • 🔒 Secure\n\n"
    buttons = []
    for row in rows:
        text += f"✅ {row['title']} — ₹{row['price']:.0f}\n"
        buttons.append([InlineKeyboardButton(
            f"🛒 {row['title']} — ₹{row['price']:.0f}",
            callback_data=f"product_{row['id']}",
        )])
    buttons.append([InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")])
    await q.edit_message_text(text + FOOTER, reply_markup=InlineKeyboardMarkup(buttons))

async def show_product(update: Update, context: ContextTypes.DEFAULT_TYPE, product_id: int):
    q = update.callback_query
    await q.answer()
    conn = db()
    row = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    conn.close()
    if not row or row["is_sold"]:
        await q.edit_message_text("Ye account abhi sold ho gaya hai.", reply_markup=back_menu())
        return
    balance = get_balance(q.from_user.id)
    text = (
        f"🛒 {row['title']}\n\n"
        f"📂 Category: {row['category'].title()}\n"
        f"💰 Price: ₹{row['price']:.0f}\n"
        f"👛 Aapka Balance: ₹{balance:.0f}\n"
        f"⚡ Delivery: Instant\n\n"
        "Buy karte hi balance se payment hoga aur account ki login details turant mil jayengi."
        + FOOTER
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"✅ Buy Now — ₹{row['price']:.0f}", callback_data=f"buy_{row['id']}")],
        [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
    ])
    await q.edit_message_text(text, reply_markup=kb)

async def buy_product(update: Update, context: ContextTypes.DEFAULT_TYPE, product_id: int):
    q = update.callback_query
    await q.answer()
    user_id = q.from_user.id
    conn = db()
    row = conn.execute("SELECT * FROM products WHERE id=? AND is_sold=0", (product_id,)).fetchone()
    if not row:
        conn.close()
        await q.edit_message_text("Ye account sold ho gaya hai.", reply_markup=back_menu())
        return
    balance = get_balance(user_id)
    price = float(row["price"])
    if balance < price:
        conn.close()
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Balance", callback_data="add_balance")],
            [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
        ])
        await q.edit_message_text(
            f"❌ Insufficient Balance\n\n💰 Price: ₹{price:.0f}\n👛 Aapka Balance: ₹{balance:.0f}\n💳 Kami: ₹{price - balance:.0f}\n\nPehle Add Balance se balance add karein, phir Buy karein." + FOOTER,
            reply_markup=kb,
        )
        return
    # Deduct + mark sold + record purchase in one go
    conn.execute("UPDATE users SET balance = balance - ? WHERE user_id=?", (price, user_id))
    conn.execute(
        "UPDATE products SET is_sold=1, sold_to=?, sold_at=? WHERE id=?",
        (user_id, datetime.now().isoformat(), product_id),
    )
    cur = conn.execute(
        "INSERT INTO purchases (user_id, product_id, price, account_username, created_at) VALUES (?,?,?,?,?)",
        (user_id, product_id, price, row["account_username"], datetime.now().isoformat()),
    )
    order_id = cur.lastrowid
    conn.commit()
    conn.close()
    now = datetime.now().strftime("%d-%m-%Y %I:%M %p")
    text = (
        "🎉 Order Successful — Thank You!\n\n"
        f"🧾 Order ID: `BS{order_id:06d}`\n"
        f"🛒 Product: {row['title']}\n"
        f"💰 Paid: ₹{price:.0f}\n"
        f"🕒 Date: {now}\n\n"
        "🔐 Aapka Account:\n"
        f"👤 Username: `{row['account_username']}`\n"
        f"🔑 Password: `{row['account_password']}`\n"
    )
    if row["extra"]:
        text += f"📝 Note: {row['extra']}\n"
    text += (
        "\n⚠️ Turant login karke password aur email change kar lein.\n"
        "Details kisi se share na karein. Koi problem ho to Order ID ke saath Support par batayein."
        + FOOTER
    )
    await q.edit_message_text(text, reply_markup=back_menu(), parse_mode="Markdown")

async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    balance = get_balance(q.from_user.id)
    conn = db()
    total_spent = conn.execute("SELECT COALESCE(SUM(price),0) FROM purchases WHERE user_id=?", (q.from_user.id,)).fetchone()[0]
    orders = conn.execute("SELECT COUNT(*) FROM purchases WHERE user_id=?", (q.from_user.id,)).fetchone()[0]
    conn.close()
    await q.edit_message_text(
        f"💰 My Wallet\n\n👛 Available Balance: ₹{balance:.0f}\n🛍️ Total Orders: {orders}\n💸 Total Spent: ₹{float(total_spent):.0f}\n\nBalance kam hai to Add Balance se Razorpay se turant add karein." + FOOTER,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Balance", callback_data="add_balance")],
            [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
        ]),
    )

async def show_add_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not razorpay_configured():
        msg = "⚠️ Payment System — Temporarily Unavailable\n\nAdd Balance abhi setup me hai. Kripya thodi der baad try karein ya Support par sampark karein."
        if UPI_ID:
            msg += f"\n\nYa UPI par pay karke UTR bhejein: {UPI_ID}"
        await q.edit_message_text(msg + FOOTER, reply_markup=back_menu())
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("₹100", callback_data="pay_100"),
         InlineKeyboardButton("₹200", callback_data="pay_200")],
        [InlineKeyboardButton("₹500", callback_data="pay_500"),
         InlineKeyboardButton("₹1000", callback_data="pay_1000")],
        [InlineKeyboardButton("✏️ Custom Amount", callback_data="pay_custom")],
        [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
    ])
    await q.edit_message_text(
        "➕ Add Balance — Secure Payment\n\n"
        "1️⃣ Amount chunein\n"
        "2️⃣ Razorpay se safe payment karein (UPI / Card / NetBanking)\n"
        "3️⃣ Payment karte hi balance auto add ho jayega\n\n"
        "💡 Minimum: ₹10  •  Balance kabhi expire nahi hota" + FOOTER,
        reply_markup=kb,
    )

async def create_payment(update: Update, context: ContextTypes.DEFAULT_TYPE, amount: float):
    q = update.callback_query
    await q.answer("Payment link bana raha hoon...")
    user_id = q.from_user.id
    link_id, short_url = create_razorpay_link(user_id, amount)
    if not link_id:
        await q.edit_message_text(
            "❌ Payment link nahi bana. Thodi der baad try karein ya Support se sampark karein.",
            reply_markup=back_menu(),
        )
        return
    conn = db()
    cur = conn.execute(
        "INSERT INTO payments (user_id, amount, razorpay_link_id, razorpay_url, status, created_at) VALUES (?,?,?,?,?,?)",
        (user_id, amount, link_id, short_url, "created", datetime.now().isoformat()),
    )
    payment_db_id = cur.lastrowid
    conn.commit()
    conn.close()
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💳 Pay Now - Razorpay", url=short_url)],
        [InlineKeyboardButton("✅ Maine Pay Kar Diya - Check Karo", callback_data=f"checkpay_{payment_db_id}")],
        [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
    ])
    await q.edit_message_text(
        f"💳 Amount: ₹{amount:.0f}\n\n"
        "Upar Pay Now dabakar Razorpay se payment karein.\n"
        "Payment ke baad 'Maine Pay Kar Diya' dabayein, balance auto add ho jayega.",
        reply_markup=kb,
    )

async def check_payment(update: Update, context: ContextTypes.DEFAULT_TYPE, payment_db_id: int):
    q = update.callback_query
    await q.answer("Payment check kar raha hoon...")
    conn = db()
    row = conn.execute("SELECT * FROM payments WHERE id=?", (payment_db_id,)).fetchone()
    if not row:
        conn.close()
        await q.edit_message_text("Payment record nahi mila.", reply_markup=back_menu())
        return
    if row["status"] == "paid":
        conn.close()
        await q.edit_message_text(
            f"✅ Ye payment pehle hi add ho chuka hai. Balance: ₹{get_balance(q.from_user.id):.0f}",
            reply_markup=back_menu(),
        )
        return
    data = check_razorpay_link(row["razorpay_link_id"])
    conn.close()
    if data and data.get("status") == "paid":
        add_balance_to_user(row["user_id"], float(row["amount"]))
        conn = db()
        conn.execute("UPDATE payments SET status='paid' WHERE id=?", (payment_db_id,))
        conn.commit()
        conn.close()
        await q.edit_message_text(
            f"🎉 Payment mil gaya! ₹{float(row['amount']):.0f} balance add ho gaya.\n"
            f"Aapka Balance: ₹{get_balance(q.from_user.id):.0f}",
            reply_markup=main_menu(),
        )
    else:
        status = data.get("status") if data else "unknown"
        await q.edit_message_text(
            f"⏳ Payment abhi confirm nahi hua (status: {status}).\n"
            "Agar aapne pay kar diya hai to 1-2 minute rukkar dobara Check dabayein.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Dobara Check Karo", callback_data=f"checkpay_{payment_db_id}")],
                [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
            ]),
        )

async def show_purchases(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    conn = db()
    rows = conn.execute(
        "SELECT p.*, pr.title FROM purchases p LEFT JOIN products pr ON pr.id=p.product_id WHERE p.user_id=? ORDER BY p.id DESC LIMIT 10",
        (q.from_user.id,),
    ).fetchall()
    conn.close()
    if not rows:
        await q.edit_message_text("🛍️ My Orders\n\nAapne abhi tak koi order nahi kiya.\nPehle Add Balance karein, phir account khareedein." + FOOTER, reply_markup=back_menu())
        return
    text = "🛍️ My Orders — Recent 10\n\n"
    for r in rows:
        text += f"🧾 `BS{r['id']:06d}` • {r['title'] or 'Account'} — ₹{float(r['price']):.0f} • {r['created_at'][:10]} • ✅ Delivered\n"
    await q.edit_message_text(text + FOOTER, reply_markup=back_menu(), parse_mode="Markdown")

async def show_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    msg = "🆘 Support — BUY SELL\n\nHum aapki help ke liye hain. Reply time: jaldi se jaldi.\n\n✉️ Message bhejte time ye zaroor likhein:\n• Aapki User ID\n• Order ID (jaise BS000001)\n• Problem ka screenshot\n\nIsse help jaldi milegi."
    if SUPPORT_USERNAME:
        msg += f"\n\n💬 Support: {SUPPORT_USERNAME}"
    msg += "\n\n⚠️ Account details kisi aur se share na karein."
    await q.edit_message_text(msg + FOOTER, reply_markup=back_menu())

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    get_or_create_user(update)
    if data == "menu":
        await start(update, context)
    elif data == "cat_facebook":
        await show_category(update, context, "facebook")
    elif data == "cat_instagram":
        await show_category(update, context, "instagram")
    elif data.startswith("product_"):
        await show_product(update, context, int(data.split("_", 1)[1]))
    elif data.startswith("buy_"):
        await buy_product(update, context, int(data.split("_", 1)[1]))
    elif data == "balance":
        await show_balance(update, context)
    elif data == "add_balance":
        await show_add_balance(update, context)
    elif data.startswith("pay_") and data != "pay_custom":
        await create_payment(update, context, float(data.split("_", 1)[1]))
    elif data == "pay_custom":
        context.user_data["awaiting_amount"] = True
        await q.answer()
        await q.edit_message_text("Kitna amount add karna hai? Sirf number bhejein, jaise: 150", reply_markup=back_menu())
    elif data.startswith("checkpay_"):
        await check_payment(update, context, int(data.split("_", 1)[1]))
    elif data == "purchases":
        await show_purchases(update, context)
    elif data == "support":
        await show_support(update, context)
    elif data == "help":
        await show_help(update, context)
    elif data == "terms":
        await show_terms(update, context)

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    get_or_create_user(update)
    text = update.message.text.strip()
    # Custom amount for Add Balance
    if context.user_data.get("awaiting_amount"):
        context.user_data["awaiting_amount"] = False
        try:
            amount = float(text)
            if amount < 10 or amount > 100000:
                await update.message.reply_text("Amount ₹10 se ₹1,00,000 ke beech hona chahiye.", reply_markup=main_menu())
                return
        except ValueError:
            await update.message.reply_text("Sirf number bhejein, jaise: 150", reply_markup=main_menu())
            return
        # Reuse payment creation via a fake callback flow - create directly
        if not razorpay_configured():
            await update.message.reply_text("Razorpay abhi set nahi hai. Admin se sampark karein.", reply_markup=main_menu())
            return
        link_id, short_url = create_razorpay_link(update.effective_user.id, amount)
        if not link_id:
            await update.message.reply_text("Payment link nahi bana. Baad me try karein.", reply_markup=main_menu())
            return
        conn = db()
        cur = conn.execute(
            "INSERT INTO payments (user_id, amount, razorpay_link_id, razorpay_url, status, created_at) VALUES (?,?,?,?,?,?)",
            (update.effective_user.id, amount, link_id, short_url, "created", datetime.now().isoformat()),
        )
        pid = cur.lastrowid
        conn.commit()
        conn.close()
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("💳 Pay Now - Razorpay", url=short_url)],
            [InlineKeyboardButton("✅ Maine Pay Kar Diya - Check Karo", callback_data=f"checkpay_{pid}")],
            [InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu")],
        ])
        await update.message.reply_text(
            f"💳 Amount: ₹{amount:.0f}\nPay Now dabakar payment karein, phir Check dabayein.",
            reply_markup=kb,
        )
        return
    await update.message.reply_text("Menu ke liye /start dabayein.", reply_markup=main_menu())

# ---------------- Admin ----------------

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Aap admin nahi hain.")
        return
    conn = db()
    users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    stock = conn.execute("SELECT COUNT(*) FROM products WHERE is_sold=0").fetchone()[0]
    sold = conn.execute("SELECT COUNT(*) FROM products WHERE is_sold=1").fetchone()[0]
    revenue = conn.execute("SELECT COALESCE(SUM(price),0) FROM purchases").fetchone()[0]
    conn.close()
    await update.message.reply_text(
        f"📊 BUY SELL — Admin Dashboard\n\n"
        f"👥 Total Users: {users}\n"
        f"📦 Stock Available: {stock}\n"
        f"✅ Sold: {sold}\n"
        f"💰 Total Sale: ₹{revenue:.0f}\n\n"
        "🛠️ Commands:\n"
        "/addstock facebook 100 username password\n"
        "/addstock instagram 100 username password\n"
        "/addbalance <user_id> <amount>",
        reply_markup=main_menu(),
    )

async def addstock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Aap admin nahi hain.")
        return
    # /addstock facebook 100 username password
    parts = (update.message.text or "").split()
    if len(parts) < 5:
        await update.message.reply_text("Use: /addstock facebook 100 username password")
        return
    _, category, price, username, password = parts[:5]
    extra = " ".join(parts[5:]) if len(parts) > 5 else ""
    if category not in ("facebook", "instagram"):
        await update.message.reply_text("Category facebook ya instagram honi chahiye.")
        return
    try:
        price_f = float(price)
    except ValueError:
        await update.message.reply_text("Price number me likhein.")
        return
    conn = db()
    conn.execute(
        "INSERT INTO products (category, title, price, account_username, account_password, extra) VALUES (?,?,?,?,?,?)",
        (category, f"{category.title()} Account", price_f, username, password, extra),
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Stock add ho gaya: {category} - ₹{price_f:.0f} - {username}")

async def addbalance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Aap admin nahi hain.")
        return
    parts = (update.message.text or "").split()
    if len(parts) != 3:
        await update.message.reply_text("Use: /addbalance <user_id> <amount>")
        return
    try:
        add_balance_to_user(int(parts[1]), float(parts[2]))
    except ValueError:
        await update.message.reply_text("user_id aur amount number me likhein.")
        return
    await update.message.reply_text(f"✅ ₹{parts[2]} balance add kar diya user {parts[1]} ko.")

# ---------------- Main ----------------

def main():
    init_db()
    if not BOT_TOKEN:
        print("ERROR: TELEGRAM_BOT_TOKEN .env me set karein. README.md dekhein.")
        return
    if not razorpay_configured():
        print("WARNING: RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET set nahi hain - Add Balance kaam nahi karega.")
    # Slow proxy / network ke liye timeout badhaya gaya hai
    request = HTTPXRequest(connect_timeout=30.0, read_timeout=60.0, write_timeout=30.0, pool_timeout=30.0)
    app = Application.builder().token(BOT_TOKEN).request(request).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("addstock", addstock_cmd))
    app.add_handler(CommandHandler("addbalance", addbalance_cmd))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    print(f"Bot chal raha hai: {SHOP_NAME} - /start se test karein")
    app.run_polling()

if __name__ == "__main__":
    main()
