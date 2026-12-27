"""
OpenRouter LLM client wrapper.

Validates the API key, opens an OpenAI-compatible client pointed at OpenRouter,
and exposes a simple `call()` method for chat completions with usage metadata.
"""

import requests
from openai import OpenAI
import json
from app.settings import settings
from app.wiki import get_wiki_content_from_keywords, prepare_context

class LLM:
    """
    Thin wrapper around the OpenRouter chat completions API.

    Default model is a free OpenRouter route; callers can pass a different model
    name when constructing an instance.
    """

    # Default free model route on OpenRouter (overridable per instance in __init__)
    MODEL = "openrouter/free"
    # API key from environment / .env (strip whitespace to avoid auth failures)
    openrouter_api_key = settings.OPENROUTER_KEY.strip()
    # OpenAI SDK base URL redirected to OpenRouter's compatible endpoint
    OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
    # Lazily set by connect(); None until connect() succeeds
    openrouter_client = None

    def __init__(self, model="openrouter/free"):
        """
        Create an LLM helper bound to a specific OpenRouter model id.

        Args:
            model: OpenRouter model slug (default: free route).
        """
        self.MODEL = model

    def validate_key(self):
        """
        Check that OPENROUTER_KEY is accepted by OpenRouter.

        Calls GET /api/v1/key with a Bearer token and returns a status dict
        used by callers to decide whether to proceed with generation.

        Returns:
            dict with keys status (200 or 403) and message (human-readable).
        """
        response = requests.get(
            "https://openrouter.ai/api/v1/key",
            headers={"Authorization": f"Bearer {self.openrouter_api_key}"},
        )
        result = response.json()
        if response.ok:
            # Key is valid; include the key label from OpenRouter for logging
            key_info = result["data"]
            print(f"Success! OpenRouter accepted your key {key_info['label']}")
            return {
                "status": 200,
                "message": f"Success! OpenRouter accepted your key {key_info['label']}",
            }
        else:
            # Key rejected — surface provider error message and HTTP status
            print(
                f"OpenRouter did not accept this key: {result['error']['message']} "
                f"(error {response.status_code})"
            )
            return {
                "status": 403,
                "message": (
                    f"OpenRouter did not accept this key: {result['error']['message']} "
                    f"(error {response.status_code})"
                ),
            }

    def connect(self):
        """
        Instantiate the OpenAI SDK client pointed at OpenRouter.

        Must be called successfully before `call()`. Uses a long timeout and
        several retries to tolerate transient network/provider issues.

        Returns:
            True on success, False if client construction raises.
        """
        try:
            self.openrouter_client = OpenAI(
                api_key=self.openrouter_api_key,
                base_url=self.OPENROUTER_BASE_URL,
                timeout=120,   # Seconds before a single request is aborted
                max_retries=5,  # Automatic retries for transient failures
            )
            print("connected to open router service")
            return True
        except Exception as e:
            print(e)
            return False

    def get_wiki_search_keywords(self, question: str):
        system_prompt = (
                "You are a content writer whoose job is to figureout the wikipedia friendly search keywords from a question or a statement from user. The output must be a comma separated sentence of keywords. Please note for context size limitation try to limit the keyword count to max 5 which are best matching for the user's question "
                "If the answer is not contained in the excerpts, say you do not have enough information from the document."
            )

        user_prompt = f"""
        Question: {question}"""

        # D. Call OpenRouter free model
        response = self.openrouter_client.chat.completions.create(
            model=self.MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.2  # Low temperature keeps answers factual and grounded
        )
        print("Model used->", response.model)
        return response.choices[0].message.content

    # Tools Section
    # preparing the tool method
    def tool_fetch_wiki_context_from_question(self, qsn: str):
        keywords_csv_for_wikipedia = self.get_wiki_search_keywords(qsn)
        print(f"Keywords: {keywords_csv_for_wikipedia}")
        wiki_content_list = get_wiki_content_from_keywords(keywords_csv_for_wikipedia)
        final_context = prepare_context(wiki_content_list)
        return final_context

    # preparing tool defination json
    tool_defination_fetch_wiki_context_from_question = {
        "type": "function",
        "function": {
            "name": "tool_fetch_wiki_context_from_question",
            "description": "Read user input and prepare wiki context by extracting keywords from it and getting data from wikipedia by those keywords",
            "parameters": {
                "type": "object",
                "properties": {
                    "qsn": {"type": "string", "description": "The user given input statement"},
                },
                "required": ["qsn"],
            },
        },
    }
    tools = [tool_defination_fetch_wiki_context_from_question]
    # tool executer
    def handle_tool_call(self, tool_call):
        """Run the tool that the model asked for and package the result as a message"""
        try:
            arguments = json.loads(tool_call.function.arguments)
            result = self.tool_fetch_wiki_context_from_question(**arguments)
        except Exception as error:
            result = f"The tool call failed: {error}"
        return {"role": "tool", "tool_call_id": tool_call.id, "content": result}

    # End of tools section
    def call(self, system_prompt=(""), user_text="", temparature=0.2):
        """
        Send a chat completion request and return text plus usage metadata.

        Args:
            system_prompt: Instructions that steer the model's behavior.
            user_text: The user-facing content / question (wrapped into a user message).
            temparature: Sampling temperature (low = more factual / deterministic).

        Returns:
            dict with keys:
              - text: model reply content
              - model: actual model id used by the provider
              - tokens: prompt / completion / total token counts
              - cost: OpenRouter cost field when present, else None
        """
        # Wrap user input in a consistent prompt template
        user_prompt = f"""
        User's message: {user_text}"""
        # Call OpenRouter free (or configured) model via OpenAI-compatible SDK
        response = self.openrouter_client.chat.completions.create(
            model=self.MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temparature,  # Low temperature keeps answers factual and grounded
        )
        print("Model used->", response.model)
        usage = response.usage

        # Token counts from the usage object returned with the completion
        prompt_tokens = usage.prompt_tokens
        completion_tokens = usage.completion_tokens
        total_tokens = usage.total_tokens

        # Cost (OpenRouter-specific extra field on the OpenAI SDK usage object)
        cost = getattr(usage, "cost", None)

        return {
            "text": response.choices[0].message.content,
            "model": response.model,
            "tokens": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
            },
            "cost": cost,
        }

    def call_with_tools(self, system_prompt=(""), user_text="", temparature=0.2):
            # Wrap user input in a consistent prompt template
            user_prompt = f"""
            User's message: {user_text}"""
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            # Call OpenRouter free (or configured) model via OpenAI-compatible SDK
            response = self.openrouter_client.chat.completions.create(
                model=self.MODEL,
                messages=messages,
                temperature=temparature,  # Low temperature keeps answers factual and grounded
                tools=self.tools
            )
            message = response.choices[0].message
            messages.append(message)
            for tool_call in message.tool_calls:
                messages.append(self.handle_tool_call(tool_call))

            response = self.openrouter_client.chat.completions.create(model=self.MODEL, messages=messages, tools=self.tools)
            print("Model used->", response.model)
            usage = response.usage
    
            # Token counts from the usage object returned with the completion
            prompt_tokens = usage.prompt_tokens
            completion_tokens = usage.completion_tokens
            total_tokens = usage.total_tokens
    
            # Cost (OpenRouter-specific extra field on the OpenAI SDK usage object)
            cost = getattr(usage, "cost", None)
    
            return {
                "text": response.choices[0].message.content,
                "model": response.model,
                "tokens": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                },
                "cost": cost,
            }
    
# Shared default LLM instance used by routes and the background worker
llm = LLM()
