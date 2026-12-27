declare module "plotly.js-basic-dist-min" {
  type Trace = {
    type: "scatter";
    mode: "lines+markers";
    name: string;
    x: string[];
    y: number[];
    line: { color: string; width: number };
    marker: { size: number; symbol: string };
    hovertemplate: string;
  };
  const Plotly: {
    react: (
      node: HTMLElement,
      data: Trace[],
      layout: Record<string, unknown>,
      config: Record<string, unknown>,
    ) => Promise<HTMLElement>;
    purge: (node: HTMLElement) => void;
    Plots: { resize: (node: HTMLElement) => Promise<unknown> };
  };
  export default Plotly;
}
