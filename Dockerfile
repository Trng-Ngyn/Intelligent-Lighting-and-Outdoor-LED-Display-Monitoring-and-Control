# Use the same Debian release and CPython ABI as the runtime stage.
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS dependencies

WORKDIR /build
COPY requirements-w5-inference.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --no-compile --only-binary=:all: \
        --target /opt/w5/python -r requirements.txt \
    && find /opt/w5/python/numpy /opt/w5/python/scipy /opt/w5/python/sklearn /opt/w5/python/sympy \
        -type d -name tests -prune -exec rm -rf '{}' +

FROM gcr.io/distroless/python3-debian13:nonroot@sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/w5/python \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1

COPY --from=dependencies /opt/w5/ /opt/w5/
COPY app /service/app
COPY models/autoencoder.onnx models/autoencoder_preprocessing.joblib \
     models/autoencoder_threshold.json models/isolation_forest.joblib /service/models/

WORKDIR /service
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=3s --start-period=15s --retries=3 \
    CMD ["/usr/bin/python3.13", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=2).close()"]

ENTRYPOINT ["/usr/bin/python3.13"]
CMD ["-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
