import datetime
from flask import Blueprint, request, jsonify
from utils.db import get_db
from utils.auth_middleware import token_required

clients_bp = Blueprint('clients', __name__)

# ── GET ALL CLIENTS ───────────────────────────────────────────────────────────
@clients_bp.route('/', methods=['GET'])
@token_required
def get_clients():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, name, email, phone, address, country, created_at
            FROM clients
            WHERE company_id = %s
            ORDER BY created_at DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        clients = [{
            'id':         r[0],
            'name':       r[1],
            'email':      r[2],
            'phone':      r[3],
            'address':    r[4],
            'country':    r[5],
            'created_at': r[6].isoformat() if r[6] else None
        } for r in rows]

        return jsonify(clients), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── GET SINGLE CLIENT ─────────────────────────────────────────────────────────
@clients_bp.route('/<int:client_id>', methods=['GET'])
@token_required
def get_client(client_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, name, email, phone, address, country, created_at
            FROM clients
            WHERE id = %s AND company_id = %s
            """,
            (client_id, request.company_id)
        )
        r = cur.fetchone()

        if not r:
            return jsonify({'error': 'Client not found'}), 404

        return jsonify({
            'id':         r[0],
            'name':       r[1],
            'email':      r[2],
            'phone':      r[3],
            'address':    r[4],
            'country':    r[5],
            'created_at': r[6].isoformat() if r[6] else None
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── CREATE CLIENT ─────────────────────────────────────────────────────────────
@clients_bp.route('/', methods=['POST'])
@token_required
def create_client():
    data = request.get_json()

    name    = data.get('name', '').strip()
    email   = data.get('email', '').strip().lower()
    phone   = data.get('phone', '').strip()
    address = data.get('address', '').strip()
    country = data.get('country', '').strip()

    if not name:
        return jsonify({'error': 'Client name is required'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO clients (company_id, name, email, phone, address, country)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (request.company_id, name, email, phone, address, country)
        )
        client_id = cur.fetchone()[0]
        conn.commit()

        return jsonify({
            'message':   'Client created',
            'client_id': client_id
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── UPDATE CLIENT ─────────────────────────────────────────────────────────────
@clients_bp.route('/<int:client_id>', methods=['PUT'])
@token_required
def update_client(client_id):
    data = request.get_json()

    name    = data.get('name', '').strip()
    email   = data.get('email', '').strip().lower()
    phone   = data.get('phone', '').strip()
    address = data.get('address', '').strip()
    country = data.get('country', '').strip()

    if not name:
        return jsonify({'error': 'Client name is required'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        # Security — company_id check ensures user can only update their own clients
        cur.execute(
            """
            UPDATE clients
            SET name=%s, email=%s, phone=%s, address=%s, country=%s
            WHERE id=%s AND company_id=%s
            """,
            (name, email, phone, address, country, client_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Client not found'}), 404

        conn.commit()
        return jsonify({'message': 'Client updated'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── DELETE CLIENT ─────────────────────────────────────────────────────────────
@clients_bp.route('/<int:client_id>', methods=['DELETE'])
@token_required
def delete_client(client_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "DELETE FROM clients WHERE id=%s AND company_id=%s",
            (client_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Client not found'}), 404

        conn.commit()
        return jsonify({'message': 'Client deleted'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── GET CLIENT HISTORY ────────────────────────────────────────────────────────
@clients_bp.route('/<int:client_id>/history', methods=['GET'])
@token_required
def get_client_history(client_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        # Verify client belongs to this company
        cur.execute(
            "SELECT id FROM clients WHERE id=%s AND company_id=%s",
            (client_id, request.company_id)
        )
        if not cur.fetchone():
            return jsonify({'error': 'Client not found'}), 404

        # Get quotes
        cur.execute(
            """
            SELECT id, number, status, total, currency, created_at
            FROM quotes
            WHERE client_id=%s AND company_id=%s
            ORDER BY created_at DESC
            """,
            (client_id, request.company_id)
        )
        quotes = [{
            'id':         r[0],
            'number':     r[1],
            'status':     r[2],
            'total':      float(r[3]),
            'currency':   r[4],
            'created_at': r[5].isoformat() if r[5] else None,
            'type':       'quote'
        } for r in cur.fetchall()]

        # Get invoices
        cur.execute(
            """
            SELECT id, number, status, total, currency, created_at
            FROM invoices
            WHERE client_id=%s AND company_id=%s
            ORDER BY created_at DESC
            """,
            (client_id, request.company_id)
        )
        invoices = [{
            'id':         r[0],
            'number':     r[1],
            'status':     r[2],
            'total':      float(r[3]),
            'currency':   r[4],
            'created_at': r[5].isoformat() if r[5] else None,
            'type':       'invoice'
        } for r in cur.fetchall()]

        return jsonify({
            'quotes':   quotes,
            'invoices': invoices
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()