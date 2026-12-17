# CEP engine of a rice plot DT (Esper)
# Evaluates the expert rules of rules.epl on the readings of the plot.

# Stage 1: compile the engine and collect its dependencies with Maven
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /build
COPY pom.xml .
COPY src ./src
RUN mvn -q -B package dependency:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/build/lib

# Stage 2: run the engine on a Java runtime with a small memory footprint
FROM eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /build/target/cep-engine.jar .
COPY --from=build /build/lib ./lib
COPY rules.epl .
ENV JAVA_TOOL_OPTIONS="-Xmx64m -Xss256k -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=32m"
ENV MALLOC_ARENA_MAX=2
CMD ["java", "-cp", "cep-engine.jar:lib/*", "CepEngine"]
