# MESSY DATETIMES: the benchmark container (the paper's container table), every verb and every parser of the paper.
#
#   docker run --rm ghcr.io/edgaere/messydatetimes compare 2024-10-30 "2024-10-30 00:00"
#   docker run --rm -v $PWD/data:/data -v $PWD/out:/out ghcr.io/edgaere/messydatetimes \
#       run --system dateparser --tier silver --out /out/answers_dateparser.jsonl
#   docker run --rm -e ANTHROPIC_API_KEY -v $PWD/data:/data ghcr.io/edgaere/messydatetimes run --system ...
#
# The release files (the tiers) are read from /data (MESSY_DATETIMES_DATA) and downloaded there when missing; mount a
# directory to keep them. API keys come from the environment only (-e ANTHROPIC_API_KEY -e OPENAI_API_KEY).
#
# Time zone: the paper ran every parser with TZ=Europe/Zurich and a fixed reference time, 2026-10-18T09:00:00+02:00;
# `run` sets both by default (--timezone, --now) for the Python process and every runtime it starts (Node, Java,
# DataPrep), so the image's own TZ (UTC) does not change an answer. The Node and JVM parsers answer in that local time,
# and `score` re-attaches the zone (local_zone in the answers' meta).
#
# Every third-party artifact is fetched from its upstream in this build, pinned to the paper's version: the Python
# parsers from PyPI (docker/parsers-requirements.txt), DataPrep 0.4.4 with its environment (docker/dataprep-requirements.txt)
# in CPython 3.10.12, chrono-node 2.10.1 from npm, Natty 0.13 and Stanford CoreNLP 4.5.7 / 3.9.2 from Maven Central
# (docker/jvm/*.xml), HeidelTime 2.2.1 from its GitHub release (SHA-256 pinned).

# ---- the JVM parsers: jars from Maven Central and the HeidelTime release, the runners compiled ----
FROM maven:3.9.11-eclipse-temurin-21 AS jars
WORKDIR /build
COPY docker/jvm/pom-parsers.xml docker/jvm/pom-heideltime.xml ./
RUN mvn -q -B -f pom-parsers.xml dependency:copy-dependencies -DoutputDirectory=/opt/jvm/lib \
 && mvn -q -B -f pom-heideltime.xml dependency:copy-dependencies -DoutputDirectory=/opt/jvm/lib-heideltime
ADD --checksum=sha256:f5786fb5a50c8ec0e345e25c8606dd0a7ed07007af9efb5e7f0cd6d095c8fc32 \
    https://github.com/HeidelTime/heideltime/releases/download/VERSION2.2.1/heideltime-standalone-2.2.1.tar.gz /tmp/heideltime.tar.gz
RUN tar xzf /tmp/heideltime.tar.gz -C /tmp \
 && cp /tmp/heideltime-standalone/de.unihd.dbs.heideltime.standalone.jar /opt/jvm/lib/ \
 && cp /tmp/heideltime-standalone/de.unihd.dbs.heideltime.standalone.jar /opt/jvm/lib-heideltime/ \
 && cp /tmp/heideltime-standalone/config.props /opt/jvm/heideltime.props
FROM eclipse-temurin:21.0.12.1_1-jdk-noble AS javac
COPY --from=jars /opt/jvm /opt/jvm
COPY src/messy_datetimes/runners/*.java /build/java/
RUN javac -nowarn -encoding UTF-8 -d /opt/jvm/classes -cp "$(ls /opt/jvm/lib/*.jar | tr '\n' ':')" /build/java/*.java

# ---- the Node parsers: Node 24.19.0 and chrono-node 2.10.1 ----
FROM node:24.19.0-bookworm-slim AS node
RUN mkdir -p /opt/node && cd /opt/node && npm init -y > /dev/null && npm install --no-audit --no-fund chrono-node@2.10.1

# ---- DataPrep 0.4.4: its own CPython 3.10.12 environment ----
FROM python:3.12.15-slim-bookworm AS dataprep
COPY docker/dataprep-requirements.txt /tmp/
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy
RUN pip install --no-cache-dir uv==0.12.20 \
 && uv python install 3.10.12 \
 && uv venv --python 3.10.12 /opt/dataprep \
 && uv pip install --no-cache --python /opt/dataprep/bin/python -r /tmp/dataprep-requirements.txt

# ---- R 4.5.3 with lubridate 1.9.5 (the column tier's lubridate inferrer), from conda-forge; the compiler toolchain
#      r-base pulls in is only needed to build packages and is dropped (1.4 GB -> 0.4 GB, same answers) ----
FROM mambaorg/micromamba:2.10.0-debian12-slim AS rlang
USER root
RUN micromamba create -y -q -p /opt/r -c conda-forge --override-channels \
        r-base=4.5.3=h502d0c9_4 r-lubridate=1.9.5=r45h54b55ab_0 r-timechange=0.4.0=r45h3697838_0 \
 && micromamba clean -a -y \
 && rm -rf /opt/r/x86_64-conda-linux-gnu /opt/r/libexec/gcc /opt/r/lib/gcc /opt/r/share/doc /opt/r/share/man \
 && /opt/r/bin/Rscript -e 'library(lubridate); stopifnot(packageVersion("lubridate") == "1.9.5")'

# ---- SQLite 3.54.1, the version the paper ran (bookworm ships 3.40.1): built from the checksummed source; the
#      interpreter's sqlite3 module links libsqlite3.so.0, found first in /usr/local/lib ----
FROM python:3.12.15-slim-bookworm AS sqlite
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev make
ADD --checksum=sha256:926ef8d3eab93fbf6e06011901273eec076b25594a4e1cdadd50c987f4f6d64e https://www.sqlite.org/2026/sqlite-autoconf-3540100.tar.gz /tmp/sqlite.tar.gz
RUN mkdir /tmp/sqlite && tar xzf /tmp/sqlite.tar.gz -C /tmp/sqlite --strip-components=1 && cd /tmp/sqlite \
 && ./configure --prefix=/opt/sqlite --disable-static && make -j2 && make install

# ---- the container ----
FROM python:3.12.15-slim-bookworm
COPY --from=eclipse-temurin:21.0.12.1_1-jre-noble /opt/java/openjdk /opt/java/openjdk
COPY --from=javac /opt/jvm /opt/jvm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /opt/node/node_modules /opt/node/node_modules
COPY --from=dataprep /opt/python /opt/python
COPY --from=dataprep /opt/dataprep /opt/dataprep
COPY --from=rlang /opt/r /opt/r
COPY --from=sqlite /opt/sqlite/lib/ /usr/local/lib/
COPY docker/parsers-requirements.txt docker/inferrers-requirements.txt /tmp/
COPY pyproject.toml README.md /src/
COPY src /src/src
# curl: `scan` streams the WDC parts through it
# PostgreSQL 18 (postgres-mdy, postgres-dmy) from the PostgreSQL apt repository; the runner starts a throwaway cluster
# (libnss-wrapper: under docker run --user, for a user the image's passwd file does not hold)
# MySQL 8.4.11 (mysql-cast, mysql-strict) from Oracle's generic tarball, the build the paper ran (Debian ships MariaDB);
# the runner initialises and starts a throwaway server. SQLite (sqlite-*) is the interpreter's own.
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
 && install -d /usr/share/postgresql-common/pgdg \
 && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update && apt-get install -y --no-install-recommends postgresql-18=18.6-1.pgdg12+2 postgresql-client-18=18.6-1.pgdg12+2 libaio1 libnuma1 xz-utils libnss-wrapper \
 && curl -fsSL -o /tmp/mysql.tar.xz https://cdn.mysql.com/Downloads/MySQL-8.4/mysql-8.4.11-linux-glibc2.28-x86_64-minimal.tar.xz \
 && mkdir -p /opt/mysql && tar -xJf /tmp/mysql.tar.xz -C /opt/mysql --strip-components=1 \
 && rm -rf /tmp/mysql.tar.xz /opt/mysql/mysql-test /opt/mysql/man /opt/mysql/docs /var/lib/apt/lists/* \
 && /opt/mysql/bin/mysqld --version \
 && pip install --no-cache-dir -r /tmp/parsers-requirements.txt -r /tmp/inferrers-requirements.txt \
 && pip install --no-cache-dir "/src[rebuild,models,parsers,inferrers]" \
 && ldconfig && python -c "import sqlite3; assert sqlite3.sqlite_version == '3.54.1', sqlite3.sqlite_version" \
 && rm -rf /src /tmp/*.txt
ENV MESSY_DATETIMES_DATA=/data \
    MESSY_DATETIMES_JAVA=/opt/java/openjdk/bin/java \
    MESSY_DATETIMES_JAVA_OPTS=-Xmx8g \
    MESSY_DATETIMES_JVM_CLASSPATH=/opt/jvm/classes:/opt/jvm/lib/* \
    MESSY_DATETIMES_HEIDELTIME_CLASSPATH=/opt/jvm/classes:/opt/jvm/lib-heideltime/* \
    MESSY_DATETIMES_HEIDELTIME_CONFIG=/opt/jvm/heideltime.props \
    MESSY_DATETIMES_NODE=/usr/local/bin/node \
    NODE_PATH=/opt/node/node_modules \
    MESSY_DATETIMES_DATAPREP_PYTHON=/opt/dataprep/bin/python \
    MESSY_DATETIMES_PG_BIN=/usr/lib/postgresql/18/bin \
    MESSY_DATETIMES_NSS_WRAPPER=/usr/lib/x86_64-linux-gnu/libnss_wrapper.so \
    MESSY_DATETIMES_MYSQL_BIN=/opt/mysql/bin \
    MESSY_DATETIMES_RSCRIPT=/opt/r/bin/Rscript \
    PYTHONUNBUFFERED=1
VOLUME /data
WORKDIR /work
ENTRYPOINT ["messy-datetimes"]
CMD ["--help"]
