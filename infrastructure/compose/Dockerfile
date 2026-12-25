FROM eclipse-temurin:21.0.9_10-jre-jammy AS java

FROM python:3.12.12-slim-bookworm AS tools
WORKDIR /opt/traffic
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC
COPY infrastructure/kafka/requirements.txt /tmp/kafka-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/kafka-requirements.txt
COPY config/ config/
COPY infrastructure/compose/local_env.py infrastructure/compose/local_env.py
COPY infrastructure/kafka/ infrastructure/kafka/
COPY infrastructure/clickhouse/ infrastructure/clickhouse/
COPY infrastructure/grafana/smoke.py infrastructure/grafana/smoke.py
COPY infrastructure/grafana/queries/ infrastructure/grafana/queries/
COPY services/ services/
COPY experiments/*.py experiments/

FROM tools AS simulation
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libxext6 libxrender1 libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir -r services/producer/requirements.txt eclipse-sumo==1.26.0 \
    && sumo --version
COPY simulation/ simulation/
COPY infrastructure/compose/run.py infrastructure/compose/run.py

FROM tools AS streaming
COPY --from=java /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
RUN java -version && python -m pip install --no-cache-dir -r services/streaming/requirements.txt
COPY infrastructure/compose/spark_jars.py infrastructure/compose/spark_jars.py
RUN python -m infrastructure.compose.spark_jars /opt/traffic/kafka-jars
COPY infrastructure/compose/run.py infrastructure/compose/run.py
ENV TRAFFIC_SPARK_KAFKA_JAR_DIR=/opt/traffic/kafka-jars
