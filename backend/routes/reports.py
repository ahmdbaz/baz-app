from flask import Blueprint, request, jsonify
from utils.db import get_db
from utils.auth_middleware import token_required
import datetime

reports_bp = Blueprint('reports', __name__)

# ── DASHBOARD SUMMARY ─────────────────────────────────────────────────────────
@reports_bp.route('/dashboard', methods=['GET'])
@token_required
def dashboard():
    conn = get_db()
    cur  = conn.cursor()

    try:
        # Total revenue (paid invoices)
        cur.execute(
            """
            SELECT COALESCE(SUM(total), 0)
            FROM invoices
            WHERE company_id=%s AND status='paid'
            """,
            (request.company_id,)
        )
        total_revenue = float(cur.fetchone()[0])

        # Outstanding (sent but not paid)
        cur.execute(
            """
            SELECT COALESCE(SUM(total), 0)
            FROM invoices
            WHERE company_id=%s AND status='sent'
            """,
            (request.company_id,)
        )
        outstanding = float(cur.fetchone()[0])

        # Overdue
        cur.execute(
            """
            SELECT COALESCE(SUM(total), 0)
            FROM invoices
            WHERE company_id=%s AND status='overdue'
            """,
            (request.company_id,)
        )
        overdue = float(cur.fetchone()[0])

        # Total clients
        cur.execute(
            "SELECT COUNT(*) FROM clients WHERE company_id=%s",
            (request.company_id,)
        )
        total_clients = cur.fetchone()[0]

        # Total invoices
        cur.execute(
            "SELECT COUNT(*) FROM invoices WHERE company_id=%s",
            (request.company_id,)
        )
        total_invoices = cur.fetchone()[0]

        # Total quotes
        cur.execute(
            "SELECT COUNT(*) FROM quotes WHERE company_id=%s",
            (request.company_id,)
        )
        total_quotes = cur.fetchone()[0]

        # Recent invoices (last 5)
        cur.execute(
            """
            SELECT i.id, i.number, i.status, i.total, i.currency,
                   i.due_date, c.name
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.id
            WHERE i.company_id=%s
            ORDER BY i.created_at DESC
            LIMIT 5
            """,
            (request.company_id,)
        )
        recent_invoices = [{
            'id':          r[0],
            'number':      r[1],
            'status':      r[2],
            'total':       float(r[3]),
            'currency':    r[4],
            'due_date':    r[5].isoformat() if r[5] else None,
            'client_name': r[6]
        } for r in cur.fetchall()]

        return jsonify({
            'total_revenue':  total_revenue,
            'outstanding':    outstanding,
            'overdue':        overdue,
            'total_clients':  total_clients,
            'total_invoices': total_invoices,
            'total_quotes':   total_quotes,
            'recent_invoices': recent_invoices
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── QUARTERLY REPORT ──────────────────────────────────────────────────────────
@reports_bp.route('/quarterly', methods=['GET'])
@token_required
def quarterly():
    year = request.args.get('year', datetime.date.today().year)

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                EXTRACT(QUARTER FROM created_at) as quarter,
                COALESCE(SUM(total), 0) as revenue,
                COUNT(*) as invoice_count
            FROM invoices
            WHERE company_id=%s
              AND status='paid'
              AND EXTRACT(YEAR FROM created_at)=%s
            GROUP BY quarter
            ORDER BY quarter
            """,
            (request.company_id, year)
        )
        rows = cur.fetchall()

        quarters = {1: 0, 2: 0, 3: 0, 4: 0}
        counts   = {1: 0, 2: 0, 3: 0, 4: 0}

        for r in rows:
            q = int(r[0])
            quarters[q] = float(r[1])
            counts[q]   = r[2]

        return jsonify({
            'year': year,
            'quarters': [
                {'quarter': f'Q{q}', 'revenue': quarters[q], 'invoice_count': counts[q]}
                for q in range(1, 5)
            ]
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── YEARLY REPORT ─────────────────────────────────────────────────────────────
@reports_bp.route('/yearly', methods=['GET'])
@token_required
def yearly():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                EXTRACT(YEAR FROM created_at) as year,
                COALESCE(SUM(total), 0) as revenue,
                COUNT(*) as invoice_count
            FROM invoices
            WHERE company_id=%s AND status='paid'
            GROUP BY year
            ORDER BY year DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        return jsonify([{
            'year':          int(r[0]),
            'revenue':       float(r[1]),
            'invoice_count': r[2]
        } for r in rows]), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── TOP CLIENTS ───────────────────────────────────────────────────────────────
@reports_bp.route('/top-clients', methods=['GET'])
@token_required
def top_clients():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT c.id, c.name,
                   COALESCE(SUM(i.total), 0) as total_revenue,
                   COUNT(i.id) as invoice_count
            FROM clients c
            LEFT JOIN invoices i ON c.id = i.client_id
              AND i.status = 'paid'
            WHERE c.company_id=%s
            GROUP BY c.id, c.name
            ORDER BY total_revenue DESC
            LIMIT 10
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        return jsonify([{
            'id':            r[0],
            'name':          r[1],
            'total_revenue': float(r[2]),
            'invoice_count': r[3]
        } for r in rows]), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── OVERDUE INVOICES ──────────────────────────────────────────────────────────
@reports_bp.route('/overdue', methods=['GET'])
@token_required
def overdue_invoices():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT i.id, i.number, i.total, i.currency,
                   i.due_date, c.name, c.email,
                   (CURRENT_DATE - i.due_date) as days_overdue
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.id
            WHERE i.company_id=%s
              AND i.status IN ('sent', 'overdue')
              AND i.due_date < CURRENT_DATE
            ORDER BY days_overdue DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        return jsonify([{
            'id':           r[0],
            'number':       r[1],
            'total':        float(r[2]),
            'currency':     r[3],
            'due_date':     r[4].isoformat() if r[4] else None,
            'client_name':  r[5],
            'client_email': r[6],
            'days_overdue': r[7]
        } for r in rows]), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()