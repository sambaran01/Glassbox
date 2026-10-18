/** Exact supplied raster mark; responsive derivatives preserve source proportions. */
export function Logo({ wordmark = true, className = "" }: { wordmark?: boolean; className?: string }) {
  return <span className={`glassbox-logo ${className}`}><img src="/brand/logo-64.webp" srcSet="/brand/logo-64.webp 1x, /brand/logo-128.webp 2x" width="42" height="40" alt={wordmark ? "" : "Glassbox"} /><span hidden={!wordmark}>GLASSBOX</span></span>;
}
