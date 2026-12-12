import json
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters, ConversationHandler
)
from telegram.error import BadRequest

BOT_TOKEN = "8728533717:AAEBua2R-7XtXe5ae85GrLAcVhAm-xds9c4"  #  # from @BotFather
ADMIN_ID = 8038576832 # your Telegram user ID     # your Telegram user ID

DB_FILE = "db.json"
(TASK_ID, EMAIL, USERNAME, ID_NUMBER, REASON,
 ACC_NUMBER, BANK_NAME, ACC_NAME, WD_AMOUNT) = range(9)

def load_db():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "r") as f:
            return json.load(f)
    return {}

def save_db(db):
    with open(DB_FILE, "w") as f:
        json.dump(db, f, indent=2)

def get_user(db, user_id):
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"balance": 0, "pending": [], "bank": None, "withdrawals": []}
    if "bank" not in db[uid]:
        db[uid]["bank"] = None
    if "withdrawals" not in db[uid]:
        db[uid]["withdrawals"] = []
    return db[uid]

# ---------- user /start ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await admin_start(update, context)
        return
    keyboard = [
        [InlineKeyboardButton("Submit", callback_data="submit"),
         InlineKeyboardButton("Balance", callback_data="balance")],
        [InlineKeyboardButton("Pending", callback_data="pending"),
         InlineKeyboardButton("Withdraw", callback_data="withdraw")]
    ]
    msg = await update.message.reply_text(
        "Welcome! What would you like to do?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    context.user_data["bot_msg_id"] = msg.message_id

# ---------- submit flow (unchanged) ----------

async def submit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Please enter your task ID:")
    context.user_data["bot_msg_id"] = query.message.message_id
    return TASK_ID

async def _advance(update: Update, context: ContextTypes.DEFAULT_TYPE, next_text: str, reply_markup=None):
    chat_id = update.message.chat_id
    try:
        await context.bot.delete_message(chat_id, update.message.message_id)
    except BadRequest:
        pass
    await context.bot.edit_message_text(
        chat_id=chat_id,
        message_id=context.user_data["bot_msg_id"],
        text=next_text,
        reply_markup=reply_markup
    )

async def task_id_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["task_id"] = update.message.text.strip()
    await _advance(update, context, "Please enter your email:")
    return EMAIL

async def email_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["email"] = update.message.text.strip()
    await _advance(update, context, "Please enter your password:")
    return USERNAME

async def username_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["username"] = update.message.text.strip()
    await _advance(update, context, "Please enter your Irecovery:")
    return ID_NUMBER

async def id_number_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["id_number"] = update.message.text.strip()
    d = context.user_data
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Accept", callback_data="sub_accept"),
        InlineKeyboardButton("Decline", callback_data="sub_decline")
    ]])
    await _advance(
        update, context,
        f"Please confirm your details:\n\n"
        f"Task ID: {d['task_id']}\n"
        f"Email: {d['email']}\n"
        f"password: {d['username']}\n"
        f"recovery: {d['id_number']}",
        reply_markup=keyboard
    )
    return ConversationHandler.END

async def sub_accept(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    d = context.user_data
    user = query.from_user

    db = load_db()
    entry = get_user(db, user.id)
    submission_id = f"{user.id}-{len(entry['pending'])+1}"
    entry["pending"].append({
        "id": submission_id,
        "task_id": d["task_id"],
        "email": d["email"],
        "password": d["username"],
        "recovery": d["id_number"],
        "status": "pending"
    })
    save_db(db)

    await query.edit_message_text("Submitted! Status: pending admin review.")

    admin_keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Confirm", callback_data=f"admin_confirm_{submission_id}"),
        InlineKeyboardButton("Decline", callback_data=f"admin_decline_{submission_id}")
    ]])
    await context.bot.send_message(
        ADMIN_ID,
        f"New submission from {user.id} (@{user.username}):\n\n"
        f"Task ID: {d['task_id']}\n"
        f"Email: {d['email']}\n"
        f"password: {d['username']}\n"
        f"rceovery: {d['id_number']}\n\n"
        f"Submission ID: {submission_id}",
        reply_markup=admin_keyboard
    )

async def sub_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Submission cancelled.")

async def admin_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    submission_id = query.data.replace("admin_confirm_", "")
    user_id = submission_id.split("-")[0]

    db = load_db()
    entry = get_user(db, user_id)
    for sub in entry["pending"]:
        if sub["id"] == submission_id:
            sub["status"] = "confirmed"
            entry["balance"] += 200
            break
    save_db(db)

    await query.edit_message_text(f"Confirmed submission {submission_id}. User credited 200.")
    await context.bot.send_message(int(user_id), f"Your submission ({submission_id}) was confirmed! +200 credited.")

async def admin_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    submission_id = query.data.replace("admin_decline_", "")
    context.user_data["decline_submission_id"] = submission_id
    await query.edit_message_text(f"Declining {submission_id}. Reply with the reason:")
    return REASON

async def decline_reason_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    submission_id = context.user_data["decline_submission_id"]
    reason = update.message.text.strip()
    user_id = submission_id.split("-")[0]

    db = load_db()
    entry = get_user(db, user_id)
    for sub in entry["pending"]:
        if sub["id"] == submission_id:
            sub["status"] = f"declined: {reason}"
            break
    save_db(db)

    await update.message.reply_text(f"Declined {submission_id}.")
    await context.bot.send_message(int(user_id), f"Failed: {reason}")
    return ConversationHandler.END

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = load_db()
    entry = get_user(db, query.from_user.id)
    save_db(db)
    await query.edit_message_text(f"Your balance: {entry['balance']}")

async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = load_db()
    entry = get_user(db, query.from_user.id)
    save_db(db)
    pending_items = [s for s in entry["pending"] if s["status"] == "pending"]
    if not pending_items:
        await query.edit_message_text("No pending submissions.")
        return
    text = "Your pending submissions:\n\n" + "\n".join(
        f"- {s['id']} (Task ID: {s['task_id']})" for s in pending_items
    )
    await query.edit_message_text(text)

# ---------- withdraw flow ----------

async def withdraw_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = load_db()
    entry = get_user(db, query.from_user.id)
    save_db(db)

    if entry["bank"] is None:
        await query.edit_message_text("First, let's set up your bank details.\n\nPlease enter your account number:")
        context.user_data["bot_msg_id"] = query.message.message_id
        return ACC_NUMBER
    else:
        await query.edit_message_text(
            f"Bank: {entry['bank']['bank_name']}\n"
            f"Account number: {entry['bank']['acc_number']}\n"
            f"Account name: {entry['bank']['acc_name']}\n\n"
            f"Enter amount to withdraw:"
        )
        context.user_data["bot_msg_id"] = query.message.message_id
        return WD_AMOUNT

async def acc_number_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["acc_number"] = update.message.text.strip()
    await _advance(update, context, "Please enter your bank name:")
    return BANK_NAME

async def bank_name_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["bank_name"] = update.message.text.strip()
    await _advance(update, context, "Please enter the account name:")
    return ACC_NAME

async def acc_name_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["acc_name"] = update.message.text.strip()
    d = context.user_data
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Save", callback_data="bank_save"),
        InlineKeyboardButton("Cancel", callback_data="bank_cancel")
    ]])
    await _advance(
        update, context,
        f"Are you sure this is correct? Bank details can't be changed later.\n\n"
        f"Account number: {d['acc_number']}\n"
        f"Bank name: {d['bank_name']}\n"
        f"Account name: {d['acc_name']}",
        reply_markup=keyboard
    )
    return ConversationHandler.END

async def bank_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    d = context.user_data
    db = load_db()
    entry = get_user(db, query.from_user.id)
    entry["bank"] = {
        "acc_number": d["acc_number"],
        "bank_name": d["bank_name"],
        "acc_name": d["acc_name"]
    }
    save_db(db)
    await query.edit_message_text("Bank details saved. Tap Withdraw again to enter an amount.")

async def bank_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Cancelled.")

async def wd_amount_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_text = update.message.text.strip()
    db = load_db()
    entry = get_user(db, update.effective_user.id)

    try:
        amount = float(amount_text)
    except ValueError:
        await _advance(update, context, "Please enter a valid number for the amount:")
        return WD_AMOUNT

    if amount <= 0:
        await _advance(update, context, "Amount must be greater than 0. Enter amount to withdraw:")
        return WD_AMOUNT

    if amount > entry["balance"]:
        await _advance(
            update, context,
            f"Amount exceeds your balance ({entry['balance']}). Enter amount to withdraw:"
        )
        return WD_AMOUNT

    context.user_data["wd_amount"] = amount_text
    save_db(db)
    bank = entry["bank"]
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Confirm", callback_data="wd_confirm"),
        InlineKeyboardButton("Decline", callback_data="wd_decline")
    ]])
    await _advance(
        update, context,
        f"Please confirm your withdrawal of {amount} to:\n\n"
        f"Bank: {bank['bank_name']}\n"
        f"Account number: {bank['acc_number']}\n"
        f"Account name: {bank['acc_name']}",
        reply_markup=keyboard
    )
    return ConversationHandler.END

async def wd_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    amount_text = context.user_data.get("wd_amount", "0")
    amount = float(amount_text)

    db = load_db()
    entry = get_user(db, user.id)

    if amount > entry["balance"]:
        await query.edit_message_text("Amount exceeds your current balance. Withdrawal cancelled.")
        return

    entry["balance"] -= amount
    request_id = f"{user.id}-wd{len(entry['withdrawals'])+1}"
    entry["withdrawals"].append({
        "id": request_id,
        "amount": amount_text,
        "bank": entry["bank"],
        "status": "pending"
    })
    save_db(db)

    await query.edit_message_text(
        f"Withdrawal request sent. {amount_text} has been debited from your balance.\n"
        f"Status: pending."
    )

    bank = entry["bank"]
    admin_keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Confirm", callback_data=f"wd_admin_confirm_{request_id}"),
        InlineKeyboardButton("Decline", callback_data=f"wd_admin_decline_{request_id}")
    ]])
    await context.bot.send_message(
        ADMIN_ID,
        f"New withdrawal request from {user.id} (@{user.username}):\n\n"
        f"Amount: {amount_text}\n"
        f"Bank: {bank['bank_name']}\n"
        f"Account number: {bank['acc_number']}\n"
        f"Account name: {bank['acc_name']}\n\n"
        f"Request ID: {request_id}",
        reply_markup=admin_keyboard
    )

async def wd_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Withdrawal cancelled.")

async def wd_admin_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    request_id = query.data.replace("wd_admin_confirm_", "")
    user_id = request_id.split("-")[0]

    db = load_db()
    entry = get_user(db, user_id)
    amount = None
    for wd in entry["withdrawals"]:
        if wd["id"] == request_id:
            wd["status"] = "confirmed"
            amount = wd["amount"]
            break
    save_db(db)

    await query.edit_message_text(f"Confirmed withdrawal {request_id}.")
    await context.bot.send_message(
        int(user_id),
        f"Your withdrawal of {amount} is successful."
    )

async def wd_admin_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    request_id = query.data.replace("wd_admin_decline_", "")
    user_id = request_id.split("-")[0]

    db = load_db()
    entry = get_user(db, user_id)
    amount = None
    for wd in entry["withdrawals"]:
        if wd["id"] == request_id:
            wd["status"] = "declined"
            amount = float(wd["amount"])
            entry["balance"] += amount  # refund the debited amount
            break
    save_db(db)

    await query.edit_message_text(f"Declined withdrawal {request_id}. Amount refunded to user.")
    await context.bot.send_message(
        int(user_id),
        f"Your withdrawal of {amount} was declined and has been refunded to your balance."
    )

# ---------- admin ----------

async def admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [[
        InlineKeyboardButton("Accounts", callback_data="admin_accounts"),
        InlineKeyboardButton("Withdrawals", callback_data="admin_withdrawals")
    ]]
    await update.message.reply_text(
        "Admin panel:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def admin_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = load_db()
    lines = []
    for uid, entry in db.items():
        for sub in entry.get("pending", []):
            if sub.get("status") != "pending":
                continue
            lines.append(
                f"User {uid} | Task ID: {sub.get('task_id', '-')} | Email: {sub.get('email', '-')} | "
                f"Username: {sub.get('username', '-')} | ID: {sub.get('id_number', '-')}"
            )
    text = "Pending accounts:\n\n" + ("\n".join(lines) if lines else "None pending.")
    await query.edit_message_text(text)

async def admin_withdrawals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = load_db()
    lines = []
    for uid, entry in db.items():
        for wd in entry.get("withdrawals", []):
            if wd.get("status") != "pending":
                continue
            bank = wd.get("bank") or {}
            lines.append(
                f"User {uid} | Amount: {wd.get('amount', '-')} | Bank: {bank.get('bank_name', '-')} | "
                f"Acc: {bank.get('acc_number', '-')} | Name: {bank.get('acc_name', '-')}"
            )
    text = "Pending withdrawals:\n\n" + ("\n".join(lines) if lines else "None pending.")
    await query.edit_message_text(text)

# ---------- app setup ----------

app = Application.builder().token(BOT_TOKEN).build()
app.add_handler(CommandHandler("start", start))

submit_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(submit_start, pattern="^submit$")],
    states={
        TASK_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, task_id_received)],
        EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, email_received)],
        USERNAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, username_received)],
        ID_NUMBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, id_number_received)],
    },
    fallbacks=[],
)
app.add_handler(submit_conv)

app.add_handler(CallbackQueryHandler(sub_accept, pattern="^sub_accept$"))
app.add_handler(CallbackQueryHandler(sub_decline, pattern="^sub_decline$"))
app.add_handler(CallbackQueryHandler(admin_confirm, pattern="^admin_confirm_"))

decline_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(admin_decline, pattern="^admin_decline_")],
    states={
        REASON: [MessageHandler(filters.TEXT & ~filters.COMMAND, decline_reason_received)],
    },
    fallbacks=[],
)
app.add_handler(decline_conv)

app.add_handler(CallbackQueryHandler(balance, pattern="^balance$"))
app.add_handler(CallbackQueryHandler(pending, pattern="^pending$"))

withdraw_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(withdraw_start, pattern="^withdraw$")],
    states={
        ACC_NUMBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, acc_number_received)],
        BANK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, bank_name_received)],
        ACC_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, acc_name_received)],
        WD_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, wd_amount_received)],
    },
    fallbacks=[],
)
app.add_handler(withdraw_conv)

app.add_handler(CallbackQueryHandler(bank_save, pattern="^bank_save$"))
app.add_handler(CallbackQueryHandler(bank_cancel, pattern="^bank_cancel$"))
app.add_handler(CallbackQueryHandler(wd_confirm, pattern="^wd_confirm$"))
app.add_handler(CallbackQueryHandler(wd_decline, pattern="^wd_decline$"))
app.add_handler(CallbackQueryHandler(wd_admin_confirm, pattern="^wd_admin_confirm_"))
app.add_handler(CallbackQueryHandler(wd_admin_decline, pattern="^wd_admin_decline_"))

app.add_handler(CallbackQueryHandler(admin_accounts, pattern="^admin_accounts$"))
app.add_handler(CallbackQueryHandler(admin_withdrawals, pattern="^admin_withdrawals$"))

print("Bot running...")
app.run_polling()
