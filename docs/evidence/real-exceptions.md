# Real exception classes

Written from the output of `scripts/real_exceptions.py` on 25 December 2026, with Python 3.13 on Linux.

Every exception class that could be imported was created with several kinds of arguments: too few, the right number, too many, by position and by name. For each one, `str(error)` was compared with the text errlineup predicts for the matching `raise`.

- **Word for word:** the prediction is exactly the text.
- **Unknown:** errlineup says it can't tell, so the message isn't judged.
- **Stored only:** the class keeps a `message=` or `reason=` but Python prints nothing. errlineup counts it as shown, on purpose.
- **Wrong:** the text differs.
- The rest fits, with `<value>` in place of what is only known at run time.

| Library | Version | Classes | Texts checked | Word for word | Unknown | Stored only | Wrong |
| --- | --- | --- | --- | --- | --- | --- | --- |
| requests | 2.34.2 | 26 | 252 | 175 | 2 | 0 | 0 |
| httpx | 0.28.1 | 28 | 148 | 148 | 0 | 0 | 0 |
| click | 8.5.1 | 12 | 71 | 49 | 5 | 0 | 0 |
| starlette | 1.11.2 | 17 | 139 | 89 | 3 | 3 | 0 |
| fastapi | 0.168.4 | 10 | 83 | 28 | 38 | 0 | 5 |
| langgraph | 1.2.0 | 23 | 186 | 98 | 15 | 2 | 0 |
| werkzeug | 3.1.9 | 49 | 493 | 52 | 12 | 0 | 0 |
| celery | 5.7.0 | 41 | 397 | 279 | 0 | 0 | 0 |
| boto3 | 1.45.8 | 13 | 114 | 68 | 2 | 0 | 0 |
| botocore | 1.45.8 | 161 | 549 | 379 | 0 | 0 | 0 |
| flask | 3.1.3 | 4 | 16 | 13 | 0 | 0 | 0 |
| jinja2 | 3.1.6 | 12 | 104 | 68 | 22 | 0 | 0 |
| urllib3 | 2.8.1 | 39 | 322 | 208 | 6 | 0 | 0 |
| rich | 15.0.0 | 18 | 176 | 123 | 0 | 2 | 0 |
| uvicorn | 0.58.0 | 3 | 30 | 21 | 0 | 0 | 0 |
| marshmallow | 4.4.0 | 5 | 58 | 46 | 0 | 0 | 0 |
| langchain_core | 1.9.6 | 27 | 263 | 177 | 16 | 0 | 1 |
| pydantic | 2.14.4 | 124 | 331 | 136 | 2 | 2 | 0 |
| typer | 0.29.5 | 16 | 73 | 55 | 5 | 0 | 0 |
| django | 6.1.4 | 130 | 1238 | 858 | 11 | 4 | 0 |
| sqlalchemy | 2.1.10 | 72 | 722 | 66 | 596 | 0 | 0 |
| aiohttp | 3.14.5 | 114 | 473 | 214 | 101 | 0 | 0 |
| redis | 8.2.1 | 51 | 483 | 351 | 2 | 0 | 0 |
| attr | 26.1.0 | 9 | 59 | 44 | 0 | 0 | 0 |
| cryptography | 51.0.1 | 18 | 162 | 126 | 0 | 0 | 0 |
| paramiko | 5.1.0 | 21 | 160 | 98 | 0 | 0 | 0 |
| scrapy | 2.20.0 | 27 | 254 | 185 | 1 | 0 | 0 |
| pandas | 3.1.2 | 44 | 428 | 285 | 2 | 0 | 0 |
| twisted | 26.10.0 | 329 | 2872 | 1738 | 66 | 1 | 3 |
| numpy | 2.5.5 | 20 | 199 | 132 | 13 | 0 | 0 |
| anyio | 4.16.0 | 20 | 164 | 119 | 0 | 0 | 0 |
| kombu | 5.7.0 | 30 | 310 | 199 | 4 | 0 | 8 |
| yaml | 6.0.5 | 11 | 90 | 35 | 40 | 0 | 0 |
| pip | 26.3 | 211 | 1700 | 1068 | 70 | 6 | 0 |
| parsel | 1.12.1 | 3 | 30 | 21 | 0 | 0 | 0 |
| tenacity | 9.2.1 | 2 | 16 | 7 | 0 | 0 | 0 |
| langsmith | 0.18.3 | 59 | 470 | 381 | 0 | 0 | 0 |
| **all** | | **1,799** | **13,635** | **8,139** | **1,034** | **20** | **17** |

## The five classes that differ

| Class | Predicted | Real | Why |
| --- | --- | --- | --- |
| `fastapi.exceptions.HTTPException("no such port", "E7")` | `E7` | `no such port: E7` | The test passed a sentence as the status code. With a number it's right |
| `fastapi.exceptions.WebSocketException("no such port", "E7")` | `E7` | `no such port: E7` | The same |
| `langchain_core.utils.mustache.ChevronError()` | nothing | `None` | That's how Python prints a `SyntaxError` without arguments |
| `twisted.web.xmlrpc.NoSuchFunction("E7", None)` | `E7` | `<NoSuchFunction E7: None>` | The text comes from another library, which errlineup doesn't read |
| `kombu.exceptions.InconsistencyError("E7", None, s)` | `E7` | `some text: (0) E7` | The same |
