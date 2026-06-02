# syntax=docker/dockerfile:1.7

# Stage 1: build (Gradle 공식 이미지 사용 — wrapper 줄바꿈/실행권한 이슈 회피)
FROM gradle:8.10-jdk21-alpine AS builder
WORKDIR /workspace
COPY --chown=gradle:gradle settings.gradle build.gradle ./
COPY --chown=gradle:gradle src ./src
RUN gradle bootJar -x test --no-daemon

# Stage 2: runtime
FROM eclipse-temurin:21-jre-alpine
WORKDIR /app
RUN addgroup -S app && adduser -S app -G app
COPY --from=builder /workspace/build/libs/*.jar /app/app.jar
USER app
EXPOSE 8080
ENTRYPOINT ["java","-jar","/app/app.jar"]
