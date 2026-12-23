"""Netflix Insights: dashboard + AI that answers questions with SQL."""
import json
import os
import re

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from dashboard import CSS, prepare, render_dashboard, render_explore, sidebar_filters
from llm import LLM, LLMError
from sql_guard import ALLOWED_TABLE, UnsafeQueryError, validate_sql

load_dotenv()
st.set_page_config(page_title="Netflix Insights", page_icon="🎬", layout="wide")

MAX_ROWS = 500
EXAMPLES = [
    "Which 10 countries produce the most titles?",
    "How many movies vs TV shows were added each year?",
    "What are the most common genres?",
    "Which directors have the most titles?",
    "What is the average movie length by release decade?",
    "Which ratings are most common for TV shows?",
]


# ---------- config & resources ----------
def cfg(key, default=None):
    try:
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        pass
    return os.getenv(key, default)


@st.cache_resource
def get_engine():
    url = cfg("DATABASE_URL")
    if not url:
        st.error("DATABASE_URL is not set. See the README.")
        st.stop()
    url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg2://", url.strip())
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)


@st.cache_resource
def get_llm():
    return LLM(cfg)


MAX_QUESTIONS = int(cfg("MAX_QUESTIONS", 25))


@st.cache_data(ttl=3600)
def get_hints():
    with get_engine().connect() as conn:
        types = [r[0] for r in conn.execute(text(f"SELECT DISTINCT type FROM {ALLOWED_TABLE} WHERE type IS NOT NULL ORDER BY 1"))]
        ratings = [r[0] for r in conn.execute(text(f"SELECT DISTINCT rating FROM {ALLOWED_TABLE} WHERE rating IS NOT NULL ORDER BY 1"))]
        stats = conn.execute(text(
            f"SELECT COUNT(*), MIN(release_year), MAX(release_year), MIN(date_added), MAX(date_added) FROM {ALLOWED_TABLE}"
        )).one()
    return {"types": types, "ratings": ratings, "stats": tuple(stats)}


def system_prompt():
    h = get_hints()
    n, ymin, ymax, dmin, dmax = h["stats"]
    return f"""You are a PostgreSQL expert helping people explore the Netflix catalog.

Table {ALLOWED_TABLE} (one row per title, {n} rows):
- show_id text (primary key), type text, title text, director text, cast_members text,
  country text, date_added date, added_year int, release_year int, rating text,
  duration text (e.g. '90 min', '2 Seasons'), duration_value int, duration_unit text ('min' or 'season'),
  listed_in text (genres), description text

Data facts:
- type values: {h['types']}
- rating values: {h['ratings']}
- release_year ranges {ymin} to {ymax}; date_added ranges {dmin} to {dmax}.
- director, cast_members, country and listed_in hold COMMA-SEPARATED lists and may be NULL.

Rules:
- Write exactly one read-only SELECT (CTEs allowed) on {ALLOWED_TABLE}. No other tables.
- To count per item in a comma-separated column, split it, for example:
  SELECT TRIM(c.name) AS country, COUNT(*) AS titles
  FROM {ALLOWED_TABLE}, UNNEST(STRING_TO_ARRAY(country, ',')) AS c(name)
  GROUP BY 1 ORDER BY 2 DESC LIMIT 10
- Use ILIKE for text matching. Skip NULL groups unless the user asks about missing data.
- Rank with ORDER BY and keep results to 50 rows unless the user asks for more.
- Give every output column a readable alias (e.g. title_count).
- Chart choice: bar for category comparisons, line for trends over time (x ascending),
  pie only for share-of-total with at most 6 slices, none for lists of titles or a single value.
  For a chart, x and y must be exact column names of your result, and y must be numeric.

Reply with ONLY one JSON object, no markdown fences and no extra text:
{{"sql": "SELECT ...", "chart": "bar", "x": "column", "y": "column", "title": "short title", "message": ""}}
- chart is one of: bar, line, pie, none.
- Write the SQL on a single line inside the JSON string.
- If the table cannot answer the question, set "sql" to "" and put a short friendly explanation in "message"."""


# ---------- AI + database ----------
def parse_json(raw):
    cleaned = re.sub(r"```(?:json)?", "", raw).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    obj = json.loads(cleaned[start:end + 1], strict=False)
    if not isinstance(obj, dict):
        raise ValueError("JSON is not an object")
    return obj


def generate_sql(question, history, last_sql=None, last_error=None):
    ctx = ""
    if history:
        ctx = "Earlier questions in this session (for follow-ups):\n" + "\n".join(
            f"- Q: {m['question']}\n  SQL: {m['sql']}" for m in history[-3:]
        ) + "\n\n"
    content = f"{ctx}Question: {question}"
    if last_error:
        content += f"\n\nYour previous attempt failed.\nSQL: {last_sql}\nProblem: {last_error}\nReturn a corrected JSON object."
    return parse_json(get_llm().chat(system_prompt(), content, max_tokens=1500))


def run_query(sql):
    safe = validate_sql(sql)
    with get_engine().begin() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL statement_timeout = '10s'"))
        result = conn.execute(text(safe))
        rows = result.fetchmany(MAX_ROWS + 1)
        cols = list(result.keys())
    truncated = len(rows) > MAX_ROWS
    df = pd.DataFrame([tuple(r) for r in rows[:MAX_ROWS]], columns=cols)
    for c in df.columns:  # Decimal -> float for charts
        if df[c].dtype == object:
            try:
                df[c] = pd.to_numeric(df[c])
            except (ValueError, TypeError):
                pass
    return safe, df, truncated


def summarize(question, df, truncated):
    if df.empty:
        return "No titles matched that question."
    note = f" (Only the first {MAX_ROWS} rows were returned.)" if truncated else ""
    try:
        return get_llm().chat(
            "Answer the user's question in 1 to 3 plain sentences using ONLY the data provided. "
            "Mention the most notable numbers. Do not invent facts. No markdown headings.",
            f"Question: {question}\n\nResults (CSV, first 20 rows):\n{df.head(20).to_csv(index=False)[:3000]}{note}",
            max_tokens=600,
        )
    except LLMError:
        return f"Here are the results ({len(df)} rows)."  # still show data if the summary call fails


def answer_question(question, history):
    last_sql = last_error = None
    for _ in range(2):  # one automatic retry with the error fed back to the model
        try:
            spec = generate_sql(question, history, last_sql, last_error)
        except ValueError:  # the model did not return valid JSON
            last_sql, last_error = "", "Your reply was not valid JSON. Reply with ONLY the JSON object."
            continue
        sql = str(spec.get("sql") or "").strip()
        if not sql:
            return {"question": question, "message": spec.get("message") or "I can't answer that from this dataset."}
        try:
            safe, df, truncated = run_query(sql)
            break
        except UnsafeQueryError as exc:
            last_sql, last_error = sql, str(exc)
        except SQLAlchemyError as exc:
            last_sql, last_error = sql, str(getattr(exc, "orig", exc))
    else:
        return {"question": question, "error": "I couldn't build a working query for that. Try rephrasing the question."}
    return {
        "question": question, "sql": safe, "df": df, "truncated": truncated,
        "chart": {k: spec.get(k) for k in ("chart", "x", "y", "title")},
        "summary": summarize(question, df, truncated),
    }


# ---------- UI ----------
@st.cache_data(ttl=3600, show_spinner="Loading data...")
def load_titles():
    with get_engine().connect() as conn:
        df = pd.read_sql(text(f"SELECT * FROM {ALLOWED_TABLE}"), conn)
    return prepare(df)


def render_chart(df, spec, key):
    kind, x, y, title = spec.get("chart"), spec.get("x"), spec.get("y"), spec.get("title")
    if kind in (None, "none") or df.empty or x not in df.columns or y not in df.columns:
        return
    if not pd.api.types.is_numeric_dtype(df[y]):
        return
    red = ["#E50914", "#B20710", "#f5f5f1", "#9a9a9a", "#564d4d", "#831010"]
    if kind == "bar":
        if len(df) > 8 and not pd.api.types.is_numeric_dtype(df[x]):
            fig = px.bar(df, x=y, y=x, orientation="h", title=title, color_discrete_sequence=red)
            fig.update_yaxes(autorange="reversed")
        else:
            fig = px.bar(df, x=x, y=y, title=title, color_discrete_sequence=red)
    elif kind == "line":
        fig = px.line(df, x=x, y=y, markers=True, title=title, color_discrete_sequence=red)
    elif kind == "pie":
        fig = px.pie(df, names=x, values=y, title=title, color_discrete_sequence=red, hole=0.45)
    else:
        return
    st.plotly_chart(fig, key=key)


def render_assistant(msg, key):
    if msg.get("error"):
        st.error(msg["error"])
    elif not msg.get("sql"):
        st.info(msg["message"])
    else:
        st.write(msg["summary"])
        render_chart(msg["df"], msg["chart"], key)
        st.dataframe(msg["df"], hide_index=True)
        if msg["truncated"]:
            st.caption(f"Showing the first {MAX_ROWS} rows.")
        with st.expander("View SQL"):
            st.code(msg["sql"], language="sql")


st.markdown(CSS, unsafe_allow_html=True)
st.session_state.setdefault("messages", [])
messages = st.session_state.messages

try:
    all_titles = load_titles()
except Exception:
    st.error("Could not load the data. Check DATABASE_URL and that you ran: python load_data.py netflix_titles.csv")
    st.stop()

BASE_COLS = ["show_id", "type", "title", "director", "cast_members", "country", "date_added",
             "release_year", "rating", "duration", "listed_in", "description"]

filtered = sidebar_filters(all_titles)
with st.sidebar:
    st.divider()
    st.caption(f"AI questions used: {len(messages)}/{MAX_QUESTIONS}")
    if st.button("Clear AI conversation"):
        st.session_state.messages = []
        st.rerun()

st.markdown("<h1>🎬 <span style='color:#E50914'>Netflix</span> Insights</h1>", unsafe_allow_html=True)
st.caption("Explore the catalog with an interactive dashboard, or ask the AI questions in plain English.")

tab_dash, tab_ai, tab_explore = st.tabs(["📊 Dashboard", "🤖 Ask AI", "🔎 Explore titles"])

with tab_dash:
    render_dashboard(filtered)

with tab_explore:
    render_explore(filtered, BASE_COLS)

with tab_ai:
    st.markdown("Ask anything about the catalog. The AI writes the SQL, runs it on PostgreSQL and explains the result.")
    st.caption("The AI searches the full dataset (sidebar filters do not apply here).")
    cols = st.columns(3)
    for i, q in enumerate(EXAMPLES):
        if cols[i % 3].button(q, key=f"ex_{i}"):
            st.session_state.pending = q

    with st.form("ask_form", clear_on_submit=True):
        typed = st.text_input("Your question", placeholder="e.g. Which year had the most Indian movies added?")
        submitted = st.form_submit_button("Ask")

    question = st.session_state.pop("pending", None) or (typed.strip() if submitted and typed else None)

    if question:
        if len(messages) >= MAX_QUESTIONS:
            st.warning("Question limit reached for this session. Clear the conversation to continue.")
        else:
            with st.spinner("Writing and running SQL..."):
                try:
                    history = [m for m in messages if m.get("sql")]
                    msg = answer_question(question, history)
                except LLMError as exc:
                    msg = {"question": question, "error": f"AI is unavailable: {exc}"}
                except SQLAlchemyError:
                    msg = {"question": question, "error": "Database error. Please try again."}
            messages.append(msg)

    for i in range(len(messages) - 1, -1, -1):  # newest first
        with st.chat_message("user"):
            st.write(messages[i]["question"])
        with st.chat_message("assistant"):
            render_assistant(messages[i], f"ai_chart_{i}")