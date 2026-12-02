# Build:  docker build -t hbk-control-plane .
# Run:    see README.md
#
# Only one base image is pulled (golang, from Docker Hub). The final image is
# built from scratch, so the build does not depend on any other registry.
FROM golang:1.23-alpine AS build
WORKDIR /src
COPY go.mod ./
COPY *.go config.example.json ./
RUN go test ./...
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/control-plane . \
 && mkdir /out/data \
 && echo "nonroot:x:65532:65532:nonroot:/data:/sbin/nologin" > /out/passwd

# Nothing but the binary, CA certificates and a user entry. No shell, non-root.
FROM scratch
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=build /out/passwd /etc/passwd
COPY --from=build /out/control-plane /control-plane
# Owned by the runtime user, so a named volume mounted here is writable.
COPY --from=build --chown=65532:65532 /out/data /data
WORKDIR /data
USER 65532:65532
EXPOSE 8787
ENTRYPOINT ["/control-plane"]
CMD ["-config", "/config/config.json"]
