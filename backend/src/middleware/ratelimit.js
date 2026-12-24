// Per-IP rate limiting. There are no user accounts in v1 (ADR-0011), so the IP is the only
// subject available -- which is why the limits are generous enough not to punish a shared NAT
// and the expensive routes are limited separately from the cheap ones.

export function rateLimit(options) {
  throw new Error('Not implemented');
}
