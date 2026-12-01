FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt requirements-agent.txt ./
RUN pip install --no-cache-dir -r requirements-agent.txt

COPY agent.py ./
COPY server ./server

RUN useradd --create-home --uid 10001 agent && chown -R agent:agent /app
USER agent

CMD ["python", "agent.py", "start"]
