"""
OpenRouter LLM client wrapper.

Validates the API key, opens an OpenAI-compatible client pointed at OpenRouter,
and exposes:
  - `call()`: plain chat completion (used by the direct/sync answer path)
  - `call_with_tools()`: chat completion that lets the model call a local tool

How the tool achieves the objective
------------------------------------
The objective of the async path is a professional answer grounded in Wikipedia,
not only the model's prior knowledge. `call_with_tools()` advertises one tool,
`tool_fetch_wiki_context_from_question`. The model decides to call it with the
user question. The app then:
  1. asks the model (via `get_wiki_search_keywords`) for up to 5 Wikipedia keywords
  2. fetches page summaries (`wiki.get_wiki_content_from_keywords`)
  3. flattens them into context (`wiki.prepare_context`)
That context is returned to the model as a tool result. A second completion
writes the final answer using the tool output.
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
        """
        Inner LLM step used by the Wikipedia tool (not a tool itself).

        Turns the user question into a short comma-separated list of Wikipedia
        search keywords (capped at about 5 by the system prompt). The tool
        `tool_fetch_wiki_context_from_question` uses this string to look up pages.

        Args:
            question: Original user question passed into the tool as `qsn`.

        Returns:
            Model text, expected to be a CSV of keywords.
        """
        # Prompt the model to emit keywords only, so Wikipedia lookups stay small
        system_prompt = (
                "You are a content writer whoose job is to figureout the wikipedia friendly search keywords from a question or a statement from user. The output must be a comma separated sentence of keywords. Please note for context size limitation try to limit the keyword count to max 5 which are best matching for the user's question "
                "If the answer is not contained in the excerpts, say you do not have enough information from the document."
            )

        user_prompt = f"""
        Question: {question}"""

        # Separate completion (no tools): keyword extraction only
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

    # --- Tools section ---
    # This is the Python function the model is allowed to invoke by name.
    # It is the mechanism that gathers Wikipedia context for the final answer.
    def tool_fetch_wiki_context_from_question(self, qsn: str):
        """
        Tool implementation: build Wikipedia context for one user question.

        Called only when the model emits a tool call named
        `tool_fetch_wiki_context_from_question`. The returned string is sent
        back to the model so the follow-up completion can answer from excerpts.

        Args:
            qsn: User question the model extracted as the tool argument.

        Returns:
            Flattened Wikipedia context (keyword plus page extract per line).
        """
        # Step 1 of the tool: LLM keyword extraction
        keywords_csv_for_wikipedia = self.get_wiki_search_keywords(qsn)
        print(f"Keywords: {keywords_csv_for_wikipedia}")
        # Step 2 of the tool: HTTP lookups against Wikipedia summaries
        wiki_content_list = get_wiki_content_from_keywords(keywords_csv_for_wikipedia)
        # Step 3 of the tool: one context blob the model can read as tool output
        final_context = prepare_context(wiki_content_list)
        return final_context

    # JSON schema advertised to the model so it knows the tool name, purpose, and args.
    # OpenAI/OpenRouter function-calling format: type=function plus parameters schema.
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
    # List passed as `tools=` on chat completions so the model can request this function
    tools = [tool_defination_fetch_wiki_context_from_question]

    def handle_tool_call(self, tool_call):
        """
        Execute one tool call requested by the model and wrap the result.

        Parses the JSON arguments the model sent, runs
        `tool_fetch_wiki_context_from_question`, and returns a message with
        role "tool" so the next completion can see the Wikipedia context.
        On failure, the error text is returned as the tool content instead of raising,
        so the model can still produce a fallback answer.
        """
        try:
            # Model sends arguments as a JSON string, e.g. {"qsn": "..."}
            arguments = json.loads(tool_call.function.arguments)
            result = self.tool_fetch_wiki_context_from_question(**arguments)
        except Exception as error:
            result = f"The tool call failed: {error}"
        # tool_call_id links this result to the specific call the model made
        return {"role": "tool", "tool_call_id": tool_call.id, "content": result}

    # --- End of tools section ---
    def call(self, system_prompt=(""), user_text="", temparature=0.2):
        """
        Send a chat completion with no tools and return text plus usage metadata.

        Used by the direct (`direct: true`) answer path. The async path uses
        `call_with_tools()` so the model can load Wikipedia context first.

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
        """
        Answer a question by letting the model call the Wikipedia context tool.

        This is the path that achieves the async objective:
          1. Send the system prompt, user question, and the tool schema.
          2. If the model requests `tool_fetch_wiki_context_from_question`, run it
             locally and append the Wikipedia context as a tool message.
          3. Call the model again with that tool result so the written answer
             is based on the fetched excerpts.

        Used by the background worker (`multi_llm_child_process`). The direct
        API path uses `call()` and does not invoke this tool.

        Returns:
            Same shape as `call()`: text, model, tokens, cost.
            Token counts are from the second (final) completion only.
        """
        # Wrap user input in a consistent prompt template
        user_prompt = f"""
            User's message: {user_text}"""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        # First completion: model may reply with tool_calls instead of final text
        response = self.openrouter_client.chat.completions.create(
            model=self.MODEL,
            messages=messages,
            temperature=temparature,  # Low temperature keeps answers factual and grounded
            tools=self.tools,  # Advertise tool_fetch_wiki_context_from_question
        )
        message = response.choices[0].message
        # Keep the assistant's tool-call message in history so the follow-up is valid
        messages.append(message)
        # Run each requested tool (normally one Wikipedia context fetch) and append results
        for tool_call in message.tool_calls:
            messages.append(self.handle_tool_call(tool_call))

        # Second completion: model now sees Wikipedia context and writes the answer
        response = self.openrouter_client.chat.completions.create(
            model=self.MODEL, messages=messages, tools=self.tools
        )
        print("Model used->", response.model)
        usage = response.usage

        # Token counts from the final completion (after the tool result is in context)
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
