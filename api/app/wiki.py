import requests

def get_wiki_content_from_keywords(key_words_csv: str):
    """
    Fetch Wikipedia REST summary extracts for a comma-separated keyword list.

    Args:
        key_words_csv: Comma-separated keywords produced by the first LLM call
                       (e.g. "Python,programming language,Guido van Rossum").

    Returns:
        List of dicts: [{"keyword": "...", "content": "<extract or empty>"}, ...]
    """
    # Split CSV string from the LLM into individual search terms
    key_words_list = key_words_csv.split(",")
    wiki_entries = []
    # Wikipedia REST API summary endpoint (title goes after the trailing slash)
    wiki_url = "https://en.wikipedia.org/api/rest_v1/page/summary/"
    # Wikipedia requires a descriptive User-Agent for API clients
    headers = {
        "User-Agent": "MyWikiApp/1.0 (sahasrangshu.guha@wbdcontractor.com)"
    }
    for keyword in key_words_list:
        # Query params kept for compatibility / future MediaWiki Action API use
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": keyword,
            "gsrlimit": 1,
            "prop": "extracts",
            "exintro": 1,
            "explaintext": 1,
            "format": "json",
            "formatversion": 2,
        }
        try:
            # Build page summary URL: spaces in titles become underscores
            api = wiki_url + keyword.strip().replace(" ", "_")
            response = requests.get(
                api,
                headers=headers,
                params=params,
                timeout=15,  # Avoid hanging the worker on slow Wikipedia responses
            )
            data = response.json()
            # Prefer the 'extract' field from the summary payload; default to empty
            wiki_entries.append({"keyword": keyword, "content": data.get("extract", "")})

        except Exception as e:
            # Skip failed keywords but continue gathering the rest
            print(e)
        continue
    return wiki_entries

def prepare_context(context_list: list[dict[str, str]]):
    """
    Flatten Wikipedia keyword/extract pairs into a single context string for the LLM.

    Args:
        context_list: Output of get_wiki_content_from_keywords().

    Returns:
        Multiline string of the form:
          keyword->
          <extract>
          ...
    """
    context = ""
    for entry in context_list:
        context += entry["keyword"]
        context += "->"
        context += "\n"
        context += entry["content"]
        context += "\n"
    return context
