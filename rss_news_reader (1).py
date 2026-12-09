"""
RSS News Reader with Summaries

Install:  pip install streamlit feedparser requests beautifulsoup4
Run:      streamlit run rss_news_reader.py
"""

import calendar
import html
import re
from collections import Counter
from datetime import datetime

import feedparser
import requests
import streamlit as st
from bs4 import BeautifulSoup

st.set_page_config(page_title="RSS News Reader", page_icon="📰", layout="wide")

DEFAULT_FEEDS = {
    "BBC World": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "BBC Technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "The Hindu - National": "https://www.thehindu.com/news/national/feeder/default.rss",
    "Times of India - Top": "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
    "TechCrunch": "https://techcrunch.com/feed/",
    "NASA": "https://www.nasa.gov/feed/",
}

HEADERS = {"User-Agent": "Mozilla/5.0 (RSS Reader)"}

STOPWORDS = set(
    """a about after all also an and any are as at be because been before being but by
    can could did do does for from had has have he her his how i if in into is it its
    just more most new no not now of on one only or other our out over said say says
    she so some such than that the their them then there these they this those to
    under up was we were what when where which while who will with would you your""".split()
)


# ---------- Helpers ----------
def clean_html(text: str) -> str:
    """Strip HTML tags and extra whitespace."""
    text = BeautifulSoup(text or "", "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def escape_md(text: str) -> str:
    """Stop feed text from being read as Markdown."""
    return re.sub(r"([\\`*_{}\[\]<>#|~$])", r"\\\1", text)


def summarize(text: str, num_sentences: int = 3) -> str:
    """Extractive summary: keep the sentences with the most frequent keywords."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(sentences) <= num_sentences:
        return text

    def tokens(s):
        return [w for w in re.findall(r"[a-z']+", s.lower()) if w not in STOPWORDS and len(w) > 2]

    freq = Counter(w for s in sentences for w in tokens(s))
    if not freq:
        return " ".join(sentences[:num_sentences])

    def score(i):
        words = tokens(sentences[i])
        if len(words) < 4:
            return 0
        average = sum(freq[w] for w in words) / len(words)
        return average * (1.2 if i < 3 else 1.0)  # news puts key facts first

    best = sorted(range(len(sentences)), key=score, reverse=True)[:num_sentences]
    return " ".join(sentences[i] for i in sorted(best))


# ---------- Data fetching ----------
@st.cache_data(ttl=600, show_spinner=False)
def fetch_feed(source: str, url: str) -> list[dict]:
    response = requests.get(url, headers=HEADERS, timeout=10)
    response.raise_for_status()
    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("Not a valid RSS/Atom feed")

    articles = []
    for entry in parsed.entries:
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        articles.append(
            {
                "source": source,
                "title": clean_html(entry.get("title", "Untitled")),
                "link": entry.get("link", ""),
                "description": clean_html(entry.get("summary", "")),
                # Feed times are UTC; convert to the computer's local time
                "date": datetime.fromtimestamp(calendar.timegm(stamp)) if stamp else None,
            }
        )
    return articles


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_article_text(url: str) -> str:
    response = requests.get(url, headers=HEADERS, timeout=10)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()
    container = soup.find("article") or soup
    paragraphs = [p.get_text(" ", strip=True) for p in container.find_all("p")]
    return " ".join(p for p in paragraphs if len(p) > 50)


# ---------- Sidebar ----------
if "feeds" not in st.session_state:
    st.session_state.feeds = DEFAULT_FEEDS.copy()

with st.sidebar:
    st.header("⚙️ Settings")

    with st.form("add_feed", clear_on_submit=True):
        name = st.text_input("Feed name")
        url = st.text_input("Feed URL")
        if st.form_submit_button("➕ Add feed"):
            if name and url.startswith(("http://", "https://")):
                st.session_state.feeds[name] = url
                st.success(f"Added {name}")
            else:
                st.error("Enter a name and a valid URL.")

    selected = st.multiselect(
        "Sources",
        list(st.session_state.feeds),
        default=list(DEFAULT_FEEDS)[:2],
    )
    query = st.text_input("🔍 Search headlines")
    max_items = st.slider("Articles to show", 5, 50, 15)
    num_sentences = st.slider("Summary length (sentences)", 1, 6, 3)

    if st.button("🔄 Refresh news"):
        fetch_feed.clear()
        fetch_article_text.clear()


# ---------- Main page ----------
st.title("📰 RSS News Reader")

if not selected:
    st.info("Pick at least one source from the sidebar.")
    st.stop()

articles = []
with st.spinner("Fetching news..."):
    for source in selected:
        try:
            articles += fetch_feed(source, st.session_state.feeds[source])
        except Exception as e:
            st.warning(f"Could not load {source}: {e}")

if query:
    q = query.lower()
    articles = [a for a in articles if q in (a["title"] + " " + a["description"]).lower()]

articles.sort(key=lambda a: a["date"] or datetime.min, reverse=True)
articles = articles[:max_items]

st.caption(f"Showing {len(articles)} articles")

if not articles:
    st.info("No articles found.")

for i, article in enumerate(articles):
    with st.container(border=True):
        st.subheader(escape_md(article["title"]))
        when = article["date"].strftime("%d %b %Y, %H:%M") if article["date"] else "Date unknown"
        st.caption(f"{article['source']} • {when}")

        if article["description"]:
            st.write(escape_md(summarize(article["description"], num_sentences)))

        col1, col2 = st.columns([1, 4])
        wants_summary = col1.button("✨ Summarize full article", key=f"sum_{i}_{article['link']}")
        if article["link"].startswith(("http://", "https://")):
            col2.link_button("Read original ↗", article["link"])

        if wants_summary:
            try:
                with st.spinner("Summarizing..."):
                    text = fetch_article_text(article["link"])
                if text:
                    st.success(escape_md(summarize(text, num_sentences)))
                else:
                    st.warning("Couldn't extract text. The site may block readers or need JavaScript.")
            except requests.RequestException as e:
                st.error(f"Failed to fetch article: {e}")
