# HNG14 Stage 1 — Profile Intelligence Service

A RESTful API that accepts a name, enriches it using Genderize,
Agify, and Nationalize APIs, stores the result in a database,
and provides CRUD operations for managing profiles.

## Endpoints

- `POST /api/profiles` — Create a new profile
- `GET /api/profiles/{id}` — Get a single profile
- `GET /api/profiles` — List all profiles (filterable)
- `DELETE /api/profiles/{id}` — Delete a profile

## Tech Stack
- Python 3 + Flask
- SQLite
- Gunicorn (production)

## Run Locally
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 app.py
```
