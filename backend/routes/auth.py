import bcrypt
import jwt
import os
import datetime
from flask import Blueprint, request, jsonify
from utils.db import get_db

auth_bp = Blueprint('auth', __name__)

# ── SIGN UP ──────────────────────────────────────────────────────────────────
@auth_bp.route('/signup', methods=['POST'])
def signup():
    data = request.get_json()

    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    # Validate
    if not email or not password:
        return jsonify({'error': 'Email and password are required'}), 400

    if len(password) < 8:
        return jsonify({'error': 'Password must be at least 8 characters'}), 400

    # Hash password — never store plain text
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    # Trial ends 14 days from now
    trial_ends_at = datetime.datetime.utcnow() + datetime.timedelta(days=14)

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, trial_ends_at, subscription_status)
            VALUES (%s, %s, %s, 'trial')
            RETURNING id
            """,
            (email, password_hash, trial_ends_at)
        )
        user_id = cur.fetchone()[0]
        conn.commit()

        return jsonify({
            'message': 'Account created successfully',
            'user_id': user_id
        }), 201

    except Exception as e:
        conn.rollback()
        if 'unique' in str(e).lower():
            return jsonify({'error': 'Email already registered'}), 409
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── LOGIN ─────────────────────────────────────────────────────────────────────
@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()

    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return jsonify({'error': 'Email and password are required'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        # Get user
        cur.execute(
            "SELECT id, password_hash, subscription_status, trial_ends_at, subscription_ends_at, grace_period_ends_at FROM users WHERE email = %s",
            (email,)
        )
        user = cur.fetchone()

        # Same error message whether email or password is wrong
        # — never tell attacker which one failed (security)
        if not user:
            return jsonify({'error': 'Invalid email or password'}), 401

        user_id, password_hash, sub_status, trial_ends, sub_ends, grace_ends = user

        # Verify password
        if not bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8')):
            return jsonify({'error': 'Invalid email or password'}), 401

        # Check subscription status
        now = datetime.datetime.utcnow()

        if sub_status == 'trial' and trial_ends and now > trial_ends:
            return jsonify({'error': 'Trial expired', 'code': 'TRIAL_EXPIRED'}), 403

        if sub_status == 'expired':
            if grace_ends and now <= grace_ends:
                # In grace period — allow login but flag it
                pass
            else:
                return jsonify({'error': 'Subscription expired', 'code': 'SUB_EXPIRED'}), 403

        # Get company_id
        cur.execute("SELECT id FROM companies WHERE user_id = %s", (user_id,))
        company = cur.fetchone()
        company_id = company[0] if company else None

        # Generate JWT — expires in 24 hours
        token = jwt.encode({
            'user_id':    user_id,
            'company_id': company_id,
            'exp':        datetime.datetime.utcnow() + datetime.timedelta(hours=24)
        }, os.getenv('JWT_SECRET'), algorithm='HS256')

        return jsonify({
            'token':      token,
            'user_id':    user_id,
            'company_id': company_id,
            'sub_status': sub_status
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── COMPANY SETUP ─────────────────────────────────────────────────────────────
@auth_bp.route('/company/setup', methods=['POST'])
def company_setup():
    from utils.auth_middleware import token_required

    token = request.headers.get('Authorization', '').replace('Bearer ', '')
    if not token:
        return jsonify({'error': 'Token required'}), 401

    try:
        data_token = jwt.decode(token, os.getenv('JWT_SECRET'), algorithms=['HS256'])
        user_id    = data_token['user_id']
    except:
        return jsonify({'error': 'Invalid token'}), 401

    data = request.get_json()

    name                = data.get('name', '').strip()
    default_currency    = data.get('default_currency', 'SAR')
    default_tax_rate    = data.get('default_tax_rate', 15.00)
    language            = data.get('language', 'ar')
    address             = data.get('address', '')
    phone               = data.get('phone', '')
    email               = data.get('email', '')
    website             = data.get('website', '')
    commercial_register = data.get('commercial_register', '')
    tax_card_number     = data.get('tax_card_number', '')

    if not name:
        return jsonify({'error': 'Company name is required'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO companies (
                user_id, name, default_currency, default_tax_rate,
                language, address, phone, email, website,
                commercial_register, tax_card_number
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (user_id, name, default_currency, default_tax_rate,
             language, address, phone, email, website,
             commercial_register, tax_card_number)
        )
        company_id = cur.fetchone()[0]
        conn.commit()

        return jsonify({
            'message':    'Company setup complete',
            'company_id': company_id
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()