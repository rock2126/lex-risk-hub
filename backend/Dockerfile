FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /src
COPY pom.xml .
COPY src src
RUN --mount=type=cache,id=finctra-risk-maven,target=/root/.m2/repository mvn -B package
FROM eclipse-temurin:17-jre-jammy
ARG TARGETARCH
COPY native/mt5-worker /app/native/mt5-worker
RUN mkdir -p /opt/mt5 && case "$TARGETARCH" in arm64) bin=compute-linux-arm64 ;; amd64) bin=compute ;; *) exit 1 ;; esac && ln -s "/app/native/mt5-worker/$bin" /opt/mt5/compute
ENV MT5_COMPUTE_WORKER=/opt/mt5/compute MT5_TERMINAL_IMAGE=/app/native/mt5-worker/terminal-image
RUN useradd --system --uid 10001 --create-home risk
WORKDIR /app
COPY --from=build /src/target/lex-risk-1.0.0.jar app.jar
USER risk
EXPOSE 4180
ENTRYPOINT ["java","-jar","app.jar"]
