FROM python:3.13-slim
WORKDIR /srv
COPY app.py ./
COPY site ./site
USER nobody
CMD ["python3", "-u", "app.py"]
