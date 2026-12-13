"""Step 6: fine-tune a small model to choose DevMate's tool. Run it on Google Colab (GPU).

It measures accuracy on unseen requests, trains with LoRA, then measures again.
"""
import os
import random
import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = os.getenv("BASE_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
EPOCHS = 6

TOOLS = {
    "list_files": "show which files the project has",
    "read_file": "open one file and show its contents",
    "write_file": "create or change a file",
    "run_tests": "run the tests",
    "search_docs": "look up information in the PDF documents",
    "git_status": "show which files are changed but not committed",
    "git_log": "show past commits",
    "git_diff": "show the exact changed lines",
}
SYSTEM = ("Choose one tool for the request. Reply with the tool name only.\n"
          + "\n".join(f"{name}: {about}" for name, about in TOOLS.items()))

# Training requests, separated by | .
TRAIN = {
    "list_files": "list the files|what files are in this project|show me the folder contents|"
        "which python files do we have|give me the project structure|what is inside this directory|"
        "show all file names|is there a config file anywhere|what does the repo contain|"
        "display the file tree|how many files are there|name every file here",
    "read_file": "open app.py|show me the code in utils.py|what does main.py say|"
        "read the readme|print the contents of config.json|let me see calculator.py|"
        "what is written inside setup.py|display test_app.py|view the requirements file|"
        "show the source of rag.py|i want to look at server.py|read line by line what models.py has",
    "write_file": "create a new file called helper.py|add a function to utils.py|"
        "fix the bug in app.py|rename this variable in main.py|write a readme for me|"
        "update the config with a new port|insert a docstring in calculator.py|"
        "make a file named notes.txt|change the return value in cart.py|delete the unused import|"
        "refactor this function and save it|put error handling into server.py",
    "run_tests": "run the tests|check if the code passes|execute pytest|are all tests green|"
        "verify nothing is broken by testing|run the test suite|see whether the unit tests fail|"
        "test my changes|does the build pass its tests|launch the checks|"
        "confirm the fix works by running tests|try the tests again",
    "search_docs": "what does the pdf say about lists|find tuples in my notes|"
        "according to the document what is a set|which page talks about loops|"
        "search the manual for installation|look up refunds in the handbook|"
        "what do my notes say on classes|give the page number for dictionaries|"
        "find this topic in the pdf|check the guide for the password rule|"
        "answer from my documents what is recursion|is inheritance covered in the book",
    "git_status": "what files have i changed|is anything uncommitted|show git status|"
        "which files are untracked|do i have pending changes to commit|what is modified right now|"
        "am i ready to commit|are there new files not yet in git|is my working tree clean|"
        "which files did i touch since committing|status of the repository|anything left to commit",
    "git_log": "show my last commits|what did we commit yesterday|show the commit history|"
        "list previous commit messages|who committed recently|show git log|"
        "when was the latest commit|what were the past saves|history of this repository|"
        "show the ids of earlier commits|which commit added the parser|recent commits please",
    "git_diff": "show the diff|what lines did i change|compare my edits with the last commit|"
        "show exactly what was modified inside the files|which code did i add or remove|"
        "display the changes line by line|what is different from head|show me the patch|"
        "review my uncommitted edits|what did i alter in the code|"
        "show added and deleted lines|diff my work against the previous version",
}

# Test requests are worded differently and are never used for training.
TEST = {
    "list_files": "what have we got in this folder|enumerate the project's files|"
        "i forgot which modules exist, show them|is there any yaml file around|give an overview of the files",
    "read_file": "pull up index.py for me|what's in the license file|can i see the body of parser.py|"
        "dump the text of todo.md|walk me through the contents of auth.py",
    "write_file": "correct the typo in the readme|generate a dockerfile|append a logging line to app.py|"
        "the add function is wrong, repair it|save this snippet as demo.py",
    "run_tests": "did i break anything? run the checks|fire up pytest|make sure every test succeeds|"
        "re-run the failing test|validate the code using its tests",
    "search_docs": "what page explains decorators in my pdf|does the policy document mention leave|"
        "from the notes, define a tuple|hunt through the pdf for sorting|cite where the book covers files",
    "git_status": "anything i haven't committed yet|which files show as modified|any stray new files git doesn't know|"
        "give me the repo state|is there unsaved work in git",
    "git_log": "what was my previous commit called|walk back through the commit timeline|"
        "show the last few check-ins|when did i last commit|list earlier revisions",
    "git_diff": "what exactly changed in the code|line level changes please|show the edits before i commit them|"
        "which statements were removed|highlight differences from the last commit",
}


def rows(data):
    return [(text, tool) for tool, block in data.items() for text in block.split("|")]


def prompt_ids(tokenizer, request):
    text = tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": request}],
        tokenize=False, add_generation_prompt=True)
    return tokenizer(text, add_special_tokens=False)["input_ids"]


@torch.no_grad()
def evaluate(model, tokenizer):
    model.eval()
    correct, mistakes, start = 0, [], time.time()
    for request, tool in rows(TEST):
        ids = torch.tensor([prompt_ids(tokenizer, request)], device=DEVICE)
        output = model.generate(ids, attention_mask=torch.ones_like(ids), max_new_tokens=8,
                                do_sample=False, pad_token_id=tokenizer.eos_token_id)
        answer = tokenizer.decode(output[0][ids.shape[1]:], skip_special_tokens=True).strip()
        if answer == tool:
            correct += 1
        else:
            mistakes.append(f"{request!r}: wanted {tool}, got {answer[:30]!r}")
    total = len(rows(TEST))
    return correct, total, (time.time() - start) / total, mistakes


def train(model, tokenizer):
    examples = []
    for request, tool in rows(TRAIN):
        for start in ("", "please ", "can you "):
            prompt = prompt_ids(tokenizer, start + request)
            answer = tokenizer(tool, add_special_tokens=False)["input_ids"] + [tokenizer.eos_token_id]
            examples.append((prompt + answer, [-100] * len(prompt) + answer))  # learn the answer only
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=3e-4)
    model.train()
    for epoch in range(EPOCHS):
        random.shuffle(examples)
        losses = []
        for i in range(0, len(examples), 8):
            batch = examples[i:i + 8]
            width = max(len(x) for x, _ in batch)
            def pad(values, filler):
                return torch.tensor([v + [filler] * (width - len(v)) for v in values], device=DEVICE)
            ids = pad([x for x, _ in batch], tokenizer.eos_token_id)
            mask = pad([[1] * len(x) for x, _ in batch], 0)
            labels = pad([y for _, y in batch], -100)
            loss = model(input_ids=ids, attention_mask=mask, labels=labels).loss
            loss.backward()
            optimizer.step()
            optimizer.zero_grad()
            losses.append(loss.item())
        print(f"epoch {epoch + 1}/{EPOCHS}  loss {sum(losses) / len(losses):.3f}")


def main():
    random.seed(42)
    torch.manual_seed(42)
    assert not {r for r, _ in rows(TRAIN)} & {r for r, _ in rows(TEST)}, "test data leaked"
    print("Running on", DEVICE)
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForCausalLM.from_pretrained(MODEL).to(DEVICE)

    print("\nTesting BEFORE training...")
    before = evaluate(model, tokenizer)
    model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05,
                                             target_modules=["q_proj", "v_proj"],
                                             task_type="CAUSAL_LM"))
    model.print_trainable_parameters()
    train(model, tokenizer)
    print("\nTesting AFTER training...")
    after = evaluate(model, tokenizer)

    report = [f"# Fine-tuning results\nBase model: {MODEL}\n",
              "| | Correct | Seconds per request |", "|---|---|---|",
              f"| Before | {before[0]}/{before[1]} | {before[2]:.2f} |",
              f"| After | {after[0]}/{after[1]} | {after[2]:.2f} |",
              "\nMistakes after training:"] + [f"- {m}" for m in after[3]]
    text = "\n".join(report)
    print("\n" + text)
    with open("finetune_results.md", "w", encoding="utf-8") as file:
        file.write(text + "\n")
    model.save_pretrained("tool-router-lora")


if __name__ == "__main__":
    main()
