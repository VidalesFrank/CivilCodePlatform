import type { NextConfig } from 'next'

// En dev, hacia dónde apunta el proxy /api → uvicorn. 127.0.0.1 evita el wslrelay
// de Docker Desktop que intercepta ::1:8000 en Windows.
const API_UPSTREAM = process.env.API_UPSTREAM ?? 'http://127.0.0.1:8001'

const nextConfig: NextConfig = {
  reactStrictMode: true,
  transpilePackages: ['@civilcode/ui', '@civilcode/icons'],
  experimental: {
    optimizePackageImports: ['@civilcode/ui', '@civilcode/icons'],
  },
  // Proxy same-origin del browser al API.
  // Beneficios:
  //   - Sin CORS en dev.
  //   - Cookies de sesión viven en el mismo origen que la UI (nada de
  //     SameSite=None/Secure cross-site en HTTP local).
  //   - El frontend puede usar NEXT_PUBLIC_API_URL="" y rutas relativas (/api/v1/…).
  async rewrites() {
    return [
      { source: '/api/:path*', destination: `${API_UPSTREAM}/api/:path*` },
      { source: '/openapi.json', destination: `${API_UPSTREAM}/openapi.json` },
    ]
  },
}

export default nextConfig
