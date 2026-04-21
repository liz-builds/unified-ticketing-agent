# Contributing

Thanks for helping improve this project.

## Development setup

Use the same steps as in [README.md](README.md): create a virtual environment, `pip install -r requirements.txt`, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, and run `streamlit run app.py`.

Do not commit real API keys, Merge credentials, or `.streamlit/secrets.toml`. Those paths are listed in `.gitignore`.

## Pull requests

Keep changes focused on a single concern. Match existing naming, typing, and import style. If you add user-facing behavior, update the README when it affects setup or configuration.

## Issues

When reporting bugs, include what you expected, what happened, and relevant error text (redact tokens and secrets).
