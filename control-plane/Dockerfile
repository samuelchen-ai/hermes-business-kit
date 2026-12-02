# Build:  docker build -t hbk-control-plane .
# Run:    see README.md
FROM golang:1.23-alpine AS build
WORKDIR /src
COPY go.mod ./
COPY *.go config.example.json ./
RUN go test ./...
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/control-plane .

# Nothing but the binary and CA certificates. No shell, non-root.
FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/control-plane /control-plane
WORKDIR /data
USER nonroot:nonroot
EXPOSE 8787
ENTRYPOINT ["/control-plane"]
CMD ["-config", "/config/config.json"]
