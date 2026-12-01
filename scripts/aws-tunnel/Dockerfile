FROM alpine:3.22

RUN apk add --no-cache openssh-client

COPY start-tunnel.sh /usr/local/bin/start-tunnel
RUN chmod 0755 /usr/local/bin/start-tunnel

ENTRYPOINT ["/usr/local/bin/start-tunnel"]
