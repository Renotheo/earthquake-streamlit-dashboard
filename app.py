import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(page_title="Earthquake Monitoring", page_icon="🌍", layout="wide")
st.title("🌍 Global Earthquake Monitoring Dashboard")
st.caption("Pipeline: USGS API → PySpark (Google Colab) → Supabase PostgreSQL → Streamlit Cloud")


def categorize_magnitude(m):
    if pd.isna(m):
        return "Unknown"
    if m < 3.0:
        return "Minor"
    if m < 4.0:
        return "Light"
    if m < 5.0:
        return "Moderate"
    return "Strong"


def categorize_depth(d):
    if pd.isna(d):
        return "Unknown"
    if d < 70:
        return "Shallow"
    if d <= 300:
        return "Intermediate"
    return "Deep"


@st.cache_resource
def get_engine():
    cfg = st.secrets["database"]
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=cfg["user"],
        password=cfg["password"],
        host=cfg["host"],
        port=int(cfg["port"]),
        database=cfg["dbname"],
        query={"sslmode": "require"},
    )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=60)
def load_data():
    engine = get_engine()
    with engine.connect() as conn:
        df_clean = pd.read_sql(
            text("SELECT * FROM public.earthquakes_clean ORDER BY event_time DESC"),
            conn,
        )
        df_summary = pd.read_sql(
            text("SELECT * FROM public.earthquakes_summary ORDER BY total_events DESC"),
            conn,
        )
        try:
            df_depth_summary = pd.read_sql(
                text("SELECT * FROM public.earthquakes_depth_summary ORDER BY total_events DESC"),
                conn,
            )
        except Exception:
            df_depth_summary = pd.DataFrame()
    return df_clean, df_summary, df_depth_summary


if st.button("🔄 Refresh Data from Supabase"):
    st.cache_data.clear()

df_clean, df_summary, df_depth_summary = load_data()

# Pengaman: buat magnitude_category jika tidak ada di tabel earthquakes_clean
if "magnitude_category" not in df_clean.columns:
    df_clean["magnitude_category"] = df_clean["magnitude"].apply(categorize_magnitude)

# Pengaman: buat/isi depth_category jika belum ada atau masih kosong (NULL)
depth_col = "depth_km" if "depth_km" in df_clean.columns else ("depth" if "depth" in df_clean.columns else None)
if depth_col and ("depth_category" not in df_clean.columns or df_clean["depth_category"].isna().all()):
    df_clean["depth_category"] = df_clean[depth_col].apply(categorize_depth)

# Pengaman: hitung ringkasan kedalaman otomatis jika tabel earthquakes_depth_summary kosong
if df_depth_summary.empty and "depth_category" in df_clean.columns and not df_clean.empty:
    df_depth_summary = (
        df_clean.groupby("depth_category", as_index=False)
        .agg(total_events=("magnitude", "count"), avg_magnitude=("magnitude", "mean"))
        .sort_values("total_events", ascending=False)
    )
    df_depth_summary["avg_magnitude"] = df_depth_summary["avg_magnitude"].round(2)

# Filter sidebar
st.sidebar.header("Filter Data")
min_mag = st.sidebar.slider("Minimum Magnitude", 0.0, 8.0, 2.0, 0.5)
search_place = st.sidebar.text_input("Search Location (e.g., Alaska, Japan)")

available_categories = sorted(df_clean["magnitude_category"].dropna().unique().tolist())
selected_categories = st.sidebar.multiselect(
    "Magnitude Category",
    options=available_categories,
    default=available_categories,
)

filtered = df_clean[
    (df_clean["magnitude"] >= min_mag)
    & (df_clean["magnitude_category"].isin(selected_categories))
].copy()

if search_place:
    filtered = filtered[filtered["place"].str.contains(search_place, case=False, na=False)]

# Metrik KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Events", len(filtered))
c2.metric("Average Magnitude", f"{filtered['magnitude'].mean():.2f}" if len(filtered) else "0.00")
c3.metric("Max Magnitude", f"{filtered['magnitude'].max():.2f}" if len(filtered) else "0.00")
c4.metric("Tsunami Alerts", int(filtered["tsunami"].fillna(0).sum()) if len(filtered) else 0)

# Grafik Magnitudo & Peta
col_left, col_right = st.columns([1, 1.3])
with col_left:
    st.subheader("Events by Magnitude Category")
    if not df_summary.empty:
        fig_bar = px.bar(
            df_summary,
            x="magnitude_category",
            y="total_events",
            color="magnitude_category",
            text="total_events",
        )
        st.plotly_chart(fig_bar, use_container_width=True)
    else:
        st.info("Belum ada data pada tabel earthquakes_summary.")

with col_right:
    st.subheader("Earthquake Epicenter Map")
    if len(filtered) > 0:
        st.map(filtered.rename(columns={"latitude": "lat", "longitude": "lon"}))
    else:
        st.info("Tidak ada titik gempa untuk filter saat ini.")

# Grafik Distribusi Kedalaman (Tugas Individu)
st.subheader("Earthquake Distribution by Depth Category")
if not df_depth_summary.empty:
    col_d1, col_d2 = st.columns(2)
    with col_d1:
        fig_depth_count = px.bar(
            df_depth_summary,
            x="depth_category",
            y="total_events",
            color="depth_category",
            text="total_events",
            title="Total Events per Depth Category",
            labels={"depth_category": "Depth Category", "total_events": "Total Events"},
        )
        st.plotly_chart(fig_depth_count, use_container_width=True)

    with col_d2:
        fig_depth_mag = px.bar(
            df_depth_summary,
            x="depth_category",
            y="avg_magnitude",
            color="depth_category",
            text="avg_magnitude",
            title="Average Magnitude per Depth Category",
            labels={"depth_category": "Depth Category", "avg_magnitude": "Average Magnitude"},
        )
        st.plotly_chart(fig_depth_mag, use_container_width=True)
else:
    st.info("Belum ada data distribusi kedalaman.")

st.subheader("Cleaned Earthquake Records")
st.dataframe(filtered, use_container_width=True)
