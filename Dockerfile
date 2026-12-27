FROM rust:1.100.1-slim-trixie AS rust
WORKDIR /rust
COPY librerias/rust/ ./
RUN cargo build --release --locked

FROM golang:1.27.5-trixie AS go
WORKDIR /go-lib
COPY librerias/go/ ./
RUN go vet . && CGO_ENABLED=1 go build -buildmode=c-shared -o libbench_go.so .

FROM python:3.13.18-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY . .
COPY --from=rust /rust/target/release/libbench_rust.so librerias/rust/target/release/
COPY --from=go /go-lib/libbench_go.so librerias/go/
# datos/ es un volumen de Docker (más rápido que una carpeta de Windows).
# Al arrancar se copian ahí los archivos de la carpeta datos/ del proyecto.
ENTRYPOINT ["sh", "-c", "cp -u /entrada/* datos/ && exec \"$@\"", "sh"]
CMD ["python", "-m", "pytest", "-q", "tests"]
