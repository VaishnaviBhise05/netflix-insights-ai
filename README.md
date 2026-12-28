# 🎬 Netflix Insights AI

An interactive Netflix dashboard with an AI assistant that **turns plain-English questions into SQL**, runs them safely on PostgreSQL, and shows the answer as a chart, a table and a short summary.

![Dashboard preview](screenshots/dashboard.png)

---

## ✨ Features

### 📊 Dashboard
- Summary cards: total titles, movies, TV shows, countries, median movie length
- Auto-generated insights (top country, top genre, peak year)
- 11 interactive charts: movies vs TV shows, titles added per year, top countries, top genres, release-year trend, content ratings, movie length, seasons per show, top directors, top actors, and a year × month heatmap
- Sidebar filters for type, release year, country, genre and rating

### 🤖 Ask AI (text-to-SQL)
- Ask questions like *"Which 10 countries produce the most titles?"* or *"What is the average movie length by release decade?"*
- The AI writes a PostgreSQL query, the app validates and runs it, then returns a chart, a table and a plain-English summary
- Shows the generated SQL so every answer can be checked
- Follow-up questions understand earlier ones
- Automatically retries once if the first query fails

### 🔎 Explore titles
- Search by title, cast, director or description
- Click a row to see the full details of a title
- Download the filtered results as CSV

---

## 🏗️ How it works

```mermaid
flowchart LR
    A[User question] --> B[LLM: Groq / Gemini]
    B --> C[Generated SQL]
    C --> D{SQL guard}
    D -- unsafe --> E[Rejected, model retries]
    D -- safe --> F[(PostgreSQL)]
    F --> G[Table + chart]
    G --> H[LLM writes summary]
```

1. The model receives the table schema and a few facts about the data (valid ratings, year ranges).
2. It replies with a JSON object containing the SQL and a chart suggestion.
3. `sql_guard.py` checks the query before it touches the database.
4. The query runs in a read-only transaction and the results are charted with Plotly.

---

## 🔒 Safety

AI-written SQL is never trusted. Three layers protect the database:

| Layer | What it does |
|---|---|
| **SQL guard** (`sql_guard.py`) | Parses the query with `sqlglot`. Only a single `SELECT` on `netflix_titles` is allowed. Blocks other tables, `INSERT`/`UPDATE`/`DELETE`/`DROP`, multiple statements, and dangerous functions. |
| **Read-only transaction** | Every query runs with `SET TRANSACTION READ ONLY`, a 10 second timeout and a 500 row cap. |
| **Session limit** | Each visitor can ask a limited number of AI questions (`MAX_QUESTIONS`, default 25) to protect free-tier quotas. |

Optional extra layer: use a read-only database user in production (see below).

---

## 🧰 Tech stack

| Area | Tools |
|---|---|
| App / UI | Streamlit |
| Database | PostgreSQL (Neon free tier) |
| AI | Groq (`openai/gpt-oss-120b`), Google Gemini, optional Anthropic Claude |
| Charts | Plotly |
| Data | pandas, SQLAlchemy |
| Safety | sqlglot |

The AI layer (`llm.py`) tries providers in this order when their key is set: **Groq → Gemini → Anthropic**. If one hits a rate limit, the next one is used automatically.

---

## 📁 Project structure

```
netflix-insights-ai/
├── app.py               # Streamlit app: tabs, AI prompts, query execution
├── dashboard.py         # Dashboard charts, sidebar filters, title explorer
├── llm.py               # AI provider layer (Groq, Gemini, Claude) with fallback
├── sql_guard.py         # SQL safety validator
├── load_data.py         # Cleans the CSV and loads it into PostgreSQL
├── requirements.txt
├── .env.example         # Template for local secrets
├── .streamlit/
│   ├── config.toml      # Dark Netflix-style theme
│   └── secrets.toml.example
└── screenshots/         # Images used in this README
```

---

## 🚀 Run it locally

### 1. Clone and install
```bash
git clone https://github.com/<your-username>/netflix-insights-ai.git
cd netflix-insights-ai
python -m venv .venv
```
Activate the environment:
- Windows: `.venv\Scripts\activate`
- Mac/Linux: `source .venv/bin/activate`

```bash
pip install -r requirements.txt
```

### 2. Get the dataset
Download **netflix_titles.csv** from Kaggle ("Netflix Movies and TV Shows" by Shivam Bansal) and place it in the project folder.

### 3. Create a free database
Sign up at [neon.tech](https://neon.tech), create a project, and copy the connection string from the **Connect** button.

### 4. Get a free AI key (one is enough)
- **Groq:** [console.groq.com](https://console.groq.com) → API Keys → Create API Key
- **Gemini:** [aistudio.google.com/apikey](https://aistudio.google.com/apikey) → Create API key

### 5. Add your secrets
Copy `.env.example` to `.env` and fill it in:
```env
DATABASE_URL=postgresql://user:password@host/dbname?sslmode=require
GROQ_API_KEY=gsk_...
GEMINI_API_KEY=
```

### 6. Load the data (once) and start the app
```bash
python load_data.py netflix_titles.csv
streamlit run app.py
```
Open http://localhost:8501.

---

## ☁️ Deploy for free (Streamlit Community Cloud)

1. Push the project to a **public** GitHub repository. `.env` and the CSV are git-ignored and must not be uploaded.
2. Go to [share.streamlit.io](https://share.streamlit.io), click **Create app**, pick the repo, branch `main`, main file `app.py`.
3. Open **Advanced settings → Secrets** and paste:
   ```toml
   DATABASE_URL = "postgresql://user:password@host/dbname?sslmode=require"
   GROQ_API_KEY = "gsk_..."
   GEMINI_API_KEY = ""
   MAX_QUESTIONS = 25
   ```
4. Click **Deploy**.

---

## ⚙️ Configuration

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `GROQ_API_KEY` | One AI key is needed | Free AI provider (used first) |
| `GEMINI_API_KEY` | One AI key is needed | Free AI provider (backup) |
| `ANTHROPIC_API_KEY` | No | Paid Claude fallback, used last |
| `LLM_PROVIDER` | No | Force one provider: `groq`, `gemini` or `anthropic` |
| `GROQ_MODEL`, `GEMINI_MODEL`, `ANTHROPIC_MODEL` | No | Override the default model for a provider |
| `MAX_QUESTIONS` | No | AI questions allowed per session (default 25) |

The dashboard and explorer work without any AI key. Only the **Ask AI** tab needs one.

### Optional: read-only database user
```sql
CREATE ROLE app_reader LOGIN PASSWORD 'choose-a-strong-password';
GRANT SELECT ON netflix_titles TO app_reader;
```
Use this role's connection string in the deployed app, and keep the full-access string only for running `load_data.py`.

---

## 💬 Example questions

- Which 10 countries produce the most titles?
- How many movies vs TV shows were added each year?
- What are the most common genres?
- Which directors have the most titles?
- What is the average movie length by release decade?
- Which ratings are most common for TV shows?
- How many Indian movies were added in 2018?

---

## ⚠️ Limitations

- Free AI models can occasionally write incorrect SQL. Open **View SQL** to check any answer.
- Free tiers have daily rate limits. If one provider runs out, the app switches to the next, or you can wait and retry.
- The dataset is a Kaggle snapshot, so it does not include recent Netflix releases.
- Neon's free database sleeps when idle, so the first request after a pause can take a few seconds.

---

## 🔮 Ideas for the future

- Add a second table (for example IMDb ratings) and let the AI join them
- Log questions to learn what users ask and improve the prompt
- Add user-uploaded CSV support
- Add automated tests for the SQL guard

---
ub.com/<your-username>) · [LinkedIn](https://www.linkedin.com/in/<your-profile>)

Dataset: *Netflix Movies and TV Shows* by Shivam Bansal on Kaggle.
