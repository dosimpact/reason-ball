const loopbackHost = /^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i;

export function localDevToolsEnabled(
  headers: Pick<Headers, "get">,
  environment = process.env.NODE_ENV,
): boolean {
  if (environment !== "development" || !loopbackHost.test(headers.get("host") ?? "")) {
    return false;
  }
  // A tunnel can replace Host with the local origin before forwarding a request.
  if (headers.get("cf-connecting-ip") !== null) return false;
  const forwardedHosts = headers.get("x-forwarded-host");
  return forwardedHosts === null || forwardedHosts.split(",").every(host => loopbackHost.test(host.trim()));
}
