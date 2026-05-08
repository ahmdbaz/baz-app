from flask import Blueprint, request, jsonify
from utils.db import get_db
from utils.auth_middleware import token_required
import datetime

quotes_bp = Blueprint('quotes', __name__)

def get_next_quote_number(cur, company_id):
    cur.execute(
        "SELECT COUNT(*) FROM quotes WHERE company_id = %s",
        (company_id,)
    )
    count = cur.fetchone()[0]
    cur.execute(
        "SELECT quote_prefix FROM companies WHERE id = %s",
        (company_id,)
    )
    prefix = cur.fetchone()[0] or 'QUO-'
    return f"{prefix}{str(count + 1).zfill(3)}"

def calculate_totals(items, tax_rate):
    subtotal = sum(item['quantity'] * item['unit_price'] for item in items)
    tax_amount = round(subtotal * (tax_rate / 100), 2)
    total = round(subtotal + tax_amount, 2)
    return round(subtotal, 2), tax_amount, total

# ── GET ALL QUOTES ────────────────────────────────────────────────────────────
@quotes_bp.route('/', methods=['GET'])
@token_required
def get_quotes():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT q.id, q.number, q.status, q.total, q.currency,
                   q.expiry_date, q.created_at, c.name as client_name
            FROM quotes q
            LEFT JOIN clients c ON q.client_id = c.id
            WHERE q.company_id = %s
            ORDER BY q.created_at DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        quotes = [{
            'id':          r[0],
            'number':      r[1],
            'status':      r[2],
            'total':       float(r[3]),
            'currency':    r[4],
            'expiry_date': r[5].isoformat() if r[5] else None,
            'created_at':  r[6].isoformat() if r[6] else None,
            'client_name': r[7]
        } for r in rows]

        return jsonify(quotes), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── GET SINGLE QUOTE ──────────────────────────────────────────────────────────
@quotes_bp.route('/<int:quote_id>', methods=['GET'])
@token_required
def get_quote(quote_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT q.id, q.number, q.status, q.subtotal, q.tax_rate,
                   q.tax_amount, q.total, q.currency, q.expiry_date,
                   q.notes, q.created_at, q.client_id,
                   c.name, c.email, c.phone, c.address
            FROM quotes q
            LEFT JOIN clients c ON q.client_id = c.id
            WHERE q.id = %s AND q.company_id = %s
            """,
            (quote_id, request.company_id)
        )
        r = cur.fetchone()

        if not r:
            return jsonify({'error': 'Quote not found'}), 404

        # Get items
        cur.execute(
            """
            SELECT qi.id, qi.description, qi.quantity, qi.unit_price,
                   qi.total, qi.product_id
            FROM quote_items qi
            WHERE qi.quote_id = %s
            """,
            (quote_id,)
        )
        items = [{
            'id':          i[0],
            'description': i[1],
            'quantity':    float(i[2]),
            'unit_price':  float(i[3]),
            'total':       float(i[4]),
            'product_id':  i[5]
        } for i in cur.fetchall()]

        return jsonify({
            'id':          r[0],
            'number':      r[1],
            'status':      r[2],
            'subtotal':    float(r[3]),
            'tax_rate':    float(r[4]),
            'tax_amount':  float(r[5]),
            'total':       float(r[6]),
            'currency':    r[7],
            'expiry_date': r[8].isoformat() if r[8] else None,
            'notes':       r[9],
            'created_at':  r[10].isoformat() if r[10] else None,
            'client': {
                'id':      r[11],
                'name':    r[12],
                'email':   r[13],
                'phone':   r[14],
                'address': r[15]
            },
            'items': items
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── CREATE QUOTE ──────────────────────────────────────────────────────────────
@quotes_bp.route('/', methods=['POST'])
@token_required
def create_quote():
    data = request.get_json()

    client_id   = data.get('client_id')
    items       = data.get('items', [])
    tax_rate    = data.get('tax_rate', 15.00)
    currency    = data.get('currency', 'SAR')
    notes       = data.get('notes', '')
    expiry_days = data.get('expiry_days', 30)

    if not client_id:
        return jsonify({'error': 'Client is required'}), 400

    if not items or len(items) == 0:
        return jsonify({'error': 'At least one item is required'}), 400

    for item in items:
        if not item.get('description'):
            return jsonify({'error': 'Each item must have a description'}), 400
        if not item.get('quantity') or item['quantity'] <= 0:
            return jsonify({'error': 'Each item must have a valid quantity'}), 400
        if item.get('unit_price') is None or item['unit_price'] < 0:
            return jsonify({'error': 'Each item must have a valid price'}), 400

    subtotal, tax_amount, total = calculate_totals(items, tax_rate)
    expiry_date = datetime.date.today() + datetime.timedelta(days=expiry_days)

    conn = get_db()
    cur  = conn.cursor()

    try:
        # Verify client belongs to this company — security check
        cur.execute(
            "SELECT id FROM clients WHERE id=%s AND company_id=%s",
            (client_id, request.company_id)
        )
        if not cur.fetchone():
            return jsonify({'error': 'Client not found'}), 404

        number = get_next_quote_number(cur, request.company_id)

        cur.execute(
            """
            INSERT INTO quotes (
                company_id, client_id, number, status, subtotal,
                tax_rate, tax_amount, total, currency, notes, expiry_date
            ) VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (request.company_id, client_id, number, subtotal,
             tax_rate, tax_amount, total, currency, notes, expiry_date)
        )
        quote_id = cur.fetchone()[0]

        # Insert items
        for item in items:
            item_total = round(item['quantity'] * item['unit_price'], 2)
            cur.execute(
                """
                INSERT INTO quote_items (
                    quote_id, product_id, description, quantity, unit_price, total
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (quote_id, item.get('product_id'), item['description'],
                 item['quantity'], item['unit_price'], item_total)
            )

        conn.commit()

        return jsonify({
            'message':  'Quote created',
            'quote_id': quote_id,
            'number':   number
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── UPDATE QUOTE STATUS ───────────────────────────────────────────────────────
@quotes_bp.route('/<int:quote_id>/status', methods=['PUT'])
@token_required
def update_quote_status(quote_id):
    data   = request.get_json()
    status = data.get('status', '')

    allowed = ['draft', 'sent', 'accepted', 'rejected', 'expired']
    if status not in allowed:
        return jsonify({'error': f'Status must be one of: {", ".join(allowed)}'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "UPDATE quotes SET status=%s WHERE id=%s AND company_id=%s",
            (status, quote_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Quote not found'}), 404

        conn.commit()
        return jsonify({'message': 'Status updated'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── CONVERT QUOTE TO INVOICE ──────────────────────────────────────────────────
@quotes_bp.route('/<int:quote_id>/convert', methods=['POST'])
@token_required
def convert_to_invoice(quote_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        # Get quote
        cur.execute(
            """
            SELECT client_id, subtotal, tax_rate, tax_amount, total,
                   currency, notes
            FROM quotes
            WHERE id=%s AND company_id=%s
            """,
            (quote_id, request.company_id)
        )
        quote = cur.fetchone()

        if not quote:
            return jsonify({'error': 'Quote not found'}), 404

        client_id, subtotal, tax_rate, tax_amount, total, currency, notes = quote

        # Get quote items
        cur.execute(
            """
            SELECT product_id, description, quantity, unit_price, total
            FROM quote_items WHERE quote_id=%s
            """,
            (quote_id,)
        )
        items = cur.fetchall()

        # Get next invoice number
        cur.execute(
            "SELECT COUNT(*) FROM invoices WHERE company_id=%s",
            (request.company_id,)
        )
        count = cur.fetchone()[0]
        cur.execute(
            "SELECT invoice_prefix FROM companies WHERE id=%s",
            (request.company_id,)
        )
        prefix     = cur.fetchone()[0] or 'INV-'
        inv_number = f"{prefix}{str(count + 1).zfill(3)}"
        due_date   = datetime.date.today() + datetime.timedelta(days=30)

        # Create invoice
        cur.execute(
            """
            INSERT INTO invoices (
                company_id, client_id, quote_id, number, status,
                subtotal, tax_rate, tax_amount, total, currency, notes, due_date
            ) VALUES (%s, %s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (request.company_id, client_id, quote_id, inv_number,
             subtotal, tax_rate, tax_amount, total, currency, notes, due_date)
        )
        invoice_id = cur.fetchone()[0]

        # Copy items
        for item in items:
            cur.execute(
                """
                INSERT INTO invoice_items (
                    invoice_id, product_id, description, quantity, unit_price, total
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (invoice_id, item[0], item[1], item[2], item[3], item[4])
            )

        # Mark quote as accepted
        cur.execute(
            "UPDATE quotes SET status='accepted' WHERE id=%s",
            (quote_id,)
        )

        conn.commit()

        return jsonify({
            'message':    'Quote converted to invoice',
            'invoice_id': invoice_id,
            'number':     inv_number
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── DELETE QUOTE ──────────────────────────────────────────────────────────────
@quotes_bp.route('/<int:quote_id>', methods=['DELETE'])
@token_required
def delete_quote(quote_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "DELETE FROM quotes WHERE id=%s AND company_id=%s",
            (quote_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Quote not found'}), 404

        conn.commit()
        return jsonify({'message': 'Quote deleted'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()