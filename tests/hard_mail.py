import mailbox
from email.message import EmailMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from email.header import Header
OWN="andy@example.com"
import sys
OUT=sys.argv[1] if len(sys.argv)>1 else "hard.mbox"
box=mailbox.mbox(OUT)
def add(m, labels="Sent", frm=f"Andy Test <{OWN}>", to="Kim <kim@corp.com>", subj="Re: thing", date="Tue, 04 Mar 2025 12:01:00 +0100", mid=None):
    for k,v in (("From",frm),("To",to),("Subject",subj),("Date",date),("Message-ID",mid or f"<{len(box)}@x>"),("X-Gmail-Labels",labels)):
        if v is not None and k not in m: m[k]=v
    box.add(m)
# 1 multipart/alternative with gmail_quote html + plain with quote
m=MIMEMultipart("alternative")
m.attach(MIMEText("Sure, works for me.\r\n\r\nOn Mon, Mar 3, 2025 at 9:14 AM Kim <kim@corp.com> wrote:\r\n> Can we move the call to Thursday?\r\n> Thanks\r\n","plain","utf-8"))
m.attach(MIMEText('<div dir="ltr">Sure, works for me.</div><br><div class="gmail_quote"><div class="gmail_attr">On Mon, Mar 3, 2025 at 9:14 AM Kim wrote:</div><blockquote>Can we move the call to Thursday?</blockquote></div>',"html","utf-8"))
add(m,subj="Re: call")
# 2 html only, with quote and signature
m=EmailMessage(); m.set_content('<html><body><div>Hi Kim,</div><div><br></div><div>The contract is attached.&nbsp;Let me know if anything is missing.</div><div><br></div><div>Kind Regards,</div><div>Andy Test</div><div class="gmail_quote">On Tue, 4 Mar 2025 at 10:00, Kim &lt;kim@corp.com&gt; wrote:<blockquote>please send the contract</blockquote></div></body></html>',subtype="html"); add(m,subj="Re: contract")
# 3 koi8-r russian, base64
m=MIMEText("Добрый день!\n\nДокументы отправил, проверьте пожалуйста.\n\nС уважением,\nАндрей\n\nвт, 4 мар. 2025 г. в 12:01, Банк <bank@gpb.ru>:\n> Ждем документы.\n","plain","koi8-r"); add(m,to="bank@gpb.ru",subj=Header("Re: заявка","utf-8").encode())
# 4 windows-1251 quoted-printable
m=EmailMessage(); m.set_content("Спасибо, получил.", charset="windows-1251", cte="quoted-printable"); add(m,to="bank@gpb.ru",subj="Re: ok")
# 5 outlook style original message + iphone signature
m=EmailMessage(); m.set_content("Yes please go ahead\n\nSent from my iPhone\n\n-----Original Message-----\nFrom: Kim <kim@corp.com>\nSent: Monday, March 3, 2025 9:14 AM\nTo: Andy\nSubject: go?\n\nShould we go ahead?\n"); add(m,subj="RE: go?")
# 6 forwarded message with a comment on top
m=EmailMessage(); m.set_content("fyi, see below\n\n---------- Forwarded message ---------\nFrom: Vendor <v@vendor.io>\nDate: Mon, Mar 3, 2025\nSubject: offer\n\nOur offer is 10k and it is very long text that must not be ingested as own.\n"); add(m,subj="Fwd: offer")
# 7 multipart/mixed with attachment
m=MIMEMultipart("mixed"); m.attach(MIMEText("Signed copy attached.\n","plain","utf-8")); a=MIMEApplication(b"%PDF-1.4 fake","pdf"); a.add_header("Content-Disposition","attachment",filename="c.pdf"); m.attach(a); add(m,subj="contract")
# 8 labels with several values, encoded From name
m=EmailMessage(); m.set_content("ok thanks"); add(m,labels="Inbox,Important,Sent,Category Personal",frm=f"{Header('Андрей Тест','utf-8').encode()} <{OWN}>",subj="Re: x")
# 9 no Sent label, own From -> still own
m=EmailMessage(); m.set_content("sent from another client, no label"); add(m,labels="Archived",subj="hello")
# 10 received mail (must be skipped)
m=EmailMessage(); m.set_content("I am Kim and this is not Andy's text"); add(m,labels="Inbox",frm="Kim <kim@corp.com>",to=OWN)
# 11 draft and chat labels (skip)
m=EmailMessage(); m.set_content("a draft never sent"); add(m,labels="Drafts"); m=EmailMessage(); m.set_content("hangouts chat line"); add(m,labels="Chat,Sent")
# 12 body starting with From (mbox escaping) and a line > 78 chars
m=EmailMessage(); m.set_content("From my side all good.\n\n"+"This is one long line that keeps going well past the usual seventy eight characters without any break at all, as people type."); add(m,subj="status")
# 13 bcc only (no To)
m=EmailMessage(); m.set_content("bcc only message"); add(m,to=None,subj="bcc")
# 14 empty body, 15 calendar
m=EmailMessage(); m.set_content(""); add(m,subj="empty"); m=EmailMessage(); m.set_content("Invitation from Google Calendar"); add(m,subj="Invitation: sync @ Tue")
# 16 top-posted reply with "Am ... schrieb" (German) and Dutch "Op ... schreef"
m=EmailMessage(); m.set_content("Prima, tot morgen!\n\nOp di 4 mrt 2025 om 10:00 schreef Jan <jan@x.nl>:\n> Zullen we morgen bellen?\n"); add(m,to="jan@x.nl",subj="Re: bellen")
# 17 inline reply (interleaved)
m=EmailMessage(); m.set_content("> Can you do Monday?\nYes.\n> And the budget?\nStill 5k.\n"); add(m,subj="Re: plan")
# 18 broken date and missing message id
m=EmailMessage(); m.set_content("date is broken here"); add(m,date="not a date",subj="odd")
box.flush(); box.close(); 
