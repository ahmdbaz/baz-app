from flask import Flask
from flask_cors import CORS
from dotenv import load_dotenv
from routes.auth import auth_bp
from routes.clients import clients_bp
from routes.products import products_bp
from routes.quotes import quotes_bp
from routes.invoices import invoices_bp
from routes.reports import reports_bp
import os

load_dotenv()

app = Flask(__name__)
CORS(app)

app.config['SECRET_KEY'] = os.getenv('JWT_SECRET')

# Register blueprints
app.register_blueprint(auth_bp, url_prefix='/auth')
app.register_blueprint(clients_bp, url_prefix='/clients')
app.register_blueprint(products_bp, url_prefix='/products')
app.register_blueprint(quotes_bp, url_prefix='/quotes')
app.register_blueprint(invoices_bp, url_prefix='/invoices')
app.register_blueprint(reports_bp, url_prefix='/reports')

# Health check
@app.route('/health')
def health():
    return {'status': 'BAZ backend is running'}

if __name__ == '__main__':
    app.run(debug=True, port=5000)