# 🎬 Ask Netflix

Ask questions about Netflix movies and TV shows in plain English. Claude writes the
PostgreSQL query, the app runs it safely, then shows a chart, a table and a short summary.

**Stack:** Streamlit, PostgreSQL (Neon), Claude API, Plotly

## 1. Get the data
Download `netflix_titles.csv` from Kaggle: search "Netflix Movies and TV Shows" (by Shivam Bansal).
Put it in this folder.

## 2. Create a free PostgreSQL database
1. Sign up at https://neon.tech and create a project.
2. Copy the connection string (looks like `postgresql://user:pass@host/db?sslmode=require`).

## 3. Get a Claude API key
Create one at https://console.anthropic.com. Add a few dollars of credit.
Each question costs a fraction of a cent.

## 4. Run locally
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then edit .env with your two secrets
python load_data.py netflix_titles.csv
streamlit run app.py
```

## 5. Deploy free on Streamlit Community Cloud
1. Push this folder to a GitHub repo (`.env` and the CSV are git-ignored).
2. Go to https://share.streamlit.io, click **Create app**, pick the repo, main file `app.py`.
3. Open **Advanced settings → Secrets** and paste:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   DATABASE_URL = "postgresql://user:pass@host/db?sslmode=require"
   MAX_QUESTIONS = 25
   ```
4. Deploy. You get a public link to put on your resume.

## How safety works
1. `sql_guard.py` parses the AI's SQL and allows only one SELECT on `netflix_titles`
   (no other tables, no dangerous functions, no multiple statements).
2. Queries run inside a `READ ONLY` transaction with a 10 second timeout and a 500 row cap.
3. Each session is limited to `MAX_QUESTIONS` questions to protect your API credit.

**Optional extra layer:** create a read-only database user and use its URL in the deployed app:
```sql
CREATE ROLE app_reader LOGIN PASSWORD 'choose-a-strong-password';
GRANT SELECT ON netflix_titles TO app_reader;
```
Keep the full-access URL only for running `load_data.py`.

## Files
| File | Purpose |
|---|---|
| `app.py` | Streamlit UI, Claude calls, query execution, charts |
| `sql_guard.py` | SQL safety validator |
| `load_data.py` | Cleans the CSV and loads it into Postgres |
| `requirements.txt` | Dependencies |

## Troubleshooting
- **"DATABASE_URL is not set":** check `.env` locally or Secrets on Streamlit Cloud.
- **Connection errors on Neon:** make sure the URL ends with `?sslmode=require`.
- **Model error:** set `ANTHROPIC_MODEL` to another current model name, for example `claude-haiku-5-5` for cheaper runs.
- **Neon sleeps when idle:** the first query after a pause can take a few seconds.

## Ideas to extend
Add a "Surprise me" button, export results to CSV, add a second table (e.g. IMDb ratings), or log questions to a table to see what people ask.
