"""Step 8: compare the fine-tuned router with Gemini, then publish it on Hugging Face.

Run on Google Colab (T4 GPU) with:  %run compare_router.py
Needs two Colab secrets (key icon on the left): GOOGLE_API_KEY and HF_TOKEN.
"""
import os
import time

import finetune

GEMINI = os.getenv("GEMINI_MODEL", "google_genai:gemini-3.5-flash-lite")
PAUSE = 5  # seconds between Gemini calls, to stay inside the free limit
ADAPTER = "tool-router-lora"
CARD = """---
base_model: {base}
library_name: peft
tags: [lora, tool-routing]
---
# DevMate tool router

A LoRA adapter that picks one of {tools} coding-assistant tools for a request.
Trained on {train} hand-written requests (each with 3 openings) as a learning project.

{table}

Limits: English only, a small test set of {test} requests, and it always picks some
tool, even for a request that needs none.
"""


def secret(name):
    """Read a key from Colab secrets, so it is never written in the code."""
    try:
        from google.colab import userdata
        return userdata.get(name)
    except ImportError:
        return os.environ[name]


def test_gemini(model, pause=PAUSE):
    """Same instructions and same requests as the fine-tuned model gets."""
    correct, seconds, tokens_in, tokens_out, mistakes = 0, 0.0, 0, 0, []
    requests = finetune.rows(finetune.TEST)
    for number, (request, tool) in enumerate(requests, 1):
        for attempt in range(5):
            try:
                start = time.time()
                reply = model.invoke([("system", finetune.SYSTEM), ("user", request)])
                seconds += time.time() - start  # waiting between calls is not counted
                break
            except Exception as error:
                if attempt == 4:
                    raise
                print(f"Gemini call failed ({type(error).__name__}), trying again in 30 s")
                time.sleep(30 if pause else 0)
        answer = str(reply.text).strip().strip("`*.\"' ")
        usage = reply.usage_metadata or {}
        tokens_in += usage.get("input_tokens", 0)
        tokens_out += usage.get("output_tokens", 0)
        if answer == tool:
            correct += 1
        else:
            mistakes.append(f"{request!r}: wanted {tool}, got {answer[:30]!r}")
        print(f"Gemini {number}/{len(requests)}", end="\r")
        time.sleep(pause)
    total = len(requests)
    return correct, total, seconds / total, mistakes, tokens_in / total, tokens_out / total


def make_report(mine, gemini, device):
    table = "\n".join([
        "| | Fine-tuned Qwen 0.5B | " + GEMINI.split(":")[-1] + " (not trained) |",
        "|---|---|---|",
        f"| Correct | {mine[0]}/{mine[1]} | {gemini[0]}/{gemini[1]} |",
        f"| Seconds per request | {mine[2]:.2f} ({device}) | {gemini[2]:.2f} (over the internet) |",
        f"| Tokens per request (in / out) | runs on own hardware | {gemini[4]:.0f} / {gemini[5]:.0f} |",
    ])
    text = ["# Tool router comparison", "", table, "",
            "Speeds are not like for like: one model runs locally, the other is a web service.",
            "", "## Fine-tuned model mistakes"] + [f"- {m}" for m in mine[3] or ["none"]]
    text += ["", "## Gemini mistakes"] + [f"- {m}" for m in gemini[3] or ["none"]]
    return table, "\n".join(text) + "\n"


def main():
    os.environ["GOOGLE_API_KEY"] = secret("GOOGLE_API_KEY")
    hf_token = secret("HF_TOKEN")
    if not os.path.isdir(ADAPTER):
        print("No trained model in this session, so training it first.")
        finetune.main()

    from huggingface_hub import HfApi
    from langchain.chat_models import init_chat_model
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(finetune.MODEL)
    base = AutoModelForCausalLM.from_pretrained(finetune.MODEL).to(finetune.DEVICE)
    model = PeftModel.from_pretrained(base, ADAPTER)
    finetune.evaluate(model, tokenizer)  # warm-up, so the timing below is fair
    print("\nTesting the fine-tuned model...")
    mine = finetune.evaluate(model, tokenizer)
    print("Testing Gemini (about 4 minutes)...")
    gemini = test_gemini(init_chat_model(GEMINI, temperature=0))

    table, report = make_report(mine, gemini, finetune.DEVICE)
    with open("compare_router.md", "w", encoding="utf-8") as file:
        file.write(report)
    print("\n" + report)

    api = HfApi(token=hf_token)
    repo = api.whoami()["name"] + "/devmate-tool-router"
    api.create_repo(repo, exist_ok=True)
    model.push_to_hub(repo, token=hf_token)
    tokenizer.push_to_hub(repo, token=hf_token)
    card = CARD.format(base=finetune.MODEL, tools=len(finetune.TOOLS),
                       train=len(finetune.rows(finetune.TRAIN)),
                       test=len(finetune.rows(finetune.TEST)), table=table)
    api.upload_file(path_or_fileobj=card.encode(), path_in_repo="README.md", repo_id=repo)
    print("Published: https://huggingface.co/" + repo)


if __name__ == "__main__":
    main()
