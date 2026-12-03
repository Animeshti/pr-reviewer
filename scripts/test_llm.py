"""Day 1 smoke test: confirms your API key + base URL + model name work.

Run:  python -m scripts.test_llm
"""
import time

from app.llm import LLMClient


def main() -> None:
    client = LLMClient()
    print(f"Model: {client.model}")
    start = time.time()
    result = client.complete(
        prompt="In one sentence, what makes a good code review comment?",
        max_tokens=200,
    )
    elapsed = time.time() - start
    print(f"\nResponse:\n{result.text}\n")
    print(f"Tokens in/out: {result.prompt_tokens}/{result.completion_tokens}")
    print(f"Latency: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
