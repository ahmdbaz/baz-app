from flask import Blueprint, request, jsonify
from utils.db import get_db
from utils.auth_middleware import token_required

products_bp = Blueprint('products', __name__)

# ── GET ALL PRODUCTS ──────────────────────────────────────────────────────────
@products_bp.route('/', methods=['GET'])
@token_required
def get_products():
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, name, description, unit_price, currency, created_at
            FROM products
            WHERE company_id = %s
            ORDER BY created_at DESC
            """,
            (request.company_id,)
        )
        rows = cur.fetchall()

        products = [{
            'id':          r[0],
            'name':        r[1],
            'description': r[2],
            'unit_price':  float(r[3]),
            'currency':    r[4],
            'created_at':  r[5].isoformat() if r[5] else None
        } for r in rows]

        return jsonify(products), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── GET SINGLE PRODUCT ────────────────────────────────────────────────────────
@products_bp.route('/<int:product_id>', methods=['GET'])
@token_required
def get_product(product_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, name, description, unit_price, currency, created_at
            FROM products
            WHERE id = %s AND company_id = %s
            """,
            (product_id, request.company_id)
        )
        r = cur.fetchone()

        if not r:
            return jsonify({'error': 'Product not found'}), 404

        return jsonify({
            'id':          r[0],
            'name':        r[1],
            'description': r[2],
            'unit_price':  float(r[3]),
            'currency':    r[4],
            'created_at':  r[5].isoformat() if r[5] else None
        }), 200

    except Exception as e:
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── CREATE PRODUCT ────────────────────────────────────────────────────────────
@products_bp.route('/', methods=['POST'])
@token_required
def create_product():
    data = request.get_json()

    name        = data.get('name', '').strip()
    description = data.get('description', '').strip()
    unit_price  = data.get('unit_price', 0)
    currency    = data.get('currency', 'SAR')

    if not name:
        return jsonify({'error': 'Product name is required'}), 400

    if not isinstance(unit_price, (int, float)) or unit_price < 0:
        return jsonify({'error': 'Invalid unit price'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO products (company_id, name, description, unit_price, currency)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (request.company_id, name, description, unit_price, currency)
        )
        product_id = cur.fetchone()[0]
        conn.commit()

        return jsonify({
            'message':    'Product created',
            'product_id': product_id
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── UPDATE PRODUCT ────────────────────────────────────────────────────────────
@products_bp.route('/<int:product_id>', methods=['PUT'])
@token_required
def update_product(product_id):
    data = request.get_json()

    name        = data.get('name', '').strip()
    description = data.get('description', '').strip()
    unit_price  = data.get('unit_price', 0)
    currency    = data.get('currency', 'SAR')

    if not name:
        return jsonify({'error': 'Product name is required'}), 400

    if not isinstance(unit_price, (int, float)) or unit_price < 0:
        return jsonify({'error': 'Invalid unit price'}), 400

    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            """
            UPDATE products
            SET name=%s, description=%s, unit_price=%s, currency=%s
            WHERE id=%s AND company_id=%s
            """,
            (name, description, unit_price, currency, product_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Product not found'}), 404

        conn.commit()
        return jsonify({'message': 'Product updated'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()


# ── DELETE PRODUCT ────────────────────────────────────────────────────────────
@products_bp.route('/<int:product_id>', methods=['DELETE'])
@token_required
def delete_product(product_id):
    conn = get_db()
    cur  = conn.cursor()

    try:
        cur.execute(
            "DELETE FROM products WHERE id=%s AND company_id=%s",
            (product_id, request.company_id)
        )

        if cur.rowcount == 0:
            return jsonify({'error': 'Product not found'}), 404

        conn.commit()
        return jsonify({'message': 'Product deleted'}), 200

    except Exception as e:
        conn.rollback()
        return jsonify({'error': 'Something went wrong'}), 500

    finally:
        cur.close()
        conn.close()