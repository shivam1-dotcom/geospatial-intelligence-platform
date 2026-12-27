import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/500.css";
import "maplibre-gl/dist/maplibre-gl.css";
import "./theme.css";

export const metadata: Metadata = {
  title: "GeoMind AI · NYC Mobility",
  description:
    "Explore historical taxi pickups, compare forecasts and test dispatch scenarios in New York City.",
  icons: { icon: "/mark.svg" },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
