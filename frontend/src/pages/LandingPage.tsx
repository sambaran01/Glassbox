import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Logo";
import { ArrowRight, ArrowUpRight, Menu, X, Database, ShieldAlert, FileCode2, Fingerprint } from "../components/icons";
import { Button, Tabs, TabsList, TabsTrigger, TabsContent } from "../components/ui";
import "./landing.css";

const views = [
  { id: "overview", label: "Dataset overview", caption: "Bike Sharing · current-target data overview. Historical runs are identified separately." },
  { id: "leakage", label: "Leakage evidence", caption: "Bike Sharing · recorded arithmetic reconstruction evidence. Unsupported checks remain explicit." },
  { id: "ledger", label: "Decision Ledger", caption: "Recorded decisions from the real Bike Sharing workspace, with reasons and evidence." },
  { id: "training", label: "Training execution", caption: "Training details from a completed local acceptance run; measurements are specific to this fixture." },
  { id: "code", label: "Generated code", caption: "The verified run’s generated training script and package artifacts, captured from the real workspace." },
  { id: "models", label: "Model results", caption: "Recorded results from a local synthetic-fixture run; not a general performance claim." },
];

function SectionLabel({ number, children }: { number: string; children: string }) {
  return <p className="landing-label"><span>{number}</span> / {children}</p>;
}

function Artwork({ name, className = "" }: { name: string; className?: string }) {
  return <img className={className} src={`/brand/${name}-960.webp`} srcSet={`/brand/${name}-640.webp 640w, /brand/${name}-960.webp 960w, /brand/${name}-1536.webp 1536w`} sizes="(max-width: 768px) 100vw, 60vw" alt="" loading="lazy" width="1536" height="1024" />;
}

export default function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => {
    const targets = document.querySelectorAll<HTMLElement>(".landing [data-reveal]");
    if ((typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.classList.add("is-revealed");
        observer.unobserve(entry.target);
      }
    }), { threshold: 0.12 });
    targets.forEach(target => { target.classList.add("reveal-pending"); observer.observe(target); });
    return () => observer.disconnect();
  }, []);
  const close = () => setMenuOpen(false);
  return <div className="landing">
    <header className="landing-nav landing-container">
      <Link to="/welcome" aria-label="Glassbox home"><Logo /></Link>
      <Button className="landing-menu-toggle" variant="quiet" aria-label={menuOpen ? "Close menu" : "Open menu"} aria-expanded={menuOpen} aria-controls="public-navigation" onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? <X /> : <Menu />}</Button>
      <nav id="public-navigation" className={menuOpen ? "is-open" : ""} aria-label="Public navigation" onKeyDown={event => { if (event.key === "Escape") close(); }}>
        <a href="#platform" onClick={close}>Platform</a><a href="#capabilities" onClick={close}>Capabilities</a><a href="#how-it-works" onClick={close}>How it works</a><Link to="/documentation" onClick={close}>Documentation</Link>
        <Link className="landing-button nav-cta" to="/workspace">Open Workspace <ArrowUpRight size={16} /></Link>
      </nav>
    </header>
    <main id="main-content">
      <section className="landing-hero">
        <img className="hero-art" src="/brand/hero-1536.webp" srcSet="/brand/hero-640.webp 640w, /brand/hero-960.webp 960w, /brand/hero-1536.webp 1536w" sizes="100vw" alt="" width="1536" height="1024" />
        <div className="hero-shade" />
        <div className="landing-container hero-content">
          <p className="landing-label"><span className="signal-dot" /> TRANSPARENT BY DESIGN</p>
          <h1>Machine learning,<br />without the<br /><em>black box.</em></h1>
          <p className="hero-description">From raw datasets to reproducible models. Understand your data, review leakage evidence, and keep every training decision visible.</p>
          <div className="landing-actions"><Link className="landing-button" to="/workspace">Launch Glassbox <ArrowUpRight size={18} /></Link><a className="landing-text-link" href="#showcase">Explore the platform <ArrowRight size={18} /></a></div>
        </div>
        <div className="hero-baseline landing-container"><span>01 / BUILT TO BE INSPECTED</span><span>TABULAR DATA. VISIBLE DECISIONS. REPRODUCIBLE MODELS.</span><a href="#platform" aria-label="Scroll to the platform">↓</a></div>
      </section>

      <section id="platform" data-reveal className="landing-section landing-container platform-intro">
        <SectionLabel number="02">THE PLATFORM</SectionLabel>
        <div className="editorial-split"><h2>A clearer way to build<br /><em>machine learning.</em></h2><div><p className="landing-lead">The result matters.<br />So does how you got there.</p><p>Glassbox connects data understanding, reviewed training plans, model diagnostics, and reproducible artifacts in one inspectable workspace. Follow the evidence from the first column to the final package.</p></div></div>
        <ol className="workflow-strip">{["Data", "Understand", "Verify", "Train", "Investigate", "Reproduce"].map((step, index) => <li key={step}><span>0{index + 1}</span><strong>{step}</strong>{index < 5 && <ArrowRight size={16} />}</li>)}</ol>
      </section>

      <section id="showcase" data-reveal className="landing-section showcase-section">
        <div className="landing-container"><div className="showcase-heading"><div><SectionLabel number="03">INSIDE THE WORKSPACE</SectionLabel><h2>Nothing hidden.<br /><em>Everything connected.</em></h2></div><p>Real application captures.<br />Real recorded evidence.<br />A workspace built for closer inspection.</p></div>
          <Tabs defaultValue="overview" className="product-tabs"><TabsList aria-label="Product screenshots">{views.map(view => <TabsTrigger value={view.id} key={view.id}>{view.label}</TabsTrigger>)}</TabsList>{views.map(view => <TabsContent value={view.id} key={view.id}><figure className="product-frame"><div className="product-chrome"><span className="chrome-dots" aria-hidden="true">● ● ●</span><span>GLASSBOX / {view.label.toUpperCase()}</span><span>LOCAL WORKSPACE</span></div><a href={`/brand/product-${view.id}.webp`} target="_blank" rel="noreferrer" aria-label={`Open full-size ${view.label} screenshot`}><img src={`/brand/product-${view.id}.webp`} alt={`Actual Glassbox ${view.label.toLowerCase()} view`} width="1440" height="1000" loading="lazy" /></a><figcaption>{view.caption} <span>Open image to inspect ↗</span></figcaption></figure></TabsContent>)}</Tabs>
        </div>
      </section>

      <section id="capabilities" data-reveal className="landing-section landing-container capabilities">
        <SectionLabel number="04">ENGINEERED FOR CLARITY</SectionLabel>
        <article className="feature-row"><div className="feature-copy"><Database className="feature-icon" size={28} /><p className="landing-label">UNDERSTAND YOUR DATA</p><h2>Before the model,<br /><em>know the data.</em></h2><p>Inspect column roles, distributions, missing values, and data-quality findings. Explore target-aware EDA and advisory feature recommendations, with analysis scope and limitations in view.</p><Link className="landing-text-link" to="/datasets">Explore datasets <ArrowRight size={18} /></Link></div><figure className="feature-product"><img src="/brand/product-overview.webp" width="1440" height="1000" alt="Real Bike Sharing dataset overview in Glassbox" loading="lazy" /><figcaption>DATA UNDERSTANDING / ACTUAL WORKSPACE</figcaption></figure></article>
        <article className="feature-row reverse"><div className="feature-copy"><ShieldAlert className="feature-icon" size={28} /><p className="landing-label">LEAKAGE & SHORTCUTS</p><h2>Question the signal.<br /><em>Inspect the evidence.</em></h2><p>Review target reconstruction, proxy, identifier, and temporal risks. Cross-partition and pipeline checks require authenticated execution evidence; unavailable checks stay visibly incomplete.</p><p className="feature-note">A confirmed arithmetic relationship is evidence of reconstruction. Whether it leaks future information depends on what is available at prediction time.</p><a className="landing-text-link" href="#engineering">See the engineering evidence <ArrowRight size={18} /></a></div><div className="feature-art"><Artwork name="verification" /><span className="art-caption">CONCEPT STUDY / TRANSPARENT VERIFICATION</span></div></article>
        <article className="training-feature"><div><FileCode2 className="feature-icon" size={28} /><p className="landing-label">REPRODUCIBLE BY CONSTRUCTION</p><h2>The code you inspect.<br /><em>The code that ran.</em></h2><p>Review and approve a plan. Follow its Decision Ledger. Execute generated training code, compare recorded results, and export a portable package with verified source and SHA-256 identity.</p><Link className="landing-text-link" to="/experiments">Explore experiments <ArrowRight size={18} /></Link></div><Artwork name="reproduce" /><div className="training-principles"><span><Fingerprint size={18} /> Verified package identity</span><span><FileCode2 size={18} /> Generate, then execute</span><span><Database size={18} /> Recorded provenance</span></div></article>
        <article className="diagnostics-feature"><p className="landing-label">MODEL PERFORMANCE</p><h3>Understand the result.<br />Keep its limits in view.</h3><p>Inspect recorded metrics and native diagnostics for supported runs, including task-specific error views and estimator-native feature importance. Coverage depends on the model and available artifacts. Feature importance is not causal attribution.</p><Link className="landing-text-link" to="/models">Open model registry <ArrowRight size={18} /></Link></article>
      </section>

      <section id="engineering" data-reveal className="landing-section engineering-section"><div className="landing-container"><SectionLabel number="05">PROOF, WITH PROVENANCE</SectionLabel><h2>Engineering you<br />can <em>inspect.</em></h2><div className="proof-grid"><article><strong>17,379<span>/ 17,379</span></strong><h3>Rows verified</h3><p>Bike Sharing arithmetic reconstruction: <code>cnt = casual + registered</code>. A local pre-training scan; split and pipeline checks were unsupported.</p><a href="https://github.com/sambaran01/Glassbox/blob/main/docs/leakage-engine.md">Repository evidence record <ArrowUpRight size={14} /></a></article><article><strong>SHA<span>–256</span></strong><h3>Integrity that can be checked</h3><p>Package manifests bind files to checksums. Generated training source is checked against the executed script before publication.</p><Link to="/documentation">Read the workflow <ArrowUpRight size={14} /></Link></article><article><strong>01<span> / LEDGER</span></strong><h3>A visible decision trail</h3><p>Reasons, evidence, confidence, and alternatives travel with automatic decisions. Review risks before approving a training plan.</p><Link to="/reports">Explore recorded reports <ArrowUpRight size={14} /></Link></article></div><p className="proof-footnote">Local acceptance evidence. Hosted M6 acceptance remains pending. No universal scale or accuracy claim.</p></div></section>

      <section id="how-it-works" data-reveal className="landing-section landing-container how-section"><div><SectionLabel number="06">FROM DATA TO ARTIFACT</SectionLabel><h2>A deliberate path.<br /><em>At every step.</em></h2><img className="closing-brand" src="/brand/logo-256.webp" width="256" height="240" alt="Glassbox glass analytics cube" loading="lazy" /></div><ol className="process-list">{[
        ["Bring your data", "Upload CSV or Parquet to register and profile a dataset."],
        ["Understand what is there", "Inspect columns, data quality, distributions, and target-aware analysis."],
        ["Review before you run", "Inspect risks, choose predictors, and approve the training plan."],
        ["Train with a visible record", "Follow execution and compare the recorded model results."],
        ["Take the evidence with you", "Inspect diagnostics and export reproducible code and artifacts."],
      ].map(([title, description], index) => <li key={title}><span>0{index + 1}</span><div><h3>{title}</h3><p>{description}</p></div><ArrowUpRight size={18} /></li>)}</ol></section>

      <section className="final-cta landing-container"><p className="landing-label">YOUR DATA. YOUR DECISIONS.</p><h2>Build models<br />you can <em>explain.</em></h2><p>Start with your data. Keep every decision visible.</p><Link className="landing-button" to="/workspace">Open Glassbox <ArrowUpRight size={18} /></Link></section>
    </main>
    <footer className="landing-footer landing-container"><Link to="/welcome" aria-label="Glassbox home"><Logo /></Link><p>Transparent machine learning.<br />From first look to final artifact.</p><div><Link to="/documentation">Documentation</Link><a href="https://github.com/sambaran01/Glassbox">Source <ArrowUpRight size={14} /></a><span className="icon-attribution">Uicons by <a href="https://www.flaticon.com/uicons">Flaticon</a></span></div><span className="footer-edition">GLASSBOX / M6 SERVICE PREVIEW</span></footer>
  </div>;
}
