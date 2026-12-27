"""Read or search the HR policies the assistant uses."""

from html import escape

import streamlit as st

from ui import api_client


def clause(source_id: str, title: str, text: str) -> str:
    return (
        f'<article class="clause"><h4><code>{escape(source_id)}</code>{escape(title)}</h4>'
        f"<p>{escape(text)}</p></article>"
    )


st.title("HR handbook")
st.write("The assistant answers policy questions only from these documents, and names the clause it used.")
query = st.text_input("Search the handbook", placeholder="For example: working from another country", max_chars=300)
if query.strip():
    results = api_client.get("/policies/search", q=query)
    if results:
        st.html("".join(clause(r["source_id"], r["section_title"], r["text"]) for r in results))
    else:
        st.info("Nothing in the handbook covers this. Try other words, or open a policy below.")
else:
    policies = api_client.get("/policies")
    for tab, policy in zip(st.tabs([p["title"] for p in policies]), policies, strict=True):
        with tab:
            st.caption(f"Version {policy['version']}, in force from {policy['effective']}")
            chapter, html = "", ""
            for section in policy["sections"]:
                new_chapter, title = section["section_title"].split(": ", 1)
                if new_chapter != chapter:
                    chapter = new_chapter
                    html += f"<h3>{escape(chapter)}</h3>"
                html += clause(section["source_id"], title, section["text"])
            st.html(html)
