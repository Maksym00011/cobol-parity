# cobol-parity with everything it needs: GnuCOBOL 3.2 (BDB indexed files), JDK 21, Python 3.12.
#
#   docker build -t cobol-parity .
#   docker run --rm -v "$PWD:/work" cobol-parity job check --contract contract.yaml
#
# The bundled examples are under /examples.

FROM ubuntu:24.04 AS base
# cobc translates COBOL to C and calls gcc, so the compiler and headers stay in the final image.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates gcc libc6-dev libgmp-dev libdb-dev libncurses-dev libjson-c-dev libxml2-dev \
 && rm -rf /var/lib/apt/lists/*

FROM base AS gnucobol
# sha256 of gnucobol-3.2.tar.xz as published on ftp.gnu.org (same as in .github/workflows/ci.yml)
ARG GNUCOBOL_VERSION=3.2
ARG GNUCOBOL_SHA256=3bb48af46ced4779facf41fdc2ee60e4ccb86eaa99d010b36685315df39c2ee2
RUN apt-get update && apt-get install -y --no-install-recommends curl xz-utils make
WORKDIR /build
RUN curl -fsSL -o gnucobol.tar.xz "https://ftp.gnu.org/gnu/gnucobol/gnucobol-${GNUCOBOL_VERSION}.tar.xz" \
 && echo "${GNUCOBOL_SHA256}  gnucobol.tar.xz" | sha256sum -c - \
 && tar xf gnucobol.tar.xz --strip-components=1 \
 && ./configure --prefix=/opt/gnucobol --with-db \
 && make -j"$(nproc)" \
 && make install

FROM base
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-21-jdk-headless python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*
COPY --from=gnucobol /opt/gnucobol /opt/gnucobol
RUN echo /opt/gnucobol/lib > /etc/ld.so.conf.d/gnucobol.conf && ldconfig
COPY pyproject.toml README.md LICENSE NOTICE /src/
COPY src /src/src
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir /src
COPY examples /examples
ENV PATH=/opt/venv/bin:/opt/gnucobol/bin:$PATH
WORKDIR /work
ENTRYPOINT ["cobol-parity"]
CMD ["--help"]
