import logging
import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    ContextTypes, MessageHandler, filters
)

# ─── CONFIG ───────────────────────────────────────────────────────────────────
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"          # Replace with your bot token
CHANNEL_USERNAME = "@miratech24"           # Forced join channel
REWARD_PER_REFERRAL = 1.5                  # Birr per referral
MIN_REFERRALS = 20                         # Minimum referrals to withdraw
MIN_WITHDRAW = 20.0                        # Minimum birr to withdraw
ADMIN_ID = 6494286367                      # Your Telegram user ID (admin)

# ─── LOGGING ──────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─── DATABASE ─────────────────────────────────────────────────────────────────
def init_db():
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            username    TEXT,
            full_name   TEXT,
            balance     REAL DEFAULT 0,
            referrals   INTEGER DEFAULT 0,
            referred_by INTEGER DEFAULT NULL,
            joined      INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            amount      REAL,
            status      TEXT DEFAULT 'pending',
            created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def register_user(user_id, username, full_name, referred_by=None):
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
    exists = c.fetchone()
    if not exists:
        c.execute(
            "INSERT INTO users (user_id, username, full_name, referred_by) VALUES (?,?,?,?)",
            (user_id, username, full_name, referred_by)
        )
        # Credit referrer
        if referred_by and referred_by != user_id:
            c.execute(
                "UPDATE users SET balance=balance+?, referrals=referrals+1 WHERE user_id=?",
                (REWARD_PER_REFERRAL, referred_by)
            )
        conn.commit()
    conn.close()
    return not exists  # True if newly registered

def mark_joined(user_id):
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("UPDATE users SET joined=1 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

def get_stats():
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    total = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM withdrawals WHERE status='pending'")
    pending = c.fetchone()[0]
    conn.close()
    return total, pending

# ─── HELPERS ──────────────────────────────────────────────────────────────────
async def is_member(bot, user_id):
    try:
        member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in [
            ChatMember.MEMBER, ChatMember.ADMINISTRATOR, ChatMember.OWNER
        ]
    except Exception:
        return False

def join_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Join Mira Tech Channel", url=f"https://t.me/miratech24")],
        [InlineKeyboardButton("✅ I Joined — Check Me", callback_data="check_join")]
    ])

def main_menu(user_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 My Balance", callback_data="balance"),
         InlineKeyboardButton("👥 My Referrals", callback_data="referrals")],
        [InlineKeyboardButton("🔗 My Invite Link", callback_data="invite")],
        [InlineKeyboardButton("💸 Withdraw", callback_data="withdraw")],
        [InlineKeyboardButton("📊 Leaderboard", callback_data="leaderboard")],
    ])

# ─── HANDLERS ─────────────────────────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args
    referred_by = int(args[0]) if args and args[0].isdigit() else None

    # Register user
    is_new = register_user(user.id, user.username, user.full_name, referred_by)

    # Check channel membership
    joined = await is_member(context.bot, user.id)

    if not joined:
        await update.message.reply_text(
            f"👋 Welcome to *Mira Tech Referral Bot*!\n\n"
            f"To use this bot, you must first join our channel.\n\n"
            f"📢 Join *{CHANNEL_USERNAME}* and then click the button below ✅",
            parse_mode="Markdown",
            reply_markup=join_keyboard()
        )
        return

    mark_joined(user.id)

    await update.message.reply_text(
        f"🎉 Welcome, *{user.first_name}*!\n\n"
        f"💵 Earn *1.5 Birr* for every friend you refer!\n"
        f"📋 Minimum *20 referrals* & *20 Birr* to withdraw.\n\n"
        f"Use the menu below to get started 👇",
        parse_mode="Markdown",
        reply_markup=main_menu(user.id)
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    data = query.data

    # ── Check join ──
    if data == "check_join":
        joined = await is_member(context.bot, user.id)
        if joined:
            mark_joined(user.id)
            await query.edit_message_text(
                f"✅ Verified! Welcome, *{user.first_name}*!\n\n"
                f"💵 Earn *1.5 Birr* per referral\n"
                f"📋 Min *20 referrals* & *20 Birr* to withdraw\n\n"
                f"Use the menu below 👇",
                parse_mode="Markdown",
                reply_markup=main_menu(user.id)
            )
        else:
            await query.edit_message_text(
                "❌ You haven't joined yet!\n\n"
                "Please join the channel first, then click the check button.",
                reply_markup=join_keyboard()
            )
        return

    # ── Check membership for all actions ──
    joined = await is_member(context.bot, user.id)
    if not joined:
        await query.edit_message_text(
            "⚠️ You left the channel!\n\nPlease rejoin to continue using the bot.",
            reply_markup=join_keyboard()
        )
        return

    row = get_user(user.id)
    if not row:
        await query.edit_message_text("Please type /start first.")
        return

    # row = (user_id, username, full_name, balance, referrals, referred_by, joined)
    _, _, full_name, balance, referrals, referred_by, _ = row

    # ── Balance ──
    if data == "balance":
        await query.edit_message_text(
            f"💰 *Your Balance*\n\n"
            f"💵 Balance: *{balance:.2f} Birr*\n"
            f"👥 Referrals: *{referrals}*\n\n"
            f"_Minimum withdraw: 20 Birr & 20 referrals_",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
        )

    # ── Referrals ──
    elif data == "referrals":
        needed = max(0, MIN_REFERRALS - referrals)
        await query.edit_message_text(
            f"👥 *Your Referrals*\n\n"
            f"✅ Total Referred: *{referrals}* people\n"
            f"💵 Earned: *{balance:.2f} Birr*\n"
            f"📋 Still need: *{needed}* more referrals to withdraw\n\n"
            f"_Each referral = 1.5 Birr_",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
        )

    # ── Invite link ──
    elif data == "invite":
        invite_link = f"https://t.me/tonpaymenttrustedtamebot?start={user.id}"
        await query.edit_message_text(
            f"🔗 *Your Referral Link*\n\n"
            f"`{invite_link}`\n\n"
            f"Share this link with friends!\n"
            f"You earn *1.5 Birr* for every person who joins using your link 💰",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📤 Share Link", url=f"https://t.me/share/url?url={invite_link}&text=Join+and+earn+Birr!")],
                [InlineKeyboardButton("🔙 Back", callback_data="back")]
            ])
        )

    # ── Withdraw ──
    elif data == "withdraw":
        if referrals < MIN_REFERRALS:
            needed = MIN_REFERRALS - referrals
            await query.edit_message_text(
                f"❌ *Cannot Withdraw Yet*\n\n"
                f"You need *{needed} more referrals* to withdraw.\n"
                f"Current referrals: *{referrals}/{MIN_REFERRALS}*\n\n"
                f"Keep sharing your link to earn more! 💪",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
            )
        elif balance < MIN_WITHDRAW:
            needed_birr = MIN_WITHDRAW - balance
            await query.edit_message_text(
                f"❌ *Cannot Withdraw Yet*\n\n"
                f"You need *{needed_birr:.2f} more Birr* to withdraw.\n"
                f"Current balance: *{balance:.2f}/{MIN_WITHDRAW} Birr*\n\n"
                f"Refer more friends to earn! 💪",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
            )
        else:
            # Save withdrawal request
            conn = sqlite3.connect("bot.db")
            c = conn.cursor()
            c.execute("INSERT INTO withdrawals (user_id, amount) VALUES (?,?)", (user.id, balance))
            conn.commit()
            conn.close()

            # Notify admin
            try:
                await context.bot.send_message(
                    ADMIN_ID,
                    f"💸 *New Withdrawal Request!*\n\n"
                    f"👤 User: {full_name} (@{user.username})\n"
                    f"🆔 ID: `{user.id}`\n"
                    f"💵 Amount: *{balance:.2f} Birr*\n"
                    f"👥 Referrals: *{referrals}*",
                    parse_mode="Markdown"
                )
            except Exception:
                pass

            await query.edit_message_text(
                f"✅ *Withdrawal Request Sent!*\n\n"
                f"💵 Amount: *{balance:.2f} Birr*\n"
                f"⏳ The admin will process your request soon.\n\n"
                f"Thank you for using Mira Tech Bot! 🙏",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
            )

    # ── Leaderboard ──
    elif data == "leaderboard":
        conn = sqlite3.connect("bot.db")
        c = conn.cursor()
        c.execute("SELECT full_name, referrals, balance FROM users ORDER BY referrals DESC LIMIT 10")
        rows = c.fetchall()
        conn.close()

        medals = ["🥇", "🥈", "🥉"] + ["🏅"] * 7
        text = "📊 *Top Referrers Leaderboard*\n\n"
        for i, (name, refs, bal) in enumerate(rows):
            text += f"{medals[i]} {name} — *{refs} refs* | {bal:.1f} Birr\n"

        await query.edit_message_text(
            text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])
        )

    # ── Back ──
    elif data == "back":
        await query.edit_message_text(
            f"🏠 *Main Menu*\n\nChoose an option below 👇",
            parse_mode="Markdown",
            reply_markup=main_menu(user.id)
        )

# ─── ADMIN COMMANDS ───────────────────────────────────────────────────────────
async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    total, pending = get_stats()
    await update.message.reply_text(
        f"📊 *Bot Stats*\n\n"
        f"👥 Total Users: *{total}*\n"
        f"💸 Pending Withdrawals: *{pending}*",
        parse_mode="Markdown"
    )

async def admin_pay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Usage: /pay <user_id>"""
    if update.effective_user.id != ADMIN_ID:
        return
    if not context.args:
        await update.message.reply_text("Usage: /pay <user_id>")
        return
    uid = int(context.args[0])
    conn = sqlite3.connect("bot.db")
    c = conn.cursor()
    c.execute("UPDATE users SET balance=0 WHERE user_id=?", (uid,))
    c.execute("UPDATE withdrawals SET status='paid' WHERE user_id=? AND status='pending'", (uid,))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Marked user {uid} as paid and reset balance.")
    try:
        await context.bot.send_message(uid, "✅ Your withdrawal has been processed! Thank you 🙏")
    except Exception:
        pass

# ─── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    init_db()
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", admin_stats))
    app.add_handler(CommandHandler("pay", admin_pay))
    app.add_handler(CallbackQueryHandler(button_handler))

    logger.info("Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
