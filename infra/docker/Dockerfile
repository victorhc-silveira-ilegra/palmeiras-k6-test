FROM --platform=$BUILDPLATFORM golang:1.27.5-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS builder

WORKDIR /build/k6

ARG TARGETOS TARGETARCH
ENV GOTOOLCHAIN=local
RUN go mod download go.k6.io/k6/v2@v2.4.0 \
    && cp -R "$(go env GOMODCACHE)/go.k6.io/k6/v2@v2.4.0/." . \
    && chmod -R u+w . \
    && go get golang.org/x/net@v0.64.0 \
    && CGO_ENABLED=0 GOOS="$TARGETOS" GOARCH="$TARGETARCH" go build -trimpath -o /out/k6 .

FROM alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

RUN apk --no-cache upgrade && adduser -D -u 12345 k6

COPY --from=builder /out/k6 /usr/bin/k6

WORKDIR /app

COPY --chown=k6:k6 data ./data
COPY --chown=k6:k6 src ./src
COPY --chown=k6:k6 vendor ./vendor
COPY --chown=k6:k6 .env.example ./.env.example

ENV TARGET_ENV=azion_edge

USER 12345

ENTRYPOINT ["k6"]
CMD ["run", "src/presentation/scenarios/smoke.ts"]
