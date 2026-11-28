import os
from dotenv import load_dotenv

load_dotenv(".env")
load_dotenv(".env.example")

# Main Bot Token
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Admin IDs
ADMIN_IDS_RAW = os.getenv("ADMIN_IDS", os.getenv("ADMIN_ID", ""))
ADMIN_IDS = [
    int(x.strip())
    for x in ADMIN_IDS_RAW.split(",")
    if x.strip().lstrip("-").isdigit()
]
ADMIN_ID = ADMIN_IDS[0] if ADMIN_IDS else None

# TON Payments
TON_WALLET_ADDRESS = os.getenv(
    "TON_WALLET_ADDRESS",
    "UQD2NmD_lH5f5u14KF3ShGyx4K0e3mb566SnTwyAS4U6nv3g",  # default
).strip()
TONAPI_KEY = os.getenv("TONAPI_KEY", "").strip()

# Subscription Terms
SUBSCRIPTION_PRICE_TON = float(os.getenv("SUBSCRIPTION_PRICE_TON", "4.0"))
SUBSCRIPTION_DAYS = int(os.getenv("SUBSCRIPTION_DAYS", "7"))

# Database & Storage
DATABASE_PATH = os.getenv("DATABASE_PATH", "bot.db")

# Log Chat & Topic
LOG_CHAT_ID_RAW = os.getenv("LOG_CHAT_ID", "-1004384522361").strip()
LOG_CHAT_ID = int(LOG_CHAT_ID_RAW) if LOG_CHAT_ID_RAW.lstrip("-").isdigit() else None
LOG_TOPIC_ID_RAW = os.getenv("LOG_TOPIC_ID", "1819").strip()
LOG_TOPIC_ID = int(LOG_TOPIC_ID_RAW) if LOG_TOPIC_ID_RAW.isdigit() else None

