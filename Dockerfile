FROM python:3.13-slim
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir --no-deps -r requirements.lock && pip check
COPY lab lab
COPY tests tests
RUN python -m unittest discover -s tests -v
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "lab.supervisor"]
