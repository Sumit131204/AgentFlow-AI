FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml .
RUN python -c "import tomllib; print(*tomllib.load(open('pyproject.toml','rb'))['project']['dependencies'],sep='\n')" > /tmp/requirements.txt && pip install --no-cache-dir -r /tmp/requirements.txt
COPY app app
COPY alembic alembic
USER 10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--workers","1","--no-access-log"]
