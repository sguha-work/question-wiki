import multiprocessing
from app.llm import llm
import requests

def handle_muilti_llm_child_process(question: str):
    
    def get_wiki_content_from_keywords(key_words_csv: str):
        key_words_list = key_words_csv.split(",")
        wiki_entries = []
        wiki_url = "https://en.wikipedia.org/api/rest_v1/page/summary/"
        headers = {
            "User-Agent": "MyWikiApp/1.0 (sahasrangshu.guha@wbdcontractor.com)"
        }
        for keyword in key_words_list:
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
                response = requests.get(
                    api,
                    headers=headers,
                    params=params,
                    timeout=15
                )
                data = response.json()
                wiki_entries.append({"keyword": keyword, "content": data.get("extract", "")})

            except Exception as e:
                print(e)
            continue
        return wiki_entries

    def prepare_context(context_list: list[dict[str, str]]):
        context = ""
        for entry in context_list:
            context += entry["keyword"]
            context += "->"
            context += "\n"
            context += entry["content"]
            context += "\n"
        return context
    
    def multi_llm_worker(request_queue, response_queue):
        key_validator_response = llm.validate_key()
        if key_validator_response['status'] == 200:
            connection_result = llm.connect()
            if connection_result:
                while True:
                    task = request_queue.get()
                    if task == "STOP":
                        print("[CHILD Process] Shutting down...")
                        return
                    action = task.get("action")
                    if action == "CALL_LLM":
                        # first calling the llm to get wiki search friendly keyword
                        system_prompt = (
                            "You are a content writer whoose job is to figureout the wikipedia friendly search keywords from a question or a statement from user. The output must be a comma separated sentence of keywords. Please note for context size limitation try to limit the keyword count to max 5 which are best matching for the user's question "
                            "If the answer is not contained in the excerpts, say you do not have enough information from the document."
                        )
                        user_question = task.get("user_question")
                        answer_result_from_llm = llm.call(system_prompt, user_question) # expecting a csv of search friendly kewords
                        wikipedia_content_list = get_wiki_content_from_keywords(answer_result_from_llm) 
                        final_context = prepare_context(wikipedia_content_list)
                        system_prompt = (
                            "You are a content writer whoose job is to prepare a professional content based on user provided question and given contexts. "
                            "If the answer is not contained in the excerpts, say you do not have enough information."
                        )
                        user_prompt = f"""
                            Context from the Wikipedia:
                            {final_context}
                            Question: {user_question}
                        """
                        final_answer_from_llm = llm.call(system_prompt, user_prompt)
                        response_queue.put(f"'{final_answer_from_llm}'")
                        pass
                
            else:
                # connect to llm failed
                return False
        else:
            # openrouter key validation failed
            return False
        
    if __name__ == "__main__":
        # Create two conveyor belts (Queues) to communicate
        req_queue = multiprocessing.Queue()  
        res_queue = multiprocessing.Queue()
        multi_llm_process = multiprocessing.Process(
            target=multi_llm_worker, 
            args=(req_queue, res_queue)
        )
        multi_llm_process.start()
        req_queue.put({"action": "CALL_LLM", "user_question": question})
        result = res_queue.get()
        req_queue.put("STOP")
        return result
    