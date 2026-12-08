from pathlib import Path

projectRoot = Path(__file__).resolve().parents[1]
databasePath = projectRoot / "development" / "smartCampus.db"


class Config:
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{databasePath}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False