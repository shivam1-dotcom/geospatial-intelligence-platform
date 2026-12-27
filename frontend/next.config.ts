import type { NextConfig } from "next";

const config: NextConfig = {
  output: "export",
  devIndicators: false,
  experimental: { cpus: 1, webpackMemoryOptimizations: true },
  images: { unoptimized: true },
};
export default config;
