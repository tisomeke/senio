FROM caddy:2-builder@sha256:debf8261e1329521375b2b780e854f0fd0f34d47d866df1cd31647f21b139257 AS builder

RUN xcaddy build v2.11.9 \
	--with github.com/caddy-dns/dynv6@71fad600afb29911aa04cbfd99f7d5d878c3bc48

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

COPY --from=builder /usr/bin/caddy /usr/bin/caddy
