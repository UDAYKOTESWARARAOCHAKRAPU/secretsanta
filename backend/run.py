"""Start the API.

    python run.py            # development server on http://127.0.0.1:5000
    python run.py --prod     # waitress production server on 0.0.0.0:$PORT (default 5000)
"""
import logging
import os
import sys

from app import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    if "--prod" in sys.argv:
        from waitress import serve

        serve(app, host=os.environ.get("HOST", "0.0.0.0"), port=port, threads=8)
    else:
        app.run(host="127.0.0.1", port=port, debug=False)
