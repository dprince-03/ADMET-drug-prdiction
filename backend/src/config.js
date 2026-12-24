// Environment parsing, in one place. No value is read from process.env anywhere else
// (08-REPO-STRUCTURE). Fails fast on a missing variable: a server that starts without its
// database URL and discovers it on the first request has turned a config error into an outage.

const required = (name) => {
  const value = process.env[name];
  if (value === undefined || value === '') {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
};

const optional = (name, fallback) => process.env[name] ?? fallback;

export const config = Object.freeze({
  env: optional('NODE_ENV', 'development'),
  port: Number(optional('PORT', '3000')),

  // The inference service. The backend's only route to a model.
  mlServer: {
    baseUrl: optional('ML_SERVER_URL', 'http://ml-server:8000'),
    timeoutMs: Number(optional('ML_SERVER_TIMEOUT_MS', '5000')),
    maxRetries: Number(optional('ML_SERVER_MAX_RETRIES', '2')),
    maxConcurrent: Number(optional('ML_SERVER_MAX_CONCURRENT', '8')),
  },

  database: { url: required('DATABASE_URL') },
  redis: { url: optional('REDIS_URL', 'redis://redis:6379') },

  rateLimit: {
    predictPerMinute: Number(optional('RATE_PREDICT_PER_MIN', '60')),
    resolvePerMinute: Number(optional('RATE_RESOLVE_PER_MIN', '30')),
  },

  // Outbound courtesy limit against PubChem, which is a shared public service.
  pubchem: { maxRequestsPerSecond: Number(optional('PUBCHEM_RPS', '5')) },
});
