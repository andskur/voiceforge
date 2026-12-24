"""A stand-in for a model, used by the tests as a `command` provider.

usage: stub_model.py <system file>     (prompt on standard input)
Writes like the fixture author when the system text carries a voice skill,
and like a stock assistant when it does not.
"""
import sys

system = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else ""
prompt = sys.stdin.read()
russian = "Language: Russian" in prompt
import hashlib
n = int(hashlib.sha1(prompt.encode("utf-8")).hexdigest(), 16) % 89 + 2     # a real model never gives one answer to different prompts

if "common moves" in prompt:
    print(f"- Declining: says no in the first line and gives a later date, case {n} [1, 2, 3]\n- Asking: puts the ask in one plain sentence [2, 4, 5, 6]\n- Unsupported: only one message shows it [1]\n- Invented: cites a message that is not there [1, 2, 999]")
elif "author's devices" in prompt:
    first = prompt.split("[1]\n", 1)[1].split()[:12]
    print("- Opening: starts in the middle of an action and names the place later.\n- Building an argument: stacks short claims, then one long sentence that joins them.\n"
          "- Moving between points: " + " ".join(first) + "\n- Using examples: one concrete object per paragraph.\n- Sentence habits: long sentences joined by and.\n- Ending: stops on a plain statement.")
elif "'s reply to the" in prompt:
    incoming = prompt.rsplit("~~~text", 1)[1]
    if "your rate" in incoming and "wants to say" not in prompt:
        print("QUESTION: what day rate should i quote?")
    elif "REDRAFT" in incoming and "An earlier draft failed" not in prompt:
        print("Dear Tom,\n\nI hope this email finds you well \u2014 thank you for reaching out.\n\nWarm regards,\nSam")
    elif "Language: Russian" in prompt:
        print("Добрый день!\n\nСпасибо, посмотрю сегодня.\n\nС уважением,\nСэм")
    elif "wants to say" in prompt:
        print("Hi Anna,\n\nSure, 900 a day works.\n\nKind Regards,\nSam Rivers")
    else:
        print(f"Hi Tom,\n\nGot it, thanks. Will check today and come back to you.\n\nRef {n}.\n\nKind Regards,\nSam Rivers")
elif "Write a brief" in prompt:
    print(f"The author answers a question and confirms the next step. Addressed to Anna. Reference {n}.")
elif "Which one was written by the person" in prompt:
    a = prompt.split("\nA:\n", 1)[1].split("\nB:\n", 1)[0]
    b = prompt.split("\nB:\n", 1)[1]
    stock = lambda t: "\u2014" in t or "finds you well" in t or "Надеюсь" in t
    print("B" if stock(a) and not stock(b) else "A" if stock(b) and not stock(a) else "A")
elif "DEFAULT:" in prompt and "REAL:" in prompt:
    print(f"The author skips the stock opener and gets to the point in one or two short lines. The author closes with the usual sign-off, case {n}.")
elif "Writing as Sam Rivers" in system:
    if russian:
        print(f"Добрый день!\n\nСпасибо, документы пришлю завтра.\n\nНомер {n}.\n\nС уважением,\nСэм" if "email" in prompt else f"ок, пришлю завтра ({n})")
    elif "email" in prompt:
        print(f"Hi Anna,\n\nGot it, thanks. Will send the contract today.\n\nRef {n}.\n\nKind Regards,\nSam Rivers")
    elif "post" in prompt.split("Brief:")[0] and "comment" not in prompt.split("Brief:")[0]:
        print(f"We shipped release {n} this week.\n\nTwo things went well and one did not. The one that did not was the handover, and here is what i would change.")
    elif "comment" in prompt:
        print(f"Agree with point {n}. We saw the same on our side, latency went down after we cut the retry layer.")
    else:
        print(f"ok, will send it tonight ({n})")
else:
    if russian:
        print("Здравствуйте!\n\nНадеюсь, у вас всё хорошо \u2014 благодарю вас за ваше сообщение. Я хотел бы подтвердить, что обязательно направлю все "
              "необходимые документы в ближайшее время, обеспечивая полное соответствие требованиям. Пожалуйста, не стесняйтесь обращаться, если "
              f"у вас возникнут дополнительные вопросы по обращению {n}.\n\nС наилучшими пожеланиями,\nСэм Риверс")
    else:
        print("Dear Anna,\n\nI hope this email finds you well \u2014 thank you so much for reaching out. I wanted to confirm that I will be sending "
              "over the signed contract shortly, ensuring everything is in order on our side. It's not just a formality, it's an important step "
              f"forward for both teams. Please don't hesitate to reach out if you have any further questions about item {n}.\n\nWarm regards,\nSam Rivers")
