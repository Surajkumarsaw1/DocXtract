from flask import Flask

from app.api import api

app = Flask(__name__, template_folder="app/templates", static_folder="app/static")
app.register_blueprint(api)

if __name__ == "__main__":
    app.run(debug=True, port=5000)
