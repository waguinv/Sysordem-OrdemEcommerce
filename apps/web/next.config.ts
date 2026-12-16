import type { NextConfig } from "next";

// ADR-0015: o navegador só fala com o app web; /api/* segue pela rede interna até a API.
const API_INTERNA = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_INTERNA}/api/:path*` },
      { source: "/health/:path*", destination: `${API_INTERNA}/health/:path*` },
    ];
  },
};

export default config;
