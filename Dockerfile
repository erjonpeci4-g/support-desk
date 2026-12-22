FROM python:3.13-slim
WORKDIR /desk
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY models/bge-small.onnx models/bge-small-tokenizer.json models/
COPY shop/ shop/
COPY desk/ desk/
COPY evals/__init__.py evals/grade.py evals/
COPY questions/__init__.py questions/checks.json questions/
COPY deploy/__init__.py deploy/checker.py deploy/
COPY app.py ./
COPY app/ app/
ARG VERSION=dev
ENV DESK_VERSION=$VERSION DESK_HOST=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8040
CMD ["python", "app.py"]
