"""Dashboard + explorer views for the Netflix dataset (pure pandas + Plotly)."""
import pandas as pd
import plotly.express as px
import streamlit as st

RED, GREY = "#E50914", "#9a9a9a"
TYPE_COLORS = {"Movie": RED, "TV Show": GREY}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FILTER_KEYS = ["f_type", "f_years", "f_country", "f_genre", "f_rating"]

CSS = """
<style>
.block-container {padding-top: 3.5rem;}
div[data-testid="stMetric"] {
    background: rgba(127,127,127,0.10); border: 1px solid rgba(127,127,127,0.30);
    border-left: 4px solid #E50914; padding: 14px 16px; border-radius: 10px;
}
div[data-testid="stMetricLabel"], div[data-testid="stMetricLabel"] p {opacity: 0.85;}
div[data-testid="stMetricValue"] {font-size: 1.9rem; font-weight: 700;}
.insight {
    background: rgba(127,127,127,0.10); border: 1px solid rgba(127,127,127,0.30);
    border-left: 4px solid #E50914; border-radius: 10px; padding: 12px 14px;
    font-size: 0.95rem; line-height: 1.4;
}
</style>
"""


# ---------- data prep ----------
def _split(value):
    if not isinstance(value, str):
        return []
    return [p.strip() for p in value.split(",") if p.strip()]


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for src, dst in (("country", "countries"), ("listed_in", "genres"),
                     ("director", "directors"), ("cast_members", "cast_list")):
        df[dst] = df[src].map(_split)
    added = pd.to_datetime(df["date_added"], errors="coerce")
    df["added_year"] = added.dt.year
    df["added_month"] = added.dt.month
    return df


def top_counts(df: pd.DataFrame, col: str, n: int = 10) -> pd.DataFrame:
    s = df[col].explode().dropna()
    return s.value_counts().head(n).rename_axis("name").reset_index(name="titles")


# ---------- chart helpers ----------
def style(fig, height=340):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=50, b=10),
                      legend_title_text=None, title_font_size=16)
    return fig


def show(fig, key):
    st.plotly_chart(style(fig), key=key)


def hbar(data, title):
    fig = px.bar(data, x="titles", y="name", orientation="h", text="titles", title=title)
    fig.update_traces(marker_color=RED, textposition="outside", cliponaxis=False)
    fig.update_yaxes(autorange="reversed", title=None)
    fig.update_xaxes(title=None, showgrid=False)
    return fig


# ---------- sidebar filters ----------
def sidebar_filters(df: pd.DataFrame) -> pd.DataFrame:
    st.sidebar.subheader("🎛️ Filters")
    st.sidebar.caption("Apply to Dashboard and Explore.")
    if st.sidebar.button("Reset filters"):
        for k in FILTER_KEYS:
            st.session_state.pop(k, None)

    types = sorted(df["type"].dropna().unique())
    sel_types = st.sidebar.multiselect("Type", types, default=types, key="f_type")

    years_series = df["release_year"].dropna()
    lo, hi = int(years_series.min()), int(years_series.max())
    years = st.sidebar.slider("Release year", lo, hi, (lo, hi), key="f_years") if lo < hi else (lo, hi)

    country_opts = top_counts(df, "countries", 60)["name"].tolist()
    genre_opts = top_counts(df, "genres", 100)["name"].tolist()
    rating_opts = df["rating"].value_counts().index.tolist()
    sel_countries = st.sidebar.multiselect("Country", country_opts, key="f_country", placeholder="All countries")
    sel_genres = st.sidebar.multiselect("Genre", genre_opts, key="f_genre", placeholder="All genres")
    sel_ratings = st.sidebar.multiselect("Rating", rating_opts, key="f_rating", placeholder="All ratings")

    out = df
    if sel_types:
        out = out[out["type"].isin(sel_types)]
    out = out[out["release_year"].between(years[0], years[1])]
    if sel_countries:
        out = out[out["countries"].map(lambda l: any(c in l for c in sel_countries))]
    if sel_genres:
        out = out[out["genres"].map(lambda l: any(g in l for g in sel_genres))]
    if sel_ratings:
        out = out[out["rating"].isin(sel_ratings)]
    st.sidebar.success(f"{len(out):,} of {len(df):,} titles selected")
    return out


# ---------- dashboard ----------
def render_dashboard(df: pd.DataFrame) -> None:
    if df.empty:
        st.warning("No titles match the current filters. Try widening them in the sidebar.")
        return

    movies = df[df["type"] == "Movie"]
    shows = df[df["type"] == "TV Show"]
    movie_mins = movies.loc[movies["duration_unit"] == "min", "duration_value"].dropna()
    med_len = f"{movie_mins.median():.0f} min" if len(movie_mins) else "-"
    n_countries = df["countries"].explode().dropna().nunique()

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total titles", f"{len(df):,}")
    k2.metric("Movies", f"{len(movies):,}")
    k3.metric("TV shows", f"{len(shows):,}")
    k4.metric("Countries", f"{n_countries:,}")
    k5.metric("Median movie length", med_len)

    # Auto insights
    tc, tg = top_counts(df, "countries", 1), top_counts(df, "genres", 1)
    added = df["added_year"].dropna()
    insights = []
    if len(tc):
        insights.append(f"🌍 <b>{tc.name[0]}</b> leads with <b>{tc.titles[0]:,}</b> titles.")
    if len(tg):
        insights.append(f"🎭 <b>{tg.name[0]}</b> is the most common genre ({tg.titles[0]:,} titles).")
    if len(added):
        peak = int(added.value_counts().idxmax())
        insights.append(f"📅 The most titles were added in <b>{peak}</b> ({int((added == peak).sum()):,}).")
    if insights:
        cols = st.columns(len(insights))
        for c, text_ in zip(cols, insights):
            c.markdown(f"<div class='insight'>{text_}</div>", unsafe_allow_html=True)
    st.write("")

    # Row: type split + added per year
    c1, c2 = st.columns([1, 2])
    with c1:
        counts = df["type"].value_counts().rename_axis("type").reset_index(name="titles")
        fig = px.pie(counts, names="type", values="titles", hole=0.55, title="Movies vs TV shows",
                     color="type", color_discrete_map=TYPE_COLORS)
        fig.update_traces(textinfo="percent+label")
        fig.update_layout(showlegend=False)
        show(fig, "c_type")
    with c2:
        by_year = (df.dropna(subset=["added_year"]).groupby(["added_year", "type"]).size()
                   .reset_index(name="titles"))
        by_year["added_year"] = by_year["added_year"].astype(int)
        fig = px.bar(by_year, x="added_year", y="titles", color="type", title="Titles added to Netflix per year",
                     color_discrete_map=TYPE_COLORS)
        fig.update_xaxes(title=None, dtick=1, tickformat="d")
        fig.update_yaxes(title=None)
        show(fig, "c_added")

    # Row: countries + genres
    c1, c2 = st.columns(2)
    with c1:
        show(hbar(top_counts(df, "countries", 10), "Top 10 countries"), "c_countries")
    with c2:
        show(hbar(top_counts(df, "genres", 10), "Top 10 genres"), "c_genres")

    # Row: release trend + ratings
    c1, c2 = st.columns(2)
    with c1:
        rel = df.dropna(subset=["release_year"]).copy()
        rel = rel[rel["release_year"] >= rel["release_year"].max() - 40]
        trend = rel.groupby(["release_year", "type"]).size().reset_index(name="titles")
        fig = px.line(trend, x="release_year", y="titles", color="type", markers=True,
                      title="Titles by release year (last 40 years)", color_discrete_map=TYPE_COLORS)
        fig.update_xaxes(title=None, tickformat="d")
        fig.update_yaxes(title=None)
        show(fig, "c_release")
    with c2:
        ratings = df["rating"].value_counts().head(12).rename_axis("rating").reset_index(name="titles")
        fig = px.bar(ratings, x="rating", y="titles", text="titles", title="Content ratings")
        fig.update_traces(marker_color=RED, textposition="outside", cliponaxis=False)
        fig.update_xaxes(title=None)
        fig.update_yaxes(title=None, showgrid=False)
        show(fig, "c_ratings")

    # Row: duration + seasons
    c1, c2 = st.columns(2)
    with c1:
        if len(movie_mins):
            fig = px.histogram(movie_mins.to_frame("minutes"), x="minutes", nbins=30, title="Movie length (minutes)")
            fig.update_traces(marker_color=RED)
            fig.update_xaxes(title=None)
            fig.update_yaxes(title=None)
            show(fig, "c_duration")
        else:
            st.info("No movies in the current selection.")
    with c2:
        seasons = shows.loc[shows["duration_unit"] == "season", "duration_value"].dropna()
        if len(seasons):
            sc = seasons.astype(int).clip(upper=10).value_counts().sort_index().rename_axis("seasons").reset_index(name="titles")
            sc["seasons"] = sc["seasons"].astype(str).replace({"10": "10+"})
            fig = px.bar(sc, x="seasons", y="titles", text="titles", title="TV shows by number of seasons")
            fig.update_traces(marker_color=GREY, textposition="outside", cliponaxis=False)
            fig.update_xaxes(title=None)
            fig.update_yaxes(title=None, showgrid=False)
            show(fig, "c_seasons")
        else:
            st.info("No TV shows in the current selection.")

    # Row: people
    c1, c2 = st.columns(2)
    with c1:
        show(hbar(top_counts(df, "directors", 10), "Top 10 directors"), "c_directors")
    with c2:
        show(hbar(top_counts(df, "cast_list", 10), "Top 10 actors"), "c_cast")

    # Heatmap
    hm = df.dropna(subset=["added_year", "added_month"])
    if len(hm):
        pv = (hm.pivot_table(index="added_year", columns="added_month", values="show_id", aggfunc="count")
                .reindex(columns=range(1, 13)).fillna(0))
        fig = px.imshow(pv.values, x=MONTHS, y=[str(int(y)) for y in pv.index], aspect="auto",
                        color_continuous_scale="Reds", title="When Netflix adds content (year x month)")
        fig.update_layout(coloraxis_showscale=False)
        show(fig, "c_heatmap")


# ---------- explorer ----------
def render_explore(df: pd.DataFrame, base_cols: list) -> None:
    q = st.text_input("Search by title, cast, director or description", key="explore_q",
                      placeholder="e.g. Stranger, Christopher Nolan, heist")
    view = df
    if q and q.strip():
        hay = (df["title"].fillna("") + " " + df["cast_members"].fillna("") + " "
               + df["director"].fillna("") + " " + df["description"].fillna("")).str.lower()
        view = df[hay.str.contains(q.strip().lower(), regex=False)]
    st.caption(f"{len(view):,} titles (sidebar filters apply). Click a row to see details.")

    table_cols = ["title", "type", "country", "release_year", "rating", "duration", "listed_in"]
    event = st.dataframe(view[table_cols], hide_index=True, height=380,
                         on_select="rerun", selection_mode="single-row", key="explore_table")
    rows = event.selection.rows if event else []
    if rows and rows[0] < len(view):
        r = view.iloc[rows[0]]
        st.markdown(f"### {r['title']}")
        st.caption(f"{r['type']} · {r['release_year']} · {r['rating']} · {r['duration']}")
        st.write(r["description"])
        st.markdown(f"**Genres:** {r['listed_in']}  \n**Country:** {r['country']}  \n"
                    f"**Director:** {r['director']}  \n**Cast:** {r['cast_members']}")
    st.download_button("⬇️ Download these results (CSV)", view[base_cols].to_csv(index=False),
                       "netflix_filtered.csv", "text/csv")