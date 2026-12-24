# Changelog

## 0.1.0

First version.

- `scan`: finds silent, twin and withheld messages without AI. Reads messages built with f-strings, `%`, `.format()`, `+` and inside your own exception classes
- `lineup`: asks a local model which messages can be understood, after checking the model
- `serve`: a dashboard with the results and a lineup you can play yourself
- `show`: prints the exact question for one message
- Baselines, GitHub annotations, settings in `pyproject.toml`, Docker Compose
