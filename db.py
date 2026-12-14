import os
import json
import uuid
import psycopg2
import psycopg2.extras

def get_conn():
    url = os.environ["DATABASE_URL"]
    return psycopg2.connect(url)

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            balance NUMERIC DEFAULT 0,
            acc_number TEXT,
            bank_name TEXT,
            acc_name TEXT,
            referral_code TEXT UNIQUE,
            referred_by BIGINT,
            username TEXT
        )
    """)
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by BIGINT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS submissions (
            id TEXT PRIMARY KEY,
            user_id BIGINT,
            task_id TEXT,
            email TEXT,
            username TEXT,
            id_number TEXT,
            status TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id TEXT PRIMARY KEY,
            user_id BIGINT,
            amount NUMERIC,
            bank_name TEXT,
            acc_number TEXT,
            acc_name TEXT,
            status TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

def ensure_user(user_id, referred_by=None, username=None):
    conn = get_conn()
    cur = conn.cursor()
    ref_code = uuid.uuid4().hex[:10]
    cur.execute(
        "INSERT INTO users (user_id, referral_code, referred_by, username) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (user_id) DO NOTHING",
        (user_id, ref_code, referred_by, username)
    )
    if username is not None:
        cur.execute("UPDATE users SET username = %s WHERE user_id = %s", (username, user_id))
    conn.commit()
    cur.close()
    conn.close()

def get_referral_code(user_id):
    row = get_user_row(user_id)
    return row["referral_code"]

def get_user_id_by_referral_code(code):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE referral_code = %s", (code,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row[0] if row else None

def get_referred_by(user_id):
    row = get_user_row(user_id)
    return row["referred_by"]

def get_user_row(user_id):
    ensure_user(user_id)
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT * FROM users WHERE user_id = %s", (user_id,))
    row = dict(cur.fetchone())
    cur.close()
    conn.close()
    return row

def set_balance(user_id, new_balance):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET balance = %s WHERE user_id = %s", (new_balance, user_id))
    conn.commit()
    cur.close()
    conn.close()

def adjust_balance(user_id, delta):
    ensure_user(user_id)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET balance = balance + %s WHERE user_id = %s", (delta, user_id))
    conn.commit()
    cur.close()
    conn.close()

def set_bank(user_id, acc_number, bank_name, acc_name):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET acc_number = %s, bank_name = %s, acc_name = %s WHERE user_id = %s",
        (acc_number, bank_name, acc_name, user_id)
    )
    conn.commit()
    cur.close()
    conn.close()

def add_submission(sub_id, user_id, task_id, email, username, id_number):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO submissions (id, user_id, task_id, email, username, id_number, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'pending')",
        (sub_id, user_id, task_id, email, username, id_number)
    )
    conn.commit()
    cur.close()
    conn.close()

def get_submission(sub_id):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT * FROM submissions WHERE id = %s", (sub_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return dict(row) if row else None

def set_submission_status(sub_id, status):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE submissions SET status = %s WHERE id = %s", (status, sub_id))
    conn.commit()
    cur.close()
    conn.close()

def get_pending_submissions(user_id=None):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if user_id is not None:
        cur.execute("SELECT * FROM submissions WHERE status = 'pending' AND user_id = %s", (user_id,))
    else:
        cur.execute("SELECT * FROM submissions WHERE status = 'pending'")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return rows

def add_withdrawal(wd_id, user_id, amount, bank_name, acc_number, acc_name):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO withdrawals (id, user_id, amount, bank_name, acc_number, acc_name, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'pending')",
        (wd_id, user_id, amount, bank_name, acc_number, acc_name)
    )
    conn.commit()
    cur.close()
    conn.close()

def get_withdrawal(wd_id):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT * FROM withdrawals WHERE id = %s", (wd_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return dict(row) if row else None

def set_withdrawal_status(wd_id, status):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE withdrawals SET status = %s WHERE id = %s", (status, wd_id))
    conn.commit()
    cur.close()
    conn.close()

def get_pending_withdrawals():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT * FROM withdrawals WHERE status = 'pending'")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return rows

def count_submissions(user_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM submissions WHERE user_id = %s", (user_id,))
    n = cur.fetchone()[0]
    cur.close()
    conn.close()
    return n

def count_withdrawals(user_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM withdrawals WHERE user_id = %s", (user_id,))
    n = cur.fetchone()[0]
    cur.close()
    conn.close()
    return n

def get_all_user_ids():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    ids = [r[0] for r in cur.fetchall()]
    cur.close()
    conn.close()
    return ids

def get_all_users_with_balance():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT user_id, username, balance FROM users ORDER BY user_id")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return rows

def get_setting(key, default=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = %s", (key,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row[0] if row else default

def set_setting(key, value):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO settings (key, value) VALUES (%s, %s) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (key, str(value))
    )
    conn.commit()
    cur.close()
    conn.close()
