import os
from flask import Flask, g, redirect, request, session, url_for
from config import BASE_DIR, Config
from database.db import get_connection, init_app as init_db_app, init_db
from database.seed_data import seed_database
from models.user import UserModel
from routes.auth import auth_bp
from routes.billing import billing_bp
from routes.dashboard import dashboard_bp
from routes.products import products_bp
from routes.reports import reports_bp
from utils.alerts import get_alert_summary


def create_app(config_class=Config) -> Flask:
    """Application factory for GreenLeaf Grocers Inventory & Sales System."""
    app = Flask(
        __name__,
        template_folder=os.path.join(BASE_DIR, "templates"),
        static_folder=os.path.join(BASE_DIR, "public", "static"),
        static_url_path="/static",
    )
    app.config.from_object(config_class)

    init_db_app(app)

    # Ensure database schema exists (and auto-seed ephemeral serverless DBs like Vercel /tmp)
    db_path = app.config.get("DATABASE_PATH", "")
    if db_path and db_path != ":memory:":
        if not os.path.exists(db_path):
            init_db(db_path)
        if app.config.get("AUTO_SEED"):
            conn = get_connection(db_path)
            try:
                user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            finally:
                conn.close()
            if user_count == 0:
                seed_database(db_path=db_path, force=False)

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(reports_bp)

    @app.before_request
    def load_logged_in_user():
        user_id = session.get("user_id")
        if user_id is None:
            g.user = None
        else:
            g.user = UserModel.get_by_id(user_id)
            if g.user is None:
                session.clear()

    @app.context_processor
    def inject_global_context():
        alert_counts = {"low_stock_count": 0, "expiry_count": 0}
        if getattr(g, "user", None) and g.user["role"] == "admin":
            try:
                summary = get_alert_summary(days=app.config.get("EXPIRY_ALERT_DAYS", 15))
                alert_counts = {
                    "low_stock_count": summary["low_stock_count"],
                    "expiry_count": summary["expiry_count"],
                }
            except Exception:
                pass
        return {
            "current_user": getattr(g, "user", None),
            "nav_alerts": alert_counts,
        }

    @app.errorhandler(403)
    def forbidden(_err):
        return (
            "Access Denied: Your account role does not have permission to view this page.",
            403,
        )

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/static/") or request.path == "/favicon.ico":
            return ("Not Found", 404)
        if getattr(g, "user", None):
            target = "dashboard.index" if g.user["role"] == "admin" else "billing.pos"
            return redirect(url_for(target))
        return redirect(url_for("auth.login"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
