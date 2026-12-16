"""SmartPark AI – Flask API and static frontend.

Run with `python app.py` (or `flask --app app run`). On first start the database
and the ML model are created automatically if they are missing.
"""
import hmac
import logging
import os

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

import allocation
import config
import db
import ml
from validation import validate_park_request


def create_app(db_path=None, model_path=None, dataset_path=None, slots_csv=None, admin_token=None):
    db_path = db_path or config.DB_PATH
    model_path = model_path or config.MODEL_PATH
    dataset_path = dataset_path or config.DATASET_CSV
    slots_csv = slots_csv or config.SLOTS_CSV
    admin_token = admin_token if admin_token is not None else config.ADMIN_TOKEN

    app = Flask(__name__, static_folder=config.STATIC_DIR, static_url_path="/static")

    # ── Bootstrap: idempotent DB setup + model load (retrains if stale) ──────
    db.init_db(db_path, slots_csv)
    bundle = ml.load_or_train(model_path, dataset_path)

    def get_db():
        if "db" not in g:
            g.db = db.connect(db_path)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # ── Error handling: always JSON for /api ─────────────────────────────────
    @app.errorhandler(allocation.AllocationError)
    def allocation_error(exc):
        return jsonify({"success": False, "error": str(exc)}), exc.status

    @app.errorhandler(HTTPException)
    def http_error(exc):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": exc.description}), exc.code
        return exc

    @app.errorhandler(Exception)
    def unhandled(exc):
        app.logger.exception("Unhandled error on %s", request.path)
        return jsonify({"success": False, "error": "Internal server error"}), 500

    # ── Routes ───────────────────────────────────────────────────────────────
    @app.route("/")
    def index():
        return send_from_directory(config.STATIC_DIR, "index.html")

    @app.route("/api/options")
    def options():
        return jsonify({
            "vehicle_types": config.VEHICLE_TYPES,
            "day_types": config.DAY_TYPES,
            "visit_purposes": config.VISIT_PURPOSES,
            "entry_hour_range": [config.ENTRY_HOUR_MIN, config.ENTRY_HOUR_MAX],
        })

    @app.route("/api/model")
    def model_info():
        return jsonify({
            "algorithm": "RandomForestRegressor (one-hot encoded features)",
            "features": ml.FEATURES,
            "trained_at": bundle["trained_at"],
            "sklearn_version": bundle["sklearn_version"],
            "metrics": bundle["metrics"],
        })

    @app.route("/api/park", methods=["POST"])
    def park():
        req, errors = validate_park_request(request.get_json(silent=True))
        if errors:
            return jsonify({"success": False, "error": "; ".join(errors)}), 400

        predicted = ml.predict_duration(bundle, req)
        try:
            result = allocation.allocate(get_db(), req, predicted)
        except allocation.NoSlotAvailable as exc:
            return jsonify({
                "success": False,
                "error": str(exc),
                "predicted_duration": round(predicted, 2),
                "zone": allocation.zone_for_duration(predicted),
                "slot_size": config.SIZE_FOR_VEHICLE[req["vehicle_type"]],
            }), exc.status

        return jsonify({"success": True, "predicted_duration": round(predicted, 2), **result})

    @app.route("/api/slots")
    def slots():
        rows = get_db().execute(
            "SELECT slot_id, floor, slot_size, zone, is_available FROM parking_slots ORDER BY slot_id"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

    @app.route("/api/slots/stats")
    def stats():
        conn = get_db()
        total, available = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(is_available), 0) FROM parking_slots"
        ).fetchone()

        def breakdown(col, order=None):
            rows = [dict(r) for r in conn.execute(
                f"SELECT {col}, COUNT(*) AS total, SUM(is_available) AS available "
                f"FROM parking_slots GROUP BY {col} ORDER BY {col}"
            )]
            if order:
                rows.sort(key=lambda r: order.index(r[col]) if r[col] in order else len(order))
            return rows

        s = conn.execute(
            """
            SELECT SUM(exited_at IS NULL) AS active,
                   SUM(exited_at IS NOT NULL) AS completed,
                   SUM(fallback) AS fallbacks,
                   AVG(CASE WHEN exited_at IS NOT NULL
                            THEN ABS(actual_duration - predicted_duration) END) AS mae
            FROM parking_sessions
            """
        ).fetchone()

        return jsonify({
            "total": total,
            "available": available,
            "occupied": total - available,
            "by_floor": breakdown("floor"),
            "by_zone": breakdown("zone", config.ZONES),
            "by_size": breakdown("slot_size", config.SIZE_ORDER),
            "sessions": {
                "active": s["active"] or 0,
                "completed": s["completed"] or 0,
                "fallback_allocations": s["fallbacks"] or 0,
                "observed_mae_hours": round(s["mae"], 3) if s["mae"] is not None else None,
            },
        })

    @app.route("/api/sessions")
    def sessions():
        status = request.args.get("status", "all")
        if status not in ("all", "active", "completed"):
            return jsonify({"success": False, "error": "status must be all, active or completed"}), 400
        try:
            limit = min(max(int(request.args.get("limit", 20)), 1), 200)
        except ValueError:
            return jsonify({"success": False, "error": "limit must be an integer"}), 400
        where = {"all": "", "active": "WHERE exited_at IS NULL",
                 "completed": "WHERE exited_at IS NOT NULL"}[status]
        rows = get_db().execute(
            f"SELECT * FROM parking_sessions {where} ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return jsonify([dict(r) | {"fallback": bool(r["fallback"])} for r in rows])

    @app.route("/api/release/<slot_id>", methods=["POST"])
    def release(slot_id):
        result = allocation.release(get_db(), slot_id)
        return jsonify({"success": True, **result})

    @app.route("/api/reset", methods=["POST"])
    def reset():
        if admin_token and not hmac.compare_digest(
            request.headers.get("X-Admin-Token", ""), admin_token
        ):
            return jsonify({"success": False, "error": "Admin token required"}), 401
        closed = allocation.reset_all(get_db())
        return jsonify({
            "success": True,
            "message": "All slots have been reset to available.",
            "sessions_closed": closed,
        })

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG") == "1"
    application = create_app()
    print(f"Smart Parking API running -> http://127.0.0.1:{port}")
    application.run(host="127.0.0.1", port=port, debug=debug)
