FROM python:3.13-slim

RUN useradd --create-home app && mkdir /data && chown app /data
COPY pyproject.toml README.md LICENSE /src/
COPY src /src/src
RUN pip install --no-cache-dir /src && rm -rf /src

USER app
WORKDIR /code
EXPOSE 4774
ENTRYPOINT ["errlineup"]
CMD ["serve", "/code", "--host", "0.0.0.0", "--db", "/data/results.db"]
