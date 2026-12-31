# The CI smoke test mounts a prebuilt iProver and uses base instead.
ARG UV_BASE=iprover

# Pinned ubuntu version to 24.04, which is the latest LTS release as of June 2024.
FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04 AS devtools

# Install a few basics (git for cloning repos, curl for downloads).
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    wget \
    bzip2 \
    graphviz \
    ca-certificates \
    curl \
    bash \
    gnupg \
    git \
    lsb-release \
    m4 \
    pkg-config \
    php-cli \
    php-curl \
    php-xml \
    unzip \
    zlib1g-dev \
    libgmp-dev \
    python3 \
    python3-pip \
    python3-venv \
    python3-setuptools \
    && curl -fsSL https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && corepack enable \
    && corepack prepare pnpm@latest --activate \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspaces

USER root

# Only the prebuilt CI image uses Ubuntu's Z3 packages.
FROM devtools AS base
RUN apt-get update && apt-get install -y --no-install-recommends libz3-dev z3 \
    && rm -rf /var/lib/apt/lists/*

# Z3 4.16 requires C++20 std::format, available with Ubuntu 24.04's GCC 13.
FROM ocaml/opam:ubuntu-24.04-ocaml-4.14 AS lib-base
USER root
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    cmake make clang g++ curl default-jdk python3 python3-setuptools python-is-python3 sudo \
    libgmp-dev pkg-config rsync zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

USER opam
RUN opam-2.4 install --yes ocamlfind ocamlgraph zarith yojson

FROM lib-base AS z3-build
WORKDIR /home/opam/z3-source
RUN curl -fsSL https://github.com/Z3Prover/z3/archive/refs/tags/z3-4.16.0.tar.gz -o z3.tar.gz \
    && echo "c68c3e5e4810b16126b8cb4c47eee85c1ac3e24a81914c8e371b40de9dd33ac7  z3.tar.gz" | sha256sum -c - \
    && tar -xzf z3.tar.gz --strip-components=1 && rm z3.tar.gz
RUN opam-2.4 exec -- cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
    -DZ3_BUILD_OCAML_BINDINGS=ON -DZ3_BUILD_TEST_EXECUTABLES=OFF
ARG Z3_BUILD_JOBS
RUN LD_LIBRARY_PATH="$PWD/build" opam-2.4 exec -- cmake --build build --parallel "${Z3_BUILD_JOBS:-$(nproc)}"
RUN sudo DESTDIR=/z3-install cmake --install build
# Z3's CMake install omits the OCaml package needed by iProver.
RUN cd build/src/api/ml && opam-2.4 exec -- ocamlfind install z3 \
    META *.cmi *.cmx *.cmxa *.cma *.cmxs *.a -dll dllz3ml.so

FROM z3-build AS iprover-build
WORKDIR /home/opam
RUN git clone https://gitlab.com/korovin/iprover.git /home/opam/iprover \
    && cd /home/opam/iprover \
    && opam-2.4 exec -- ./configure \
    && opam-2.4 exec -- make build

FROM devtools AS iprover
COPY --from=iprover-build /home/opam/iprover/iprover-build/ /opt/iprover/
COPY --from=z3-build /z3-install/usr/local/ /usr/local/
RUN test -x /opt/iprover/iproveropt-multi-core.sh \
    && test -x /opt/iprover/get_children.sh \
    && test -f /opt/iprover/HOS-ML/run_problem.py \
    && ln -s /opt/iprover/iproveropt /usr/local/bin/iproveropt \
    && ln -s /opt/iprover/iproveropt-multi-core.sh /usr/local/bin/iproveropt-multi-core.sh \
    && ldconfig \
    && z3 --version \
    && ldd /usr/local/bin/iproveropt > /tmp/iprover-dependencies \
    && cat /tmp/iprover-dependencies \
    && ! grep -F 'not found' /tmp/iprover-dependencies \
    && rm /tmp/iprover-dependencies
ENV IPROVEROPT=/usr/local/bin/iproveropt

FROM ${UV_BASE} AS uv
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /uvx /usr/local/bin/
RUN uv --version && uvx --version
