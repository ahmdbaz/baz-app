from flask import Blueprint, request, jsonify
from utils.db import get_db
from utils.auth_middleware import token_required
import datetime

invoices_bp = Blueprint('invoices', __name__)

# ── GET ALL INVOICES ──────────────────────────────────────────────────────────
@invoices_bp.route('/', methods=['GET'])
@token_required
def get_invoices():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT i.id, i.number, i.status, i.total, i.currency,
                   i.due_date, i.created_at, c.name as client_name
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.id
            WHERE i.company_id = %s
            ORDER BY i.created_at DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        invoices = [{
            'id':          r[0],
            'number':      r[1],
            'status':      r[2],
            'total':       float(r[3]),
            'currency':    r[4],
            'due_date':    r[5].isoformat() if r[5] else None,
            'created_at':  r[6].isoformat() if r[6] else None,
            'client_name': r[7]
        } for r in rows]

        return jsonify(invoices), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── GET SINGLE INVOICE ────────────────────────────────────────────────────────
@invoices_bp.route('/<int:invoice_id>', methods=['GET'])
@token_required
def get_invoice(invoice_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT i.id, i.number, i.status, i.subtotal, i.tax_rate,
                   i.tax_amount, i.total, i.currency, i.due_date,
                   i.notes, i.created_at, i.client_id, i.quote_id,
                   c.name, c.email, c.phone, c.address
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.id
            WHERE i.id = %s AND i.company_id = %s
            """,
            (invoice_id, request.company_id)
        )
        r = cur.fetchone()

        if not r:
            return jsonify({'error': 'Invoice not found'}), 404

        # Get items
        cur.execute(
            """
            SELECT ii.id, ii.description, ii.quantity, ii.unit_price,
                   ii.total, ii.product_id
            FROM invoice_items ii
            WHERE ii.invoice_id = %s
            """,
            (invoice_id,)
        )
        items = [{
            'id':          i[0],
            'description': i[1],
            'quantity':    float(i[2]),
            'unit_price':  float(i[3]),
            'total':       float(i[4]),
            'product_id':  i[5]
        } for i in cur.fetchall()]

        # Get payments
        cur.execute(
            """
            SELECT id, amount, payment_date, method, notes
            FROM payments
            WHERE invoice_id = %s
            ORDER BY payment_date DESC
            """,
            (invoice_id,)
        )
        payments = [{
            'id':           p[0],
            'amount':       float(p[1]),
            'payment_date': p[2].isoformat() if p[2] else None,
            'method':       p[3],
            'notes':        p[4]
        } for p in cur.fetchall()]

        total_paid    = sum(p['amount'] for p in payments)
        amount_due    = float(r[6]) - total_paid

        return jsonify({
            'id':          r[0],
            'number':      r[1],
            'status':      r[2],
            'subtotal':    float(r[3]),
            'tax_rate':    float(r[4]),
            'tax_amount':  float(r[5]),
            'total':       float(r[6]),
            'currency':    r[7],
            'due_date':    r[8].isoformat() if r[8] else None,
            'notes':       r[9],
            'created_at':  r[10].isoformat() if r[10] else None,
            'quote_id':    r[12],
            'client': {
                'id':      r[11],
                'name':    r[13],
                'email':   r[14],
                'phone':   r[15],
                'address': r[16]
            },
            'items':       items,
            'payments':    payments,
            'total_paid':  total_paid,
            'amount_due':  amount_due
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── CREATE INVOICE ────────────────────────────────────────────────────────────
@invoices_bp.route('/', methods=['POST'])
@token_required
def create_invoice():
    data = request.get_json()

    client_id  = data.get('client_id')
    items      = data.get('items', [])
    tax_rate   = data.get('tax_rate', 15.00)
    currency   = data.get('currency', 'SAR')
    notes      = data.get('notes', '')
    due_days   = data.get('due_days', 30)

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

    subtotal   = round(sum(i['quantity'] * i['unit_price'] for i in items), 2)
    tax_amount = round(subtotal * (tax_rate / 100), 2)
    total      = round(subtotal + tax_amount, 2)
    due_date   = datetime.date.today() + datetime.timedelta(days=due_days)

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "SELECT id FROM clients WHERE id=%s AND company_id=%s",
            (client_id, request.company_id)
        )
        if not cur.fetchone():
            return jsonify({'error': 'Client not found'}), 404

        cur.execute(
            "SELECT COUNT(*) FROM invoices WHERE company_id=%s",
            (request.company_id,)
        )
        count = cur.fetchone()[0]
        cur.execute(
            "SELECT invoice_prefix FROM companies WHERE id=%s",
            (request.company_id,)
        )
        prefix = cur.fetchone()[0] or 'INV-'
        number = f"{prefix}{str(count + 1).zfill(3)}"

        cur.execute(
            """
            INSERT INTO invoices (
                company_id, client_id, number, status, subtotal,
                tax_rate, tax_amount, total, currency, notes, due_date
            ) VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (request.company_id, client_id, number, subtotal,
             tax_rate, tax_amount, total, currency, notes, due_date)
        )
        invoice_id = cur.fetchone()[0]

        for item in items:
            item_total = round(item['quantity'] * item['unit_price'], 2)
            cur.execute(
                """
                INSERT INTO invoice_items (
                    invoice_id, product_id, description, quantity, unit_price, total
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (invoice_id, item.get('product_id'), item['description'],
                 item['quantity'], item['unit_price'], item_total)
            )

        conn.commit()

        return jsonify({
            'message':    'Invoice created',
            'invoice_id': invoice_id,
            'number':     number
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── UPDATE INVOICE STATUS ─────────────────────────────────────────────────────
@invoices_bp.route('/<int:invoice_id>/status', methods=['PUT'])
@token_required
def update_invoice_status(invoice_id):
    data   = request.get_json()
    status = data.get('status', '')

    allowed = ['draft', 'sent', 'paid', 'overdue']
    if status not in allowed:
        return jsonify({'error': f'Status must be one of: {", ".join(allowed)}'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "UPDATE invoices SET status=%s WHERE id=%s AND company_id=%s",
            (status, invoice_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Invoice not found'}), 404

        conn.commit()
        return jsonify({'message': 'Status updated'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── RECORD PAYMENT ────────────────────────────────────────────────────────────
@invoices_bp.route('/<int:invoice_id>/payments', methods=['POST'])
@token_required
def record_payment(invoice_id):
    data = request.get_json()

    amount       = data.get('amount')
    payment_date = data.get('payment_date')
    method       = data.get('method', '')
    notes        = data.get('notes', '')

    if not amount or amount <= 0:
        return jsonify({'error': 'Valid amount is required'}), 400

    if not payment_date:
        return jsonify({'error': 'Payment date is required'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        # Verify invoice belongs to this company
        cur.execute(
            "SELECT id, total FROM invoices WHERE id=%s AND company_id=%s",
            (invoice_id, request.company_id)
        )
        invoice = cur.fetchone()

        if not invoice:
            return jsonify({'error': 'Invoice not found'}), 404

        cur.execute(
            """
            INSERT INTO payments (invoice_id, amount, payment_date, method, notes)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (invoice_id, amount, payment_date, method, notes)
        )
        payment_id = cur.fetchone()[0]

        # Check if fully paid
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE invoice_id=%s",
            (invoice_id,)
        )
        total_paid = float(cur.fetchone()[0])
        invoice_total = float(invoice[1])

        if total_paid >= invoice_total:
            cur.execute(
                "UPDATE invoices SET status='paid' WHERE id=%s",
                (invoice_id,)
            )

        conn.commit()

        return jsonify({
            'message':    'Payment recorded',
            'payment_id': payment_id,
            'total_paid': total_paid,
            'amount_due': max(0, invoice_total - total_paid)
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── DELETE INVOICE ────────────────────────────────────────────────────────────
@invoices_bp.route('/<int:invoice_id>', methods=['DELETE'])
@token_required
def delete_invoice(invoice_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "DELETE FROM invoices WHERE id=%s AND company_id=%s",
            (invoice_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Invoice not found'}), 404

        conn.commit()
        return jsonify({'message': 'Invoice deleted'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()