import sqlite3
import json
import os
import random
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

# ==================== CONFIGURATION ====================

BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"  # Replace with your bot token
ADMIN_ID = 8170952537  # Replace with your Telegram user ID
QR_IMAGE_URL = "https://your-qr-image-url.com/qr.jpg"  # Replace with your QR code URL

# Database file
DB_PATH = "premium_bot.db"

# Screenshots directory
SCREENSHOTS_DIR = "payment_proofs"
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

# Conversation states
(WAITING_SCREENSHOT, WAITING_UTR, WAITING_KEY_SEND, WAITING_BROADCAST,
 WAITING_COUPON_CODE, WAITING_BAN_ID, WAITING_UNBAN_ID, WAITING_ADD_KEY,
 WAITING_BULK_KEYS, WAITING_PRODUCT_ID) = range(10)

# Plan details
PLANS = {
    "1": {"days": 1, "price": 100, "name": "1 Day"},
    "3": {"days": 3, "price": 250, "name": "3 Days"},
    "7": {"days": 7, "price": 450, "name": "7 Days"},
    "15": {"days": 15, "price": 600, "name": "15 Days"},
    "30": {"days": 30, "price": 900, "name": "30 Days"},
    "lifetime": {"days": 3650, "price": 1200, "name": "Lifetime"}
}

# ==================== DATABASE SETUP ====================

class Database:
    def __init__(self):
        self.conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.create_tables()
    
    def create_tables(self):
        # Users table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance INTEGER DEFAULT 0,
            join_date TEXT,
            is_banned INTEGER DEFAULT 0,
            total_spent INTEGER DEFAULT 0,
            referral_code TEXT UNIQUE,
            referred_by INTEGER
        )''')
        
        # Plans table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY,
            name TEXT,
            days INTEGER,
            price INTEGER,
            is_active INTEGER DEFAULT 1
        )''')
        
        # Insert default plans
        for plan_id, plan in PLANS.items():
            self.cursor.execute('INSERT OR IGNORE INTO plans (id, name, days, price) VALUES (?, ?, ?, ?)',
                               (plan_id, plan['name'], plan['days'], plan['price']))
        
        # Keys table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_value TEXT UNIQUE,
            plan_id TEXT,
            status TEXT DEFAULT 'available',
            sold_to INTEGER,
            sold_date TEXT,
            expiry_date TEXT,
            FOREIGN KEY (plan_id) REFERENCES plans(id)
        )''')
        
        # Orders table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT UNIQUE,
            user_id INTEGER,
            plan_id TEXT,
            amount INTEGER,
            status TEXT DEFAULT 'pending',
            payment_type TEXT,
            proof_path TEXT,
            created_at TEXT,
            approved_at TEXT,
            key_sent TEXT
        )''')
        
        # Coupons table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS coupons (
            code TEXT PRIMARY KEY,
            discount_type TEXT,
            discount_value INTEGER,
            expiry_date TEXT,
            usage_limit INTEGER,
            used_count INTEGER DEFAULT 0
        )''')
        
        # Referrals table
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER,
            referred_id INTEGER,
            reward_given INTEGER DEFAULT 0,
            date TEXT
        )''')
        
        self.conn.commit()
    
    def execute(self, query, params=()):
        self.cursor.execute(query, params)
        self.conn.commit()
        return self.cursor
    
    def fetch_one(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchone()
    
    def fetch_all(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchall()

db = Database()

# ==================== HELPER FUNCTIONS ====================

def generate_order_id():
    return f"ORD{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(100, 999)}"

def generate_referral_code(user_id):
    return f"REF{user_id}{datetime.now().strftime('%m%d')}"

def format_date(date_str):
    if not date_str:
        return "N/A"
    return datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S.%f').strftime('%d %b %Y')

def calculate_expiry(days):
    return datetime.now() + timedelta(days=days)

def is_admin(user_id):
    return user_id == ADMIN_ID

# ==================== USER HANDLERS ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Premium welcome message with stylish UI"""
    user = update.effective_user
    
    # Check if user exists
    existing = db.fetch_one("SELECT * FROM users WHERE user_id = ?", (user.id,))
    
    if not existing:
        # Generate referral code
        ref_code = generate_referral_code(user.id)
        
        # Check for referral
        referred_by = None
        if context.args and context.args[0].startswith('ref_'):
            try:
                referred_by = int(context.args[0].split('_')[1])
                if referred_by != user.id:
                    # Add referral reward
                    db.execute("UPDATE users SET balance = balance + 50 WHERE user_id = ?", (referred_by,))
                    db.execute("INSERT INTO referrals (referrer_id, referred_id, date) VALUES (?, ?, ?)",
                              (referred_by, user.id, str(datetime.now())))
            except:
                pass
        
        # Register user
        db.execute('''INSERT INTO users (user_id, username, first_name, join_date, referral_code, referred_by)
                     VALUES (?, ?, ?, ?, ?, ?)''',
                   (user.id, user.username, user.first_name, str(datetime.now()), ref_code, referred_by))
    
    if existing and existing[5]:  # is_banned
        await update.message.reply_text("🚫 **You are banned from using this bot.**\nContact admin for support.", parse_mode='Markdown')
        return
    
    # Premium welcome message
    welcome_msg = f"""
🌟 **WELCOME TO PREMIUM KEYS STORE** 🌟

━━━━━━━━━━━━━━━━━━━━
✨ **Hello {user.first_name}!** ✨

💎 **Your Trusted Source for Premium Keys**
✅ Instant Delivery • 24/7 Support • Best Prices

━━━━━━━━━━━━━━━━━━━━

⚡ **Why Choose Us?**
• 🔥 100% Working Keys
• 🚀 Instant Auto Delivery
• 💰 Best Price Guarantee
• 🎁 Referral Rewards
• 🛡️ Secure Payments

━━━━━━━━━━━━━━━━━━━━

💡 **Getting Started:** Click any button below!
"""
    
    keyboard = [
        [InlineKeyboardButton("🛒 BUY KEY", callback_data="buy_key")],
        [InlineKeyboardButton("📦 MY ORDERS", callback_data="my_orders"),
         InlineKeyboardButton("⏳ ACTIVE PLAN", callback_data="active_plan")],
        [InlineKeyboardButton("🎫 REDEEM COUPON", callback_data="redeem_coupon"),
         InlineKeyboardButton("🤝 REFERRAL", callback_data="referral")],
        [InlineKeyboardButton("🆘 HELP", callback_data="help"),
         InlineKeyboardButton("📞 CONTACT ADMIN", callback_data="contact_admin")]
    ]
    
    await update.message.reply_text(welcome_msg, parse_mode='Markdown',
                                    reply_markup=InlineKeyboardMarkup(keyboard))

async def buy_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show available plans"""
    query = update.callback_query
    await query.answer()
    
    plans = db.fetch_all("SELECT id, name, days, price FROM plans WHERE is_active = 1")
    
    keyboard = []
    for plan in plans:
        plan_id, name, days, price = plan
        keyboard.append([InlineKeyboardButton(f"📦 {name} — ₹{price}", callback_data=f"select_plan_{plan_id}")])
    
    keyboard.append([InlineKeyboardButton("🔙 BACK", callback_data="main_menu")])
    
    msg = """
💎 **SELECT YOUR PLAN**

━━━━━━━━━━━━━━━━━━━━

🎯 **Choose the perfect plan for you:**

✅ 100% Working Keys
✅ Instant Delivery
✅ 24/7 Support
✅ Money-back Guarantee

━━━━━━━━━━━━━━━━━━━━

💳 **Payment Methods:**
• UPI / Bank Transfer
• Crypto (USDT)

👇 **Click on any plan below to proceed:**
"""
    
    await query.edit_message_text(msg, parse_mode='Markdown',
                                  reply_markup=InlineKeyboardMarkup(keyboard))

async def select_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show plan details and payment instructions"""
    query = update.callback_query
    await query.answer()
    
    plan_id = query.data.split('_')[2]
    plan = db.fetch_one("SELECT name, days, price FROM plans WHERE id = ?", (plan_id,))
    
    if not plan:
        await query.edit_message_text("❌ Plan not found!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 BACK", callback_data="buy_key")]]))
        return
    
    name, days, price = plan
    context.user_data['selected_plan'] = plan_id
    context.user_data['selected_price'] = price
    
    msg = f"""
💎 **PLAN DETAILS**

━━━━━━━━━━━━━━━━━━━━

📦 **Plan:** {name}
⏰ **Validity:** {days} days
💰 **Price:** ₹{price}

━━━━━━━━━━━━━━━━━━━━

💳 **PAYMENT INSTRUCTIONS**

1️⃣ **Send Payment to:**
`premium@upi` (UPI ID)

2️⃣ **Amount:** ₹{price}

3️⃣ **QR Code:** (Scan to pay)
"""

    keyboard = [
        [InlineKeyboardButton("📸 SHOW QR CODE", callback_data="show_qr")],
        [InlineKeyboardButton("✅ I HAVE PAID", callback_data="payment_done")],
        [InlineKeyboardButton("🔙 BACK", callback_data="buy_key")]
    ]
    
    await query.edit_message_text(msg, parse_mode='Markdown',
                                  reply_markup=InlineKeyboardMarkup(keyboard))

async def show_qr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show QR code for payment"""
    query = update.callback_query
    await query.answer()
    
    price = context.user_data.get('selected_price', 0)
    
    await context.bot.send_photo(
        chat_id=query.message.chat_id,
        photo=QR_IMAGE_URL,
        caption=f"💳 **SCAN TO PAY**\n\n💰 Amount: ₹{price}\n📱 UPI ID: `premium@upi`\n\nAfter payment, click 'I HAVE PAID' button.",
        parse_mode='Markdown'
    )

async def payment_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ask for payment proof"""
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [InlineKeyboardButton("📸 Send Screenshot", callback_data="send_screenshot")],
        [InlineKeyboardButton("📝 Send UTR Number", callback_data="send_utr")],
        [InlineKeyboardButton("🔙 BACK", callback_data="buy_key")]
    ]
    
    await query.edit_message_text(
        "💳 **PAYMENT CONFIRMATION**\n\n"
        "How would you like to send payment proof?\n\n"
        "✅ **Screenshot:** Take a screenshot of payment\n"
        "✅ **UTR Number:** Share transaction reference\n\n"
        "Click below to proceed:",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def send_screenshot_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Prompt for screenshot"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "📸 **SEND PAYMENT SCREENSHOT**\n\n"
        "Please send a clear screenshot of your payment.\n\n"
        "⚠️ Make sure the screenshot shows:\n"
        "• Transaction ID\n"
        "• Amount paid\n"
        "• Payment status\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_SCREENSHOT

async def send_utr_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Prompt for UTR number"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "📝 **SEND UTR NUMBER**\n\n"
        "Please send your UTR (Transaction Reference) Number.\n\n"
        "Example: `HDFC123456789`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_UTR

async def handle_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save screenshot and create order"""
    user = update.effective_user
    photo = update.message.photo[-1]
    file = await photo.get_file()
    
    order_id = generate_order_id()
    file_path = f"{SCREENSHOTS_DIR}/{order_id}.jpg"
    await file.download_to_drive(file_path)
    
    # Create order
    db.execute('''INSERT INTO orders (order_id, user_id, plan_id, amount, payment_type, proof_path, created_at)
                  VALUES (?, ?, ?, ?, ?, ?, ?)''',
               (order_id, user.id, context.user_data['selected_plan'], 
                context.user_data['selected_price'], 'screenshot', file_path, str(datetime.now())))
    
    # Notify admin
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ APPROVE", callback_data=f"approve_{order_id}"),
         InlineKeyboardButton("❌ REJECT", callback_data=f"reject_{order_id}")]
    ])
    
    await context.bot.send_photo(
        ADMIN_ID,
        photo=open(file_path, 'rb'),
        caption=f"💸 **NEW PAYMENT RECEIVED**\n\n"
                f"🆔 Order: `{order_id}`\n"
                f"👤 User: {user.first_name}\n"
                f"🆔 User ID: `{user.id}`\n"
                f"📦 Plan: {context.user_data['selected_plan']}\n"
                f"💰 Amount: ₹{context.user_data['selected_price']}\n"
                f"📸 Proof: Screenshot",
        parse_mode='Markdown',
        reply_markup=keyboard
    )
    
    await update.message.reply_text(
        f"✅ **PAYMENT PROOF RECEIVED!**\n\n"
        f"🆔 Order ID: `{order_id}`\n\n"
        f"⏳ Waiting for admin approval.\n"
        f"You will receive your key within 5 minutes.\n\n"
        f"📌 Use /start to check order status.",
        parse_mode='Markdown'
    )
    
    context.user_data.clear()
    return ConversationHandler.END

async def handle_utr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save UTR and create order"""
    user = update.effective_user
    utr = update.message.text.strip()
    
    order_id = generate_order_id()
    
    # Create order
    db.execute('''INSERT INTO orders (order_id, user_id, plan_id, amount, payment_type, proof_path, created_at)
                  VALUES (?, ?, ?, ?, ?, ?, ?)''',
               (order_id, user.id, context.user_data['selected_plan'], 
                context.user_data['selected_price'], 'utr', utr, str(datetime.now())))
    
    # Notify admin
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ APPROVE", callback_data=f"approve_{order_id}"),
         InlineKeyboardButton("❌ REJECT", callback_data=f"reject_{order_id}")]
    ])
    
    await context.bot.send_message(
        ADMIN_ID,
        f"💸 **NEW PAYMENT RECEIVED**\n\n"
        f"🆔 Order: `{order_id}`\n"
        f"👤 User: {user.first_name}\n"
        f"🆔 User ID: `{user.id}`\n"
        f"📦 Plan: {context.user_data['selected_plan']}\n"
        f"💰 Amount: ₹{context.user_data['selected_price']}\n"
        f"📝 UTR: `{utr}`",
        parse_mode='Markdown',
        reply_markup=keyboard
    )
    
    await update.message.reply_text(
        f"✅ **PAYMENT PROOF RECEIVED!**\n\n"
        f"🆔 Order ID: `{order_id}`\n\n"
        f"⏳ Waiting for admin approval.\n"
        f"You will receive your key within 5 minutes.\n\n"
        f"📌 Use /start to check order status.",
        parse_mode='Markdown'
    )
    
    context.user_data.clear()
    return ConversationHandler.END

async def my_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's order history"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    orders = db.fetch_all('''SELECT order_id, plan_id, amount, status, created_at 
                             FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 10''', (user_id,))
    
    if not orders:
        await query.edit_message_text(
            "📦 **NO ORDERS FOUND**\n\nYou haven't placed any orders yet.\n\nClick BUY KEY to get started!",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 BUY KEY", callback_data="buy_key"),
                                                InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]])
        )
        return
    
    msg = "📦 **YOUR ORDERS**\n\n━━━━━━━━━━━━━━━━━━━━\n\n"
    for order in orders:
        order_id, plan_id, amount, status, created_at = order
        status_emoji = "✅" if status == "completed" else "⏳" if status == "pending" else "❌"
        status_text = "COMPLETED" if status == "completed" else "PENDING" if status == "pending" else "REJECTED"
        
        msg += f"🆔 `{order_id}`\n"
        msg += f"📦 Plan: {plan_id}\n"
        msg += f"💰 Amount: ₹{amount}\n"
        msg += f"{status_emoji} Status: {status_text}\n"
        msg += f"📅 Date: {format_date(created_at)}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    keyboard = [[InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]]
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def active_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's active plan and key"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    # Get active key (not expired)
    keys = db.fetch_all('''SELECT k.key_value, p.name, p.days, k.sold_date 
                           FROM keys k 
                           JOIN plans p ON k.plan_id = p.id 
                           WHERE k.sold_to = ? AND k.status = 'sold'
                           ORDER BY k.sold_date DESC LIMIT 1''', (user_id,))
    
    if not keys:
        await query.edit_message_text(
            "⏳ **NO ACTIVE PLAN**\n\nYou don't have any active subscription.\n\nClick BUY KEY to purchase a plan!",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 BUY KEY", callback_data="buy_key"),
                                                InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]])
        )
        return
    
    key_value, plan_name, days, sold_date = keys[0]
    purchase_date = datetime.strptime(sold_date, '%Y-%m-%d %H:%M:%S.%f')
    expiry_date = purchase_date + timedelta(days=days)
    days_left = (expiry_date - datetime.now()).days
    
    if days_left < 0:
        await query.edit_message_text(
            "⏰ **PLAN EXPIRED**\n\nYour plan has expired. Please purchase a new plan!",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 BUY KEY", callback_data="buy_key"),
                                                InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]])
        )
        return
    
    msg = f"""
✨ **ACTIVE PLAN** ✨

━━━━━━━━━━━━━━━━━━━━

🔑 **Your Key:**
`{key_value}`

📦 **Plan:** {plan_name}
📅 **Purchased:** {purchase_date.strftime('%d %b %Y')}
⏰ **Expires:** {expiry_date.strftime('%d %b %Y')}
📊 **Days Left:** {days_left} days

━━━━━━━━━━━━━━━━━━━━

💡 **Need help?** Contact support below!
"""
    
    keyboard = [
        [InlineKeyboardButton("📞 CONTACT SUPPORT", callback_data="contact_admin")],
        [InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]
    ]
    
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def redeem_coupon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Coupon redemption"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "🎫 **REDEEM COUPON**\n\n"
        "Enter your coupon code to get discount!\n\n"
        "Format: `/coupon YOUR_CODE`\n\n"
        "Example: `/coupon SAVE20`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_COUPON_CODE

async def apply_coupon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Apply coupon code"""
    code = update.message.text.strip().upper()
    
    coupon = db.fetch_one('''SELECT discount_type, discount_value, expiry_date, usage_limit, used_count 
                             FROM coupons WHERE code = ?''', (code,))
    
    if not coupon:
        await update.message.reply_text("❌ Invalid coupon code!")
        return ConversationHandler.END
    
    discount_type, discount_value, expiry_date, usage_limit, used_count = coupon
    
    # Check expiry
    if datetime.now() > datetime.strptime(expiry_date, '%Y-%m-%d %H:%M:%S.%f'):
        await update.message.reply_text("❌ Coupon has expired!")
        return ConversationHandler.END
    
    # Check usage limit
    if usage_limit and used_count >= usage_limit:
        await update.message.reply_text("❌ Coupon usage limit reached!")
        return ConversationHandler.END
    
    context.user_data['coupon'] = code
    context.user_data['discount_type'] = discount_type
    context.user_data['discount_value'] = discount_value
    
    discount_text = f"{discount_value}%" if discount_type == "percentage" else f"₹{discount_value}"
    
    await update.message.reply_text(
        f"✅ **COUPON APPLIED!**\n\n"
        f"Code: `{code}`\n"
        f"Discount: {discount_text} off\n\n"
        f"Proceed to buy key to avail discount!",
        parse_mode='Markdown'
    )
    return ConversationHandler.END

async def referral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show referral info"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    user = db.fetch_one("SELECT referral_code FROM users WHERE user_id = ?", (user_id,))
    
    if not user:
        await query.edit_message_text("Error fetching referral code!")
        return
    
    referral_code = user[0]
    bot_username = context.bot.username
    referral_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    
    # Count referrals
    referrals = db.fetch_all("SELECT * FROM referrals WHERE referrer_id = ?", (user_id,))
    referral_count = len(referrals)
    
    msg = f"""
🎁 **REFERRAL PROGRAM** 🎁

━━━━━━━━━━━━━━━━━━━━

✨ **Your Referral Link:**
`{referral_link}`

👥 **Referrals:** {referral_count} users
💰 **Reward:** ₹50 per referral

━━━━━━━━━━━━━━━━━━━━

📌 **How it works:**

1️⃣ Share your link with friends
2️⃣ They sign up using your link
3️⃣ You get ₹50 in wallet
4️⃣ They get ₹25 bonus!

━━━━━━━━━━━━━━━━━━━━

💡 **Share this link and earn!**
"""
    
    keyboard = [
        [InlineKeyboardButton("🔗 SHARE LINK", callback_data="share_link")],
        [InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]
    ]
    
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def share_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Share referral link"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    bot_username = context.bot.username
    referral_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    
    await query.edit_message_text(
        f"🔗 **YOUR REFERRAL LINK**\n\n"
        f"`{referral_link}`\n\n"
        f"Share this link with friends to earn rewards!",
        parse_mode='Markdown'
    )

async def help_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Help menu"""
    query = update.callback_query
    await query.answer()
    
    msg = """
🆘 **HELP & SUPPORT** 🆘

━━━━━━━━━━━━━━━━━━━━

❓ **Frequently Asked Questions:**

**Q: How to buy a key?**
A: Click BUY KEY → Select plan → Make payment → Send proof

**Q: How long does delivery take?**
A: Within 5 minutes after payment approval

**Q: What payment methods?**
A: UPI, Bank Transfer, Crypto (USDT)

**Q: Refund policy?**
A: No refunds, but replacement for non-working keys

**Q: Key not working?**
A: Contact admin with proof of purchase

━━━━━━━━━━━━━━━━━━━━

📞 **Contact Admin:** @PremiumSupportBot

💡 **Support Hours:** 24/7
"""
    
    keyboard = [[InlineKeyboardButton("🔙 BACK", callback_data="main_menu")]]
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def contact_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Contact admin"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "📞 **CONTACT ADMIN**\n\n"
        "For any issues or queries, contact admin directly:\n\n"
        "👤 **Admin:** @PremiumAdmin\n"
        "📧 **Email:** support@premiumkeys.com\n\n"
        "Or use /support command to send message!",
        parse_mode='Markdown'
    )

async def support_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Forward support message to admin"""
    user = update.effective_user
    message = update.message.text.replace('/support', '').strip()
    
    if not message:
        await update.message.reply_text(
            "📝 **SEND SUPPORT MESSAGE**\n\n"
            "Usage: `/support Your message here`\n\n"
            "Example: `/support My key is not working`",
            parse_mode='Markdown'
        )
        return
    
    # Forward to admin
    await context.bot.send_message(
        ADMIN_ID,
        f"📨 **SUPPORT MESSAGE**\n\n"
        f"👤 From: {user.first_name}\n"
        f"🆔 User ID: `{user.id}`\n"
        f"💬 Message: {message}",
        parse_mode='Markdown'
    )
    
    await update.message.reply_text(
        "✅ **MESSAGE SENT!**\n\n"
        "Admin will reply to you shortly.\n"
        "Please wait patiently.",
        parse_mode='Markdown'
    )

# ==================== ADMIN HANDLERS ====================

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show admin panel"""
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Unauthorized access!")
        return
    
    keyboard = [
        [InlineKeyboardButton("📥 PENDING PAYMENTS", callback_data="admin_pending")],
        [InlineKeyboardButton("🔑 ADD KEYS", callback_data="admin_add_keys")],
        [InlineKeyboardButton("📦 VIEW STOCK", callback_data="admin_stock")],
        [InlineKeyboardButton("👥 USERS", callback_data="admin_users")],
        [InlineKeyboardButton("📊 STATS", callback_data="admin_stats")],
        [InlineKeyboardButton("📢 BROADCAST", callback_data="admin_broadcast")],
        [InlineKeyboardButton("🚫 BAN USER", callback_data="admin_ban")],
        [InlineKeyboardButton("♻️ UNBAN USER", callback_data="admin_unban")],
        [InlineKeyboardButton("🎟 MANAGE COUPONS", callback_data="admin_coupons")],
    ]
    
    msg = """
⚙️ **ADMIN CONTROL PANEL** ⚙️

━━━━━━━━━━━━━━━━━━━━

Welcome back, Admin!

📌 **Quick Actions:**
• Approve pending payments
• Add/manage keys
• View system stats
• Manage users

━━━━━━━━━━━━━━━━━━━━

Select an option below:
"""
    
    await update.message.reply_text(msg, parse_mode='Markdown',
                                    reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show pending payments"""
    query = update.callback_query
    await query.answer()
    
    pending = db.fetch_all("SELECT order_id, user_id, plan_id, amount, payment_type, proof_path, created_at FROM orders WHERE status = 'pending'")
    
    if not pending:
        await query.edit_message_text(
            "✅ **NO PENDING PAYMENTS**\n\nAll orders are processed!",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]])
        )
        return
    
    for order in pending:
        order_id, user_id, plan_id, amount, payment_type, proof_path, created_at = order
        
        user = db.fetch_one("SELECT first_name FROM users WHERE user_id = ?", (user_id,))
        user_name = user[0] if user else "Unknown"
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ APPROVE", callback_data=f"approve_{order_id}"),
             InlineKeyboardButton("❌ REJECT", callback_data=f"reject_{order_id}")]
        ])
        
        if payment_type == "screenshot" and os.path.exists(proof_path):
            with open(proof_path, 'rb') as f:
                await context.bot.send_photo(
                    query.message.chat_id,
                    photo=f,
                    caption=f"💸 **PENDING ORDER**\n\n"
                            f"🆔 Order: `{order_id}`\n"
                            f"👤 User: {user_name}\n"
                            f"🆔 User ID: `{user_id}`\n"
                            f"📦 Plan: {plan_id}\n"
                            f"💰 Amount: ₹{amount}\n"
                            f"📅 Date: {format_date(created_at)}",
                    parse_mode='Markdown',
                    reply_markup=keyboard
                )
        else:
            await context.bot.send_message(
                query.message.chat_id,
                f"💸 **PENDING ORDER**\n\n"
                f"🆔 Order: `{order_id}`\n"
                f"👤 User: {user_name}\n"
                f"🆔 User ID: `{user_id}`\n"
                f"📦 Plan: {plan_id}\n"
                f"💰 Amount: ₹{amount}\n"
                f"📝 UTR: `{proof_path}`\n"
                f"📅 Date: {format_date(created_at)}",
                parse_mode='Markdown',
                reply_markup=keyboard
            )
    
    await query.delete_message()

async def approve_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Approve order and ask for key"""
    query = update.callback_query
    await query.answer()
    
    order_id = query.data.split('_')[1]
    context.user_data['approve_order_id'] = order_id
    
    await query.edit_message_caption(
        caption=f"✅ **ORDER APPROVAL**\n\nOrder: `{order_id}`\n\nSend the key for this order:\n\nFormat: `/sendkey YOUR_KEY`\n\nType /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_KEY_SEND

async def send_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send key to user"""
    if not is_admin(update.effective_user.id):
        return
    
    key_value = update.message.text.replace('/sendkey', '').strip()
    order_id = context.user_data.get('approve_order_id')
    
    if not order_id:
        await update.message.reply_text("❌ No order selected!")
        return
    
    # Get order details
    order = db.fetch_one("SELECT user_id, plan_id FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        await update.message.reply_text("❌ Order not found!")
        return
    
    user_id, plan_id = order
    
    # Get plan details
    plan = db.fetch_one("SELECT days FROM plans WHERE id = ?", (plan_id,))
    if not plan:
        await update.message.reply_text("❌ Plan not found!")
        return
    
    days = plan[0]
    expiry_date = calculate_expiry(days)
    
    # Save key
    db.execute('''INSERT INTO keys (key_value, plan_id, status, sold_to, sold_date, expiry_date)
                  VALUES (?, ?, 'sold', ?, ?, ?)''',
               (key_value, plan_id, user_id, str(datetime.now()), str(expiry_date)))
    
    # Update order
    db.execute('''UPDATE orders SET status = 'completed', approved_at = ?, key_sent = ? WHERE order_id = ?''',
               (str(datetime.now()), key_value, order_id))
    
    # Update user total spent
    order_amount = db.fetch_one("SELECT amount FROM orders WHERE order_id = ?", (order_id,))[0]
    db.execute("UPDATE users SET total_spent = total_spent + ? WHERE user_id = ?", (order_amount, user_id))
    
    # Send key to user
    await context.bot.send_message(
        user_id,
        f"🎉 **PAYMENT APPROVED!** 🎉\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"✅ Your payment has been verified!\n\n"
        f"🔑 **YOUR KEY:**\n`{key_value}`\n\n"
        f"📦 **Plan:** {plan_id}\n"
        f"⏰ **Expires:** {expiry_date.strftime('%d %b %Y')}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💡 **Instructions:**\n"
        f"1. Copy the key above\n"
        f"2. Use it in the product\n"
        f"3. Enjoy!\n\n"
        f"📞 Need help? Contact @PremiumSupport",
        parse_mode='Markdown'
    )
    
    await update.message.reply_text(f"✅ Key sent to user! Order {order_id} completed.")
    context.user_data.clear()
    return ConversationHandler.END

async def reject_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Reject order"""
    query = update.callback_query
    await query.answer()
    
    order_id = query.data.split('_')[1]
    
    # Get user
    order = db.fetch_one("SELECT user_id FROM orders WHERE order_id = ?", (order_id,))
    if order:
        user_id = order[0]
        
        # Notify user
        await context.bot.send_message(
            user_id,
            f"❌ **PAYMENT REJECTED** ❌\n\n"
            f"Order ID: `{order_id}`\n\n"
            f"Your payment could not be verified.\n"
            f"Please contact admin for assistance.\n\n"
            f"📞 Admin: @PremiumAdmin",
            parse_mode='Markdown'
        )
    
    # Update order
    db.execute("UPDATE orders SET status = 'rejected' WHERE order_id = ?", (order_id,))
    
    await query.edit_message_caption(caption=f"❌ Order {order_id} rejected!")

async def admin_add_keys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add keys menu"""
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [InlineKeyboardButton("➕ ADD SINGLE KEY", callback_data="add_single")],
        [InlineKeyboardButton("📁 ADD BULK KEYS", callback_data="add_bulk")],
        [InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]
    ]
    
    await query.edit_message_text(
        "🔑 **KEY MANAGEMENT**\n\n"
        "Select how to add keys:\n\n"
        "• Single: Add one key at a time\n"
        "• Bulk: Upload .txt file with multiple keys",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def add_single_key_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Prompt for single key"""
    query = update.callback_query
    await query.answer()
    
    # Get plans for selection
    plans = db.fetch_all("SELECT id, name FROM plans WHERE is_active = 1")
    
    keyboard = [[InlineKeyboardButton(f"{p[1]}", callback_data=f"key_plan_{p[0]}")] for p in plans]
    keyboard.append([InlineKeyboardButton("🔙 BACK", callback_data="admin_add_keys")])
    
    await query.edit_message_text(
        "🔑 **ADD SINGLE KEY**\n\n"
        "First, select the plan for this key:",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def select_key_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Select plan for key"""
    query = update.callback_query
    await query.answer()
    
    plan_id = query.data.split('_')[2]
    context.user_data['key_plan'] = plan_id
    
    await query.edit_message_text(
        f"🔑 **ADD KEY**\n\n"
        f"Plan: {plan_id}\n\n"
        f"Send the key value:\n\n"
        f"Example: `XXXX-XXXX-XXXX-XXXX`\n\n"
        f"Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_ADD_KEY

async def save_single_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save single key"""
    key_value = update.message.text.strip()
    plan_id = context.user_data.get('key_plan')
    
    try:
        db.execute("INSERT INTO keys (key_value, plan_id, status) VALUES (?, ?, 'available')",
                   (key_value, plan_id))
        await update.message.reply_text(f"✅ **KEY ADDED!**\n\nKey: `{key_value}`\nPlan: {plan_id}", parse_mode='Markdown')
    except:
        await update.message.reply_text("❌ Key already exists or invalid!")
    
    context.user_data.clear()
    return ConversationHandler.END

async def add_bulk_keys_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Prompt for bulk keys file"""
    query = update.callback_query
    await query.answer()
    
    # Get plans for selection
    plans = db.fetch_all("SELECT id, name FROM plans WHERE is_active = 1")
    
    keyboard = [[InlineKeyboardButton(f"{p[1]}", callback_data=f"bulk_plan_{p[0]}")] for p in plans]
    keyboard.append([InlineKeyboardButton("🔙 BACK", callback_data="admin_add_keys")])
    
    await query.edit_message_text(
        "📁 **ADD BULK KEYS**\n\n"
        "First, select the plan for these keys:",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def select_bulk_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Select plan for bulk keys"""
    query = update.callback_query
    await query.answer()
    
    plan_id = query.data.split('_')[2]
    context.user_data['bulk_plan'] = plan_id
    
    await query.edit_message_text(
        f"📁 **UPLOAD KEYS FILE**\n\n"
        f"Plan: {plan_id}\n\n"
        f"Send a .txt file with one key per line:\n\n"
        f"Example format:\n"
        f"`KEY1-XXXX-1111`\n"
        f"`KEY2-YYYY-2222`\n"
        f"`KEY3-ZZZZ-3333`\n\n"
        f"Send the file now:",
        parse_mode='Markdown'
    )
    return WAITING_BULK_KEYS

async def save_bulk_keys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save bulk keys from file"""
    if not update.message.document:
        await update.message.reply_text("❌ Please send a .txt file!")
        return WAITING_BULK_KEYS
    
    file = await update.message.document.get_file()
    content = await file.download_as_bytearray()
    keys_text = content.decode('utf-8')
    keys = [k.strip() for k in keys_text.split('\n') if k.strip()]
    
    plan_id = context.user_data.get('bulk_plan')
    added = 0
    
    for key in keys:
        try:
            db.execute("INSERT INTO keys (key_value, plan_id, status) VALUES (?, ?, 'available')",
                       (key, plan_id))
            added += 1
        except:
            pass
    
    await update.message.reply_text(f"✅ **BULK KEYS ADDED!**\n\n"
                                    f"📊 Total: {len(keys)}\n"
                                    f"✅ Added: {added}\n"
                                    f"❌ Failed: {len(keys) - added}\n"
                                    f"📦 Plan: {plan_id}",
                                    parse_mode='Markdown')
    
    context.user_data.clear()
    return ConversationHandler.END

async def admin_stock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View stock by plan"""
    query = update.callback_query
    await query.answer()
    
    plans = db.fetch_all("SELECT id, name FROM plans WHERE is_active = 1")
    
    msg = "📦 **KEY STOCK REPORT**\n\n━━━━━━━━━━━━━━━━━━━━\n\n"
    
    for plan in plans:
        plan_id, name = plan
        available = db.fetch_one("SELECT COUNT(*) FROM keys WHERE plan_id = ? AND status = 'available'", (plan_id,))[0]
        sold = db.fetch_one("SELECT COUNT(*) FROM keys WHERE plan_id = ? AND status = 'sold'", (plan_id,))[0]
        
        msg += f"📌 **{name}**\n"
        msg += f"   ✅ Available: {available}\n"
        msg += f"   💸 Sold: {sold}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    keyboard = [[InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]]
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View all users"""
    query = update.callback_query
    await query.answer()
    
    users = db.fetch_all("SELECT user_id, first_name, balance, total_spent, is_banned FROM users ORDER BY total_spent DESC LIMIT 20")
    
    msg = "👥 **USER MANAGEMENT**\n\n━━━━━━━━━━━━━━━━━━━━\n\n"
    
    for user in users:
        user_id, name, balance, spent, banned = user
        status = "🚫 BANNED" if banned else "✅ ACTIVE"
        msg += f"👤 {name}\n"
        msg += f"   🆔 `{user_id}`\n"
        msg += f"   💰 Balance: ₹{balance}\n"
        msg += f"   💸 Spent: ₹{spent}\n"
        msg += f"   📌 Status: {status}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    keyboard = [
        [InlineKeyboardButton("🚫 BAN USER", callback_data="admin_ban"),
         InlineKeyboardButton("♻️ UNBAN", callback_data="admin_unban")],
        [InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]
    ]
    
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show system stats"""
    query = update.callback_query
    await query.answer()
    
    total_users = db.fetch_one("SELECT COUNT(*) FROM users")[0]
    active_users = db.fetch_one("SELECT COUNT(*) FROM users WHERE is_banned = 0")[0]
    total_orders = db.fetch_one("SELECT COUNT(*) FROM orders")[0]
    completed_orders = db.fetch_one("SELECT COUNT(*) FROM orders WHERE status = 'completed'")[0]
    pending_orders = db.fetch_one("SELECT COUNT(*) FROM orders WHERE status = 'pending'")[0]
    total_revenue = db.fetch_one("SELECT SUM(amount) FROM orders WHERE status = 'completed'")[0] or 0
    available_keys = db.fetch_one("SELECT COUNT(*) FROM keys WHERE status = 'available'")[0]
    
    msg = f"""
📊 **SYSTEM STATISTICS** 📊

━━━━━━━━━━━━━━━━━━━━

👥 **USERS**
• Total: {total_users}
• Active: {active_users}

━━━━━━━━━━━━━━━━━━━━

📦 **ORDERS**
• Total: {total_orders}
• Completed: {completed_orders}
• Pending: {pending_orders}

━━━━━━━━━━━━━━━━━━━━

💰 **FINANCE**
• Revenue: ₹{total_revenue}

━━━━━━━━━━━━━━━━━━━━

🔑 **KEYS**
• Available: {available_keys}

━━━━━━━━━━━━━━━━━━━━

📅 **Last Updated:** {datetime.now().strftime('%d %b %Y, %H:%M')}
"""
    
    keyboard = [[InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]]
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start broadcast"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "📢 **BROADCAST MESSAGE**\n\n"
        "Send the message you want to broadcast to all users.\n\n"
        "You can use:\n"
        "• Text\n"
        "• Photo with caption\n\n"
        "Send the broadcast now:",
        parse_mode='Markdown'
    )
    return WAITING_BROADCAST

async def send_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send broadcast to all users"""
    users = db.fetch_all("SELECT user_id FROM users WHERE is_banned = 0")
    
    success = 0
    failed = 0
    
    status_msg = await update.message.reply_text("📢 Sending broadcast...")
    
    for user in users:
        try:
            if update.message.photo:
                photo = update.message.photo[-1]
                caption = update.message.caption or "📢 Announcement"
                await context.bot.send_photo(user[0], photo=photo.file_id, caption=caption)
            else:
                await context.bot.send_message(user[0], f"📢 **ANNOUNCEMENT**\n\n{update.message.text}")
            success += 1
            await asyncio.sleep(0.05)
        except:
            failed += 1
    
    await status_msg.edit_text(f"✅ **BROADCAST COMPLETED**\n\n"
                               f"📨 Sent: {success} users\n"
                               f"❌ Failed: {failed} users")
    
    context.user_data.clear()
    return ConversationHandler.END

async def admin_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ban user prompt"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "🚫 **BAN USER**\n\n"
        "Send the User ID to ban:\n\n"
        "Example: `123456789`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_BAN_ID

async def ban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ban user"""
    try:
        user_id = int(update.message.text.strip())
        db.execute("UPDATE users SET is_banned = 1 WHERE user_id = ?", (user_id,))
        
        await context.bot.send_message(user_id, "🚫 **YOU HAVE BEEN BANNED**\n\nContact admin for more information.", parse_mode='Markdown')
        await update.message.reply_text(f"✅ User {user_id} banned!")
    except:
        await update.message.reply_text("❌ Invalid User ID!")
    
    context.user_data.clear()
    return ConversationHandler.END

async def admin_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unban user prompt"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "♻️ **UNBAN USER**\n\n"
        "Send the User ID to unban:\n\n"
        "Example: `123456789`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_UNBAN_ID

async def unban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unban user"""
    try:
        user_id = int(update.message.text.strip())
        db.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (user_id,))
        
        await context.bot.send_message(user_id, "✅ **YOU HAVE BEEN UNBANNED**\n\nYou can now use the bot again.", parse_mode='Markdown')
        await update.message.reply_text(f"✅ User {user_id} unbanned!")
    except:
        await update.message.reply_text("❌ Invalid User ID!")
    
    context.user_data.clear()
    return ConversationHandler.END

async def admin_coupons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manage coupons"""
    query = update.callback_query
    await query.answer()
    
    coupons = db.fetch_all("SELECT code, discount_type, discount_value, expiry_date, used_count FROM coupons")
    
    msg = "🎟 **COUPON MANAGEMENT**\n\n━━━━━━━━━━━━━━━━━━━━\n\n"
    
    if coupons:
        for coupon in coupons:
            code, dtype, value, expiry, used = coupon
            msg += f"📌 `{code}`\n"
            msg += f"   Discount: {value}{'%' if dtype == 'percentage' else '₹'}\n"
            msg += f"   Used: {used} times\n"
            msg += f"   Expires: {format_date(expiry)}\n"
            msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    else:
        msg += "No coupons available.\n\n"
    
    keyboard = [
        [InlineKeyboardButton("➕ CREATE COUPON", callback_data="create_coupon")],
        [InlineKeyboardButton("🔙 BACK", callback_data="admin_panel")]
    ]
    
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def create_coupon_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Create coupon prompt"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "🎟 **CREATE COUPON**\n\n"
        "Send coupon details in format:\n\n"
        "`CODE TYPE VALUE DAYS LIMIT`\n\n"
        "Where:\n"
        "• CODE: Coupon code (e.g., SAVE20)\n"
        "• TYPE: 'percentage' or 'fixed'\n"
        "• VALUE: Discount amount\n"
        "• DAYS: Valid for (days)\n"
        "• LIMIT: Usage limit (0 for unlimited)\n\n"
        "Example:\n"
        "`SAVE20 percentage 20 30 100`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    return WAITING_COUPON_CODE

async def save_coupon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save coupon to database"""
    try:
        parts = update.message.text.split()
        code = parts[0].upper()
        dtype = parts[1]
        value = int(parts[2])
        days = int(parts[3])
        limit = int(parts[4]) if len(parts) > 4 else 0
        
        expiry = datetime.now() + timedelta(days=days)
        
        db.execute('''INSERT INTO coupons (code, discount_type, discount_value, expiry_date, usage_limit)
                      VALUES (?, ?, ?, ?, ?)''',
                   (code, dtype, value, str(expiry), limit if limit > 0 else None))
        
        await update.message.reply_text(f"✅ **COUPON CREATED!**\n\n"
                                        f"Code: `{code}`\n"
                                        f"Discount: {value}{'%' if dtype == 'percentage' else '₹'}\n"
                                        f"Valid for: {days} days\n"
                                        f"Usage limit: {limit if limit > 0 else 'Unlimited'}",
                                        parse_mode='Markdown')
    except:
        await update.message.reply_text("❌ Invalid format! Please try again.")
    
    context.user_data.clear()
    return ConversationHandler.END

async def main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return to main menu"""
    query = update.callback_query
    await query.answer()
    
    user = query.from_user
    
    keyboard = [
        [InlineKeyboardButton("🛒 BUY KEY", callback_data="buy_key")],
        [InlineKeyboardButton("📦 MY ORDERS", callback_data="my_orders"),
         InlineKeyboardButton("⏳ ACTIVE PLAN", callback_data="active_plan")],
        [InlineKeyboardButton("🎫 REDEEM COUPON", callback_data="redeem_coupon"),
         InlineKeyboardButton("🤝 REFERRAL", callback_data="referral")],
        [InlineKeyboardButton("🆘 HELP", callback_data="help"),
         InlineKeyboardButton("📞 CONTACT ADMIN", callback_data="contact_admin")]
    ]
    
    if is_admin(user.id):
        keyboard.append([InlineKeyboardButton("⚙️ ADMIN PANEL", callback_data="admin_panel")])
    
    await query.edit_message_text(
        "🏠 **MAIN MENU**\n\nSelect an option below:",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel current operation"""
    context.user_data.clear()
    await update.message.reply_text("❌ Operation cancelled!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 MAIN MENU", callback_data="main_menu")]]))
    return ConversationHandler.END

# ==================== MAIN FUNCTION ====================

def main():
    """Start the bot"""
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    
    # Conversation handlers
    payment_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(send_screenshot_prompt, pattern="send_screenshot"),
                      CallbackQueryHandler(send_utr_prompt, pattern="send_utr")],
        states={
            WAITING_SCREENSHOT: [MessageHandler(filters.PHOTO, handle_screenshot)],
            WAITING_UTR: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_utr)],
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    coupon_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(redeem_coupon, pattern="redeem_coupon")],
        states={WAITING_COUPON_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, apply_coupon)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    key_send_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(approve_order, pattern="approve_")],
        states={WAITING_KEY_SEND: [CommandHandler("sendkey", send_key)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    broadcast_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_broadcast, pattern="admin_broadcast")],
        states={WAITING_BROADCAST: [MessageHandler(filters.PHOTO | filters.TEXT, send_broadcast)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    ban_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_ban, pattern="admin_ban")],
        states={WAITING_BAN_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, ban_user)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    unban_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_unban, pattern="admin_unban")],
        states={WAITING_UNBAN_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, unban_user)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    add_key_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(add_single_key_prompt, pattern="add_single")],
        states={
            WAITING_ADD_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_single_key)],
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    bulk_keys_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(add_bulk_keys_prompt, pattern="add_bulk")],
        states={
            WAITING_BULK_KEYS: [MessageHandler(filters.Document.ALL, save_bulk_keys)],
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    coupon_create_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(create_coupon_prompt, pattern="create_coupon")],
        states={WAITING_COUPON_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_coupon)]},
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    # Command handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("support", support_message))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("cancel", cancel))
    
    # Callback handlers
    app.add_handler(CallbackQueryHandler(buy_key, pattern="buy_key"))
    app.add_handler(CallbackQueryHandler(select_plan, pattern="select_plan_"))
    app.add_handler(CallbackQueryHandler(show_qr, pattern="show_qr"))
    app.add_handler(CallbackQueryHandler(payment_done, pattern="payment_done"))
    app.add_handler(CallbackQueryHandler(my_orders, pattern="my_orders"))
    app.add_handler(CallbackQueryHandler(active_plan, pattern="active_plan"))
    app.add_handler(CallbackQueryHandler(referral, pattern="referral"))
    app.add_handler(CallbackQueryHandler(share_link, pattern="share_link"))
    app.add_handler(CallbackQueryHandler(help_support, pattern="help"))
    app.add_handler(CallbackQueryHandler(contact_admin, pattern="contact_admin"))
    app.add_handler(CallbackQueryHandler(main_menu, pattern="main_menu"))
    app.add_handler(CallbackQueryHandler(admin_pending, pattern="admin_pending"))
    app.add_handler(CallbackQueryHandler(reject_order, pattern="reject_"))
    app.add_handler(CallbackQueryHandler(admin_add_keys, pattern="admin_add_keys"))
    app.add_handler(CallbackQueryHandler(select_key_plan, pattern="key_plan_"))
    app.add_handler(CallbackQueryHandler(select_bulk_plan, pattern="bulk_plan_"))
    app.add_handler(CallbackQueryHandler(admin_stock, pattern="admin_stock"))
    app.add_handler(CallbackQueryHandler(admin_users, pattern="admin_users"))
    app.add_handler(CallbackQueryHandler(admin_stats, pattern="admin_stats"))
    app.add_handler(CallbackQueryHandler(admin_coupons, pattern="admin_coupons"))
    app.add_handler(CallbackQueryHandler(admin_panel, pattern="admin_panel"))
    
    # Add conversation handlers
    app.add_handler(payment_conv)
    app.add_handler(coupon_conv)
    app.add_handler(key_send_conv)
    app.add_handler(broadcast_conv)
    app.add_handler(ban_conv)
    app.add_handler(unban_conv)
    app.add_handler(add_key_conv)
    app.add_handler(bulk_keys_conv)
    app.add_handler(coupon_create_conv)
    
    # Start bot
    print("🤖 Premium Bot Started!")
    print(f"Admin ID: {ADMIN_ID}")
    print("Bot is running...")
    
    app.run_polling()

if __name__ == "__main__":
    main()