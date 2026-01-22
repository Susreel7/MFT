/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  // Allow connections to MFT services
  async rewrites() {
    const gatewayUrl = process.env.NEXT_PUBLIC_GATEWAY_URL || 'http://localhost:8001';
    const featureUrl = process.env.NEXT_PUBLIC_FEATURE_URL || 'http://localhost:8003';
    const predictionUrl = process.env.NEXT_PUBLIC_PREDICTION_URL || 'http://localhost:8004';
    const strategyUrl = process.env.NEXT_PUBLIC_STRATEGY_URL || 'http://localhost:8010';
    const simulatorUrl = process.env.NEXT_PUBLIC_SIMULATOR_URL || 'http://localhost:8006';
    const mlUrl = process.env.NEXT_PUBLIC_ML_URL || 'http://localhost:8007';
    const orderbookUrl = process.env.NEXT_PUBLIC_ORDERBOOK_URL || 'http://localhost:8002';

    return [
      {
        source: '/api/gateway/:path*',
        destination: `${gatewayUrl}/:path*`,
      },
      {
        source: '/api/orderbook/:path*',
        destination: `${orderbookUrl}/:path*`,
      },
      {
        source: '/api/features/:path*',
        destination: `${featureUrl}/:path*`,
      },
      {
        source: '/api/prediction/:path*',
        destination: `${predictionUrl}/:path*`,
      },
      {
        source: '/api/strategy/:path*',
        destination: `${strategyUrl}/:path*`,
      },
      {
        source: '/api/simulator/:path*',
        destination: `${simulatorUrl}/:path*`,
      },
      {
        source: '/api/ml/:path*',
        destination: `${mlUrl}/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
