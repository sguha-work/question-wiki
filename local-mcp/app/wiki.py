import asyncio
import httpx

class Wiki:

    def prepare_context(self, context_list: list[dict[str, str]]):
        context = ""
        for entry in context_list:
            context += entry["keyword"]
            context += "->"
            context += "\n"
            context += entry["content"]
            context += "\n"
        return context
    
    async def get_wiki_context_by_ketword(self, client: httpx.AsyncClient, keyword):
        wiki_url = "https://en.wikipedia.org/api/rest_v1/page/summary/"
        headers = {
            "User-Agent": "MyWikiApp/1.0 (sahasrangshu.guha@wbdcontractor.com)"
        }
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": keyword,
            "gsrlimit": 1,
            "prop": "extracts",
            "exintro": 1,
            "explaintext": 1,
            "format": "json",
            "formatversion": 2
        }
        try:
            api = wiki_url + keyword.strip().replace(" ", "_")
            response = await client.get(api, headers=headers,params=params, follow_redirects=True)
            if response.status_code == 200:
                data = response.json()
                return {"keyword": keyword, "content": data.get("extract", "")}
            return None 
        except Exception as e:
            print(e)
        return None

    async def get_wiki_context(self, key_words_csv):
        key_words_list = key_words_csv.split(",")
        wiki_entries = []
        async with httpx.AsyncClient(timeout=10.0) as client:
            tasks = [self.get_wiki_context_by_ketword(client, kw) for kw in key_words_list]
            wiki_entries = await asyncio.gather(*tasks)
        return self.prepare_context(wiki_entries)

wiki = Wiki()