"""
Connection to the local AI model through Ollama (https://ollama.com).

Ollama runs on the laptop at http://localhost:11434. No internet and no login
are needed after the model has been downloaded once.
"""
import json
import time

import requests

from . import config


class LLMError(Exception):
    pass


class OllamaClient:
    def __init__(self, model=None, url=None, num_ctx=None, timeout=None):
        self.model = model or config.MODEL
        self.url = (url or config.OLLAMA_URL).rstrip("/")
        self.num_ctx = num_ctx or config.NUM_CTX
        self.timeout = timeout or config.REQUEST_TIMEOUT
        self.http = requests.Session()
        self.http.trust_env = False   # talk to the local Ollama directly, never through a proxy

    # ------------------------------------------------------------ health check
    def health(self):
        """Return dict: running (bool), model_ready (bool), models (list), message (str)."""
        try:
            r = self.http.get(f"{self.url}/api/tags", timeout=5)
            r.raise_for_status()
            models = [m.get("name", "") for m in r.json().get("models", [])]
        except Exception:
            return {"running": False, "model_ready": False, "models": [], "model": self.model,
                    "message": "Ollama is not running. Start the Ollama app, then refresh."}
        wanted = self.model if ":" in self.model else self.model + ":latest"
        ready = any(m == wanted or m == self.model for m in models)
        msg = "AI model ready" if ready else f"Model '{self.model}' not downloaded. Run: ollama pull {self.model}"
        return {"running": True, "model_ready": ready, "models": models, "model": self.model, "message": msg}

    def warm_up(self):
        """Load the model into GPU memory so the first real request is fast."""
        try:
            self.http.post(f"{self.url}/api/generate",
                          json={"model": self.model, "prompt": "", "keep_alive": "30m"}, timeout=self.timeout)
        except Exception:
            pass

    # ------------------------------------------------------------ main call
    def chat_json(self, system, user, schema, extra_messages=None, temperature=0.0):
        """Send a chat request and return the parsed JSON object (dict)."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if extra_messages:
            messages.extend(extra_messages)
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "format": schema,                       # structured output: forces valid JSON
            "keep_alive": "30m",
            "options": {"temperature": temperature, "num_ctx": self.num_ctx, "num_predict": 3072, "seed": 7},
        }
        if any(t in self.model.lower() for t in ("qwen3", "deepseek-r1", "gpt-oss")):
            body["think"] = False                   # reasoning models: answer directly
        last = None
        for attempt in range(3):                    # retry on network hiccups only
            try:
                r = self.http.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
                if r.status_code == 404:
                    raise LLMError(f"Model '{self.model}' not found. Run: ollama pull {self.model}")
                r.raise_for_status()
                content = r.json().get("message", {}).get("content", "")
                return json.loads(content)
            except LLMError:
                raise
            except json.JSONDecodeError as e:
                raise LLMError(f"AI returned invalid JSON: {e}")
            except Exception as e:                  # connection error, timeout ...
                last = e
                time.sleep(1.5 * (attempt + 1))
        raise LLMError(f"Could not reach Ollama at {self.url}: {last}")


def get_client():
    if config.BACKEND == "mock":
        from .mock_llm import MockLLM
        return MockLLM()
    return OllamaClient()
