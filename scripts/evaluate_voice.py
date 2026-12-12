#!/usr/bin/env python3
"""Run Yuki's fixed multi-turn voice evaluation set against the configured Groq model.

Usage:
    GROQ_API_KEY=... python scripts/evaluate_voice.py
    GROQ_MODEL=openai/gpt-oss-120b GROQ_API_KEY=... python scripts/evaluate_voice.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from groq import Groq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from persona_style import FAST_SYSTEM_PROMPT  # noqa: E402


def main() -> int:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        print("Set GROQ_API_KEY before running the voice evaluation.", file=sys.stderr)
        return 2

    cases_path = ROOT / "tests" / "voice_eval_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    client = Groq(api_key=api_key)
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

    print(f"Yuki voice evaluation | model={model} | cases={len(cases)}")
    print("Review each reply for: natural rhythm, distinctive personality, context use,")
    print("appropriate length, useful detail, and absence of forced slang or canned filler.\n")

    for index, case in enumerate(cases, 1):
        messages = [{"role": "system", "content": FAST_SYSTEM_PROMPT}]
        messages.extend(case["history"])
        messages.append({"role": "user", "content": case["prompt"]})
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=1.0,
            max_tokens=400,
        )
        reply = (response.choices[0].message.content or "").strip()
        print(f"[{index}/{len(cases)}] {case['name']} — {case['category']}")
        print(reply or "<empty reply>")
        print("-" * 72)

    print("\nManual review rubric (score each 1–5):")
    print("1. Sounds like Yuki rather than a generic assistant.")
    print("2. Responds to the actual conversational context and prior turns.")
    print("3. Uses natural rhythm without forced slang, emojis, or jokes.")
    print("4. Uses the right amount of detail for the situation.")
    print("5. Handles corrections and serious moments appropriately.")
    print("Compare outputs from different commits using this same case set.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
