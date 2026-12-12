"""Streamlit UI: family profiles, upload/manual entry, confirm screen, charts, explanations."""

import streamlit as st


def main() -> None:
    """Render the labx app."""
    st.set_page_config(page_title="labx: Lab Report Explainer", layout="wide")
    st.title("labx: Lab Report Explainer")
    st.caption("Informational only. Not a diagnosis. Talk to your doctor about your results.")
    st.info("Scaffold only: features land from Day 1 onwards.")


main()
