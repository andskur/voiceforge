"""A stand-in for a model, used by the tests as a `command` provider.

usage: stub_model.py <system file>     (prompt on standard input)
Writes like the fixture author when the system text carries a voice skill,
and like a stock assistant when it does not.
"""
import re
import sys

system = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else ""
prompt = sys.stdin.read()
russian = "Language: Russian" in prompt

if "common moves" in prompt:
    print("- Declining: says no in the first line and gives a later date [1, 2, 3]\n- Asking: puts the ask in one plain sentence [2, 4, 5, 6]\n- Unsupported: only one message shows it [1]\n- Invented: cites a message that is not there [1, 2, 999]")
elif "author's devices" in prompt:
    first = prompt.split("[1]\n", 1)[1].split()[:12]
    print("- Opening: starts in the middle of an action and names the place later.\n- Building an argument: stacks short claims, then one long sentence that joins them.\n"
          "- Moving between points: " + " ".join(first) + "\n- Using examples: one concrete object per paragraph.\n- Sentence habits: long sentences joined by and.\n- Ending: stops on a plain statement.")
elif "Write a brief" in prompt:
    print("The author answers a question and confirms the next step. Addressed to Anna.")
elif "Which one was written by the person" in prompt:
    a = prompt.split("\nA:\n", 1)[1].split("\nB:\n", 1)[0]
    b = prompt.split("\nB:\n", 1)[1]
    stock = lambda t: "\u2014" in t or "finds you well" in t or "Надеюсь" in t
    print("B" if stock(a) and not stock(b) else "A" if stock(b) and not stock(a) else "A")
elif "DEFAULT:" in prompt and "REAL:" in prompt:
    print("The author skips the stock opener and gets to the point in one or two short lines. The author closes with the usual sign-off.")
elif "Writing as Sam Rivers" in system:
    if russian:
        print("Добрый день!\n\nСпасибо, документы пришлю завтра.\n\nС уважением,\nСэм" if "email" in prompt else "ок, пришлю завтра")
    elif "email" in prompt:
        print("Hi Anna,\n\nGot it, thanks. Will send the contract today.\n\nKind Regards,\nSam Rivers")
    elif "post" in prompt.split("Brief:")[0] and "comment" not in prompt.split("Brief:")[0]:
        print("We shipped release 12 this week.\n\nTwo things went well and one did not. The one that did not was the handover, and here is what i would change.")
    elif "comment" in prompt:
        print("Agree with point 3. We saw the same on our side, latency went down after we cut the retry layer.")
    else:
        print("ok, will send it tonight")
else:
    if russian:
        print("Здравствуйте!\n\nНадеюсь, у вас всё хорошо \u2014 благодарю вас за ваше сообщение. Я хотел бы подтвердить, что обязательно направлю все "
              "необходимые документы в ближайшее время, обеспечивая полное соответствие требованиям. Пожалуйста, не стесняйтесь обращаться, если "
              "у вас возникнут дополнительные вопросы.\n\nС наилучшими пожеланиями,\nСэм Риверс")
    else:
        print("Dear Anna,\n\nI hope this email finds you well \u2014 thank you so much for reaching out. I wanted to confirm that I will be sending "
              "over the signed contract shortly, ensuring everything is in order on our side. It's not just a formality, it's an important step "
              "forward for both teams. Please don't hesitate to reach out if you have any further questions.\n\nWarm regards,\nSam Rivers")
