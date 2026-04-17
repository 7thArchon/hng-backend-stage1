import os
import sqlite3
import requests
from datetime import datetime, timezone
from flask import Flask, request, jsonify, make_response
from flask_cors import CORS
from uuid6 import uuid7


app = Flask(__name__)
CORS(app)

DATABASE = os.getenv("DATABASE_PATH", "profiles.db")

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS profiles (
                 id TEXT PRIMARY KEY,
                 name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
                 gender TEXT NOT NULL,
                 gender_probability REAL NOT NULL,
                 sample_size INTEGER NOT NULL,
                 age INTEGER NOT NULL,
                 age_group TEXT NOT NULL,
                 country_id TEXT NOT NULL,
                 country_probability REAL NOT NULL,
                 created_at TEXT NOT NULL
                     )


        """)
    
    conn.commit()
    conn.close()


def row_to_full_dict(row):
       return{
        "id": row["id"],
        "name": row["name"],
        "gender": row["gender"],
        "gender_probability": row["gender_probability"],
        "sample_size": row["sample_size"],
        "age": row["age"],
        "age_group": row["age_group"],
        "country_id": row["country_id"],
        "country_probability": row["country_probability"],
        "created_at": row["created_at"]

        }
    

def row_to_summary_dict(row):
        return{
            "id": row["id"],
            "name": row["name"],
            "gender": row["gender"],
            "age": row["age"],
            "age_group": row["age_group"],
            "country_id": row["country_id"]
        }

init_db()


def classify_age_group(age):
      if age <= 12:
            return "child"
      elif age <= 19:
            return "teenager"
      elif age <= 59:
            return "adult"
      else:
            return "senior"
      

def enrich_name(name):
      # Genderize Call
        try:
            g_resp = requests.get(
                  "https://api.genderize.io",
                  params = {"name":name},
                  timeout = 10
            )
            g_resp.raise_for_status()
            g_data = g_resp.json()
        except requests.exceptions.RequestException:
              return None, (
                    jsonify({"status":"error","message": "Genderize returned an invalid response"}),
                    502
              )
        
        # Validate Genderize response

        if g_data.get("gender") is None or g_data.get("count",0) == 0:
              return None, (
                    jsonify({
                          "status":"error","message": "Genderize returned an invalid response"
                    }),
                    502
              )
        
        # Agify Call Next
        try:
              a_resp = requests.get(
                    "https://api.agify.io",
                    params = {"name": name},
                    timeout = 10
              )
              a_resp.raise_for_status()
              a_data = a_resp.json()
        except requests.exceptions.RequestException:
              return None, (
                    jsonify({
                          "status":"error","message": "Agify returned an invalid response"
                    }),
                    502
              )
        if a_data.get("age") is None:
              return None, (
                    jsonify({
                          "status":"error","message": "Agify returned an invalid response"
                    }),
                    502
              )
        
        # Nationalize call
        try:
              n_resp = requests.get(
                    "https://api.nationalize.io",
                    params = {"name": name},
                    timeout=10

              )
              n_resp.raise_for_status()
              n_data = n_resp.json()
        except requests .exceptions.RequestException:
              return None, (
                    jsonify({
                          "status":"error","message":"Nationalize returned an invalid response"
                    }),
                    502
              )
        # Validate Nationalize response
        countries = n_data.get("country",[])
        if not countries:
              return None, (
                    jsonify({
                          "status":"error","message":"Nationalize returned an invalid response"
                    }),
                    502
              )
        
        top_country = max(countries,key=lambda c: c.get("probability",0))
        age = a_data["age"]
        profile_data = {
              "id": str(uuid7()),
              "name":name.strip(),
              "gender":g_data["gender"],
              "gender_probability": g_data["probability"],
              "sample_size": g_data["count"],
              "age": age,
              "age_group": classify_age_group(age),
              "country_id": top_country["country_id"],
              "country_probability": top_country["probability"],
              "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        }

        return profile_data, None



# ── ENDPOINT 1: CREATE PROFILE ─────────────────────────────────
@app.route("/api/profiles", methods=["POST"])
def create_profile():
    # 1. Parse request body
    body = request.get_json(silent=True)

    # 2. Validate: missing body or missing name key → 400
    if body is None or "name" not in body:
        return jsonify({
            "status": "error",
            "message": "Missing or empty name"
        }), 400

    name = body.get("name")

    # 3. Validate: name must be a non-empty string → 422 for wrong type
    if not isinstance(name, str):
        return jsonify({
            "status": "error",
            "message": "Invalid type: name must be a string"
        }), 422

    name = name.strip()
    if not name:
        return jsonify({
            "status": "error",
            "message": "Missing or empty name"
        }), 400

    # 4. IDEMPOTENCY: Check if profile already exists
    conn = get_db()
    existing = conn.execute(
        "SELECT * FROM profiles WHERE name = ? COLLATE NOCASE",
        (name,)
    ).fetchone()

    if existing:
        conn.close()
        return jsonify({
            "status": "success",
            "message": "Profile already exists",
            "data": row_to_full_dict(existing)
        }), 200

    # 5. Enrich via external APIs
    profile_data, error = enrich_name(name)
    if error:
        conn.close()
        return error

    # 6. Store in database
    try:
        conn.execute("""
            INSERT INTO profiles
            (id, name, gender, gender_probability, sample_size,
             age, age_group, country_id, country_probability, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            profile_data["id"],
            profile_data["name"],
            profile_data["gender"],
            profile_data["gender_probability"],
            profile_data["sample_size"],
            profile_data["age"],
            profile_data["age_group"],
            profile_data["country_id"],
            profile_data["country_probability"],
            profile_data["created_at"]
        ))
        conn.commit()
    except sqlite3.IntegrityError:
        # Race condition: another request inserted the same name
        existing = conn.execute(
            "SELECT * FROM profiles WHERE name = ? COLLATE NOCASE",
            (name,)
        ).fetchone()
        conn.close()
        return jsonify({
            "status": "success",
            "message": "Profile already exists",
            "data": row_to_full_dict(existing)
        }), 200
    finally:
        conn.close()

    # 7. Return created profile
    return jsonify({
        "status": "success",
        "data": profile_data
    }), 201


# ── ENDPOINT 2: GET SINGLE PROFILE ─────────────────────────────
@app.route("/api/profiles/<profile_id>", methods=["GET"])
def get_profile(profile_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM profiles WHERE id = ?",
        (profile_id,)
    ).fetchone()
    conn.close()

    if row is None:
        return jsonify({
            "status": "error",
            "message": "Profile not found"
        }), 404

    return jsonify({
        "status": "success",
        "data": row_to_full_dict(row)
    }), 200


# ── ENDPOINT 4: DELETE PROFILE ─────────────────────────────────
@app.route("/api/profiles/<profile_id>", methods=["DELETE"])
def delete_profile(profile_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM profiles WHERE id = ?",
        (profile_id,)
    ).fetchone()

    if row is None:
        conn.close()
        return jsonify({
            "status": "error",
            "message": "Profile not found"
        }), 404

    conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    conn.commit()
    conn.close()

    return "", 204


# ── GLOBAL ERROR HANDLERS ──────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return jsonify({
        "status": "error",
        "message": "Endpoint not found"
    }), 404


@app.errorhandler(500)
def internal_error(e):
    return jsonify({
        "status": "error",
        "message": "Internal server error"
    }), 500


@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify({
        "status": "error",
        "message": "Method not allowed"
    }), 405


# ── RUN THE SERVER ─────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, port=5000)