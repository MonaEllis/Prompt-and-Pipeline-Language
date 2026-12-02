"""Gemini on Vertex AI via google-genai, with disk cache and token logging.
Env: GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION (default us-central1), PPL_MODEL (verify current Flash model ID in Vertex AI docs)."""
import hashlib, json, os, time
from dataclasses import dataclass
from pathlib import Path

CACHE_DIR = Path(".cache/llm")
TOKEN_LOG = Path("logs/tokens.jsonl")
DEFAULT_MODEL = os.environ.get("PPL_MODEL", "gemini-2.5-flash")


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached: bool = False


class GeminiLLM:
    def __init__(self, model=DEFAULT_MODEL, temperature=0.1):
        self.model, self.temperature, self._client = model, temperature, None
        self.total_prompt = self.total_completion = 0

    def client(self):
        if self._client is None:
            from google import genai
            self._client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"],
                                        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"))
        return self._client

    def generate(self, prompt, schema=None):
        schema_repr = json.dumps(schema.model_json_schema(), sort_keys=True) if schema else ""
        key = hashlib.sha256(json.dumps([prompt, self.model, schema_repr, self.temperature]).encode()).hexdigest()
        path = CACHE_DIR / f"{key}.json"
        if path.exists():
            d = json.loads(path.read_text())
            self._log(prompt, d, cached=True)
            return LLMResult(d["text"], d["prompt_tokens"], d["completion_tokens"], cached=True)
        from google.genai import types
        cfg = {"temperature": self.temperature}
        if schema:
            cfg.update(response_mime_type="application/json", response_schema=schema)
        resp = self.client().models.generate_content(model=self.model, contents=prompt,
                                                      config=types.GenerateContentConfig(**cfg))
        u = resp.usage_metadata
        d = {"text": resp.text or "", "prompt_tokens": u.prompt_token_count or 0,
             "completion_tokens": u.candidates_token_count or 0}
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(d))
        self._log(prompt, d, cached=False)
        return LLMResult(d["text"], d["prompt_tokens"], d["completion_tokens"])

    def _log(self, prompt, d, cached):
        TOKEN_LOG.parent.mkdir(parents=True, exist_ok=True)
        if not cached:
            self.total_prompt += d["prompt_tokens"]
            self.total_completion += d["completion_tokens"]
        with TOKEN_LOG.open("a") as f:
            f.write(json.dumps({"t": time.time(), "model": self.model, "cached": cached,
                                "prompt_tokens": d["prompt_tokens"], "completion_tokens": d["completion_tokens"],
                                "prompt_head": prompt[:80]}) + "\n")


class ScriptedLLM:
    """Offline stand-in that replays canned answers (safe demo fallback, tests)."""
    def __init__(self, answers):
        self.answers, self.i = list(answers), 0

    def generate(self, prompt, schema=None):
        text = self.answers[min(self.i, len(self.answers) - 1)]
        self.i += 1
        return LLMResult(text, prompt_tokens=len(prompt) // 4, completion_tokens=len(text) // 4)
