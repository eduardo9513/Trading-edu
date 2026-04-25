import streamlit as st
import pandas as pd

st.set_page_config(layout="wide")

st.title("📊 Trading Dashboard")

try:
    df = pd.read_csv("trades_history.csv")
except:
    st.warning("No hay datos aún")
    st.stop()

st.metric("Total Trades", len(df))
st.metric("Win Rate", f"{df['win'].mean()*100:.2f}%")

st.subheader("Equity Curve")
st.line_chart(df["win"].cumsum())

st.subheader("Win Rate Rolling")
st.line_chart(df["win"].rolling(20).mean())

st.dataframe(df.tail(50))