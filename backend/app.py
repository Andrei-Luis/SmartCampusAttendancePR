from flask import Flask

from backend.config import Config
from backend.database.db import db


def createApp():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)

    with app.app_context():
        from backend.database import models
        db.create_all()

    return app


app = createApp()


if __name__ == "__main__":
    app.run(debug=True)