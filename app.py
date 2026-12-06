"""Standard Python deployment entrypoint for Vercel, Render, Railway, and Gunicorn."""

from web_app import main, wsgi_app

# WSGI callable expected by Vercel (@vercel/python), Gunicorn (`gunicorn app:app`), etc.
app = wsgi_app


if __name__ == "__main__":
    main()
