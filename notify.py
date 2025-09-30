import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

from loguru import logger

load_dotenv()


class NotificationKit:
    def __init__(self):
        self.email_host = os.getenv("EMAIL_HOST")
        self.email_port = os.getenv("EMAIL_PORT", "465")
        self.email_user = os.getenv("EMAIL_USER")
        self.email_pass = os.getenv("EMAIL_PASS")
        self.email_to = os.getenv("EMAIL_TO")

        logger.info(f"邮件配置检查 - HOST: {bool(self.email_host)}, USER: {bool(self.email_user)}, PASS: {bool(self.email_pass)}, TO: {bool(self.email_to)}")

    def send_email(self, title: str, content: str) -> bool:
        if not all([self.email_host, self.email_user, self.email_pass, self.email_to]):
            logger.warning("邮件配置不完整,跳过邮件通知")
            return False

        try:
            msg = MIMEMultipart()
            msg["From"] = self.email_user
            msg["To"] = self.email_to
            msg["Subject"] = title

            msg.attach(MIMEText(content, "plain", "utf-8"))

            port = int(self.email_port)
            if port == 465:
                server = smtplib.SMTP_SSL(self.email_host, port)
            else:
                server = smtplib.SMTP(self.email_host, port)
                server.starttls()

            server.login(self.email_user, self.email_pass)
            server.send_message(msg)
            server.quit()

            logger.success(f"邮件发送成功: {title}")
            return True
        except Exception as e:
            logger.error(f"邮件发送失败: {e}")
            return False

    def push_message(self, title: str, content: str):
        logger.info(f"准备发送通知: {title}")
        self.send_email(title, content)


notify = NotificationKit()