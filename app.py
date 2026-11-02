import json

import streamlit as st

from book_agent.agent.graph import invoke_agent
from book_agent.config import get_settings

st.set_page_config(page_title="Book shopping agent", layout="wide")
settings = get_settings()

st.title("Book shopping agent")
st.warning(
    "Catalogue prices and ratings come from [Books to Scrape](https://books.toscrape.com/), "
    "a demo sandbox. They were randomly assigned and are not real shop prices."
)

with st.sidebar:
    st.header("Run settings")
    prompt_name = st.radio("Prompt", ["improved", "baseline"], index=0)
    st.caption(f"Snapshot: `{settings.snapshot_id}`")
    st.caption(f"Model: `{settings.openai_model}`")
    st.markdown(
        "Try: *Find up to three mystery books under £25 each, compare their descriptions, and give me links.*"
    )

if "messages" not in st.session_state:
    st.session_state.messages = []

for item in st.session_state.messages:
    with st.chat_message(item["role"]):
        st.markdown(item["content"])
        if item.get("books"):
            for book in item["books"]:
                st.markdown(
                    f"- **{book['title']}** (£{book['price_incl_tax']}, {book['category']}) "
                    f"— [source]({book['source_url']})"
                )

question = st.chat_input("Ask for books from the frozen catalogue")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Searching the catalogue snapshot..."):
            try:
                result = invoke_agent(question, prompt_name=prompt_name)
                response = result["response"]
            except Exception as exc:  # noqa: BLE001
                response = {
                    "status": "unsupported",
                    "books": [],
                    "explanation": (
                        "The agent could not run. Check PostgreSQL, OPENAI_API_KEY, and that "
                        f"snapshot `{settings.snapshot_id}` is loaded. Details: {exc}"
                    ),
                    "clarification_question": None,
                }
                result = {"latency_ms": None, "tool_call_count": None}
        explanation = response.get("explanation") or ""
        if response.get("status") == "clarification" and response.get("clarification_question"):
            explanation = f"{explanation}\n\n{response['clarification_question']}"
        st.markdown(explanation)
        books = response.get("books") or []
        for book in books:
            st.markdown(
                f"- **{book['title']}** (£{book['price_incl_tax']}, {book['category']}) "
                f"— [source]({book['source_url']})"
            )
        with st.expander("Run metadata"):
            st.json(
                {
                    "status": response.get("status"),
                    "latency_ms": result.get("latency_ms"),
                    "tool_call_count": result.get("tool_call_count"),
                    "repair_attempts": result.get("repair_attempts"),
                    "token_usage": result.get("token_usage"),
                }
            )
            st.code(json.dumps(response, indent=2, ensure_ascii=False), language="json")
        st.session_state.messages.append(
            {"role": "assistant", "content": explanation, "books": books}
        )
