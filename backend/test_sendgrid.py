
import os
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from dotenv import load_dotenv

load_dotenv()

message = Mail(
    from_email=os.getenv("SENDGRID_FROM_EMAIL"),
    to_emails="tanmayjoshi043@gmail.com",
    subject="AI Travel Agent - SendGrid Test",
    plain_text_content="Congratulations! SendGrid is successfully integrated."
)

try:
    sg = SendGridAPIClient(os.getenv("SENDGRID_API_KEY"))
    response = sg.send(message)

    print("Status Code:", response.status_code)

    if response.status_code == 202:
        print("Email accepted by SendGrid!")

except Exception as e:
    print("Email failed:", str(e))
