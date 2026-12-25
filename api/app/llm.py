import requests
from openai import OpenAI
from app.settings import settings
class LLM:
    MODEL = "openrouter/free"
    openrouter_api_key = settings.OPENROUTER_KEY.strip()
    OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
    openrouter_client = None
    
    def __init__(self, model = "openrouter/free"):
        self.MODEL = model

    def validate_key(self):
        response = requests.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {self.openrouter_api_key}"})
        result = response.json()
        if response.ok:
            key_info = result["data"]
            print(f"Success! OpenRouter accepted your key {key_info['label']}")
            return {
                "status": 200,
                "message": f"Success! OpenRouter accepted your key {key_info['label']}"
            }
        else:
            print(f"OpenRouter did not accept this key: {result['error']['message']} (error {response.status_code})")
            return {
                    "status": 403,
                    "message": f"OpenRouter did not accept this key: {result['error']['message']} (error {response.status_code})"
                }
    
    def connect(self):
        try:
            self.openrouter_client = OpenAI(api_key=self.openrouter_api_key, base_url=self.OPENROUTER_BASE_URL, timeout=120, max_retries=5)
            print("connected to open router service")
            return True
        except Exception as e:
            print(e)
            return False
    
    def call(self, system_prompt = (''), user_text= '', temparature= 0.2):
        user_prompt = f"""
        User's message: {user_text}"""
        # D. Call OpenRouter free model
        response = self.openrouter_client.chat.completions.create(
            model=self.MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temparature  # Low temperature keeps answers factual and grounded
        )
        print("Model used->", response.model)
        usage = response.usage

        # Token counts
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
                "total_tokens": total_tokens
            }, 
            "cost": cost
        }

llm = LLM()