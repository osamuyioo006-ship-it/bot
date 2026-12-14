import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters, ConversationHandler
)
from telegram.error import BadRequest

import db

BOT_TOKEN = "8728533717:AAEBua2R-7XtXe5ae85GrLAcVhAm-xds9c4"  #  # from @BotFather
ADMIN_ID = 8038576832  # your Telegram user ID

(TASK_ID, EMAIL, USERNAME, ID_NUMBER, REASON,
 ACC_NUMBER, BANK_NAME, ACC_NAME, WD_AMOUNT, BROADCAST_MSG, SUGGESTION_MSG,
 ADD_USER_ID, ADD_AMOUNT, SUB_USER_ID, SUB_AMOUNT, ECONOMY_RATE) = range(16)

REFERRAL_PERCENT = 0.30
TZ = ZoneInfo("Africa/Lagos")

def is_withdrawal_open():
    now = datetime.now(TZ)
    # scheduled window: Saturday (5) or Sunday (6), 9pm-10pm
    if now.weekday() in (5, 6) and 21 <= now.hour < 22:
        return True
    # temporary admin override
    override = db.get_setting("withdrawal_override_until")
    if override:
        try:
            override_time = datetime.fromisoformat(override)
            if now < override_time:
                return True
        except ValueError:
            pass
    return False

# ---------- user /start ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await admin_start(update, context)
        return

    user_id = update.effective_user.id
    existing = db.get_all_user_ids()
    is_new = user_id not in existing

    referred_by = None
    if is_new and context.args:
        ref_code = context.args[0]
        referrer_id = db.get_user_id_by_referral_code(ref_code)
        if referrer_id and referrer_id != user_id:
            referred_by = referrer_id

    db.ensure_user(user_id, referred_by=referred_by, username=update.effective_user.username)

    keyboard = [
        [InlineKeyboardButton("Submit", callback_data="submit"),
         InlineKeyboardButton("Balance", callback_data="balance")],
        [InlineKeyboardButton("Pending", callback_data="pending"),
         InlineKeyboardButton("Withdraw", callback_data="withdraw")],
        [InlineKeyboardButton("Suggestion", callback_data="suggestion"),
         InlineKeyboardButton("Referral", callback_data="referral_btn")]
    ]
    msg = await update.message.reply_text(
        "Welcome! What would you like to do?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    context.user_data["bot_msg_id"] = msg.message_id

async def referral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    db.ensure_user(user_id)
    code = db.get_referral_code(user_id)
    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={code}"
    await update.message.reply_text(
        f"Your referral link:\n{link}\n\n"
        f"You earn {int(REFERRAL_PERCENT*100)}% of everything your invitees earn, for as long as they're active."
    )

# ---------- submit flow ----------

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
    await _advance(update, context, "Please enter your recovery:")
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

    submission_id = f"{user.id}-{uuid.uuid4().hex[:8]}"
    db.add_submission(submission_id, user.id, d["task_id"], d["email"], d["username"], d["id_number"])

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
        f"recovery: {d['id_number']}\n\n"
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
    sub = db.get_submission(submission_id)
    if not sub:
        await query.edit_message_text("Submission not found.")
        return

    db.set_submission_status(submission_id, "confirmed")
    payout = int(db.get_setting("economy_rate", "200"))
    db.adjust_balance(sub["user_id"], payout)

    referrer_id = db.get_referred_by(sub["user_id"])
    if referrer_id:
        commission = round(payout * REFERRAL_PERCENT, 2)
        db.adjust_balance(referrer_id, commission)
        try:
            await context.bot.send_message(
                referrer_id,
                f"You earned {commission} referral commission from an invitee's payout."
            )
        except Exception:
            pass

    await query.edit_message_text(f"Confirmed submission {submission_id}. User credited {payout}.")
    await context.bot.send_message(sub["user_id"], f"Your submission ({submission_id}) was confirmed! +{payout} credited.")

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
    sub = db.get_submission(submission_id)
    if sub:
        db.set_submission_status(submission_id, f"declined: {reason}")
        await context.bot.send_message(sub["user_id"], f"Failed: {reason}")
    await update.message.reply_text(f"Declined {submission_id}.")
    return ConversationHandler.END

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    row = db.get_user_row(query.from_user.id)
    await query.edit_message_text(f"Your balance: {row['balance']}")

async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    items = db.get_pending_submissions(user_id=query.from_user.id)
    if not items:
        await query.edit_message_text("No pending submissions.")
        return
    text = "Your pending submissions:\n\n" + "\n".join(
        f"- {s['id']} (Task ID: {s['task_id']})" for s in items
    )
    await query.edit_message_text(text)

# ---------- withdraw flow ----------

async def withdraw_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not is_withdrawal_open():
        await query.edit_message_text(
            "Withdrawals are only open 9pm-10pm on Saturdays and Sundays. Please check back then."
        )
        return ConversationHandler.END

    row = db.get_user_row(query.from_user.id)

    if row["acc_number"] is None:
        await query.edit_message_text("First, let's set up your bank details.\n\nPlease enter your account number:")
        context.user_data["bot_msg_id"] = query.message.message_id
        return ACC_NUMBER
    else:
        await query.edit_message_text(
            f"Bank: {row['bank_name']}\n"
            f"Account number: {row['acc_number']}\n"
            f"Account name: {row['acc_name']}\n\n"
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
    db.set_bank(query.from_user.id, d["acc_number"], d["bank_name"], d["acc_name"])
    await query.edit_message_text("Bank details saved. Tap Withdraw again to enter an amount.")

async def bank_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Cancelled.")

async def wd_amount_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_text = update.message.text.strip()
    row = db.get_user_row(update.effective_user.id)

    try:
        amount = float(amount_text)
    except ValueError:
        await _advance(update, context, "Please enter a valid number for the amount:")
        return WD_AMOUNT

    if amount <= 0:
        await _advance(update, context, "Amount must be greater than 0. Enter amount to withdraw:")
        return WD_AMOUNT

    if amount > float(row["balance"]):
        await _advance(
            update, context,
            f"Amount exceeds your balance ({row['balance']}). Enter amount to withdraw:"
        )
        return WD_AMOUNT

    context.user_data["wd_amount"] = amount_text
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Confirm", callback_data="wd_confirm"),
        InlineKeyboardButton("Decline", callback_data="wd_decline")
    ]])
    await _advance(
        update, context,
        f"Please confirm your withdrawal of {amount_text} to:\n\n"
        f"Bank: {row['bank_name']}\n"
        f"Account number: {row['acc_number']}\n"
        f"Account name: {row['acc_name']}",
        reply_markup=keyboard
    )
    return ConversationHandler.END

async def wd_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not is_withdrawal_open():
        await query.edit_message_text("Withdrawals just closed. Please try again during the open window.")
        return

    user = query.from_user
    amount_text = context.user_data.get("wd_amount", "0")
    amount = float(amount_text)

    row = db.get_user_row(user.id)
    if amount > float(row["balance"]):
        await query.edit_message_text("Amount exceeds your current balance. Withdrawal cancelled.")
        return

    db.adjust_balance(user.id, -amount)
    request_id = f"{user.id}-{uuid.uuid4().hex[:8]}"
    db.add_withdrawal(request_id, user.id, amount, row["bank_name"], row["acc_number"], row["acc_name"])

    await query.edit_message_text(
        f"Withdrawal request sent. {amount_text} has been debited from your balance.\n"
        f"Status: pending."
    )

    admin_keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Confirm", callback_data=f"wd_admin_confirm_{request_id}"),
        InlineKeyboardButton("Decline", callback_data=f"wd_admin_decline_{request_id}")
    ]])
    await context.bot.send_message(
        ADMIN_ID,
        f"New withdrawal request from {user.id} (@{user.username}):\n\n"
        f"Amount: {amount_text}\n"
        f"Bank: {row['bank_name']}\n"
        f"Account number: {row['acc_number']}\n"
        f"Account name: {row['acc_name']}\n\n"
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
    wd = db.get_withdrawal(request_id)
    if not wd:
        await query.edit_message_text("Request not found.")
        return
    db.set_withdrawal_status(request_id, "confirmed")
    await query.edit_message_text(f"Confirmed withdrawal {request_id}.")
    await context.bot.send_message(wd["user_id"], f"Your withdrawal of {wd['amount']} is successful.")

async def wd_admin_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    request_id = query.data.replace("wd_admin_decline_", "")
    wd = db.get_withdrawal(request_id)
    if not wd:
        await query.edit_message_text("Request not found.")
        return
    db.set_withdrawal_status(request_id, "declined")
    db.adjust_balance(wd["user_id"], float(wd["amount"]))  # refund
    await query.edit_message_text(f"Declined withdrawal {request_id}. Amount refunded to user.")
    await context.bot.send_message(wd["user_id"], f"Your withdrawal of {wd['amount']} was declined and has been refunded to your balance.")

# ---------- admin ----------

async def admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("Accounts", callback_data="admin_accounts"),
         InlineKeyboardButton("Withdrawals", callback_data="admin_withdrawals")],
        [InlineKeyboardButton("Broadcast", callback_data="admin_broadcast"),
         InlineKeyboardButton("User Balances", callback_data="admin_userbalance")],
        [InlineKeyboardButton("Add Balance", callback_data="admin_add_balance"),
         InlineKeyboardButton("Subtract Balance", callback_data="admin_subtract_balance")],
        [InlineKeyboardButton("Open Withdrawal (1hr)", callback_data="admin_open_withdrawal"),
         InlineKeyboardButton("Set Economy Rate", callback_data="admin_economy")]
    ]
    await update.message.reply_text(
        "Admin panel:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def userbalance_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    users = db.get_all_users_with_balance()
    if not users:
        await query.edit_message_text("No users yet.")
        return
    lines = [
        f"{u['user_id']} (@{u['username']}): {u['balance']}" if u['username']
        else f"{u['user_id']} (no username): {u['balance']}"
        for u in users
    ]
    await query.edit_message_text("All user balances:\n\n" + "\n".join(lines))

async def add_balance_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Enter the user ID to credit:")
    return ADD_USER_ID

async def add_balance_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        context.user_data["target_id"] = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("Please enter a valid numeric user ID:")
        return ADD_USER_ID
    await update.message.reply_text("Enter the amount to add:")
    return ADD_AMOUNT

async def add_balance_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("Please enter a valid number:")
        return ADD_AMOUNT
    target_id = context.user_data["target_id"]
    db.ensure_user(target_id)
    db.adjust_balance(target_id, amount)
    await update.message.reply_text(f"Added {amount} to user {target_id}.")
    try:
        await context.bot.send_message(target_id, f"Your balance was credited {amount} by the admin.")
    except Exception:
        pass
    return ConversationHandler.END

async def subtract_balance_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Enter the user ID to debit:")
    return SUB_USER_ID

async def subtract_balance_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        context.user_data["target_id"] = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("Please enter a valid numeric user ID:")
        return SUB_USER_ID
    await update.message.reply_text("Enter the amount to subtract:")
    return SUB_AMOUNT

async def subtract_balance_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("Please enter a valid number:")
        return SUB_AMOUNT
    target_id = context.user_data["target_id"]
    db.ensure_user(target_id)
    db.adjust_balance(target_id, -amount)
    await update.message.reply_text(f"Subtracted {amount} from user {target_id}.")
    try:
        await context.bot.send_message(target_id, f"Your balance was debited {amount} by the admin.")
    except Exception:
        pass
    return ConversationHandler.END

async def admin_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    items = db.get_pending_submissions()
    lines = [
        f"User {s['user_id']} | Task ID: {s['task_id']} | Email: {s['email']} | "
        f"Username: {s['username']} | ID: {s['id_number']}"
        for s in items
    ]
    text = "Pending accounts:\n\n" + ("\n".join(lines) if lines else "None pending.")
    await query.edit_message_text(text)

async def admin_withdrawals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    items = db.get_pending_withdrawals()
    lines = [
        f"User {w['user_id']} | Amount: {w['amount']} | Bank: {w['bank_name']} | "
        f"Acc: {w['acc_number']} | Name: {w['acc_name']}"
        for w in items
    ]
    text = "Pending withdrawals:\n\n" + ("\n".join(lines) if lines else "None pending.")
    await query.edit_message_text(text)

async def referral_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    db.ensure_user(user_id, username=query.from_user.username)
    code = db.get_referral_code(user_id)
    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={code}"
    await query.edit_message_text(
        f"Your referral link:\n{link}\n\n"
        f"You earn {int(REFERRAL_PERCENT*100)}% of everything your invitees earn, for as long as they're active."
    )

async def suggestion_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("What update or feature would you like to suggest?")
    return SUGGESTION_MSG

async def suggestion_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = update.message.text
    await context.bot.send_message(
        ADMIN_ID,
        f"Suggestion from {user.id} (@{user.username}):\n\n{text}"
    )
    await update.message.reply_text("Thanks! Your suggestion has been sent to the admin.")
    return ConversationHandler.END

async def broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return ConversationHandler.END
    await update.message.reply_text("Please input your broadcast message:")
    return BROADCAST_MSG

async def broadcast_start_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != ADMIN_ID:
        return ConversationHandler.END
    await query.edit_message_text("Please input your broadcast message:")
    return BROADCAST_MSG

async def broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text
    user_ids = db.get_all_user_ids()
    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await context.bot.send_message(uid, message)
            sent += 1
        except Exception:
            failed += 1
    await update.message.reply_text(f"Broadcast sent to {sent} users ({failed} failed).")
    return ConversationHandler.END

async def userbalance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    users = db.get_all_users_with_balance()
    if not users:
        await update.message.reply_text("No users yet.")
        return
    lines = [
        f"{u['user_id']} (@{u['username']}): {u['balance']}" if u['username']
        else f"{u['user_id']} (no username): {u['balance']}"
        for u in users
    ]
    await update.message.reply_text("All user balances:\n\n" + "\n".join(lines))

async def add_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if len(context.args) != 2:
        await update.message.reply_text("Usage: /add <user_id> <amount>")
        return
    try:
        target_id = int(context.args[0])
        amount = float(context.args[1])
    except ValueError:
        await update.message.reply_text("user_id and amount must be numbers.")
        return
    db.ensure_user(target_id)
    db.adjust_balance(target_id, amount)
    await update.message.reply_text(f"Added {amount} to user {target_id}.")
    try:
        await context.bot.send_message(target_id, f"Your balance was credited {amount} by the admin.")
    except Exception:
        pass

async def subtract_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if len(context.args) != 2:
        await update.message.reply_text("Usage: /subtract <user_id> <amount>")
        return
    try:
        target_id = int(context.args[0])
        amount = float(context.args[1])
    except ValueError:
        await update.message.reply_text("user_id and amount must be numbers.")
        return
    db.ensure_user(target_id)
    db.adjust_balance(target_id, -amount)
    await update.message.reply_text(f"Subtracted {amount} from user {target_id}.")
    try:
        await context.bot.send_message(target_id, f"Your balance was debited {amount} by the admin.")
    except Exception:
        pass

async def open_withdrawal_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    now = datetime.now(TZ)
    override_until = now + timedelta(hours=1)
    db.set_setting("withdrawal_override_until", override_until.isoformat())

    await query.edit_message_text("Withdrawal window opened for the next 1 hour.")

    user_ids = db.get_all_user_ids()
    for uid in user_ids:
        try:
            await context.bot.send_message(uid, "Withdrawal is currently open for the next one hour.")
        except Exception:
            pass

async def economy_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    current = db.get_setting("economy_rate", "200")
    await query.edit_message_text(f"Current payout rate: {current}.\nEnter new rate:")
    return ECONOMY_RATE

async def economy_rate_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        rate = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("Amount must be a whole number. Enter new rate:")
        return ECONOMY_RATE
    db.set_setting("economy_rate", str(rate))
    await update.message.reply_text(f"Payout rate set to {rate}.")
    return ConversationHandler.END

async def open_withdrawal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    now = datetime.now(TZ)
    override_until = now + timedelta(hours=1)
    db.set_setting("withdrawal_override_until", override_until.isoformat())

    await update.message.reply_text("Withdrawal window opened for the next 1 hour.")

    user_ids = db.get_all_user_ids()
    sent = 0
    for uid in user_ids:
        try:
            await context.bot.send_message(uid, "Withdrawal is currently open for the next one hour.")
            sent += 1
        except Exception:
            pass

async def economy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if len(context.args) != 1:
        current = db.get_setting("economy_rate", "200")
        await update.message.reply_text(f"Current payout rate: {current}.\nUsage: /economy <amount>")
        return
    try:
        rate = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Amount must be a whole number.")
        return
    db.set_setting("economy_rate", str(rate))
    await update.message.reply_text(f"Payout rate set to {rate}. Submissions confirmed from now on will pay {rate}.")

# ---------- app setup ----------

db.init_db()

app = Application.builder().token(BOT_TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("referral", referral))
app.add_handler(CommandHandler("userbalance", userbalance))
app.add_handler(CommandHandler("add", add_balance))
app.add_handler(CommandHandler("subtract", subtract_balance))
app.add_handler(CommandHandler("open_withdrawal", open_withdrawal))
app.add_handler(CommandHandler("economy", economy))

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
app.add_handler(CallbackQueryHandler(userbalance_button, pattern="^admin_userbalance$"))
app.add_handler(CallbackQueryHandler(referral_button, pattern="^referral_btn$"))
app.add_handler(CallbackQueryHandler(open_withdrawal_button, pattern="^admin_open_withdrawal$"))

economy_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(economy_start, pattern="^admin_economy$")],
    states={
        ECONOMY_RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, economy_rate_received)],
    },
    fallbacks=[],
)
app.add_handler(economy_conv)

add_balance_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(add_balance_start, pattern="^admin_add_balance$")],
    states={
        ADD_USER_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_balance_user_id)],
        ADD_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_balance_amount)],
    },
    fallbacks=[],
)
app.add_handler(add_balance_conv)

subtract_balance_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(subtract_balance_start, pattern="^admin_subtract_balance$")],
    states={
        SUB_USER_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, subtract_balance_user_id)],
        SUB_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, subtract_balance_amount)],
    },
    fallbacks=[],
)
app.add_handler(subtract_balance_conv)

broadcast_conv = ConversationHandler(
    entry_points=[
        CommandHandler("broadcast", broadcast_start),
        CallbackQueryHandler(broadcast_start_button, pattern="^admin_broadcast$"),
    ],
    states={
        BROADCAST_MSG: [MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_send)],
    },
    fallbacks=[],
)
app.add_handler(broadcast_conv)

suggestion_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(suggestion_start, pattern="^suggestion$")],
    states={
        SUGGESTION_MSG: [MessageHandler(filters.TEXT & ~filters.COMMAND, suggestion_received)],
    },
    fallbacks=[],
)
app.add_handler(suggestion_conv)

print("Bot running...")
app.run_polling()
