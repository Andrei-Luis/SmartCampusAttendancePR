from pathlib import Path
import os

from dotenv import load_dotenv

projectRoot = Path(__file__).resolve().parents[1]
databasePath = projectRoot / "development" / "smartCampus.db"

load_dotenv(projectRoot / ".env")


class Config:
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{databasePath}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    TEXTBEE_API_KEY = os.getenv("TEXTBEE_API_KEY")
    TEXTBEE_DEVICE_ID = os.getenv("TEXTBEE_DEVICE_ID")
    TEXTBEE_BASE_URL = os.getenv(
        "TEXTBEE_BASE_URL", "https://api.textbee.dev/api/v1"
    )
