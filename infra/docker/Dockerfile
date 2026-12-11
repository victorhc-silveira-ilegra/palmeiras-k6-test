FROM grafana/k6:2.4.0@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276

USER root
RUN apk --no-cache upgrade

WORKDIR /app

COPY --chown=k6:k6 data ./data
COPY --chown=k6:k6 src ./src
COPY --chown=k6:k6 vendor ./vendor
COPY --chown=k6:k6 .env.example ./.env.example

ENV TARGET_ENV=azion_edge

USER k6

ENTRYPOINT ["k6"]
CMD ["run", "src/presentation/scenarios/smoke.ts"]
