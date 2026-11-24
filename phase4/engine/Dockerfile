# Incremental Dogwood engine (dw-serve) on the pinned Dogwood v1.2.0 checkout.
# Build from the project root:
#   docker build -f phase4/engine/Dockerfile -t dw-serve:v1.2.0 .
FROM rust:1-bookworm AS build
WORKDIR /src
COPY external/dogwood /src/external/dogwood
COPY phase4/engine /src/phase4/engine
WORKDIR /src/phase4/engine
RUN cargo build --release && cp Cargo.lock /Cargo.lock

FROM debian:bookworm-slim
COPY --from=build /src/phase4/engine/target/release/dw-serve /usr/local/bin/dw-serve
COPY --from=build /Cargo.lock /Cargo.lock
ENTRYPOINT ["dw-serve"]
