# Sixteen Clothing — Smart Django E-Commerce & Analytics Platform

A full-stack Python / Django e-commerce web application featuring a typed business-logic service layer, AI Fit & Size Advisor, RESTful JSON APIs, ML-powered sales forecasting, CSV reporting, and an interactive admin analytics dashboard.

## Key Features

* **Customer Storefront:** Live product catalog with keyword search, category filters, price/rating sorting, discount badges, and product detail pages with **"Complete the Look"** recommendations.
* **AI Fit & Style Advisor:** Recommends clothing sizes (`S`–`XXL`) and matching outfits from height, weight, fit preference, and occasion (`Store/fit-advisor/`).
* **Cart, Wishlist, Reviews & Checkout:** Multi-size shopping cart, one-click wishlist, verified customer star reviews, promo coupon validation (`SIXTEEN10`, `STYLE20`), order tracking, and printable order invoices.
* **ML Sales Prediction:** Predicts item outlet sales using a pre-trained `scikit-learn` / `joblib` model (`model/Sales_prediction_model.pkl`).
* **Admin Analytics Dashboard:** Live KPI cards, Chart.js category & order-status visualizations, low-stock alerts, order status management, coupon management, user activation controls, and one-click CSV exports.
* **Clean Python Architecture:** Typed service layer (`Store/services.py`), custom Django management command (`seed_store`), and automated `TestCase` suite (`Store/tests.py`).

## RESTful JSON APIs

| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/Store/api/products/` | Public | List/filter products (`?search=`, `?category=`) |
| `GET` | `/Store/api/products/<id>/` | Public | Product details and customer reviews |
| `POST` | `/Store/api/fit-advisor/` | Public | JSON size & fit recommendation |
| `GET` | `/Store/api/analytics/` | Staff | Store revenue, order, and category analytics |

## Local Setup

```bash
# 1. Create and activate a virtual environment
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
# source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations & seed sample data
python manage.py migrate
python manage.py seed_store

# 4. (Optional) Create an admin superuser
python manage.py createsuperuser

# 5. Run tests
python manage.py test Store

# 6. Start the development server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.
