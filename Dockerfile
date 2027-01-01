FROM python:3.12-slim
WORKDIR /app
COPY Scrapping/lead_quality.py Scrapping/job_store.py Scrapping/api.py ./
EXPOSE 8000
CMD ["python","api.py"]
